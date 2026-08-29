"""Derive small run metrics directly from canonical events."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping

from .repetition import normalize_input
from .store import RunStore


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
    return {
        "run_id": store.run_id,
        "game_output_turns": len(outputs),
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
        "retrieval_decisions": len(retrieved),
        "retrieved_turns": retrieved_turns,
    }
