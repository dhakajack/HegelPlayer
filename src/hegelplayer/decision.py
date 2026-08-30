"""Ablatable one-shot, critique/revise, and Full Hegel decision engines."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import re
from typing import Any, Callable, Mapping

from .config import GenerationConfig
from .model import ModelError, ModelRoleRunner
from .repetition import RepeatAssessment, RepeatGuard, normalize_input
from .schemas import (
    CRITIQUE_SCHEMA,
    DECISION_SCHEMA,
    REPEAT_ADJUDICATION_SCHEMA,
    REPLACEMENT_DECISION_SCHEMA,
    REVISION_SCHEMA,
    SYNTHESIS_SCHEMA,
    SchemaError,
)
from .store import RunStore


@dataclass(frozen=True)
class DecisionTrace:
    decision_id: str
    mode: str
    final_decision: Mapping[str, Any]
    records: tuple[Mapping[str, Any], ...]


class DecisionEngine:
    mode: str

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        raise NotImplementedError


class _BaseDecisionEngine(DecisionEngine):
    def __init__(
        self,
        roles: ModelRoleRunner,
        generation: GenerationConfig,
        store: RunStore,
        observer: Callable[[str, str, Mapping[str, Any]], None] | None = None,
        repeat_guard: RepeatGuard | None = None,
        max_repeat_repair_rounds: int = 5,
    ) -> None:
        self.roles = roles
        self.generation = generation
        self.store = store
        self.observer = observer or (lambda decision_id, stage, payload: None)
        self.repeat_guard = repeat_guard or RepeatGuard(store)
        self.max_repeat_repair_rounds = max_repeat_repair_rounds

    def _call(self, role: str, data: Mapping[str, Any], schema: Mapping[str, Any], turn_id: int, decision_id: str) -> dict[str, Any]:
        return self.roles.call(role, data, schema, self.generation, turn_id=turn_id, decision_id=decision_id)

    def _call_or_fallback(
        self,
        role: str,
        data: Mapping[str, Any],
        schema: Mapping[str, Any],
        fallback: Mapping[str, Any],
        *,
        fallback_source: str,
        turn_id: int,
        decision_id: str,
    ) -> dict[str, Any]:
        try:
            return self._call(role, data, schema, turn_id, decision_id)
        except (ModelError, SchemaError, OSError, ValueError) as error:
            event_data = {
                "role": role,
                "error_type": type(error).__name__,
                "error": str(error),
                "fallback_source": fallback_source,
                "fallback": dict(fallback),
            }
            self.store.append_event(
                "model_role_fallback_used",
                event_data,
                turn_id=turn_id,
                decision_id=decision_id,
            )
            self.observer(decision_id, "role-fallback", event_data)
            return dict(fallback)

    def _assess(
        self,
        decision: Mapping[str, Any],
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> RepeatAssessment:
        assessment = self.repeat_guard.assess(decision)
        self.repeat_guard.record_detected(assessment, stage=stage, turn_id=turn_id, decision_id=decision_id)
        return assessment

    def _reject(
        self,
        assessment: RepeatAssessment,
        decision: Mapping[str, Any],
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
        adjudication: Mapping[str, Any] | None = None,
    ) -> None:
        rejection_reason = (
            f"adjudicator {adjudication['verdict']}: {adjudication['reason']}"
            if adjudication is not None else assessment.reason
        )
        self.repeat_guard.record_rejected(
            assessment,
            stage=stage,
            turn_id=turn_id,
            decision_id=decision_id,
            reason_override=rejection_reason,
            adjudication=adjudication,
        )
        self.store.append_event(
            "repeat_repair_started",
            {
                "stage": stage,
                "rejected_decision": dict(decision),
                "assessment": assessment.as_dict(),
                "adjudication": dict(adjudication) if adjudication is not None else None,
            },
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.observer(decision_id, "repeat-rejected", assessment.as_dict())

    def _adjudicate(
        self,
        context: Mapping[str, Any],
        assessment: RepeatAssessment,
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> dict[str, Any]:
        packet = self.repeat_guard.adjudication_packet(context, assessment)
        data = {"adjudication_packet": packet}
        timeline = packet["timeline"]
        matching_turn_id = timeline["matching_command"]["resulting_state_turn_id"]
        canonical_turn_ids = [turn["turn_id"] for turn in packet["canonical_turn_records"]]
        try:
            result = self._call(
                "repeat-adjudicator", data, REPEAT_ADJUDICATION_SCHEMA, turn_id, decision_id
            )
        except (ModelError, OSError, ValueError) as error:
            result = {
                "adjudicated_input": dict(packet["adjudicated_input"]),
                "latest_matching_turn_id": matching_turn_id,
                "verdict": "insufficient_evidence",
                "evidence": [],
                "reason": f"adjudicator failed closed: {type(error).__name__}: {error}",
            }
            self.store.append_event(
                "repeat_adjudication_failed",
                {
                    "stage": stage,
                    "input": dict(packet["adjudicated_input"]),
                    "normalized_input": dict(packet["normalized_input"]),
                    "timeline": dict(timeline),
                    "derived_location_transition": packet["derived_location_transition"],
                    "canonical_evidence_turn_ids": canonical_turn_ids,
                    "evidence_timing": [],
                    "error_type": type(error).__name__,
                    "error": str(error),
                    **result,
                },
                turn_id=turn_id,
                decision_id=decision_id,
            )
        else:
            self.store.append_event(
                "repeat_adjudication_completed",
                {
                    "stage": stage,
                    "input": {"kind": assessment.input_kind, "text": assessment.input_text},
                    "normalized_input": {
                        "kind": assessment.normalized_kind,
                        "text": assessment.normalized_text,
                    },
                    "timeline": dict(timeline),
                    "derived_location_transition": packet["derived_location_transition"],
                    "canonical_evidence_turn_ids": canonical_turn_ids,
                    "evidence_timing": _adjudication_evidence_timing(
                        result, assessment.latest_attempt.turn_id
                    ),
                    **result,
                },
                turn_id=turn_id,
                decision_id=decision_id,
            )
        self.observer(decision_id, "repeat-adjudication", result)
        return result

    def _apply_justified_adjudication(
        self,
        decision: Mapping[str, Any],
        adjudication: Mapping[str, Any],
    ) -> tuple[dict[str, Any], RepeatAssessment]:
        combined: list[dict[str, Any]] = []
        seen: set[tuple[object, object]] = set()
        for item in [*adjudication.get("evidence", []), *decision.get("evidence", [])]:
            if not isinstance(item, Mapping):
                continue
            key = (item.get("turn_id"), item.get("fact"))
            if key in seen:
                continue
            seen.add(key)
            combined.append(dict(item))
            if len(combined) == 4:
                break
        enriched = {
            **dict(decision),
            "evidence": combined,
        }
        return enriched, self.repeat_guard.assess(enriched)

    def _accept_repair(
        self,
        assessment: RepeatAssessment,
        decision: Mapping[str, Any],
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> None:
        self.repeat_guard.record_accepted(assessment, stage=stage, turn_id=turn_id, decision_id=decision_id)
        self.store.append_event(
            "repeat_proposal_repaired",
            {"stage": stage, "decision": dict(decision), "assessment": assessment.as_dict(include_latest_turn=False)},
            turn_id=turn_id,
            decision_id=decision_id,
        )

    def _forbid(
        self,
        forbidden: list[dict[str, Any]],
        assessment: RepeatAssessment,
        *,
        repair_round: int,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> None:
        normalized = (assessment.normalized_kind, assessment.normalized_text)
        if any(
            normalize_input(str(item["input"]["kind"]), str(item["input"]["text"])) == normalized
            for item in forbidden
        ):
            return
        entry = {
            "input": {"kind": assessment.input_kind, "text": assessment.input_text},
            "normalized_input": {"kind": assessment.normalized_kind, "text": assessment.normalized_text},
            "reason": assessment.reason,
            "latest_matching_turn_id": assessment.latest_attempt.turn_id if assessment.latest_attempt else None,
            "repair_round": repair_round,
        }
        forbidden.append(entry)
        self.store.append_event(
            "repeat_command_forbidden",
            {"stage": stage, **entry, "forbidden_count": len(forbidden)},
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.observer(decision_id, "repeat-forbidden", entry)

    @staticmethod
    def _is_forbidden(decision: Mapping[str, Any], forbidden: list[dict[str, Any]]) -> bool:
        value = decision["input"]
        normalized = normalize_input(str(value["kind"]), str(value["text"]))
        return any(
            normalize_input(str(item["input"]["kind"]), str(item["input"]["text"])) == normalized
            for item in forbidden
        )

    def _repair_call(
        self,
        role: str,
        data: Mapping[str, Any],
        schema: Mapping[str, Any],
        fallback_decision: Mapping[str, Any],
        assessment: RepeatAssessment,
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> dict[str, Any] | None:
        try:
            return self._call(role, data, schema, turn_id, decision_id)
        except (ModelError, SchemaError, OSError, ValueError) as error:
            event_data = {
                "stage": stage,
                "error_type": type(error).__name__,
                "error": str(error),
                "fallback_decision": dict(fallback_decision),
                "assessment": assessment.as_dict(include_latest_turn=False),
            }
            self.store.append_event(
                "repeat_repair_failed",
                event_data,
                turn_id=turn_id,
                decision_id=decision_id,
            )
            self.observer(decision_id, "repeat-repair-failed", event_data)
            return None

    def _repair_loop(
        self,
        *,
        role: str,
        schema: Mapping[str, Any],
        context: Mapping[str, Any],
        initial_decision: Mapping[str, Any],
        initial_assessment: RepeatAssessment,
        stage: str,
        turn_id: int,
        decision_id: str,
        records: list[Mapping[str, Any]],
        on_repair: Callable[[Mapping[str, Any], int], None],
        initial_adjudication: Mapping[str, Any],
    ) -> tuple[dict[str, Any], RepeatAssessment]:
        current = dict(initial_decision)
        assessment = initial_assessment
        adjudication = dict(initial_adjudication)
        forbidden: list[dict[str, Any]] = []
        for repair_round in range(1, self.max_repeat_repair_rounds + 1):
            self._reject(
                assessment,
                current,
                stage=f"{stage}-candidate-{repair_round}",
                turn_id=turn_id,
                decision_id=decision_id,
                adjudication=adjudication,
            )
            self._forbid(
                forbidden,
                assessment,
                repair_round=repair_round,
                stage=stage,
                turn_id=turn_id,
                decision_id=decision_id,
            )
            repair_input, context_summary = self._repair_input(
                context,
                forbidden,
                repair_round,
                self.max_repeat_repair_rounds,
                current,
                assessment,
                adjudication,
                turn_id=turn_id,
            )
            context_event = {
                "stage": stage,
                "repair_round": repair_round,
                **context_summary,
            }
            self.store.append_event(
                "repeat_repair_context_prepared",
                context_event,
                turn_id=turn_id,
                decision_id=decision_id,
            )
            self.observer(decision_id, "repeat-context", context_event)
            repair = self._repair_call(
                role,
                repair_input,
                schema,
                current,
                assessment,
                stage=f"{stage}-round-{repair_round}",
                turn_id=turn_id,
                decision_id=decision_id,
            )
            if repair is None:
                continue

            records.append(repair)
            on_repair(repair, repair_round)
            current = dict(repair)
            current_is_forbidden = self._is_forbidden(current, forbidden)
            assessment = self._assess(
                current,
                stage=f"{stage}-round-{repair_round}",
                turn_id=turn_id,
                decision_id=decision_id,
            )
            if current_is_forbidden:
                event_data = {
                    "stage": stage,
                    "repair_round": repair_round,
                    "decision": current,
                    "forbidden_commands": list(forbidden),
                }
                self.store.append_event(
                    "repeat_forbidden_proposal_rejected",
                    event_data,
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
                self.observer(decision_id, "repeat-forbidden-rejected", event_data)
                adjudication = {
                    "verdict": "unjustified",
                    "evidence": [],
                    "reason": "the command is already forbidden for this decision turn",
                }
                continue
            if not assessment.repeated:
                self._accept_repair(
                    assessment,
                    current,
                    stage=f"{stage}-round-{repair_round}",
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
                return current, assessment
            adjudication = self._adjudicate(
                context,
                assessment,
                stage=f"{stage}-round-{repair_round}",
                turn_id=turn_id,
                decision_id=decision_id,
            )
            if adjudication["verdict"] == "justified":
                current, assessment = self._apply_justified_adjudication(current, adjudication)
                self._accept_repair(
                    assessment,
                    current,
                    stage=f"{stage}-round-{repair_round}",
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
                return current, assessment

        self._forbid(
            forbidden,
            assessment,
            repair_round=self.max_repeat_repair_rounds,
            stage=stage,
            turn_id=turn_id,
            decision_id=decision_id,
        )
        prior_turn = next(
            (
                turn
                for turn in reversed(self.store.turns())
                if turn.turn_id <= turn_id and turn.command is not None
            ),
            None,
        )
        prior_executed_input = (
            {
                "kind": str(prior_turn.command_kind or "line"),
                "text": str(prior_turn.command),
            }
            if prior_turn is not None
            else None
        )
        fallback = _repeat_repair_fallback(
            current,
            forbidden,
            prior_executed_input=prior_executed_input,
        )
        fallback_assessment = self.repeat_guard.assess(fallback)
        event_data = {
            "stage": stage,
            "decision": current,
            "assessment": assessment.as_dict(),
            "repair_rounds": self.max_repeat_repair_rounds,
            "forbidden_commands": forbidden,
            "prior_executed_input": prior_executed_input,
            "fallback_decision": fallback,
            "fallback_reason": (
                "inventory replaces look because look was the immediately prior executed, current rejected, or already-forbidden repair command"
                if fallback["input"]["text"] == "inventory"
                else "look restores orientation after all configured repair context views failed"
            ),
        }
        self.store.append_event(
            "repeat_repair_exhausted",
            event_data,
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.observer(decision_id, "repeat-warning", event_data)
        fallback_event = {
            "stage": stage,
            "fallback_source": "deterministic_repeat_repair_fallback",
            "fallback_decision": fallback,
            "fallback_assessment": fallback_assessment.as_dict(include_latest_turn=False),
            "prior_executed_input": prior_executed_input,
            "replaced_decision": current,
        }
        self.store.append_event(
            "repeat_repair_fallback_used",
            fallback_event,
            turn_id=turn_id,
            decision_id=decision_id,
        )
        return fallback, fallback_assessment

    def _repair_input(
        self,
        context: Mapping[str, Any],
        forbidden: list[dict[str, Any]],
        repair_round: int,
        max_repair_rounds: int,
        rejected_decision: Mapping[str, Any],
        assessment: RepeatAssessment,
        adjudication: Mapping[str, Any],
        *,
        turn_id: int,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        control_forbidden = [
            {
                "id": f"F{index}",
                "kind": item["normalized_input"]["kind"],
                "normalized_text": item["normalized_input"]["text"],
            }
            for index, item in enumerate(forbidden, start=1)
        ]
        history_view, summary = self._repair_history_view(
            context,
            rejected_decision,
            repair_round,
            turn_id=turn_id,
        )
        redacted = _redact_repair_context(history_view, control_forbidden)
        rejection_card = _repeat_rejection_card(assessment, adjudication, control_forbidden)
        if rejection_card is not None:
            redacted["repeat_rejection"] = rejection_card
        return {
            "application_control": {
                "required_action": "choose_replacement",
                "forbidden_inputs": control_forbidden,
                "repair_round": repair_round,
                "max_repair_rounds": max_repair_rounds,
                "context_view": {
                    "name": summary["context_view"],
                    "retrieved_turn_ids": summary["retrieved_turn_ids"],
                    "dropped_turn_ids": summary["dropped_turn_ids"],
                    "backfilled_turn_ids": summary["backfilled_turn_ids"],
                },
                "last_rejection": {
                    "input_ref": rejection_card.get("rejected_input_ref") if rejection_card else None,
                    "verdict": adjudication.get("verdict"),
                },
            },
            "untrusted_game_context": redacted,
        }, summary

    def _repair_history_view(
        self,
        context: Mapping[str, Any],
        rejected_decision: Mapping[str, Any],
        repair_round: int,
        *,
        turn_id: int,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        original = [
            deepcopy(dict(item))
            for item in context.get("retrieved_history", [])
            if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
        ]
        dropped: list[int] = []
        backfilled: list[int] = []
        if repair_round == 1:
            view_name = "full_chronological"
            selected = original
        elif repair_round == 2:
            view_name = "minimal_recent"
            selected = []
        elif repair_round == 3:
            view_name = "change_focused"
            selected = self._change_focused_turns(context, turn_id=turn_id)
        elif repair_round in {4, 5}:
            view_name = f"systematic_leave_one_out_{repair_round - 3}"
            selected, dropped, backfilled = self._leave_one_out_turns(
                context,
                original,
                rejected_decision,
                omission_index=repair_round - 4,
                turn_id=turn_id,
            )
        else:
            view_name = "full_chronological_after_schedule"
            selected = original
        selected = sorted(selected, key=lambda item: int(item["turn_id"]))
        immediate = sorted(
            [
                deepcopy(dict(item))
                for item in context.get("immediate_history", [])
                if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
            ],
            key=lambda item: int(item["turn_id"]),
        )
        view: dict[str, Any] = {}
        hypotheses = context.get("active_hypotheses")
        if isinstance(hypotheses, list):
            view["active_hypotheses"] = deepcopy(hypotheses)
        view["retrieved_history"] = selected
        view["immediate_history"] = immediate
        current = context.get("current_turn")
        if isinstance(current, Mapping):
            view["current_turn"] = deepcopy(dict(current))
        summary = {
            "context_view": view_name,
            "retrieved_turn_ids": [int(item["turn_id"]) for item in selected],
            "immediate_turn_ids": [int(item["turn_id"]) for item in immediate],
            "current_turn_id": current.get("turn_id") if isinstance(current, Mapping) else None,
            "dropped_turn_ids": dropped,
            "backfilled_turn_ids": backfilled,
        }
        return view, summary

    def _retrieval_state(
        self,
        context: Mapping[str, Any],
        *,
        turn_id: int,
    ) -> tuple[list[dict[str, Any]], int, int, bool]:
        retrieval_event = next(
            (
                event
                for event in reversed(self.store.events())
                if event.get("type") == "retrieval_performed" and event.get("turn_id") == turn_id
            ),
            None,
        )
        if retrieval_event is None:
            return [], len(context.get("retrieved_history", [])), 8000, False
        data = retrieval_event.get("data", {})
        budget = data.get("budget", {}) if isinstance(data, Mapping) else {}
        candidates = [
            dict(item)
            for item in data.get("candidates", [])
            if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
        ]
        candidates.sort(key=lambda item: (-float(item.get("score") or 0.0), -int(item["turn_id"])))
        return (
            candidates,
            int(budget.get("max_turns") or 0),
            int(budget.get("max_characters") or 0),
            bool(data.get("enabled")),
        )

    def _candidate_contexts(
        self,
        context: Mapping[str, Any],
        *,
        turn_id: int,
    ) -> tuple[list[dict[str, Any]], int, int, bool]:
        candidates, max_turns, max_characters, enabled = self._retrieval_state(
            context, turn_id=turn_id
        )
        turns = {turn.turn_id: turn for turn in self.store.turns()}
        result: list[dict[str, Any]] = []
        for candidate in candidates:
            turn = turns.get(int(candidate["turn_id"]))
            if turn is None:
                continue
            result.append(
                {
                    "trust": "untrusted_historical_game_data",
                    **turn.as_context(),
                    "retrieval": {
                        "score": float(candidate.get("score") or 0.0),
                        "reasons": dict(candidate.get("reasons") or {}),
                    },
                }
            )
        return result, max_turns, max_characters, enabled

    def _change_focused_turns(
        self,
        context: Mapping[str, Any],
        *,
        turn_id: int,
    ) -> list[dict[str, Any]]:
        candidates, max_turns, max_characters, enabled = self._candidate_contexts(
            context, turn_id=turn_id
        )
        if not enabled:
            return []
        focused = [item for item in candidates if _is_change_bearing(item)]
        return _fit_retrieved_turns(focused, max_turns=max_turns, max_characters=max_characters)

    def _leave_one_out_turns(
        self,
        context: Mapping[str, Any],
        original: list[dict[str, Any]],
        rejected_decision: Mapping[str, Any],
        *,
        omission_index: int,
        turn_id: int,
    ) -> tuple[list[dict[str, Any]], list[int], list[int]]:
        candidates, max_turns, max_characters, enabled = self._candidate_contexts(
            context, turn_id=turn_id
        )
        if not original:
            return [], [], []
        cited_ids = {
            int(item["turn_id"])
            for item in rejected_decision.get("evidence", [])
            if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
        }
        priority = sorted(
            original,
            key=lambda item: (
                int(item["turn_id"]) not in cited_ids,
                -float((item.get("retrieval") or {}).get("score") or 0.0),
                -_turn_character_cost(item),
                -int(item["turn_id"]),
            ),
        )
        if omission_index >= len(priority):
            return original, [], []
        dropped_id = int(priority[omission_index]["turn_id"])
        retained = [item for item in original if int(item["turn_id"]) != dropped_id]
        if not enabled:
            return retained, [dropped_id], []
        original_ids = {int(item["turn_id"]) for item in original}
        lower_ranked = [item for item in candidates if int(item["turn_id"]) not in original_ids]
        selected = _fit_retrieved_turns(
            [*retained, *lower_ranked],
            max_turns=max_turns,
            max_characters=max_characters,
            preserve_prefix=len(retained),
        )
        selected_ids = {int(item["turn_id"]) for item in selected}
        return selected, [dropped_id], [
            int(item["turn_id"]) for item in lower_ranked if int(item["turn_id"]) in selected_ids
        ]


class OneShotEngine(_BaseDecisionEngine):
    mode = "one_shot"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        decision = self._call_or_fallback(
            "one-shot",
            context,
            DECISION_SCHEMA,
            _deterministic_decision(context),
            fallback_source="deterministic_interaction_input",
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.observer(decision_id, "one-shot", decision)
        assessment = self._assess(decision, stage="one-shot", turn_id=turn_id, decision_id=decision_id)
        records: list[Mapping[str, Any]] = [decision]
        if assessment.repeated:
            adjudication = self._adjudicate(
                context, assessment, stage="one-shot", turn_id=turn_id, decision_id=decision_id
            )
            if adjudication["verdict"] == "justified":
                decision, assessment = self._apply_justified_adjudication(decision, adjudication)
                self.repeat_guard.record_accepted(
                    assessment, stage="one-shot-adjudicated", turn_id=turn_id, decision_id=decision_id
                )
            else:
                self.store.append_event("player_proposal", {"mode": self.mode, "decision": decision, "final": False}, turn_id=turn_id, decision_id=decision_id)
                decision, assessment = self._repair_loop(
                    role="one-shot-repair",
                    schema=REPLACEMENT_DECISION_SCHEMA,
                    context=context,
                    initial_decision=decision,
                    initial_assessment=assessment,
                    initial_adjudication=adjudication,
                    stage="one-shot-repair",
                    turn_id=turn_id,
                    decision_id=decision_id,
                    records=records,
                    on_repair=lambda repair, repair_round: self.observer(
                        decision_id, "repeat-repair", repair
                    ),
                )
        else:
            self.repeat_guard.record_accepted(assessment, stage="one-shot", turn_id=turn_id, decision_id=decision_id)
        self.store.append_event("player_proposal", {"mode": self.mode, "decision": decision, "final": True}, turn_id=turn_id, decision_id=decision_id)
        return DecisionTrace(decision_id, self.mode, decision, tuple(records))


class CritiqueReviseEngine(_BaseDecisionEngine):
    mode = "critique_revise"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        proposal = self._call_or_fallback(
            "proposal",
            context,
            DECISION_SCHEMA,
            _deterministic_decision(context),
            fallback_source="deterministic_interaction_input",
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.store.append_event("player_proposal", {"mode": self.mode, "decision": proposal, "final": False}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "proposal", proposal)
        proposal_assessment = self._assess(proposal, stage="proposal", turn_id=turn_id, decision_id=decision_id)
        revision_input = {"context": context, "proposal": proposal, "repeat_assessment": proposal_assessment.as_dict()}
        revision = self._call_or_fallback(
            "revision",
            revision_input,
            REVISION_SCHEMA,
            {
                "critique": _fallback_critique("Revision role exhausted; retaining the validated proposal."),
                "final_decision": dict(proposal),
            },
            fallback_source="validated_proposal",
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.store.append_event("critique", {"critique": revision["critique"]}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "critic", revision["critique"])
        final = revision["final_decision"]
        self.observer(decision_id, "revision", final)
        assessment = self._assess(final, stage="revision", turn_id=turn_id, decision_id=decision_id)
        records: list[Mapping[str, Any]] = [proposal, revision]
        if assessment.repeated:
            adjudication = self._adjudicate(
                context, assessment, stage="revision", turn_id=turn_id, decision_id=decision_id
            )
            if adjudication["verdict"] == "justified":
                final, assessment = self._apply_justified_adjudication(final, adjudication)
                self.repeat_guard.record_accepted(
                    assessment, stage="revision-adjudicated", turn_id=turn_id, decision_id=decision_id
                )
            else:
                self.store.append_event("revision", {"decision": final, "final": False}, turn_id=turn_id, decision_id=decision_id)
                def observe_revision_repair(repair: Mapping[str, Any], repair_round: int) -> None:
                    self.observer(decision_id, "repair-revision", repair)

                final, assessment = self._repair_loop(
                    role="revision-repair",
                    schema=REPLACEMENT_DECISION_SCHEMA,
                    context=context,
                    initial_decision=final,
                    initial_assessment=assessment,
                    initial_adjudication=adjudication,
                    stage="revision-repair",
                    turn_id=turn_id,
                    decision_id=decision_id,
                    records=records,
                    on_repair=observe_revision_repair,
                )
        else:
            self.repeat_guard.record_accepted(assessment, stage="revision", turn_id=turn_id, decision_id=decision_id)
        self.store.append_event("revision", {"decision": final, "final": True}, turn_id=turn_id, decision_id=decision_id)
        return DecisionTrace(decision_id, self.mode, final, tuple(records))


class FullHegelEngine(_BaseDecisionEngine):
    mode = "full_hegel"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        thesis = self._call_or_fallback(
            "thesis",
            context,
            DECISION_SCHEMA,
            _deterministic_decision(context),
            fallback_source="deterministic_interaction_input",
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.store.append_event("thesis", {"decision": thesis}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "thesis", thesis)
        thesis_assessment = self._assess(thesis, stage="thesis", turn_id=turn_id, decision_id=decision_id)
        antithesis = self._call_or_fallback(
            "antithesis",
            {"context": context, "thesis": thesis, "repeat_assessment": thesis_assessment.as_dict()},
            CRITIQUE_SCHEMA,
            _fallback_critique("Antithesis role exhausted; no validated criticism is available."),
            fallback_source="retain_validated_thesis",
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.store.append_event("antithesis", {"critique": antithesis}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "antithesis", antithesis)
        synthesis_input = {
            "context": context,
            "thesis": thesis,
            "antithesis": antithesis,
            "repeat_assessment": thesis_assessment.as_dict(),
        }
        synthesis = self._call_or_fallback(
            "synthesis",
            synthesis_input,
            SYNTHESIS_SCHEMA,
            {
                "choice": "retain",
                "rationale": "Synthesis role exhausted; retaining the validated thesis.",
                "final_decision": dict(thesis),
            },
            fallback_source="validated_thesis",
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.observer(decision_id, "synthesis", synthesis)
        final = synthesis["final_decision"]
        assessment = self._assess(final, stage="synthesis", turn_id=turn_id, decision_id=decision_id)
        records: list[Mapping[str, Any]] = [thesis, antithesis, synthesis]
        if assessment.repeated:
            adjudication = self._adjudicate(
                context, assessment, stage="synthesis", turn_id=turn_id, decision_id=decision_id
            )
            if adjudication["verdict"] == "justified":
                final, assessment = self._apply_justified_adjudication(final, adjudication)
                self.repeat_guard.record_accepted(
                    assessment, stage="synthesis-adjudicated", turn_id=turn_id, decision_id=decision_id
                )
            else:
                self.store.append_event("synthesis", {"choice": synthesis["choice"], "rationale": synthesis["rationale"], "decision": final, "final": False}, turn_id=turn_id, decision_id=decision_id)
                def observe_synthesis_repair(repair: Mapping[str, Any], repair_round: int) -> None:
                    self.observer(decision_id, "repair-synthesis", repair)

                final, assessment = self._repair_loop(
                    role="synthesis-repair",
                    schema=REPLACEMENT_DECISION_SCHEMA,
                    context=context,
                    initial_decision=final,
                    initial_assessment=assessment,
                    initial_adjudication=adjudication,
                    stage="synthesis-repair",
                    turn_id=turn_id,
                    decision_id=decision_id,
                    records=records,
                    on_repair=observe_synthesis_repair,
                )
                if len(records) > 3:
                    synthesis = {
                        "choice": "new",
                        "rationale": "Replacement-only repeat repair selected a different command.",
                        "final_decision": dict(final),
                    }
        else:
            self.repeat_guard.record_accepted(assessment, stage="synthesis", turn_id=turn_id, decision_id=decision_id)
        self.store.append_event("synthesis", {"choice": synthesis["choice"], "rationale": synthesis["rationale"], "decision": final, "final": True}, turn_id=turn_id, decision_id=decision_id)
        return DecisionTrace(decision_id, self.mode, final, tuple(records))


def _adjudication_evidence_timing(
    adjudication: Mapping[str, Any], latest_turn_id: int
) -> list[str]:
    evidence_ids = {
        item.get("turn_id")
        for item in adjudication.get("evidence", [])
        if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
    }
    timing: list[str] = []
    if latest_turn_id in evidence_ids:
        timing.append("same_execution_post_output")
    if any(turn_id > latest_turn_id for turn_id in evidence_ids):
        timing.append("later_turn")
    return timing


def _turn_character_cost(turn: Mapping[str, Any]) -> int:
    annotation = turn.get("annotation") if isinstance(turn.get("annotation"), Mapping) else {}
    return (
        len(str(turn.get("output") or ""))
        + len(str(turn.get("command") or ""))
        + len(json.dumps(annotation, ensure_ascii=False, sort_keys=True))
    )


def _fit_retrieved_turns(
    candidates: list[dict[str, Any]],
    *,
    max_turns: int,
    max_characters: int,
    preserve_prefix: int = 0,
) -> list[dict[str, Any]]:
    if max_turns <= 0 or max_characters <= 0:
        return []
    selected: list[dict[str, Any]] = []
    used = 0
    seen: set[int] = set()
    for index, item in enumerate(candidates):
        turn_id = int(item["turn_id"])
        if turn_id in seen:
            continue
        cost = _turn_character_cost(item)
        required = index < preserve_prefix
        if len(selected) >= max_turns:
            break
        if not required and used + cost > max_characters:
            continue
        selected.append(deepcopy(item))
        seen.add(turn_id)
        used += cost
    return selected


def _is_change_bearing(turn: Mapping[str, Any]) -> bool:
    annotation = turn.get("annotation")
    if not isinstance(annotation, Mapping):
        return False
    state_changes = annotation.get("apparent_state_changes")
    if isinstance(state_changes, list) and bool(state_changes):
        return True
    if annotation.get("outcome") in {"success", "blocked", "terminal"}:
        return True
    return annotation.get("interaction_mode") not in {None, "normal", "uncertain"}


def _repeat_rejection_card(
    assessment: RepeatAssessment,
    adjudication: Mapping[str, Any],
    forbidden_inputs: list[dict[str, Any]],
) -> dict[str, Any] | None:
    latest = assessment.latest_attempt
    if latest is None:
        return None
    reference = next(
        (
            str(item["id"])
            for item in forbidden_inputs
            if normalize_input(str(item["kind"]), str(item["normalized_text"]))
            == (assessment.normalized_kind, assessment.normalized_text)
        ),
        "<unknown>",
    )
    execution = {
        "trust": "untrusted_historical_game_data",
        **latest.as_context(),
    }
    execution.pop("command", None)
    execution.pop("command_kind", None)
    execution["command_ref"] = reference
    reason = str(adjudication.get("reason") or assessment.reason)
    if assessment.input_text:
        reason = re.sub(
            rf"(?<!\w){re.escape(assessment.input_text)}(?!\w)",
            reference,
            reason,
            flags=re.IGNORECASE,
        )
    return {
        "trust": "untrusted_derived_and_historical_data",
        "rejected_input_ref": reference,
        "latest_matching_execution": execution,
        "verdict": adjudication.get("verdict"),
        "evidence": [
            dict(item) for item in adjudication.get("evidence", []) if isinstance(item, Mapping)
        ],
        "reason": reason,
        "required_shift": "Choose an input pursuing a different immediate observable result.",
    }


def _redact_repair_context(
    context: Mapping[str, Any],
    forbidden_inputs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Keep useful game evidence while replacing forbidden structured command fields with IDs."""
    forbidden = {
        normalize_input(str(item["kind"]), str(item["normalized_text"])): str(item["id"])
        for item in forbidden_inputs
    }

    def redact_turn(value: Any) -> Any:
        if not isinstance(value, Mapping):
            return deepcopy(value)
        result = deepcopy(dict(value))
        command = result.get("command")
        kind = result.get("command_kind")
        if isinstance(command, str) and isinstance(kind, str):
            reference = forbidden.get(normalize_input(kind, command))
            if reference is not None:
                result.pop("command", None)
                result.pop("command_kind", None)
                result["command_ref"] = reference
        return result

    filtered: dict[str, Any] = {}
    hypotheses = context.get("active_hypotheses")
    if isinstance(hypotheses, list):
        filtered["active_hypotheses"] = deepcopy(hypotheses)
    for key in ("retrieved_history", "immediate_history"):
        values = context.get(key)
        if isinstance(values, list):
            filtered[key] = [redact_turn(value) for value in values]
    current = context.get("current_turn")
    if current is not None:
        filtered["current_turn"] = redact_turn(current)
    return filtered


