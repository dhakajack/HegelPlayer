"""Ablatable one-shot, critique/revise, and Full Hegel decision engines."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .config import GenerationConfig
from .model import ModelError, ModelRoleRunner
from .repetition import RepeatAssessment, RepeatGuard
from .schemas import (
    CRITIQUE_SCHEMA,
    DECISION_SCHEMA,
    REPEAT_DECISION_SCHEMA,
    REPEAT_REVISION_SCHEMA,
    REPEAT_SYNTHESIS_SCHEMA,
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
    ) -> None:
        self.roles = roles
        self.generation = generation
        self.store = store
        self.observer = observer or (lambda decision_id, stage, payload: None)
        self.repeat_guard = repeat_guard or RepeatGuard(store)

    def _call(self, role: str, data: Mapping[str, Any], schema: Mapping[str, Any], turn_id: int, decision_id: str) -> dict[str, Any]:
        return self.roles.call(role, data, schema, self.generation, turn_id=turn_id, decision_id=decision_id)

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
    ) -> None:
        self.repeat_guard.record_rejected(assessment, stage=stage, turn_id=turn_id, decision_id=decision_id)
        self.store.append_event(
            "repeat_repair_started",
            {"stage": stage, "rejected_decision": dict(decision), "assessment": assessment.as_dict()},
            turn_id=turn_id,
            decision_id=decision_id,
        )
        self.observer(decision_id, "repeat-rejected", assessment.as_dict())

    def _finish_repair(
        self,
        assessment: RepeatAssessment,
        decision: Mapping[str, Any],
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
    ) -> None:
        if assessment.repeated and not assessment.justified:
            self.repeat_guard.record_rejected(assessment, stage=stage, turn_id=turn_id, decision_id=decision_id)
            self.store.append_event(
                "repeat_repair_exhausted",
                {"stage": stage, "decision": dict(decision), "assessment": assessment.as_dict()},
                turn_id=turn_id,
                decision_id=decision_id,
            )
            self.observer(decision_id, "repeat-warning", assessment.as_dict())
            return
        self.repeat_guard.record_accepted(assessment, stage=stage, turn_id=turn_id, decision_id=decision_id)
        self.store.append_event(
            "repeat_proposal_repaired",
            {"stage": stage, "decision": dict(decision), "assessment": assessment.as_dict(include_latest_turn=False)},
            turn_id=turn_id,
            decision_id=decision_id,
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
        except (ModelError, SchemaError) as error:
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

    @staticmethod
    def _repair_input(
        context: Mapping[str, Any],
        decision: Mapping[str, Any],
        assessment: RepeatAssessment,
    ) -> dict[str, Any]:
        assessment_data = assessment.as_dict()
        reference = _turn_reference(context, assessment_data.get("latest_attempt_turn_id"))
        if reference is not None:
            assessment_data.pop("latest_attempt", None)
            assessment_data["latest_attempt_reference"] = reference
        return {
            "rejected_decision": dict(decision),
            "assessment": assessment_data,
        }


class OneShotEngine(_BaseDecisionEngine):
    mode = "one_shot"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        decision = self._call("one-shot", context, DECISION_SCHEMA, turn_id, decision_id)
        self.observer(decision_id, "one-shot", decision)
        assessment = self._assess(decision, stage="one-shot", turn_id=turn_id, decision_id=decision_id)
        records: list[Mapping[str, Any]] = [decision]
        if assessment.repeated and not assessment.justified:
            self.store.append_event("player_proposal", {"mode": self.mode, "decision": decision, "final": False}, turn_id=turn_id, decision_id=decision_id)
            self._reject(assessment, decision, stage="one-shot", turn_id=turn_id, decision_id=decision_id)
            repair = self._repair_call(
                "one-shot",
                {"context": context, "repeat_repair": self._repair_input(context, decision, assessment)},
                REPEAT_DECISION_SCHEMA,
                decision,
                assessment,
                stage="one-shot-repair",
                turn_id=turn_id,
                decision_id=decision_id,
            )
            if repair is not None:
                records.append(repair)
                decision = repair["final_decision"]
                self.observer(decision_id, "repeat-repair", decision)
                assessment = self._assess(decision, stage="one-shot-repair", turn_id=turn_id, decision_id=decision_id)
                self._finish_repair(assessment, decision, stage="one-shot-repair", turn_id=turn_id, decision_id=decision_id)
        else:
            self.repeat_guard.record_accepted(assessment, stage="one-shot", turn_id=turn_id, decision_id=decision_id)
        self.store.append_event("player_proposal", {"mode": self.mode, "decision": decision, "final": True}, turn_id=turn_id, decision_id=decision_id)
        return DecisionTrace(decision_id, self.mode, decision, tuple(records))


class CritiqueReviseEngine(_BaseDecisionEngine):
    mode = "critique_revise"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        proposal = self._call("proposal", context, DECISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("player_proposal", {"mode": self.mode, "decision": proposal, "final": False}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "proposal", proposal)
        proposal_assessment = self._assess(proposal, stage="proposal", turn_id=turn_id, decision_id=decision_id)
        revision_input = {"context": context, "proposal": proposal, "repeat_assessment": proposal_assessment.as_dict()}
        revision = self._call("revision", revision_input, REVISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("critique", {"critique": revision["critique"]}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "critic", revision["critique"])
        final = revision["final_decision"]
        self.observer(decision_id, "revision", final)
        assessment = self._assess(final, stage="revision", turn_id=turn_id, decision_id=decision_id)
        records: list[Mapping[str, Any]] = [proposal, revision]
        if assessment.repeated and not assessment.justified:
            self.store.append_event("revision", {"decision": final, "final": False}, turn_id=turn_id, decision_id=decision_id)
            self._reject(assessment, final, stage="revision", turn_id=turn_id, decision_id=decision_id)
            repaired_revision = self._repair_call(
                "revision",
                {**revision_input, "repeat_repair": self._repair_input(context, final, assessment)},
                REPEAT_REVISION_SCHEMA,
                final,
                assessment,
                stage="revision-repair",
                turn_id=turn_id,
                decision_id=decision_id,
            )
            if repaired_revision is not None:
                revision = repaired_revision
                records.append(revision)
                self.store.append_event("critique", {"critique": revision["critique"], "repair": True}, turn_id=turn_id, decision_id=decision_id)
                self.observer(decision_id, "repair-critic", revision["critique"])
                final = revision["final_decision"]
                self.observer(decision_id, "repair-revision", final)
                assessment = self._assess(final, stage="revision-repair", turn_id=turn_id, decision_id=decision_id)
                self._finish_repair(assessment, final, stage="revision-repair", turn_id=turn_id, decision_id=decision_id)
        else:
            self.repeat_guard.record_accepted(assessment, stage="revision", turn_id=turn_id, decision_id=decision_id)
        self.store.append_event("revision", {"decision": final, "final": True}, turn_id=turn_id, decision_id=decision_id)
        return DecisionTrace(decision_id, self.mode, final, tuple(records))


class FullHegelEngine(_BaseDecisionEngine):
    mode = "full_hegel"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        thesis = self._call("thesis", context, DECISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("thesis", {"decision": thesis}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "thesis", thesis)
        thesis_assessment = self._assess(thesis, stage="thesis", turn_id=turn_id, decision_id=decision_id)
        antithesis = self._call(
            "antithesis",
            {"context": context, "thesis": thesis, "repeat_assessment": thesis_assessment.as_dict()},
            CRITIQUE_SCHEMA,
            turn_id,
            decision_id,
        )
        self.store.append_event("antithesis", {"critique": antithesis}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "antithesis", antithesis)
        synthesis_input = {
            "context": context,
            "thesis": thesis,
            "antithesis": antithesis,
            "repeat_assessment": thesis_assessment.as_dict(),
        }
        synthesis = self._call(
            "synthesis",
            synthesis_input,
            SYNTHESIS_SCHEMA,
            turn_id,
            decision_id,
        )
        self.observer(decision_id, "synthesis", synthesis)
        final = synthesis["final_decision"]
        assessment = self._assess(final, stage="synthesis", turn_id=turn_id, decision_id=decision_id)
        records: list[Mapping[str, Any]] = [thesis, antithesis, synthesis]
        if assessment.repeated and not assessment.justified:
            self.store.append_event("synthesis", {"choice": synthesis["choice"], "rationale": synthesis["rationale"], "decision": final, "final": False}, turn_id=turn_id, decision_id=decision_id)
            self._reject(assessment, final, stage="synthesis", turn_id=turn_id, decision_id=decision_id)
            repaired_synthesis = self._repair_call(
                "synthesis",
                {**synthesis_input, "repeat_repair": self._repair_input(context, final, assessment)},
                REPEAT_SYNTHESIS_SCHEMA,
                final,
                assessment,
                stage="synthesis-repair",
                turn_id=turn_id,
                decision_id=decision_id,
            )
            if repaired_synthesis is not None:
                synthesis = repaired_synthesis
                records.append(synthesis)
                self.observer(decision_id, "repair-synthesis", synthesis)
                final = synthesis["final_decision"]
                assessment = self._assess(final, stage="synthesis-repair", turn_id=turn_id, decision_id=decision_id)
                self._finish_repair(assessment, final, stage="synthesis-repair", turn_id=turn_id, decision_id=decision_id)
        else:
            self.repeat_guard.record_accepted(assessment, stage="synthesis", turn_id=turn_id, decision_id=decision_id)
        self.store.append_event("synthesis", {"choice": synthesis["choice"], "rationale": synthesis["rationale"], "decision": final, "final": True}, turn_id=turn_id, decision_id=decision_id)
        return DecisionTrace(decision_id, self.mode, final, tuple(records))


def create_engine(
    mode: str,
    roles: ModelRoleRunner,
    generation: GenerationConfig,
    store: RunStore,
    observer: Callable[[str, str, Mapping[str, Any]], None] | None = None,
    repeat_guard: RepeatGuard | None = None,
) -> DecisionEngine:
    engines = {
        "one_shot": OneShotEngine,
        "critique_revise": CritiqueReviseEngine,
        "full_hegel": FullHegelEngine,
    }
    try:
        return engines[mode](roles, generation, store, observer, repeat_guard)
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
            prefix = "WARNING: repeat repair failed"
        lines.extend(
            [
                f"{prefix}: {assessment['input']['text']} [{assessment['input']['kind']}]",
                f"Latest matching attempt: turn {assessment['latest_attempt_turn_id']}",
                f"Reason: {assessment['reason']}",
            ]
        )
        if stage == "repeat-repair-failed":
            lines.append(f"Repair error: {payload['error_type']}: {payload['error']}")
    else:
        lines.extend(_format_decision(payload))
    return "\n".join(lines)


def _format_decision(decision: Mapping[str, Any], *, indent: str = "") -> list[str]:
    proposed = decision["input"]
    return [
        f"{indent}Intent: {decision['intent']}",
        *_format_evidence(decision.get("evidence", []), indent=indent),
        f"{indent}Expected consequence: {decision['expected_consequence']}",
        f"{indent}Repeat justification: {decision.get('repeat_justification') or '<not a repeat>'}",
        f"{indent}Proposed input: {proposed['text']} [{proposed['kind']}]",
    ]


def _format_evidence(evidence: Any, *, indent: str = "") -> list[str]:
    if not evidence:
        return [f"{indent}Evidence: <none>"]
    lines = [f"{indent}Evidence:"]
    lines.extend(f"{indent}  - Turn {item['turn_id']}: {item['fact']}" for item in evidence)
    return lines
