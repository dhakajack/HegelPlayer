"""Deterministic, disposable Markdown chronicle derived from canonical run artifacts."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import html
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Sequence

from .metrics import derive_hypothesis_diagnostics, derive_metrics
from .remglk import render_presentation
from .retrieval import FTS_COLUMNS, TURN_COLUMNS, turn_index_projection
from .schemas import schemas_for_role
from .store import RunStore, TurnRecord, atomic_write_text


@dataclass(frozen=True)
class PromptEvidence:
    role: str
    metadata: Mapping[str, Any]
    text: str | None
    source: str
    verification: str
    schemas: tuple[Mapping[str, Any], ...]
    schema_source: str


@dataclass(frozen=True)
class RunSnapshot:
    manifest: Mapping[str, Any]
    events: tuple[Mapping[str, Any], ...]
    turns: tuple[TurnRecord, ...]
    integrity_errors: tuple[str, ...]
    metrics: Mapping[str, Any]
    hypothesis_diagnostics: tuple[Mapping[str, Any], ...]
    prompts: tuple[PromptEvidence, ...]
    index_verification: Mapping[int, Mapping[str, Any]]
    index_note: str


def capture_run_snapshot(store: RunStore, prompts_path: Path | None = None) -> RunSnapshot:
    """Capture all mutable run inputs once before pure rendering."""
    manifest = store.read_manifest()
    events = tuple(store.events())
    turns = tuple(store.turns(events))
    index_verification, index_note = _verify_index(store.retrieval_path, turns)
    return RunSnapshot(
        manifest=manifest,
        events=events,
        turns=turns,
        integrity_errors=tuple(store.verify(events)),
        metrics=derive_metrics(store, events),
        hypothesis_diagnostics=tuple(derive_hypothesis_diagnostics(events)),
        prompts=tuple(_prompt_evidence(store, manifest, prompts_path)),
        index_verification=index_verification,
        index_note=index_note,
    )


def render_mechanics_report(snapshot: RunSnapshot) -> str:
    """Render a snapshot without gameplay, database writes, or model calls."""
    manifest = snapshot.manifest
    events = list(snapshot.events)
    last = events[-1] if events else None
    lines = [
        "# HegelPlayer Mechanics Chronicle",
        "",
        "> Deterministic derived report. Canonical authority remains `events.jsonl`, "
        "`transcript.txt`, `manifest.json`, and the snapshotted prompts.",
        "",
        "## Run identity",
        "",
        f"- Run: {_inline(manifest.get('run_id', 'unknown'))}",
        f"- Manifest status: {_inline(manifest.get('status', 'unknown'))}",
        f"- Started: {_inline(manifest.get('started_at_utc'))}",
        f"- Ended: {_inline(manifest.get('ended_at_utc'))}",
        f"- Included events: {len(events)}",
        f"- Final included event: {_inline(last.get('event_id') if last else 'none')} "
        f"(sequence {_inline(last.get('sequence') if last else 'none')})",
        "",
    ]
    if manifest.get("status") in {None, "created", "running"}:
        lines.extend([
            "**Point-in-time active-run snapshot:** later events and SQLite changes may not be included.",
            "",
        ])
    lines.extend(_object_section("Configuration and features", {
        "game": manifest.get("game"),
        "interpreter": manifest.get("interpreter"),
        "model": manifest.get("model"),
        "features": manifest.get("features"),
        "retrieval": manifest.get("retrieval"),
        "hegelplayer": manifest.get("hegelplayer"),
    }))
    lines.extend(["## Prompt evidence", ""])
    if not snapshot.prompts:
        lines.extend(["No recorded prompts were available.", ""])
    for prompt in snapshot.prompts:
        lines.extend([
            f"### {_inline(prompt.role)}",
            "",
            f"- File: {_inline(prompt.metadata.get('filename'))}",
            f"- Version: {_inline(prompt.metadata.get('version'))}",
            f"- Recorded SHA-256: {_inline(prompt.metadata.get('sha256'))}",
            f"- Source: {_inline(prompt.source)}",
            f"- Verification: {_inline(prompt.verification)}",
            "",
        ])
        if prompt.text is None:
            lines.extend(["Exact prompt text is unavailable.", ""])
        else:
            lines.extend(_details("Exact system prompt", prompt.text, json_value=False))
        if prompt.schemas:
            lines.extend([f"Structured-output schema source: {_inline(prompt.schema_source)}.", ""])
            for schema in prompt.schemas:
                name = schema.get("name", "unnamed") if isinstance(schema, Mapping) else "unnamed"
                lines.extend(_details(f"Structured response schema: {name}", schema))
        else:
            lines.extend(["Structured response schema is unavailable.", ""])
    integrity = "verified" if not snapshot.integrity_errors else "FAILED"
    lines.extend([
        "## Integrity and derived metrics",
        "",
        f"- Canonical event/output integrity: **{integrity}**",
        f"- Retrieval SQLite verification: {_inline(snapshot.index_note)}",
        "",
    ])
    if snapshot.integrity_errors:
        lines.extend(_details("Integrity errors", list(snapshot.integrity_errors)))
    lines.extend(_details("Complete derived metrics", snapshot.metrics))
    lines.extend(_render_hypothesis_diagnostics(snapshot.hypothesis_diagnostics))
    lines.extend(["## Chronological mechanics", ""])

    turns_by_id = {turn.turn_id: turn for turn in snapshot.turns}
    selected_content = {turn.turn_id: turn.as_context() for turn in snapshot.turns}
    groups = _event_groups(events)
    hypotheses: dict[str, dict[str, Any]] = {}
    for title, group, turn_id in groups:
        lines.extend([f"## {title}", ""])
        seen_annotation = False
        seen_retrieval = False
        seen_decision = False
        for event in group:
            event_type = str(event.get("type", "unknown"))
            seen_annotation |= event_type in {"turn_annotation", "annotation_regenerated"}
            seen_retrieval |= event_type == "retrieval_performed"
            seen_decision |= event_type in {
                "player_proposal", "thesis", "critique", "revision", "antithesis", "synthesis"
            } or (event_type.startswith("model_call_") and event.get("data", {}).get("role") != "annotation")
            _apply_hypothesis_event(hypotheses, event)
            lines.extend(_render_event(event, selected_content))
        if turn_id is not None:
            turn = turns_by_id.get(turn_id)
            if turn is None:
                lines.extend(["### Derived retrieval-table projection", "", "No canonical turn could be reconstructed.", ""])
            else:
                lines.extend(_render_projection(turn, snapshot.index_verification.get(turn_id, {})))
            if not seen_annotation:
                lines.extend(["**Missing mechanic:** no annotation completed for this turn.", ""])
            if not seen_retrieval:
                lines.extend(["**Missing mechanic:** no retrieval decision was recorded for this turn.", ""])
            if not seen_decision:
                lines.extend(["**Missing mechanic:** no player decision was completed for this turn.", ""])
            active = [value for value in hypotheses.values() if value.get("status") == "active"]
            lines.extend(["### Post-turn active hypotheses", ""])
            if active:
                for item in sorted(active, key=lambda value: str(value.get("id", ""))):
                    lines.append(f"- {_inline(item.get('id'))}: {_inline(item.get('statement'))}")
                lines.append("")
                lines.extend(_details("Complete active-hypothesis snapshot", active))
            else:
                lines.extend(["No hypothesis was active.", ""])
    if not events:
        lines.extend(["No events were recorded.", ""])
    return "\n".join(lines).rstrip() + "\n"


def _render_hypothesis_diagnostics(
    diagnostics: Sequence[Mapping[str, Any]],
) -> list[str]:
    lines = [
        "## Offline hypothesis diagnostics",
        "",
        "Deterministic heuristic signals for human review only; they do not reject, alter, or rank hypotheses.",
        "",
    ]
    flagged = [item for item in diagnostics if item.get("signals")]
    if not diagnostics:
        return [*lines, "No new-format hypothesis creation was available to evaluate.", ""]
    if not flagged:
        return [*lines, f"Evaluated {len(diagnostics)} hypothesis creation(s); no heuristic signal fired.", ""]
    lines.extend([
        f"Evaluated {len(diagnostics)} hypothesis creation(s); {len(flagged)} had one or more signals.",
        "",
    ])
    for item in flagged:
        signals = ", ".join(f"`{signal}`" for signal in item.get("signals", []))
        lines.extend([
            f"### {_inline(item.get('hypothesis_id'))}",
            "",
            f"- Created turn: {_inline(item.get('created_turn_id'))}",
            f"- Status: {_inline(item.get('status'))}",
            f"- Terminal turn: {_inline(item.get('terminal_turn_id'))}",
            f"- Lifetime in turns: {_inline(item.get('lifetime_turns'))}",
            f"- Signals: {signals}",
            f"- Statement: {_inline(item.get('statement'))}",
            f"- Disproof condition: {_inline(item.get('disproof_condition'))}",
            f"- Decision relevance: {_inline(item.get('decision_relevance'))}",
            "",
        ])
    return lines


def write_mechanics_report(
    store: RunStore,
    output_path: Path | None = None,
    prompts_path: Path | None = None,
) -> Path:
    output = output_path or store.mechanics_path
    snapshot = capture_run_snapshot(store, prompts_path)
    atomic_write_text(output, render_mechanics_report(snapshot))
    return output


def _event_groups(events: Sequence[Mapping[str, Any]]) -> list[tuple[str, list[Mapping[str, Any]], int | None]]:
    groups: list[tuple[str, list[Mapping[str, Any]], int | None]] = []
    current: list[Mapping[str, Any]] = []
    current_turn: int | None = None
    cleanup_types = {
        "run_failed", "run_interrupted", "interpreter_closed", "interpreter_terminated",
        "interpreter_cleanup_failed",
        "model_unloaded", "model_unload_failed", "run_ended",
    }
    for event in events:
        event_type = event.get("type")
        if event_type == "game_output":
            if current:
                groups.append(("Run setup" if current_turn is None else f"Turn {current_turn}", current, current_turn))
            current_turn = event.get("turn_id") if isinstance(event.get("turn_id"), int) else None
            current = [event]
        elif current_turn is not None and event_type in cleanup_types:
            if current:
                groups.append((f"Turn {current_turn}", current, current_turn))
            current_turn = None
            current = [event]
        else:
            current.append(event)
    if current:
        title = "Cleanup and termination" if current_turn is None and groups else "Run setup"
        groups.append((title if current_turn is None else f"Turn {current_turn}", current, current_turn))
    return groups


def _render_event(event: Mapping[str, Any], turns: Mapping[int, Mapping[str, Any]]) -> list[str]:
    event_type = str(event.get("type", "unknown"))
    raw_data = event.get("data")
    data = raw_data if isinstance(raw_data, dict) else {}
    identifiers = [
        f"event {_inline(event.get('event_id'))}", f"sequence {_inline(event.get('sequence'))}",
        f"time {_inline(event.get('timestamp_utc'))}", f"turn {_inline(event.get('turn_id'))}",
        f"decision {_inline(event.get('decision_id'))}",
    ]
    lines = [f"### {_inline(event_type)}", "", " · ".join(identifiers), ""]
    if not isinstance(raw_data, dict):
        lines.extend(["Malformed event payload; the complete canonical event follows.", ""])
        lines.extend(_details("Complete event data", event))
        return lines

    consumed: set[str] = set()
    known = True
    if event_type == "game_output":
        consumed.update({
            "command", "command_kind", "output", "output_sha256",
            "presentation", "presentation_sha256",
        })
        lines.extend([
            f"Actual input: `{_inline(data.get('command_kind') or 'opening')}` {_inline(data.get('command'))}",
            f"Output SHA-256: {_inline(data.get('output_sha256'))}", "",
        ])
        if isinstance(data.get("presentation"), Mapping):
            presentation = data["presentation"]
            windows = presentation.get("windows", [])
            requests = presentation.get("input_requests", [])
            outbound = presentation.get("outbound_protocol_events", [])
            readable = render_presentation(presentation, str(data.get("output", "")))
            lines.extend([
                "**Screen-ordered game display**", "", _pre(readable), "",
                "**Exact raw buffer output**", "", _pre(str(data.get("output", ""))), "",
                f"Structured presentation SHA-256: {_inline(data.get('presentation_sha256'))}.",
                f"RemGlk generation {_inline(presentation.get('generation'))}; "
                f"{len(windows) if isinstance(windows, list) else 0} windows; "
                f"{len(requests) if isinstance(requests, list) else 0} input requests; "
                f"{len(outbound) if isinstance(outbound, list) else 0} exact outbound protocol events.", "",
            ])
            lines.extend(_details("Exact structured presentation", presentation))
        else:
            lines.extend(["**Exact raw game output**", "", _pre(str(data.get("output", ""))), ""])
    elif event_type in {"model_call_completed", "model_call_failed"}:
        consumed.update({
            "role", "attempt", "max_attempts", "prompt_version", "prompt_sha256", "duration_seconds",
            "prompt_tokens", "completion_tokens", "total_tokens", "finish_reason", "configured_max_tokens",
            "effective_max_tokens", "input", "raw_response",
            "schema_enforcement", "http_diagnostics",
        })
        outcome = "completed" if event_type.endswith("completed") else "failed"
        lines.extend([
            f"Model role {_inline(data.get('role'))} {outcome} on attempt {_inline(data.get('attempt'))} "
            f"of {_inline(data.get('max_attempts'))}; prompt version {_inline(data.get('prompt_version'))}, "
            f"hash {_inline(data.get('prompt_sha256'))}; finish reason {_inline(data.get('finish_reason'))}.",
            f"Latency/tokens: {_inline(data.get('duration_seconds'))} seconds; "
            f"{_inline(data.get('prompt_tokens'))} prompt + {_inline(data.get('completion_tokens'))} completion "
            f"= {_inline(data.get('total_tokens'))} total.", "",
            f"Output allowance: {_inline(data.get('effective_max_tokens'))} tokens "
            f"(configured {_inline(data.get('configured_max_tokens'))}).", "",
            f"Structured-output enforcement: {_inline(data.get('schema_enforcement') or 'not recorded')}.", "",
        ])
        if data.get("http_diagnostics"):
            lines.extend(_details("Selected HTTP diagnostics", data.get("http_diagnostics")))
        if event_type == "model_call_failed":
            consumed.update({"error_type", "error", "will_retry", "next_attempt_max_tokens"})
            lines.extend([f"Error: {_inline(data.get('error_type'))}: {_inline(data.get('error'))}. "
                          f"Will retry: {_inline(data.get('will_retry'))}; next output allowance: "
                          f"{_inline(data.get('next_attempt_max_tokens'))}.", ""])
        lines.extend(_details("Exact model input/context", data.get("input")))
        if "validation_feedback" in data:
            consumed.add("validation_feedback")
            lines.extend(_details("Trusted structured-retry feedback", data.get("validation_feedback")))
        if "next_validation_feedback" in data:
            consumed.add("next_validation_feedback")
            lines.extend(_details("Feedback supplied to the next attempt", data.get("next_validation_feedback")))
        if "parsed_response" in data:
            consumed.add("parsed_response")
            lines.extend(_details("Parsed response", data.get("parsed_response")))
        if "raw_response" in data:
            lines.extend(_details("Raw model response", str(data.get("raw_response", "")), json_value=False))
    elif event_type == "retrieval_performed":
        consumed.update({
            "enabled", "query_terms", "query_term_sources", "suppressed_query_lines", "candidates",
            "selected", "exclusions", "characters_used", "budget",
        })
        selected_ids = [item.get("turn_id") for item in data.get("selected", []) if isinstance(item, dict)]
        selected = [turns[item] for item in selected_ids if item in turns]
        lines.extend([
            f"Retrieval enabled: {_inline(data.get('enabled'))}; query terms: {_inline(data.get('query_terms'))}; "
            f"selected {len(selected_ids)} turns; characters used: {_inline(data.get('characters_used'))}.", "",
            f"Query terms by source: {_inline(data.get('query_term_sources', {}))}; "
            f"suppressed interpreter lines: {_inline(data.get('suppressed_query_lines', []))}.", "",
        ])
        lines.extend(_details("Retrieval budget", data.get("budget")))
        lines.extend(_details("Candidates and scores", data.get("candidates")))
        lines.extend(_details("Exclusions", data.get("exclusions")))
        lines.extend(_details("Selected-turn scoring metadata", data.get("selected")))
        if selected:
            lines.extend(_details("Complete selected turn content available to the player", selected))
        else:
            lines.extend(["No prior turn content was selected for the player.", ""])
    elif event_type in {"turn_annotation", "annotation_regenerated"}:
        consumed.update({"annotation", "source_output_sha256", "degraded"})
        annotation = data.get("annotation") or {}
        lines.extend([
            f"Accepted sparse annotation linked to source {_inline(data.get('source_output_sha256'))}; "
            f"degraded {_inline(data.get('degraded'))}.", "",
            *_details("Complete sparse annotation", annotation),
        ])
    elif event_type == "annotation_degraded":
        consumed.update({"error_type", "error", "fallback"})
        lines.extend([f"Annotation degraded after {_inline(data.get('error_type'))}: {_inline(data.get('error'))}.", ""])
        lines.extend(_details("Fallback sparse annotation", data.get("fallback")))
    elif event_type == "candidate_change_verification":
        consumed.update({
            "status", "source_output_sha256", "candidates", "verdicts",
            "supported_state_changes", "effective_annotation",
        })
        verdicts = data.get("verdicts", [])
        counts = Counter(
            str(item.get("verdict"))
            for item in verdicts
            if isinstance(item, Mapping)
        )
        lines.extend([
            f"Candidate changes verified against source {_inline(data.get('source_output_sha256'))}: "
            f"{counts['supported']} supported, {counts['unsupported']} unsupported, "
            f"{counts['uncertain']} uncertain.", "",
        ])
        lines.extend(_details("Candidate claims", data.get("candidates")))
        lines.extend(_details("Verification verdicts and line citations", verdicts))
        lines.extend(_details("Supported changes exposed downstream", data.get("supported_state_changes")))
        lines.extend(_details("Effective sparse annotation", data.get("effective_annotation")))
    elif event_type == "candidate_change_verification_degraded":
        consumed.update({
            "status", "error_type", "error", "source_output_sha256", "candidates",
            "supported_state_changes", "effective_annotation",
        })
        lines.extend([
            f"Candidate-change verification unavailable after {_inline(data.get('error_type'))}: "
            f"{_inline(data.get('error'))}. No candidate changes were exposed downstream.", "",
        ])
        lines.extend(_details("Unverified candidate claims retained for audit", data.get("candidates")))
        lines.extend(_details("Effective sparse annotation", data.get("effective_annotation")))
    elif event_type == "window_location_diagnostic":
        consumed.update({
            "authority", "source_presentation_sha256", "location_label",
            "epoch_id", "epoch_classification", "grid_windows_compared", "matches", "comparisons",
        })
        lines.extend([
            "Window/location comparison is **shadow-only** and cannot alter annotation or gameplay.", "",
            f"Understood location: {_inline(data.get('location_label'))}; compared "
            f"{_inline(data.get('grid_windows_compared'))} grid windows; "
            f"{_inline(data.get('matches'))} whole-label matches.",
            f"Source presentation SHA-256: {_inline(data.get('source_presentation_sha256'))}.", "",
        ])
        lines.extend(_details("Grid-window comparisons", data.get("comparisons")))
    elif event_type == "presentation_epoch_observed":
        consumed.update({
            "authority", "source_presentation_sha256", "epoch", "location_calibration",
        })
        epoch = data.get("epoch", {})
        calibration = data.get("location_calibration", {})
        comparisons = calibration.get("comparisons", []) if isinstance(calibration, Mapping) else []
        lines.extend([
            "Presentation epoch and calibration are **shadow-only** and cannot alter annotation or gameplay.", "",
            f"Epoch {_inline(epoch.get('epoch_id'))}; class {_inline(epoch.get('classification'))}; "
            f"transition {_inline(epoch.get('transition'))}; resumed from "
            f"{_inline(epoch.get('resumed_from_epoch_id'))}.",
            f"Location calibration: {_inline(calibration.get('status'))}; "
            f"{len(comparisons) if isinstance(comparisons, list) else 0} grid sources considered.",
            f"Source presentation SHA-256: {_inline(data.get('source_presentation_sha256'))}.", "",
        ])
        lines.extend(_details("Deterministic epoch record", epoch))
        lines.extend(_details("Shadow location calibration", calibration))
    elif event_type == "interface_intake_observed":
        consumed.update({
            "mode", "authority", "source_presentation_sha256", "status", "family",
            "required_input_kind", "controls", "selected_items", "deterministic_control_id",
            "decline_reasons", "row_count", "retained_binding_evidence",
        })
        lines.extend([
            f"Conservative interface intake ran in **{_inline(data.get('mode'))}** mode with "
            f"{_inline(data.get('authority'))} authority.",
            f"Result: **{_inline(data.get('status'))}**; family {_inline(data.get('family'))}; "
            f"required input {_inline(data.get('required_input_kind'))}; "
            f"{_inline(data.get('row_count'))} source rows.",
            f"Source presentation SHA-256: {_inline(data.get('source_presentation_sha256'))}.", "",
        ])
        lines.extend(_details("Recognized controls", data.get("controls")))
        lines.extend(_details("Displayed selection evidence", data.get("selected_items")))
        if data.get("decline_reasons"):
            lines.extend(_details("Reasons for declining specialist intake", data.get("decline_reasons")))
    elif event_type == "interface_player_decision":
        consumed.update({
            "source", "family", "objective", "selected_control", "response",
            "final_decision", "consecutive_interface_operations",
        })
        response = data.get("response", {})
        final_decision = data.get("final_decision", {})
        lines.extend([
            f"Interface decision source: **{_inline(data.get('source'))}**; "
            f"family {_inline(data.get('family'))}.",
            f"Objective: {_inline(data.get('objective'))}.",
            f"Selected {_inline(response.get('selected_control_id'))}: "
            f"{_inline(data.get('selected_control'))}.",
            f"Expected interface effect: {_inline(response.get('expected_interface_effect'))}.",
            f"Typed input: {_inline(final_decision.get('input'))}.", "",
        ])
    elif event_type == "interface_control_suppressed":
        consumed.update({
            "reason", "prior_activation_turn_id", "selected_items",
            "suppressed_controls", "remaining_control_ids",
        })
        lines.extend([
            "A Select/Read control was withheld for this decision only; later contextual "
            "reselection remains possible.",
            f"Reason: {_inline(data.get('reason'))}; prior activation turn "
            f"{_inline(data.get('prior_activation_turn_id'))}.",
            f"Remaining controls: {_inline(data.get('remaining_control_ids'))}.", "",
        ])
        lines.extend(_details("Identical returned selection", data.get("selected_items")))
        lines.extend(_details("Temporarily suppressed controls", data.get("suppressed_controls")))
    elif event_type == "interface_player_degraded":
        consumed.update(data)
        lines.extend([
            "Interface delegation failed open; the ordinary player retained control.",
            f"Reason: {_inline(data.get('reason'))}; family {_inline(data.get('family'))}; "
            f"error {_inline(data.get('error'))}.", "",
        ])
    elif event_type == "interpreter_input_recovered":
        consumed.update({
            "stage", "authority", "ready_reason", "expected_kind",
            "original_input", "replacement_input", "reason",
        })
        lines.extend([
            "A locally invalid or request-incompatible input was recovered before dispatch.", "",
            f"Stage: {_inline(data.get('stage'))}; interpreter state: "
            f"{_inline(data.get('ready_reason'))}; expected kind: {_inline(data.get('expected_kind'))}.",
            f"Reason: {_inline(data.get('reason'))}.", "",
        ])
        lines.extend(_details("Original input", data.get("original_input")))
        lines.extend(_details("Dispatched replacement", data.get("replacement_input")))
    elif event_type in {"player_proposal", "thesis", "revision", "synthesis"}:
        consumed.update({"decision", "final", "mode", "choice", "rationale"})
        decision = data.get("decision") or {}
        lines.extend([
            f"Decision mode {_inline(data.get('mode'))}; final {_inline(data.get('final'))}.",
            f"Intent: {_inline(decision.get('intent'))}.",
            f"Evidence: {_inline(decision.get('evidence'))}.",
            f"Expected consequence: {_inline(decision.get('expected_consequence'))}.",
            f"Input: {_inline(decision.get('input'))}.", "",
        ])
        if "repeat_justification" in decision:
            lines.extend([
                f"Legacy repeat justification: {_inline(decision.get('repeat_justification'))}.", "",
            ])
        if "hypothesis_operations" in decision:
            lines.extend([
                f"Legacy embedded hypothesis operations: {_inline(decision.get('hypothesis_operations'))}.", "",
            ])
        if event_type == "synthesis":
            lines.extend([f"Synthesis choice: {_inline(data.get('choice'))}; rationale: {_inline(data.get('rationale'))}.", ""])
        decision_extra = {
            name: value for name, value in decision.items()
            if name not in {
                "intent", "evidence", "expected_consequence", "repeat_justification", "input",
                "hypothesis_operations",
            }
        }
        if decision_extra:
            lines.extend(_details("Additional decision data", decision_extra))
    elif event_type in {"critique", "antithesis"}:
        consumed.update({"critique", "repair", "repair_round"})
        critique = data.get("critique") or {}
        lines.extend([
            f"Critic verdict: {_inline(critique.get('verdict'))}; risk: {_inline(critique.get('identified_risk'))}; "
            f"evidence: {_inline(critique.get('evidence'))}; recommendation: "
            f"{_inline(critique.get('recommended_change'))}; repair {_inline(data.get('repair'))}; "
            f"round {_inline(data.get('repair_round'))}.", "",
        ])
        critique_extra = {
            name: value for name, value in critique.items()
            if name not in {"verdict", "identified_risk", "evidence", "recommended_change"}
        }
        if critique_extra:
            lines.extend(_details("Additional critique data", critique_extra))
    elif event_type == "hypothesis_maintenance_completed":
        consumed.update({"operations", "applied"})
        lines.extend([
            f"Hypothesis maintenance proposed {_inline(data.get('operations'))}.",
            f"Applied canonical changes: {_inline(data.get('applied'))}.", "",
        ])
    elif event_type == "hypothesis_maintenance_degraded":
        consumed.update({"error_type", "error"})
        lines.extend([
            f"Hypothesis maintenance degraded after {_inline(data.get('error_type'))}: "
            f"{_inline(data.get('error'))}. Command selection continued.", "",
        ])
    elif event_type == "model_role_fallback_used":
        consumed.update({"role", "error_type", "error", "fallback_source", "fallback"})
        lines.extend([
            f"Model role {_inline(data.get('role'))} exhausted its structured attempts after "
            f"{_inline(data.get('error_type'))}: {_inline(data.get('error'))}.",
            f"Run continued using {_inline(data.get('fallback_source'))}.", "",
        ])
        lines.extend(_details("Complete fallback value", data.get("fallback")))
    elif event_type == "repeat_command_forbidden":
        consumed.update(data)
        lines.extend([
            f"Forbidden for this decision turn at stage {_inline(data.get('stage'))}, "
            f"repair round {_inline(data.get('repair_round'))}: "
            f"{_inline(data.get('input'))}, normalized {_inline(data.get('normalized_input'))}; reason "
            f"{_inline(data.get('reason'))}; latest matching turn "
            f"{_inline(data.get('latest_matching_turn_id'))}; forbidden count "
            f"{_inline(data.get('forbidden_count'))}.", "",
        ])
    elif event_type == "repeat_forbidden_proposal_rejected":
        consumed.update(data)
        lines.extend([
            f"Repair round {_inline(data.get('repair_round'))} proposed a command already forbidden "
            f"for this turn: {_inline(data.get('decision'))}; forbidden commands "
            f"{_inline(data.get('forbidden_commands'))}.", "",
        ])
    elif event_type == "repeat_repair_context_prepared":
        consumed.update(data)
        lines.extend([
            f"Repair round {_inline(data.get('repair_round'))} used context view "
            f"**{_inline(data.get('context_view'))}**.",
            f"Current turn {_inline(data.get('current_turn_id'))}; immediate turns retained "
            f"{_inline(data.get('immediate_turn_ids'))}; retrieved turns "
            f"{_inline(data.get('retrieved_turn_ids'))}.",
            f"Dropped turns {_inline(data.get('dropped_turn_ids'))}; backfilled turns "
            f"{_inline(data.get('backfilled_turn_ids'))}.", "",
        ])
    elif event_type == "repeat_repair_fallback_used":
        consumed.update(data)
        lines.extend([
            f"Repair exhaustion used deterministic continuity fallback "
            f"{_inline(data.get('fallback_source'))}.", "",
        ])
        lines.extend(_details("Fallback decision", data.get("fallback_decision")))
        lines.extend(_details("Fallback recurrence assessment", data.get("fallback_assessment")))
        lines.extend(_details("Replaced rejected decision", data.get("replaced_decision")))
    elif event_type in {"repeat_adjudication_completed", "repeat_adjudication_failed"}:
        consumed.update(data)
        lines.extend([
            f"Repeat adjudicator target: {_inline(data.get('adjudicated_input') or data.get('input'))}; "
            f"latest matching turn {_inline(data.get('latest_matching_turn_id'))}; "
            f"verdict **{_inline(data.get('verdict'))}**.",
            f"Evidence timing: {_inline(data.get('evidence_timing'))}; evidence "
            f"{_inline(data.get('evidence'))}; reason {_inline(data.get('reason'))}.",
            f"Derived location transition (non-authoritative): "
            f"{_inline(data.get('derived_location_transition'))}.", "",
        ])
        if data.get("timeline") is not None:
            lines.extend(_details("Labeled repeat-adjudication timeline", data.get("timeline")))
            lines.extend([
                f"Canonical evidence turn records: "
                f"{_inline(data.get('canonical_evidence_turn_ids'))}.", "",
            ])
        if event_type == "repeat_adjudication_failed":
            lines.extend([
                f"The adjudicator failed closed as insufficient evidence: "
                f"{_inline(data.get('error_type'))}: {_inline(data.get('error'))}.", "",
            ])
    elif event_type.startswith("repeat_"):
        consumed.update(data)
        lines.extend(_details("Repeat mechanics", data))
    elif event_type == "hypothesis_created":
        consumed.add("hypothesis")
        lines.extend(_details("Created hypothesis", data.get("hypothesis")))
    elif event_type in {
        "hypothesis_status_changed", "hypothesis_falsified", "hypothesis_resolved", "hypothesis_retired",
    }:
        consumed.update({"hypothesis_id", "change"})
        lifecycle = {
            "hypothesis_falsified": "Falsified",
            "hypothesis_resolved": "Resolved",
            "hypothesis_retired": "Retired",
        }.get(event_type, "Changed legacy hypothesis")
        lines.extend([f"{lifecycle} {_inline(data.get('hypothesis_id'))}: {_inline(data.get('change'))}.", ""])
    elif event_type == "hypothesis_operation_rejected":
        consumed.update({"error", "operations"})
        lines.extend([f"Rejected hypothesis operation: {_inline(data.get('error'))}.", ""])
        lines.extend(_details("Rejected operations", data.get("operations")))
    elif event_type == "human_checkpoint":
        consumed.update({
            "model_proposed_input", "comment", "override_input", "actual_input", "enabled",
            "end_run_requested",
        })
        lines.extend([
            f"Checkpoint enabled {_inline(data.get('enabled'))}; proposed {_inline(data.get('model_proposed_input'))}; "
            f"comment {_inline(data.get('comment'))}; "
            f"override {_inline(data.get('override_input'))}; actual {_inline(data.get('actual_input'))}; "
            f"end run requested {_inline(data.get('end_run_requested', False))}.", "",
        ])
    elif event_type in {"command_selected", "command_dispatch_started", "command_dispatch_blocked", "command_executed"}:
        consumed.update(data)
        lines.extend([f"Command flow: {_inline(data)}.", ""])
    elif event_type in {
        "run_started", "model_preflight_passed", "model_loaded", "interpreter_started", "run_failed",
        "run_interrupted", "human_quit_requested", "interpreter_closed", "interpreter_terminated",
        "interpreter_cleanup_failed", "model_unloaded",
        "model_unload_failed", "run_ended",
    }:
        consumed.update(data)
        lines.extend([f"Lifecycle data: {_inline(data)}.", ""])
    else:
        known = False

    if not known:
        lines.extend(["Unknown event type; the complete canonical event follows.", ""])
        lines.extend(_details("Complete event data", event))
        return lines

    additional = {name: value for name, value in data.items() if name not in consumed}
    if additional:
        lines.extend(_details("Additional event data", additional))
    return lines


def _render_projection(turn: TurnRecord, verification: Mapping[str, Any]) -> list[str]:
    projection = turn_index_projection(turn)
    status = verification.get("status", "verification unavailable")
    lines = ["### Derived retrieval-table/FTS projection", "", f"SQLite comparison: **{_inline(status)}**.", ""]
    if verification.get("differences"):
        lines.extend(_details("SQLite differences", verification["differences"]))
    lines.extend(_details("Complete derived turns and FTS fields", projection))
    return lines


def _apply_hypothesis_event(items: dict[str, dict[str, Any]], event: Mapping[str, Any]) -> None:
    data = event.get("data", {})
    if event.get("type") == "hypothesis_created" and isinstance(data.get("hypothesis"), dict):
        item = dict(data["hypothesis"])
        items[str(item.get("id"))] = item
    elif event.get("type") in {
        "hypothesis_status_changed", "hypothesis_falsified", "hypothesis_resolved", "hypothesis_retired",
    }:
        identifier = str(data.get("hypothesis_id"))
        change = data.get("change")
        if identifier in items and isinstance(change, dict):
            items[identifier]["status"] = change.get("to")
            items[identifier]["evidence_turn_ids"] = list(dict.fromkeys([
                *items[identifier].get("evidence_turn_ids", []), *change.get("evidence_turn_ids", []),
            ]))


def _verify_index(path: Path, turns: Sequence[TurnRecord]) -> tuple[dict[int, Mapping[str, Any]], str]:
    if not path.exists():
        return ({turn.turn_id: {"status": "verification unavailable"} for turn in turns}, "unavailable (index absent)")
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True, timeout=0)
        connection.row_factory = sqlite3.Row
        actual_turns = {int(row["turn_id"]): dict(row) for row in connection.execute("SELECT * FROM turns")}
        actual_fts = {int(row["rowid"]): dict(row) for row in connection.execute("SELECT rowid, * FROM turn_fts")}
        for row in actual_fts.values():
            if "mentioned_objects" not in row and "entities" in row:
                row["mentioned_objects"] = row["entities"]
    except sqlite3.Error as error:
        return (
            {turn.turn_id: {"status": "verification unavailable", "error": str(error)} for turn in turns},
            f"unavailable ({type(error).__name__}: {error})",
        )
    finally:
        if connection is not None:
            connection.close()
    result: dict[int, Mapping[str, Any]] = {}
    for turn in turns:
        expected = turn_index_projection(turn)
        if turn.turn_id not in actual_turns or turn.turn_id not in actual_fts:
            missing = []
            if turn.turn_id not in actual_turns:
                missing.append("turns")
            if turn.turn_id not in actual_fts:
                missing.append("turn_fts")
            result[turn.turn_id] = {"status": "missing row", "differences": {"missing": missing}}
            continue
        differences: dict[str, Any] = {}
        for table, columns, actual in (
            ("turns", TURN_COLUMNS, actual_turns[turn.turn_id]),
            ("fts", FTS_COLUMNS, actual_fts[turn.turn_id]),
        ):
            changed = {
                name: {"expected": expected[table][name], "actual": actual.get(name)}
                for name in columns if expected[table][name] != actual.get(name)
            }
            if changed:
                differences[table] = changed
        result[turn.turn_id] = {"status": "mismatch" if differences else "match", "differences": differences}
    statuses = {item["status"] for item in result.values()}
    note = "all projected rows match" if statuses <= {"match"} else ", ".join(sorted(statuses))
    return result, note


def _prompt_evidence(
    store: RunStore, manifest: Mapping[str, Any], fallback: Path | None,
) -> list[PromptEvidence]:
    result: list[PromptEvidence] = []
    raw_prompts = manifest.get("prompts")
    if not isinstance(raw_prompts, dict):
        return result
    for role, raw in sorted(raw_prompts.items()):
        metadata = raw if isinstance(raw, dict) else {}
        expected = metadata.get("sha256")
        candidates: list[tuple[Path, str]] = []
        snapshot = metadata.get("snapshot")
        if isinstance(snapshot, str):
            candidate = (store.directory / snapshot).resolve()
            try:
                candidate.relative_to(store.directory.resolve())
            except ValueError:
                pass
            else:
                candidates.append((candidate, f"run snapshot `{snapshot}`"))
        filename = metadata.get("filename")
        if snapshot is None and fallback is not None and isinstance(filename, str):
            candidates.append(((fallback / filename).resolve(), f"verified fallback `{fallback / filename}`"))
        text: str | None = None
        source = "none"
        verification = "exact prompt text unavailable"
        mismatched = False
        for candidate, label in candidates:
            try:
                candidate_text = candidate.read_text(encoding="utf-8")
            except OSError:
                continue
            digest = hashlib.sha256(candidate_text.encode("utf-8")).hexdigest()
            if digest == expected:
                text, source, verification = candidate_text, label, "SHA-256 match"
                break
            mismatched = True
        if text is None and mismatched:
            verification = "hash mismatch; exact prompt text unavailable"
        recorded_schemas = metadata.get("schemas")
        if isinstance(recorded_schemas, list) and all(isinstance(item, dict) for item in recorded_schemas):
            schemas = tuple(dict(item) for item in recorded_schemas)
            schema_source = "exact contracts recorded in the run manifest"
        else:
            schemas = tuple(dict(item) for item in schemas_for_role(str(role)))
            schema_source = (
                "current HegelPlayer role contracts; exact historical contracts were not recorded"
                if schemas else "none"
            )
        result.append(PromptEvidence(str(role), metadata, text, source, verification, schemas, schema_source))
    return result


def _object_section(title: str, value: object) -> list[str]:
    return [f"## {title}", "", *_details(f"Complete {title.casefold()}", value)]


def _details(summary: str, value: object, *, json_value: bool = True) -> list[str]:
    content = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) if json_value else str(value)
    return ["<details>", f"<summary>{html.escape(summary)}</summary>", "", _pre(content), "", "</details>", ""]


def _pre(value: str) -> str:
    return f"<pre>{html.escape(value, quote=False)}</pre>"


def _inline(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return html.escape(str(value), quote=False).replace("\n", " ")