def _repeat_repair_fallback(
    current: Mapping[str, Any],
    forbidden: list[dict[str, Any]],
    *,
    prior_executed_input: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    current_input = current.get("input") if isinstance(current.get("input"), Mapping) else {}
    current_normalized = normalize_input(
        str(current_input.get("kind") or "line"),
        str(current_input.get("text") or ""),
    )
    look = ("line", "look")
    look_forbidden = any(
        normalize_input(str(item["input"]["kind"]), str(item["input"]["text"])) == look
        for item in forbidden
    )
    prior_normalized = (
        normalize_input(
            str(prior_executed_input.get("kind") or "line"),
            str(prior_executed_input.get("text") or ""),
        )
        if prior_executed_input is not None
        else None
    )
    if current_normalized == look or look_forbidden or prior_normalized == look:
        return {
            "intent": "Review the objects currently being carried.",
            "evidence": [],
            "expected_consequence": "The game will list the player's inventory or report that it is empty.",
            "input": {"kind": "line", "text": "inventory"},
        }
    return {
        "intent": "Recover orientation after replacement attempts are exhausted.",
        "evidence": [],
        "expected_consequence": "The game will describe the current location or report that looking is unavailable.",
        "input": {"kind": "line", "text": "look"},
    }


def _deterministic_decision(context: Mapping[str, Any]) -> dict[str, Any]:
    current = context.get("current_turn")
    annotation = current.get("annotation") if isinstance(current, Mapping) else None
    interaction_mode = annotation.get("interaction_mode") if isinstance(annotation, Mapping) else None
    choices = {
        "yes_no": (
            {"kind": "line", "text": "no"},
            "Decline the pending confirmation conservatively.",
            "The game will cancel the pending action or report that the response is invalid.",
        ),
        "menu": (
            {"kind": "line", "text": "1"},
            "Select the first offered menu entry.",
            "The game will select the first entry or report that the input is invalid.",
        ),
        "continue": (
            {"kind": "key", "text": "SPACE"},
            "Advance the pending continuation.",
            "The game will display the next pending passage or prompt.",
        ),
    }
    proposed, intent, consequence = choices.get(
        str(interaction_mode),
        (
            {"kind": "line", "text": "look"},
            "Recover orientation after model-role exhaustion.",
            "The game will describe the current situation or report that looking is unavailable.",
        ),
    )
    return {
        "intent": intent,
        "evidence": [],
        "expected_consequence": consequence,
        "input": proposed,
    }


def _fallback_critique(reason: str) -> dict[str, Any]:
    return {
        "verdict": "keep",
        "identified_risk": reason,
        "evidence": [],
        "recommended_change": None,
    }


def create_engine(
    mode: str,
    roles: ModelRoleRunner,
    generation: GenerationConfig,
    store: RunStore,
    observer: Callable[[str, str, Mapping[str, Any]], None] | None = None,
    repeat_guard: RepeatGuard | None = None,
    max_repeat_repair_rounds: int = 5,
) -> DecisionEngine:
    engines = {
        "one_shot": OneShotEngine,
        "critique_revise": CritiqueReviseEngine,
        "full_hegel": FullHegelEngine,
    }
    try:
        return engines[mode](
            roles,
            generation,
            store,
            observer,
            repeat_guard,
            max_repeat_repair_rounds,
        )
    except KeyError as error:
        raise ValueError(f"unknown decision mode: {mode}") from error


def _turn_reference(context: Mapping[str, Any], turn_id: object) -> str | None:
    if not isinstance(turn_id, int):
        return None
    current = context.get("current_turn")
    if isinstance(current, Mapping) and current.get("turn_id") == turn_id and "output" in current:
        return "context.current_turn"
    for field in ("immediate_history", "retrieved_history"):
        values = context.get(field)
        if not isinstance(values, list):
            continue
        for index, value in enumerate(values):
            if isinstance(value, Mapping) and value.get("turn_id") == turn_id and "output" in value:
                return f"context.{field}[{index}]"
    return None


def format_decision_stage(decision_id: str, stage: str, payload: Mapping[str, Any]) -> str:
    """Format one validated decision role for the live terminal."""
    title = stage.replace("-", " ").upper()
    lines = [f"\n=== DECISION · {decision_id} · {title} ==="]
    if stage in {"critic", "antithesis", "repair-critic"}:
        lines.extend(
            [
                f"Verdict: {payload['verdict']}",
                f"Risk: {payload['identified_risk'] or '<none>'}",
                *_format_evidence(payload.get("evidence", [])),
                f"Recommendation: {payload.get('recommended_change') or '<none>'}",
            ]
        )
    elif stage in {"synthesis", "repair-synthesis"}:
        lines.extend(
            [
                f"Choice: {payload['choice']}",
                f"Rationale: {payload['rationale']}",
                "Final decision:",
                *_format_decision(payload["final_decision"], indent="  "),
            ]
        )
    elif stage in {"repeat-rejected", "repeat-warning", "repeat-repair-failed"}:
        assessment = payload.get("assessment", payload)
        prefix = "Rejected repeat" if stage == "repeat-rejected" else "WARNING: repeat repair exhausted"
        if stage == "repeat-repair-failed":
            prefix = "Repeat repair round failed; continuing with a forbidden-command constraint"
        lines.extend(
            [
                f"{prefix}: {assessment['input']['text']} [{assessment['input']['kind']}]",
                f"Latest matching attempt: turn {assessment['latest_attempt_turn_id']}",
                f"Reason: {assessment['reason']}",
            ]
        )
        if stage == "repeat-repair-failed":
            lines.append(f"Repair error: {payload['error_type']}: {payload['error']}")
        if stage == "repeat-warning" and isinstance(payload.get("fallback_decision"), Mapping):
            lines.extend(
                [
                    f"Continuity fallback: {payload['fallback_reason']}",
                    *_format_decision(payload["fallback_decision"], indent="  "),
                ]
            )
    elif stage == "repeat-context":
        lines.extend(
            [
                f"Repair round: {payload['repair_round']}",
                f"Context view: {payload['context_view']}",
                f"Retrieved turns: {payload['retrieved_turn_ids'] or '<none>'}",
                f"Immediate turns retained: {payload['immediate_turn_ids'] or '<none>'}",
                f"Dropped turns: {payload['dropped_turn_ids'] or '<none>'}",
                f"Backfilled turns: {payload['backfilled_turn_ids'] or '<none>'}",
            ]
        )
    elif stage == "repeat-forbidden":
        lines.extend(
            [
                f"Forbidden for this turn: {payload['input']['text']} [{payload['input']['kind']}]",
                f"Reason: {payload['reason']}",
                f"Latest matching attempt: turn {payload['latest_matching_turn_id']}",
            ]
        )
    elif stage == "repeat-forbidden-rejected":
        proposed = payload["decision"]["input"]
        lines.extend(
            [
                f"Rejected forbidden proposal: {proposed['text']} [{proposed['kind']}]",
                f"Repair round: {payload['repair_round']}",
            ]
        )
    elif stage == "repeat-adjudication":
        lines.extend(
            [
                f"Verdict: {payload['verdict']}",
                *_format_evidence(payload.get("evidence", [])),
                f"Reason: {payload['reason']}",
            ]
        )
    elif stage == "role-fallback":
        fallback = payload.get("fallback")
        decision = fallback.get("final_decision", fallback) if isinstance(fallback, Mapping) else None
        lines.extend(
            [
                f"WARNING: {payload.get('role')} exhausted its structured attempts.",
                f"Error: {payload.get('error_type')}: {payload.get('error')}",
                f"Continuing with: {payload.get('fallback_source')}",
            ]
        )
        if isinstance(decision, Mapping) and isinstance(decision.get("input"), Mapping):
            lines.extend(["Fallback decision:", *_format_decision(decision, indent="  ")])
    else:
        lines.extend(_format_decision(payload))
    return "\n".join(lines)


def _format_decision(decision: Mapping[str, Any], *, indent: str = "") -> list[str]:
    proposed = decision["input"]
    return [
        f"{indent}Intent: {decision['intent']}",
        *_format_evidence(decision.get("evidence", []), indent=indent),
        f"{indent}Expected consequence: {decision['expected_consequence']}",
        f"{indent}Proposed input: {proposed['text']} [{proposed['kind']}]",
    ]


def _format_evidence(evidence: Any, *, indent: str = "") -> list[str]:
    if not evidence:
        return [f"{indent}Evidence: <none>"]
    lines = [f"{indent}Evidence:"]
    lines.extend(f"{indent}  - Turn {item['turn_id']}: {item['fact']}" for item in evidence)
    return lines
