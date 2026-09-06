"""Derive small run metrics directly from canonical events."""

from __future__ import annotations

from collections import Counter
import re
from typing import Any, Iterable, Mapping

from .repetition import normalize_input
from .store import RunStore


_PLAYER_ACTION_PRESCRIPTION = re.compile(
    r"\b(?:the\s+)?player\b.{0,160}\b(?:needs?|should|must|wants?|ought|has)\s+to\b",
    re.IGNORECASE,
)
_DISCREDITED_DISPROOF = re.compile(
    r"\b(?:parser\s+(?:failure|error)|not\s+mentioned|does\s+not\s+mention|"
    r"no\s+mention|nothing\s+happens|no\s+response)\b",
    re.IGNORECASE,
)
_PLAYER_ACTION_DISPROOF = re.compile(
    r"\b(?:the\s+)?player\s+(?:finds?|gets?|takes?|obtains?|reaches?|leaves?|"
    r"opens?|enters?|acquires?)\b",
    re.IGNORECASE,
)


def derive_hypothesis_diagnostics(events: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Flag heuristic hypothesis-quality signals without affecting gameplay."""
    events = list(events)
    locations: dict[int, str] = {}
    decisive_ids: set[str] = set()
    terminal: dict[str, tuple[str, int | None]] = {}
    for event in events:
        event_type = str(event.get("type", ""))
        data = event.get("data", {})
        if not isinstance(data, Mapping):
            continue
        if event_type in {"turn_annotation", "annotation_regenerated"}:
            annotation = data.get("annotation")
            if not isinstance(annotation, Mapping):
                continue
            turn_id = event.get("turn_id")
            location = annotation.get("location_label")
            if isinstance(turn_id, int) and isinstance(location, str) and location.strip():
                locations[turn_id] = location.strip()
            relevance = annotation.get("hypothesis_relevance", [])
            if isinstance(relevance, list):
                decisive_ids.update(
                    str(item.get("hypothesis_id"))
                    for item in relevance
                    if isinstance(item, Mapping)
                    and item.get("relation") in {"resolves", "disproves"}
                    and item.get("hypothesis_id")
                )
        status = {
            "hypothesis_falsified": "falsified",
            "hypothesis_resolved": "resolved",
            "hypothesis_retired": "retired",
        }.get(event_type)
        identifier = data.get("hypothesis_id")
        if status and identifier:
            terminal[str(identifier)] = (
                status,
                event.get("turn_id") if isinstance(event.get("turn_id"), int) else None,
            )

    diagnostics: list[dict[str, Any]] = []
    for event in events:
        if event.get("type") != "hypothesis_created":
            continue
        data = event.get("data", {})
        hypothesis = data.get("hypothesis") if isinstance(data, Mapping) else None
        if not isinstance(hypothesis, Mapping) or not hypothesis.get("id"):
            continue
        identifier = str(hypothesis["id"])
        statement = str(hypothesis.get("statement") or "")
        disproof = str(hypothesis.get("disproof_condition") or "")
        created_turn = hypothesis.get("created_turn_id")
        if not isinstance(created_turn, int):
            created_turn = event.get("turn_id") if isinstance(event.get("turn_id"), int) else None
        status, terminal_turn = terminal.get(
            identifier,
            (str(hypothesis.get("status") or "active"), None),
        )
        signals: list[str] = []
        if re.search(r"\band\b", statement, re.IGNORECASE):
            signals.append("statement_contains_and")
        if re.search(r"\bor\b", statement, re.IGNORECASE):
            signals.append("statement_contains_or")
        if _PLAYER_ACTION_PRESCRIPTION.search(statement):
            signals.append("player_action_prescription")
        location = locations.get(created_turn) if created_turn is not None else None
        if location and re.search(rf"\b{re.escape(location)}\b", statement, re.IGNORECASE):
            signals.append("mentions_creation_turn_location")
        if _DISCREDITED_DISPROOF.search(disproof):
            signals.append("disproof_uses_parser_failure_or_absence")
        if _PLAYER_ACTION_DISPROOF.search(disproof):
            signals.append("disproof_describes_player_task_completion")
        lifetime = (
            terminal_turn - created_turn
            if terminal_turn is not None and created_turn is not None
            else None
        )
        if status == "retired" and lifetime is not None and 0 <= lifetime <= 2:
            signals.append("retired_within_two_turns")
        if status == "retired" and identifier not in decisive_ids:
            signals.append("retired_without_decisive_relationship")
        diagnostics.append({
            "hypothesis_id": identifier,
            "created_turn_id": created_turn,
            "status": status,
            "terminal_turn_id": terminal_turn,
            "lifetime_turns": lifetime,
            "statement": statement,
            "disproof_condition": disproof,
            "decision_relevance": str(hypothesis.get("decision_relevance") or ""),
            "signals": signals,
        })
    return diagnostics


def derive_metrics(
    store: RunStore,
    events: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    events = list(store.events() if events is None else events)
    outputs = [event for event in events if event.get("type") == "game_output"]
    calls = [event for event in events if event.get("type") == "model_call_completed"]
    failed_calls = [event for event in events if event.get("type") == "model_call_failed"]
    attempts = [*calls, *failed_calls]
    initial_attempts = [event for event in attempts if event.get("data", {}).get("attempt") == 1]
    initial_length_failures = [
        event for event in failed_calls
        if event.get("data", {}).get("attempt") == 1
        and event.get("data", {}).get("finish_reason") == "length"
    ]
    initial_length_by_role = Counter(str(event.get("data", {}).get("role")) for event in initial_length_failures)
    checkpoints = [event for event in events if event.get("type") == "human_checkpoint"]
    executed = [event for event in events if event.get("type") == "command_executed"]
    commands = [
        normalize_input(
            str(event.get("data", {}).get("input", {}).get("kind", "line")),
            str(event.get("data", {}).get("input", {}).get("text", "")),
        )
        for event in executed
    ]
    repeats = sum(left == right and bool(left[1]) for left, right in zip(commands, commands[1:]))
    command_counts = Counter(command for command in commands if command[1])
    recurrence_count = sum(count - 1 for count in command_counts.values() if count > 1)
    role_counts = Counter(str(event.get("data", {}).get("role")) for event in calls)
    tokens = sum(int(event.get("data", {}).get("total_tokens") or 0) for event in attempts)
    latency = sum(float(event.get("data", {}).get("duration_seconds") or 0.0) for event in attempts)
    hypotheses_created = sum(event.get("type") == "hypothesis_created" for event in events)
    hypotheses_falsified = sum(event.get("type") == "hypothesis_falsified" for event in events)
    hypotheses_resolved = sum(event.get("type") == "hypothesis_resolved" for event in events)
    hypotheses_retired = sum(event.get("type") == "hypothesis_retired" for event in events)
    legacy_hypotheses_changed = sum(event.get("type") == "hypothesis_status_changed" for event in events)
    hypothesis_diagnostics = derive_hypothesis_diagnostics(events)
    hypothesis_diagnostic_counts = Counter(
        signal for item in hypothesis_diagnostics for signal in item["signals"]
    )
    retrieved = [event for event in events if event.get("type") == "retrieval_performed"]
    retrieved_turns = sum(len(event.get("data", {}).get("selected", [])) for event in retrieved)
    adjudications = [
        event for event in events
        if event.get("type") in {"repeat_adjudication_completed", "repeat_adjudication_failed"}
    ]
    adjudication_verdicts = Counter(
        str(event.get("data", {}).get("verdict")) for event in adjudications
    )
    repair_failures = [event for event in events if event.get("type") == "repeat_repair_failed"]
    role_fallbacks = [event for event in events if event.get("type") == "model_role_fallback_used"]
    fallback_roles = Counter(str(event.get("data", {}).get("role")) for event in role_fallbacks)
    change_verifications = [
        event for event in events if event.get("type") == "candidate_change_verification"
    ]
    change_verification_degraded = [
        event for event in events if event.get("type") == "candidate_change_verification_degraded"
    ]
    change_verdicts = Counter(
        str(verdict.get("verdict"))
        for event in change_verifications
        for verdict in event.get("data", {}).get("verdicts", [])
        if isinstance(verdict, Mapping)
    )
    change_candidates_considered = sum(
        len(event.get("data", {}).get("candidates", []))
        for event in [*change_verifications, *change_verification_degraded]
    )
    structured_outputs = [
        event for event in outputs
        if isinstance(event.get("data", {}).get("presentation"), Mapping)
    ]
    window_location_diagnostics = [
        event for event in events if event.get("type") == "window_location_diagnostic"
    ]
    presentation_epochs = [
        event for event in events if event.get("type") == "presentation_epoch_observed"
    ]
    interface_intakes = [
        event for event in events if event.get("type") == "interface_intake_observed"
    ]
    interface_decisions = [
        event for event in events if event.get("type") == "interface_player_decision"
    ]
    interface_suppressions = [
        event for event in events if event.get("type") == "interface_control_suppressed"
    ]
    interface_degraded = [
        event for event in events if event.get("type") == "interface_player_degraded"
    ]
    interface_intake_statuses = Counter(
        str(event.get("data", {}).get("status")) for event in interface_intakes
    )
    interface_intake_families = Counter(
        str(event.get("data", {}).get("family"))
        for event in interface_intakes
        if event.get("data", {}).get("family")
    )
    presentation_epoch_classes = Counter(
        str(event.get("data", {}).get("epoch", {}).get("classification"))
        for event in presentation_epochs
    )
    presentation_calibration_comparisons = [
        comparison
        for event in presentation_epochs
        for comparison in event.get("data", {}).get("location_calibration", {}).get("comparisons", [])
        if isinstance(comparison, Mapping)
    ]
    input_recoveries = [
        event for event in events if event.get("type") == "interpreter_input_recovered"
    ]
    outbound_protocol_events = sum(
        len(presentation.get("outbound_protocol_events", []))
        for event in structured_outputs
        for presentation in [event.get("data", {}).get("presentation", {})]
        if isinstance(presentation.get("outbound_protocol_events"), list)
    )
    comparable_window_location_turns = sum(
        bool(event.get("data", {}).get("location_label"))
        and _has_visible_nonempty_grid_comparison(event.get("data", {}))
        for event in window_location_diagnostics
    )
    matched_window_location_turns = sum(
        int(event.get("data", {}).get("matches") or 0) > 0
        and _has_visible_nonempty_grid_comparison(event.get("data", {}))
        for event in window_location_diagnostics
    )
    return {
        "run_id": store.run_id,
        "game_output_turns": len(outputs),
        "structured_game_output_turns": len(structured_outputs),
        "remglk_outbound_protocol_events": outbound_protocol_events,
        "window_location_diagnostic_turns": len(window_location_diagnostics),
        "window_location_comparable_turns": comparable_window_location_turns,
        "window_location_matched_turns": matched_window_location_turns,
        "window_location_match_rate": round(
            matched_window_location_turns / comparable_window_location_turns,
            6,
        ) if comparable_window_location_turns else 0.0,
        "presentation_epoch_observations": len(presentation_epochs),
        "presentation_epoch_transitions": sum(
            bool(event.get("data", {}).get("epoch", {}).get("transition"))
            for event in presentation_epochs
        ),
        "presentation_epoch_classes": dict(sorted(presentation_epoch_classes.items())),
        "presentation_location_calibration_comparisons": len(presentation_calibration_comparisons),
        "presentation_strong_secondary_evidence": sum(
            bool(item.get("strong_secondary_evidence"))
            for item in presentation_calibration_comparisons
        ),
        "interface_intake_observations": len(interface_intakes),
        "interface_intake_statuses": dict(sorted(interface_intake_statuses.items())),
        "interface_intake_families": dict(sorted(interface_intake_families.items())),
        "interface_player_decisions": len(interface_decisions),
        "interface_control_suppressions": len(interface_suppressions),
        "interface_control_suppressions_by_reason": dict(sorted(Counter(
            str(event.get("data", {}).get("reason")) for event in interface_suppressions
        ).items())),
        "interface_player_deterministic_decisions": sum(
            event.get("data", {}).get("source") == "deterministic_continuation"
            for event in interface_decisions
        ),
        "interface_player_model_decisions": sum(
            event.get("data", {}).get("source") == "specialist_model"
            for event in interface_decisions
        ),
        "interface_player_degraded": len(interface_degraded),
        "interpreter_input_recoveries": len(input_recoveries),
        "interpreter_input_recoveries_by_reason": dict(sorted(Counter(
            str(event.get("data", {}).get("reason")) for event in input_recoveries
        ).items())),
        "player_commands": len(executed),
        "model_calls": len(calls),
        "model_attempts": len(attempts),
        "model_calls_by_role": dict(sorted(role_counts.items())),
        "model_retries": sum(bool(event.get("data", {}).get("will_retry")) for event in failed_calls),
        "initial_model_attempts": len(initial_attempts),
        "initial_attempt_length_failures": len(initial_length_failures),
        "initial_attempt_length_failure_rate": round(
            len(initial_length_failures) / len(initial_attempts), 6
        ) if initial_attempts else 0.0,
        "initial_attempt_length_failures_by_role": dict(sorted(initial_length_by_role.items())),
        "retry_attempt_length_failures": sum(
            event.get("data", {}).get("attempt", 1) > 1
            and event.get("data", {}).get("finish_reason") == "length"
            for event in failed_calls
        ),
        "length_escalated_attempts": sum(
            int(event.get("data", {}).get("effective_max_tokens") or 0)
            > int(event.get("data", {}).get("configured_max_tokens") or 0)
            for event in attempts
        ),
        "degraded_annotations": sum(event.get("type") == "annotation_degraded" for event in events),
        "candidate_change_verifications": len(change_verifications),
        "candidate_change_verification_degraded": len(change_verification_degraded),
        "candidate_changes_considered": change_candidates_considered,
        "candidate_changes_supported": change_verdicts["supported"],
        "candidate_changes_unsupported": change_verdicts["unsupported"],
        "candidate_changes_uncertain": change_verdicts["uncertain"],
        "degraded_hypothesis_maintenance": sum(
            event.get("type") == "hypothesis_maintenance_degraded" for event in events
        ),
        "model_role_fallbacks": len(role_fallbacks),
        "model_role_fallbacks_by_role": dict(sorted(fallback_roles.items())),
        "deterministic_decision_fallbacks": sum(
            event.get("data", {}).get("fallback_source") == "deterministic_interaction_input"
            for event in role_fallbacks
        ),
        "reported_total_tokens": tokens,
        "model_latency_seconds": round(latency, 6),
        "human_checkpoints": len(checkpoints),
        "human_comments": sum(event.get("data", {}).get("comment") is not None for event in checkpoints),
        "human_overrides": sum(event.get("data", {}).get("override_input") is not None for event in checkpoints),
        "human_quit_requests": sum(event.get("type") == "human_quit_requested" for event in events),
        "consecutive_exact_command_repeats": repeats,
        "executed_command_recurrences": recurrence_count,
        "distinct_repeated_commands": sum(count > 1 for count in command_counts.values()),
        "maximum_command_frequency": max(command_counts.values(), default=0),
        "repeat_proposals_detected": sum(event.get("type") == "repeat_proposal_detected" for event in events),
        "repeat_proposals_justified": sum(event.get("type") == "repeat_proposal_accepted" for event in events),
        "repeat_proposals_rejected": sum(event.get("type") == "repeat_proposal_rejected" for event in events),
        "repeat_proposals_repaired": sum(event.get("type") == "repeat_proposal_repaired" for event in events),
        "repeat_repair_rounds_started": sum(event.get("type") == "repeat_repair_started" for event in events),
        "repeat_commands_forbidden": sum(event.get("type") == "repeat_command_forbidden" for event in events),
        "forbidden_repeat_proposals_rejected": sum(
            event.get("type") == "repeat_forbidden_proposal_rejected" for event in events
        ),
        "repeat_repairs_exhausted": sum(event.get("type") == "repeat_repair_exhausted" for event in events),
        "repeat_repair_fallbacks": sum(
            event.get("type") == "repeat_repair_fallback_used" for event in events
        ),
        "repeat_repair_context_views": dict(sorted(Counter(
            str(event.get("data", {}).get("context_view"))
            for event in events
            if event.get("type") == "repeat_repair_context_prepared"
        ).items())),
        "repeat_repairs_failed": len(repair_failures),
        "repeat_repair_failures_unchanged_input": sum(
            "must change the rejected input" in str(event.get("data", {}).get("error", ""))
            for event in repair_failures
        ),
        "repeat_repair_failures_forbidden_input": sum(
            (
                "matches a command forbidden for this turn" in str(event.get("data", {}).get("error", ""))
                or "matches forbidden input" in str(event.get("data", {}).get("error", ""))
            )
            for event in repair_failures
        ),
        "repeat_adjudications": len(adjudications),
        "repeat_adjudications_justified": adjudication_verdicts["justified"],
        "repeat_adjudications_justified_same_execution": sum(
            event.get("data", {}).get("verdict") == "justified"
            and "same_execution_post_output" in event.get("data", {}).get("evidence_timing", [])
            for event in adjudications
        ),
        "repeat_adjudications_insufficient_evidence": adjudication_verdicts["insufficient_evidence"],
        "repeat_adjudications_unjustified": adjudication_verdicts["unjustified"],
        "repeat_adjudication_failures": sum(
            event.get("type") == "repeat_adjudication_failed" for event in adjudications
        ),
        "hypotheses_created": hypotheses_created,
        "hypotheses_falsified": hypotheses_falsified,
        "hypotheses_resolved": hypotheses_resolved,
        "hypotheses_retired": hypotheses_retired,
        "hypothesis_status_changes": (
            legacy_hypotheses_changed + hypotheses_falsified + hypotheses_resolved + hypotheses_retired
        ),
        "offline_hypothesis_diagnostics_evaluated": len(hypothesis_diagnostics),
        "offline_hypotheses_with_signals": sum(bool(item["signals"]) for item in hypothesis_diagnostics),
        "offline_hypothesis_diagnostic_signals": dict(sorted(hypothesis_diagnostic_counts.items())),
        "retrieval_decisions": len(retrieved),
        "retrieved_turns": retrieved_turns,
    }


def _has_visible_nonempty_grid_comparison(data: Mapping[str, Any]) -> bool:
    """Support corrected metrics for new and already-retained diagnostic events."""
    comparisons = data.get("comparisons")
    if not isinstance(comparisons, list):
        return False
    for comparison in comparisons:
        if not isinstance(comparison, Mapping) or not str(comparison.get("text") or "").strip():
            continue
        geometry = comparison.get("window_geometry")
        heights = [
            geometry.get(name) for name in ("gridheight", "height")
            if isinstance(geometry, Mapping) and isinstance(geometry.get(name), int)
        ]
        if not heights or max(heights) > 0:
            return True
    return False
