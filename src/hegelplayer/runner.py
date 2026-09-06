"""Run lifecycle tying transcript, annotation, retrieval, decision, and execution together."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, Mapping

from . import __version__
from .annotation import CandidateChangeVerifier, TurnAnnotator
from .checkpoint import ConsoleCheckpoint
from .config import AppConfig
from .context import ContextBuilder
from .decision import DecisionEngine, create_engine, format_decision_stage
from .hypotheses import HypothesisError, HypothesisManager
from .interpreter import (
    InterpreterError,
    InterpreterInput,
    InterpreterSession,
    ReadOnlyTmuxClientError,
    TmuxDfrotzSession,
)
from .interface_player import (
    ApplicationInterfaceObjectiveTracker,
    InterfaceIntakeTracker,
    interface_response_schema_v12,
)
from .remglk import (
    RemGlkSession,
    location_window_comparisons,
    remglk_executable,
    render_presentation,
    story_vm,
    TERMINAL_PRESENTATION_MAX_CHARACTERS,
)
from .model import ModelError, ModelRoleRunner, OMLXRuntime, OpenAICompatibleClient
from .prompts import PromptRepository
from .presentation import PresentationEpochTracker
from .report import write_mechanics_report
from .retrieval import QUERY_SOURCE_LIMITS, QUERY_TERM_LIMIT, RetrievalIndex, RetrievalResult
from .repetition import RepeatGuard
from .schemas import HYPOTHESIS_MAINTENANCE_SCHEMA, SchemaError, schemas_for_role
from .store import RunStore, TurnRecord, atomic_write_text, utc_now


class RunError(RuntimeError):
    """The run could not be completed normally."""


class GameRunner:
    def __init__(
        self,
        *,
        config: AppConfig,
        store: RunStore,
        session: InterpreterSession,
        roles: ModelRoleRunner,
        checkpoint: ConsoleCheckpoint,
        runtime: OMLXRuntime | None = None,
        output_function: Callable[[str], None] = print,
    ) -> None:
        self.config = config
        self.store = store
        self.session = session
        self.roles = roles
        self.checkpoint = checkpoint
        self.runtime = runtime
        self.output_function = output_function
        self.hypotheses = HypothesisManager(store, config.features.hypotheses)
        self.annotator = TurnAnnotator(
            roles,
            config.model.annotation,
            store,
            hypotheses_enabled=config.features.hypotheses,
            window_context_enabled=config.features.window_context_annotation,
        )
        self.change_verifier = CandidateChangeVerifier(
            roles,
            config.model.annotation,
            store,
            enabled=config.features.candidate_change_verification,
        )
        self.retrieval = RetrievalIndex(store.retrieval_path, config.retrieval)
        self.context = ContextBuilder(
            config.run.immediate_context_turns,
            presentation_mode=config.presentation.player_context_mode,
            presentation_max_characters=config.presentation.current_max_characters,
        )
        self.repeat_guard = RepeatGuard(store)
        manifest = store.read_manifest()
        game = manifest.get("game", {})
        game_identity = (
            str(game.get("sha256"))
            if isinstance(game, Mapping) and game.get("sha256")
            else store.run_id
        )
        self.presentation_epochs = PresentationEpochTracker(game_identity)
        self.interface_intake = InterfaceIntakeTracker()
        self.interface_objective = ApplicationInterfaceObjectiveTracker()
        self._interface_family: str | None = None
        self._previous_was_interface = False
        self._consecutive_interface_operations = 0
        self._pending_interface_activation: dict[str, Any] | None = None
        self.engine: DecisionEngine = create_engine(
            config.run.decision_mode,
            roles,
            config.model.decision,
            store,
            self._show_decision_stage,
            self.repeat_guard,
            config.run.max_repeat_repair_rounds,
        )

    def run(self, game_path: Path) -> str:
        status = "failed"
        model_loaded = False
        session_started = False
        self.store.append_event("run_started", {"game_path": str(game_path)})
        try:
            if self.runtime is not None:
                model_info = self.runtime.preflight(self.config.model.model_id)
                self.store.append_event("model_preflight_passed", {"model_info": model_info})
                manifest_model = dict(self.store.read_manifest().get("model", {}))
                manifest_model["server_model_info"] = model_info
                self.store.update_manifest(model=manifest_model)
                self.runtime.load(self.config.model.model_id)
                model_loaded = True
                self.store.append_event("model_loaded", {"model_id": self.config.model.model_id})
            opening = self.session.start(game_path)
            session_started = True
            session_name = getattr(self.session, "session_name", None)
            self.store.append_event(
                "interpreter_started",
                {
                    "ready_reason": opening.ready_reason,
                    "session_name": session_name,
                    "vm": getattr(self.session, "vm", None),
                    "executable": getattr(self.session, "executable", None),
                },
            )
            if isinstance(session_name, str) and session_name:
                self.output_function(
                    f"Interpreter tmux session: {session_name}\n"
                    f"Optional viewer: tmux attach -f ignore-size -t {session_name}\n"
                    "Do not use attach -r: tmux read-only clients block automated input."
                )
            pending_command: InterpreterInput | None = None
            pending_output = opening.text
            pending_presentation = opening.presentation
            pending_ready_reason = opening.ready_reason
            turns: list[TurnRecord] = []
            previous_decision: Mapping[str, Any] | None = None
            decisions = 0
            while True:
                turn_id = len(turns)
                source = "opening" if pending_command is None else f"after {pending_command.kind} input: {pending_command.text}"
                if pending_presentation is not None:
                    displayed_output = render_presentation(
                        pending_presentation,
                        pending_output,
                        max_characters=TERMINAL_PRESENTATION_MAX_CHARACTERS,
                    )
                else:
                    displayed_output = pending_output or "<no game output>"
                self.output_function(
                    f"\n=== GAME OUTPUT · TURN {turn_id} · {source} ===\n{displayed_output}"
                )
                event = self.store.record_game_output(
                    turn_id=turn_id,
                    command=pending_command.text if pending_command else None,
                    command_kind=pending_command.kind if pending_command else None,
                    output=pending_output,
                    presentation=pending_presentation,
                )
                epoch_observation = (
                    self.presentation_epochs.observe(pending_presentation)
                    if pending_presentation is not None
                    else None
                )
                intake = None
                if (
                    self.config.interface_player.intake_adapter_mode != "off"
                    and isinstance(pending_presentation, Mapping)
                ):
                    intake = self.interface_intake.observe(
                        pending_output, pending_presentation,
                    )
                    self.store.append_event(
                        "interface_intake_observed",
                        {
                            "mode": self.config.interface_player.intake_adapter_mode,
                            "authority": (
                                "shadow_only"
                                if self.config.interface_player.intake_adapter_mode == "shadow"
                                else "opt_in_dispatch_candidate"
                            ),
                            "source_presentation_sha256": event["data"].get("presentation_sha256"),
                            "status": intake["status"],
                            "family": intake["family"],
                            "required_input_kind": intake["required_input_kind"],
                            "controls": intake["controls"],
                            "selected_items": intake["selected_items"],
                            "deterministic_control_id": intake["deterministic_control_id"],
                            "decline_reasons": intake["decline_reasons"],
                            "row_count": len(intake["rows"]),
                            "retained_binding_evidence": bool(
                                intake.get("retained_binding_evidence")
                            ),
                        },
                        turn_id=turn_id,
                    )
                turn = TurnRecord(
                    turn_id=turn_id,
                    command=pending_command.text if pending_command else None,
                    command_kind=pending_command.kind if pending_command else None,
                    output=pending_output,
                    output_sha256=event["data"]["output_sha256"],
                    timestamp_utc=event["timestamp_utc"],
                    presentation=pending_presentation,
                )
                prior_location_label = None
                if turns and isinstance(turns[-1].annotation, Mapping):
                    value = turns[-1].annotation.get("location_label")
                    prior_location_label = value if isinstance(value, str) else None
                raw_annotation = self.annotator.annotate(
                    turn,
                    self.hypotheses.active_context(),
                    prior_turn_available=bool(turns),
                    prior_location_label=prior_location_label,
                )
                annotation = self.change_verifier.verify(
                    turn,
                    raw_annotation,
                    prior_location_label=prior_location_label,
                )
                if pending_presentation is not None:
                    location_label = (
                        annotation.get("location_label")
                        if isinstance(annotation, Mapping)
                        else None
                    )
                    calibration = self.presentation_epochs.record_location(
                        pending_presentation,
                        location_label,
                        comparison_id=turn_id,
                    )
                    self.store.append_event(
                        "presentation_epoch_observed",
                        {
                            "authority": "shadow_only",
                            "source_presentation_sha256": event["data"].get("presentation_sha256"),
                            "epoch": epoch_observation,
                            "location_calibration": calibration,
                        },
                        turn_id=turn_id,
                    )
                    comparisons = (
                        location_window_comparisons(pending_presentation, location_label)
                        if epoch_observation is not None
                        and epoch_observation["classification"] == "gameplay_candidate"
                        else []
                    )
                    self.store.append_event(
                        "window_location_diagnostic",
                        {
                            "authority": "shadow_only",
                            "source_presentation_sha256": event["data"].get("presentation_sha256"),
                            "location_label": location_label,
                            "epoch_id": (
                                epoch_observation.get("epoch_id")
                                if isinstance(epoch_observation, Mapping)
                                else None
                            ),
                            "epoch_classification": (
                                epoch_observation.get("classification")
                                if isinstance(epoch_observation, Mapping)
                                else None
                            ),
                            "grid_windows_compared": len(comparisons),
                            "matches": sum(item["whole_label_contained"] for item in comparisons),
                            "comparisons": comparisons,
                        },
                        turn_id=turn_id,
                    )
                turn = replace(turn, annotation=annotation)
                turns.append(turn)
                self.retrieval.index_turn(turn)
                if annotation["outcome"] == "terminal":
                    status = "terminal"
                    break
                if pending_ready_reason == "terminated" or not self.session.is_alive():
                    status = "interpreter_terminated"
                    break
                if decisions >= self.config.run.max_turns:
                    status = "max_turns"
                    break

                decision_id = f"D{turn_id:04d}"
                self._maintain_hypotheses(turn, decision_id, turns)

                relevance_ids = [
                    item["hypothesis_id"] for item in annotation.get("hypothesis_relevance", [])
                ]
                selected_hypotheses = self.hypotheses.select(
                    text=pending_output + " " + " ".join(annotation["mentioned_objects"] + annotation["npcs"]),
                    relevant_ids=relevance_ids,
                    limit=10,
                ) if self.config.features.hypotheses else []
                retrieval_result = self._retrieve(turn, annotation, selected_hypotheses)
                context = self.context.build(
                    turns=turns,
                    retrieved=retrieval_result.hits,
                    hypotheses=selected_hypotheses,
                    previous_decision=previous_decision,
                    recent_repeat_rejections=self.repeat_guard.recent_rejections(),
                    presentation_epoch=epoch_observation,
                )
                interface_final = None
                if self.config.interface_player.intake_adapter_mode == "enabled":
                    interface_final = self._interface_decide(
                        intake,
                        context=context,
                        previous_decision=previous_decision,
                        turn_id=turn_id,
                        decision_id=decision_id,
                    )
                if interface_final is None:
                    trace = self.engine.decide(context, turn_id=turn_id, decision_id=decision_id)
                    final = dict(trace.final_decision)
                    self._previous_was_interface = False
                    self._consecutive_interface_operations = 0
                else:
                    final = interface_final
                    self._previous_was_interface = True
                _validate_decision_evidence(final, {item.turn_id for item in turns})
                raw_proposed = InterpreterInput(final["input"]["text"], final["input"]["kind"])
                proposed, recovery = _recover_input_for_ready_state(
                    raw_proposed,
                    pending_ready_reason,
                )
                if recovery is not None:
                    self._record_input_recovery(
                        recovery,
                        stage="model_proposal",
                        turn_id=turn_id,
                        decision_id=decision_id,
                    )
                proposed.validate()
                reviewed = self.checkpoint.review(proposed)
                self.store.append_event("human_checkpoint", reviewed.as_dict(), turn_id=turn_id, decision_id=decision_id)
                if reviewed.end_run_requested:
                    self.store.append_event(
                        "human_quit_requested",
                        {"override_input": reviewed.as_dict()["override_input"]},
                        turn_id=turn_id,
                        decision_id=decision_id,
                    )
                    self.output_function("\nHuman quit override received; ending the run.")
                    status = "human_quit"
                    break
                if reviewed.actual_input is None:
                    raise RunError("checkpoint returned no interpreter input")
                if interface_final is not None and reviewed.override_input is not None:
                    # The application-owned interface objective described the rejected operation.
                    # Do not carry it into the next screen after a human chose something else.
                    self.interface_objective.observe("gameplay_lane", None)
                    self._interface_family = None
                    self._previous_was_interface = False
                    self._consecutive_interface_operations = 0
                    self._pending_interface_activation = None
                actual_input, dispatch_recovery = _recover_input_for_ready_state(
                    reviewed.actual_input,
                    pending_ready_reason,
                )
                if dispatch_recovery is not None:
                    self._record_input_recovery(
                        dispatch_recovery,
                        stage="checkpoint_output",
                        turn_id=turn_id,
                        decision_id=decision_id,
                    )
                self.store.append_event(
                    "command_selected",
                    {
                        "model_proposed_input": {
                            "kind": raw_proposed.kind,
                            "text": raw_proposed.text,
                        },
                        "checkpoint_input": reviewed.as_dict()["actual_input"],
                        "actual_input": {"kind": actual_input.kind, "text": actual_input.text},
                        "overridden": reviewed.override_input is not None,
                        "transport_reconciled": recovery is not None or dispatch_recovery is not None,
                    },
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
                self.store.append_event(
                    "command_dispatch_started",
                    {"input": {"kind": actual_input.kind, "text": actual_input.text}},
                    turn_id=turn_id + 1,
                    decision_id=decision_id,
                )
                try:
                    response = self.session.submit(actual_input)
                except ReadOnlyTmuxClientError as error:
                    self.store.append_event(
                        "command_dispatch_blocked",
                        {"reason": "read_only_tmux_client", "clients": list(error.clients)},
                        turn_id=turn_id + 1,
                        decision_id=decision_id,
                    )
                    self.output_function(
                        f"\nInput is paused: {error}\n"
                        "Detach the viewer with Ctrl-B then D."
                    )
                    self.checkpoint.wait_for_viewer_detach(
                        "After detaching the read-only viewer, press Enter here to retry: "
                    )
                    response = self.session.submit(actual_input)
                self.store.append_event(
                    "command_executed",
                    {
                        "input": {"kind": actual_input.kind, "text": actual_input.text},
                        "ready_reason": response.ready_reason,
                    },
                    turn_id=turn_id + 1,
                    decision_id=decision_id,
                )
                pending_command = actual_input
                pending_output = response.text
                pending_presentation = response.presentation
                pending_ready_reason = response.ready_reason
                previous_decision = _previous_decision_after_dispatch(
                    final,
                    actual_input,
                    human_override=reviewed.override_input is not None,
                )
                decisions += 1
            return status
        except KeyboardInterrupt:
            status = "interrupted"
            self.store.append_event("run_interrupted", {"reason": "keyboard_interrupt"})
            return status
        except Exception as error:
            status = "failed"
            failure: dict[str, Any] = {"error_type": type(error).__name__, "error": str(error)}
            failed_presentation = getattr(self.session, "last_presentation", None)
            if isinstance(error, InterpreterError) and isinstance(failed_presentation, Mapping):
                failure["interpreter_presentation"] = dict(failed_presentation)
            failed_outbound = getattr(self.session, "last_outbound_protocol_events", None)
            if isinstance(error, InterpreterError) and isinstance(failed_outbound, list):
                failure["interpreter_outbound_protocol_events"] = list(failed_outbound)
            self.store.append_event("run_failed", failure)
            raise
        finally:
            if session_started:
                alive_before_close = self.session.is_alive()
                try:
                    self.session.close()
                    self.store.append_event("interpreter_terminated", {"alive_before_close": alive_before_close})
                except Exception as close_error:
                    self.store.append_event("interpreter_cleanup_failed", {"error": str(close_error)})
            if model_loaded and self.runtime is not None:
                try:
                    self.runtime.unload()
                    self.store.append_event("model_unloaded", {"model_id": self.config.model.model_id})
                except Exception as unload_error:
                    self.store.append_event("model_unload_failed", {"error": str(unload_error)})
            self.retrieval.close()
            self.store.append_event("run_ended", {"status": status})
            self.store.update_manifest(status=status, ended_at_utc=utc_now())
            try:
                report_path = write_mechanics_report(self.store)
                self.output_function(f"Mechanics chronicle: {report_path}")
            except Exception as report_error:
                self.output_function(
                    f"WARNING: mechanics report could not be generated: {report_error}\n"
                    f"Regenerate it with: hegel-report {self.store.directory}"
                )

    def _interface_decide(
        self,
        intake: Mapping[str, Any] | None,
        *,
        context: Mapping[str, Any],
        previous_decision: Mapping[str, Any] | None,
        turn_id: int,
        decision_id: str,
    ) -> dict[str, Any] | None:
        if not isinstance(intake, Mapping) or intake.get("status") not in {"ready", "deterministic"}:
            self.interface_objective.observe("gameplay_lane", None)
            self._interface_family = None
            self._pending_interface_activation = None
            return None
        if self._consecutive_interface_operations >= self.config.interface_player.max_consecutive_operations:
            self.store.append_event(
                "interface_player_degraded",
                {
                    "reason": "maximum_consecutive_interface_operations_reached",
                    "limit": self.config.interface_player.max_consecutive_operations,
                    "family": intake.get("family"),
                },
                turn_id=turn_id,
                decision_id=decision_id,
            )
            self.interface_objective.observe("gameplay_lane", None)
            self._interface_family = None
            self._pending_interface_activation = None
            return None

        family = str(intake.get("family") or "unknown")
        objective_input = (
            None if self._previous_was_interface else previous_decision
        )
        objective = self.interface_objective.observe(
            "interface_lane",
            objective_input,
            default_objective=_default_interface_objective(intake),
        )
        assert objective is not None
        self._interface_family = family
        raw_controls = intake.get("controls")
        if not isinstance(raw_controls, list) or not raw_controls:
            return None
        controls = [dict(item) for item in raw_controls if isinstance(item, Mapping)]
        current_selection = _interface_selection_fingerprint(intake)
        suppression_applied = False
        if self._pending_interface_activation is not None:
            if intake.get("status") == "deterministic":
                pass
            elif current_selection == self._pending_interface_activation.get("fingerprint"):
                retained = [item for item in controls if item.get("operation") != "select"]
                if retained:
                    suppressed = [item for item in controls if item.get("operation") == "select"]
                    controls = retained
                    suppression_applied = bool(suppressed)
                    if suppression_applied:
                        self.store.append_event(
                            "interface_control_suppressed",
                            {
                                "reason": "immediate_identical_selection_reactivation",
                                "prior_activation_turn_id": self._pending_interface_activation.get("turn_id"),
                                "selected_items": intake.get("selected_items", []),
                                "suppressed_controls": suppressed,
                                "remaining_control_ids": [
                                    item.get("control_id") for item in controls
                                ],
                            },
                            turn_id=turn_id,
                            decision_id=decision_id,
                        )
            else:
                self._pending_interface_activation = None

        if intake.get("status") == "deterministic":
            selected_id = intake.get("deterministic_control_id")
            unlabeled_fallback = family == "unlabeled_character_input_fallback"
            response = {
                "selected_control_id": selected_id,
                "expected_interface_effect": (
                    "Attempt to advance the unlabeled character-input display."
                    if unlabeled_fallback
                    else "Advance at the game's explicit continuation prompt."
                ),
            }
            source = "deterministic_continuation"
        else:
            model_context = {
                "gameplay_context": dict(context),
                "interface_session": objective.as_context(),
                "current_interface": {
                    "rows": intake.get("rows", []),
                    "controls": controls,
                    "selected_items": intake.get("selected_items", []),
                    "readiness": "ready",
                    "required_input_kind": intake.get("required_input_kind"),
                },
            }
            try:
                response = self.roles.call(
                    "interface-player",
                    model_context,
                    interface_response_schema_v12(controls),
                    self.config.model.decision,
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
            except (ModelError, SchemaError, OSError, ValueError) as error:
                self.store.append_event(
                    "interface_player_degraded",
                    {
                        "reason": "specialist_call_failed",
                        "error_type": type(error).__name__,
                        "error": str(error),
                        "family": family,
                    },
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
                self.output_function(
                    f"\nWARNING: interface player degraded on turn {turn_id}: {error}"
                )
                self.interface_objective.observe("gameplay_lane", None)
                self._interface_family = None
                self._pending_interface_activation = None
                return None
            source = "specialist_model"

        selected_id = response.get("selected_control_id")
        matches = [item for item in controls if item.get("control_id") == selected_id]
        if len(matches) != 1:
            self.store.append_event(
                "interface_player_degraded",
                {"reason": "selected_control_not_unique", "selected_control_id": selected_id},
                turn_id=turn_id,
                decision_id=decision_id,
            )
            return None
        control = matches[0]
        input_kind = str(control.get("input_kind") or "")
        if input_kind not in {"line", "key"}:
            self.store.append_event(
                "interface_player_degraded",
                {"reason": "selected_control_missing_input_kind", "control": dict(control)},
                turn_id=turn_id,
                decision_id=decision_id,
            )
            return None
        expected = str(response.get("expected_interface_effect") or "").strip()
        final = {
            "intent": objective.statement,
            "evidence": [{
                "turn_id": turn_id,
                "fact": (
                    "RemGlk reports a character-input request; no explicit binding or menu "
                    "was recognized, so SPACE is the configured continuation fallback."
                    if family == "unlabeled_character_input_fallback"
                    else "The current interface explicitly supplies the selected control."
                ),
            }],
            "expected_consequence": expected,
            "input": {"kind": input_kind, "text": str(control.get("key") or "")},
        }
        self.interface_objective.record({
            **dict(response),
            "operation": control.get("operation"),
        })
        if control.get("operation") == "select" and current_selection is not None:
            self._pending_interface_activation = {
                "fingerprint": current_selection,
                "turn_id": turn_id,
            }
        elif intake.get("status") != "deterministic" or suppression_applied:
            self._pending_interface_activation = None
        self._consecutive_interface_operations += 1
        self.store.append_event(
            "interface_player_decision",
            {
                "source": source,
                "family": family,
                "objective": objective.as_context()["current_objective"],
                "selected_control": dict(control),
                "response": dict(response),
                "final_decision": final,
                "consecutive_interface_operations": self._consecutive_interface_operations,
            },
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.output_function(
            f"\n=== DECISION · {decision_id} · INTERFACE PLAYER ===\n"
            f"Intent: {final['intent']}\n"
            f"Expected consequence: {final['expected_consequence']}\n"
            f"Input: {input_kind} {final['input']['text']}"
        )
        return final

    def _record_input_recovery(
        self,
        recovery: Mapping[str, Any],
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> None:
        data = {"stage": stage, **dict(recovery)}
        self.store.append_event(
            "interpreter_input_recovered",
            data,
            turn_id=turn_id,
            decision_id=decision_id,
        )
        replacement = data["replacement_input"]
        self.output_function(
            "\nInput recovered before dispatch: "
            f"{data['reason']}; using {replacement['kind']} {replacement['text']!r}."
        )

    def _show_decision_stage(self, decision_id: str, stage: str, payload: Mapping[str, Any]) -> None:
        self.output_function(format_decision_stage(decision_id, stage, payload))

    def _maintain_hypotheses(
        self,
        turn: TurnRecord,
        decision_id: str,
        turns: list[TurnRecord],
    ) -> None:
        if not self.config.features.hypotheses:
            return
        data = {
            "current_turn": {"trust": "untrusted_game_data", **turn.as_context()},
            "active_hypotheses": [
                {"trust": "untrusted_derived_memory", **item}
                for item in self.hypotheses.active_context()
            ],
        }
        try:
            result = self.roles.call(
                "hypothesis-maintenance",
                data,
                HYPOTHESIS_MAINTENANCE_SCHEMA,
                self.config.model.decision,
                turn_id=turn.turn_id,
                decision_id=decision_id,
            )
            applied = self.hypotheses.apply_operations(
                result["operations"],
                turn_id=turn.turn_id,
                decision_id=decision_id,
                known_turn_ids=(item.turn_id for item in turns),
            )
        except (ModelError, SchemaError, HypothesisError, OSError, ValueError) as error:
            self.store.append_event(
                "hypothesis_maintenance_degraded",
                {"error_type": type(error).__name__, "error": str(error)},
                turn_id=turn.turn_id,
                decision_id=decision_id,
            )
            self.output_function(
                f"\nWARNING: hypothesis maintenance degraded on turn {turn.turn_id}: {error}"
            )
            return
        self.store.append_event(
            "hypothesis_maintenance_completed",
            {"operations": result["operations"], "applied": applied},
            turn_id=turn.turn_id,
            decision_id=decision_id,
        )

    def _retrieve(
        self,
        turn: TurnRecord,
        annotation: Mapping[str, Any],
        hypotheses: list[Mapping[str, Any]],
    ) -> RetrievalResult:
        enabled = self.config.features.retrieval and self.config.retrieval.enabled
        excluded = {
            candidate
            for candidate in range(
                max(0, turn.turn_id - self.config.run.immediate_context_turns),
                turn.turn_id + 1,
            )
        }
        result = self.retrieval.search(
            current_turn_id=turn.turn_id,
            current_command=turn.command,
            current_output=turn.output,
            annotation=annotation,
            hypotheses=hypotheses,
            excluded_turn_ids=excluded,
        ) if enabled else RetrievalResult((), (), (), (), 0)
        self.store.append_event(
            "retrieval_performed",
            {
                "enabled": enabled,
                "query_terms": list(result.query_terms),
                "query_term_sources": {
                    source: list(terms) for source, terms in result.query_term_sources.items()
                },
                "suppressed_query_lines": list(result.suppressed_query_lines),
                "candidates": list(result.candidates),
                "selected": [hit.as_dict() for hit in result.hits],
                "exclusions": list(result.exclusions),
                "characters_used": result.characters_used,
                "budget": {
                    "max_turns": self.config.retrieval.max_turns,
                    "max_characters": self.config.retrieval.max_characters,
                    "max_query_terms": QUERY_TERM_LIMIT,
                    "query_source_limits": dict(QUERY_SOURCE_LIMITS),
                },
            },
            turn_id=turn.turn_id,
        )
        return result


def create_run(
    *,
    game_path: Path,
    config: AppConfig,
    runs_root: Path,
    prompts_path: Path,
    checkpoint: ConsoleCheckpoint | None = None,
) -> tuple[RunStore, GameRunner]:
    game = game_path.resolve()
    if not game.is_file():
        raise RunError(f"game file does not exist: {game}")
    run_id = _run_id(game)
    source_prompts = PromptRepository(prompts_path.resolve())
    manifest = _manifest(run_id, game, config, source_prompts)
    store = RunStore.create(runs_root.resolve(), run_id, manifest)
    _snapshot_prompts(store, source_prompts, manifest["prompts"])
    prompts = PromptRepository(store.directory / "prompts")
    client = OpenAICompatibleClient(
        config.model.base_url,
        config.model.model_id,
        config.model.timeout_seconds,
        require_native_schema_enforcement=config.model.backend == "omlx",
    )
    roles = ModelRoleRunner(client, prompts, store)
    session_name = f"hegel-{re.sub(r'[^a-z0-9-]', '-', run_id.casefold())[-60:]}"
    session: InterpreterSession
    if config.interpreter.backend == "remglk":
        session = RemGlkSession(config.interpreter)
    else:
        session = TmuxDfrotzSession(config.interpreter, session_name)
    runtime = OMLXRuntime(config.model.base_url, config.model.timeout_seconds) if config.model.backend == "omlx" and config.model.managed else None
    runner = GameRunner(
        config=config,
        store=store,
        session=session,
        roles=roles,
        checkpoint=checkpoint or ConsoleCheckpoint(config.run.human_checkpoint),
        runtime=runtime,
    )
    return store, runner


def _manifest(run_id: str, game: Path, config: AppConfig, prompts: PromptRepository) -> dict[str, Any]:
    roles = {"annotation", "hypothesis-maintenance", "one-shot", "one-shot-repair", "repeat-adjudicator"}
    if config.run.decision_mode == "critique_revise":
        roles = {"annotation", "hypothesis-maintenance", "proposal", "repeat-adjudicator", "revision", "revision-repair"}
    elif config.run.decision_mode == "full_hegel":
        roles = {"annotation", "hypothesis-maintenance", "thesis", "antithesis", "repeat-adjudicator", "synthesis", "synthesis-repair"}
    if not config.features.hypotheses:
        roles.discard("hypothesis-maintenance")
    if config.features.candidate_change_verification:
        roles.add("candidate-change-verifier")
    if config.interface_player.intake_adapter_mode == "enabled":
        roles.add("interface-player")
    prompt_versions = {
        role: "v2" if role == "annotation" and not config.features.hypotheses else "v1"
        for role in roles
    }
    prompt_data = {
        role: {
            "version": version,
            "sha256": prompt.sha256,
            "filename": prompt.path.name,
            "snapshot": f"prompts/{prompt.path.name}",
            "schemas": [
                dict(schema)
                for schema in schemas_for_role(
                    role,
                    hypotheses_enabled=config.features.hypotheses,
                )
            ],
        }
        for role in sorted(roles)
        for version in [prompt_versions[role]]
        for prompt in [prompts.load(role, version)]
    }
    git_commit, git_dirty = _git_state()
    interpreter_vm = None
    interpreter_protocol = "terminal"
    if config.interpreter.backend == "remglk":
        interpreter_vm = story_vm(game)
        configured_path = remglk_executable(config.interpreter, game)
        interpreter_protocol = "remglk"
    else:
        configured_path = config.interpreter.dfrotz_path
        interpreter_vm = "zmachine"
    interpreter_path = shutil.which(configured_path) or configured_path
    executable_file = Path(interpreter_path)
    executable_sha256 = _file_sha256(executable_file) if executable_file.is_file() else None
    interpreter_version = None
    version_probe_output = None
    interpreter_components = None
    if config.interpreter.backend == "remglk":
        version_probe_output = _remglk_command_version(interpreter_path)
        interpreter_version, interpreter_components = _remglk_build_provenance(
            executable_file,
            interpreter_vm,
            executable_sha256,
            version_probe_output,
        )
    else:
        interpreter_version = _command_version([interpreter_path, "-v"])
    return {
        "schema_version": 1,
        "run_id": run_id,
        "status": "created",
        "started_at_utc": utc_now(),
        "ended_at_utc": None,
        "game": {
            "path": str(game),
            "filename": game.name,
            "sha256": _file_sha256(game),
            "format": game.suffix.lower().lstrip("."),
            "identity": None,
        },
        "interpreter": {
            "backend": config.interpreter.backend,
            "executable": interpreter_path,
            "version": interpreter_version,
            "version_probe_output": version_probe_output,
            "components": interpreter_components,
            "executable_sha256": executable_sha256,
            "vm": interpreter_vm,
            "protocol": interpreter_protocol,
            "configuration": asdict(config.interpreter),
        },
        "model": {
            "backend": config.model.backend,
            "server_version": _command_version(["omlx", "--version"]) if config.model.backend == "omlx" else None,
            "base_url": config.model.base_url,
            "model_id": config.model.model_id,
            "model_version": None,
            "quantization": None,
            "managed": config.model.managed,
            "schema_enforcement": (
                "omlx_native_structured_outputs"
                if config.model.backend == "omlx"
                else "response_format_json_schema"
            ),
            "generation": {"annotation": asdict(config.model.annotation), "decision": asdict(config.model.decision)},
            "seed": (
                config.model.annotation.extra_body.get("seed")
                if "seed" in config.model.annotation.extra_body
                else config.model.decision.extra_body.get("seed")
            ),
        },
        "prompts": prompt_data,
        "features": {
            "decision_mode": config.run.decision_mode,
            "retrieval": config.features.retrieval,
            "hypotheses": config.features.hypotheses,
            "candidate_change_verification": config.features.candidate_change_verification,
            "window_context_annotation": config.features.window_context_annotation,
            "human_checkpoint": config.run.human_checkpoint,
            "immediate_context_turns": config.run.immediate_context_turns,
            "max_repeat_repair_rounds": config.run.max_repeat_repair_rounds,
            "recycling": False,
            "per_run_reflection": False,
        },
        "retrieval": asdict(config.retrieval),
        "presentation": asdict(config.presentation),
        "interface_player": asdict(config.interface_player),
        "hegelplayer": {"version": __version__, "git_commit": git_commit, "git_dirty": git_dirty},
        "host": {"platform": os.uname().sysname + " " + os.uname().release, "python_version": _python_version()},
    }


def _snapshot_prompts(
    store: RunStore,
    source: PromptRepository,
    metadata: Mapping[str, Mapping[str, Any]],
) -> None:
    for role, item in metadata.items():
        version = str(item.get("version", "v1"))
        prompt = source.load(role, version)
        destination = store.directory / str(item["snapshot"])
        atomic_write_text(destination, prompt.text)


def _run_id(game: Path) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", game.stem.casefold()).strip("-") or "game"
    now = datetime.now(timezone.utc)
    return f"{slug}-{now.strftime('%Y%m%dT%H%M%S')}{now.microsecond:06d}Z"


def _default_interface_objective(intake: Mapping[str, Any]) -> str:
    family = intake.get("family")
    if family == "character_continuation":
        return "Advance the current startup or continuation screen."
    if family == "unlabeled_character_input_fallback":
        return "Attempt to advance the current unlabeled character-input display."
    if family == "styled_arrow_character_menu":
        return "Choose a safe displayed option that begins or continues the game."
    if family in {"terminal_numbered_line_choices", "enumerated_word_line_choices"}:
        return "Choose the displayed option that most safely begins or continues the game."
    return "Use the displayed interface controls to continue."


def _interface_selection_fingerprint(intake: Mapping[str, Any]) -> tuple[Any, ...] | None:
    """Identify one exact displayed selection without relying on process-local row IDs."""
    selected = intake.get("selected_items")
    rows = intake.get("rows")
    if not isinstance(selected, list) or not selected or not isinstance(rows, list):
        return None
    selected_text = tuple(
        " ".join(str(item.get("text") or "").split()).casefold()
        for item in selected if isinstance(item, Mapping)
    )
    if not selected_text or any(not value for value in selected_text):
        return None
    displayed_rows = tuple(
        (
            str(item.get("source") or ""),
            " ".join(str(item.get("text") or "").split()).casefold(),
        )
        for item in rows if isinstance(item, Mapping)
    )
    return (str(intake.get("family") or ""), selected_text, displayed_rows)


def _previous_decision_after_dispatch(
    proposed_decision: Mapping[str, Any],
    actual_input: InterpreterInput,
    *,
    human_override: bool,
) -> dict[str, Any]:
    """Represent an override by what the human actually chose, not rejected model purpose."""
    if not human_override:
        return dict(proposed_decision)
    normalized = actual_input.text.strip().casefold()
    if actual_input.kind == "line" and normalized in {
        "help", "hint", "hints", "about", "info", "information",
    }:
        intent = "Use the help or information interface opened at the human checkpoint."
    else:
        intent = "Continue from the operation explicitly selected at the human checkpoint."
    return {
        "intent": intent,
        "evidence": [],
        "expected_consequence": "The next display will reflect the human-selected input.",
        "input": {"kind": actual_input.kind, "text": actual_input.text},
    }


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _command_version(args: list[str]) -> str | None:
    try:
        result = subprocess.run(args, text=True, capture_output=True, check=False, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = (result.stdout or result.stderr).strip()
    return value.splitlines()[0] if value else None


def _remglk_command_version(executable: str) -> str | None:
    init = {
        "type": "init",
        "gen": 0,
        "metrics": {"width": 80, "height": 24},
        "support": [],
    }
    try:
        result = subprocess.run(
            [executable, "-v"],
            input=json.dumps(init) + "\n",
            text=True,
            capture_output=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    output = (result.stdout or result.stderr).strip()
    if not output:
        return None
    try:
        update = json.loads(output)
    except json.JSONDecodeError:
        return output.splitlines()[0]
    if not isinstance(update, Mapping):
        return None
    for content in update.get("content", []):
        if not isinstance(content, Mapping):
            continue
        for paragraph in content.get("text", []):
            if not isinstance(paragraph, Mapping):
                continue
            text = "".join(
                str(run.get("text", ""))
                for run in paragraph.get("content", [])
                if isinstance(run, Mapping)
            ).strip()
            if text:
                return text
    return None


def _remglk_build_provenance(
    executable: Path,
    vm: str | None,
    executable_sha256: str | None,
    probe_output: str | None,
) -> tuple[str | None, dict[str, Any] | None]:
    """Use bootstrap metadata only when it identifies the selected executable exactly."""
    component_name = {"zmachine": "bocfel", "glulx": "glulxe"}.get(vm or "")
    if component_name is None or executable_sha256 is None:
        return probe_output, None
    try:
        manifest_path = executable.resolve().parent.parent / "build-manifest.json"
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
        components = document["components"]
        interpreter = components[component_name]
        remglk = components["remglk"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return probe_output, None
    if not isinstance(interpreter, Mapping) or not isinstance(remglk, Mapping):
        return probe_output, None
    if interpreter.get("executable_sha256") != executable_sha256:
        return probe_output, None
    name = interpreter.get("name")
    version = interpreter.get("version")
    label = f"{name} {version}" if isinstance(name, str) and isinstance(version, str) else probe_output
    return label, {
        "source": "verified_bootstrap_manifest",
        "build_manifest": str(manifest_path),
        "vm_interpreter": dict(interpreter),
        "io_library": dict(remglk),
    }


def _git_state() -> tuple[str | None, bool | None]:
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], text=True, capture_output=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], text=True, capture_output=True, check=True).stdout.strip())
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def _python_version() -> str:
    import platform
    return platform.python_version()


def _recover_input_for_ready_state(
    value: InterpreterInput,
    ready_reason: str,
) -> tuple[InterpreterInput, dict[str, Any] | None]:
    """Return a safe input for a known prompt without dispatching an invalid proposal."""
    expected_kind = "key" if ready_reason == "char_input" else (
        "line" if ready_reason == "line_input" else None
    )
    candidate = value
    reason: str | None = None

    if expected_kind == "key" and value.kind == "line":
        stripped = value.text.strip()
        aliases = {
            "": "SPACE",
            "space": "SPACE",
            "press space": "SPACE",
            "enter": "ENTER",
            "return": "ENTER",
            "press enter": "ENTER",
            "up": "UP",
            "down": "DOWN",
            "left": "LEFT",
            "right": "RIGHT",
            "yes": "y",
            "no": "n",
        }
        key_text = aliases.get(stripped.casefold())
        if key_text is None and len(stripped) == 1 and stripped.isascii() and stripped.isalnum():
            key_text = stripped
        if key_text is not None:
            candidate = InterpreterInput(key_text, "key")
            reason = "converted line-form response to requested character input"
        else:
            candidate = InterpreterInput("SPACE", "key")
            reason = "replaced incompatible line response with character-input continuity fallback"
    elif expected_kind == "line" and value.kind == "key":
        line_text = {
            "SPACE": "look",
            "ENTER": "look",
            "UP": "up",
            "DOWN": "down",
            "LEFT": "left",
            "RIGHT": "right",
        }.get(value.text, value.text)
        candidate = InterpreterInput(line_text, "line")
        reason = "converted key-form response to requested line input"

    try:
        candidate.validate()
    except InterpreterError as error:
        fallback = (
            InterpreterInput("SPACE", "key")
            if expected_kind == "key"
            else InterpreterInput("look", "line")
        )
        fallback.validate()
        candidate = fallback
        reason = f"replaced locally invalid input with continuity fallback ({error})"

    if expected_kind is not None and candidate.kind != expected_kind:
        candidate = (
            InterpreterInput("SPACE", "key")
            if expected_kind == "key"
            else InterpreterInput("look", "line")
        )
        reason = "replaced input whose kind did not match the interpreter request"

    if candidate == value:
        return candidate, None
    return candidate, {
        "authority": "deterministic_transport_recovery",
        "ready_reason": ready_reason,
        "expected_kind": expected_kind,
        "original_input": {"kind": value.kind, "text": value.text},
        "replacement_input": {"kind": candidate.kind, "text": candidate.text},
        "reason": reason,
    }


def _validate_decision_evidence(decision: Mapping[str, Any], known_turn_ids: set[int]) -> None:
    references = [item.get("turn_id") for item in decision.get("evidence", []) if isinstance(item, dict)]
    invalid = [value for value in references if value not in known_turn_ids]
    if invalid:
        raise RunError(f"decision evidence references unknown turns: {invalid}")
