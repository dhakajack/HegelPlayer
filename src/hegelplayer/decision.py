"""Ablatable one-shot, critique/revise, and Full Hegel decision engines."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .config import GenerationConfig
from .model import ModelRoleRunner
from .schemas import CRITIQUE_SCHEMA, DECISION_SCHEMA, REVISION_SCHEMA, SYNTHESIS_SCHEMA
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
    ) -> None:
        self.roles = roles
        self.generation = generation
        self.store = store
        self.observer = observer or (lambda decision_id, stage, payload: None)

    def _call(self, role: str, data: Mapping[str, Any], schema: Mapping[str, Any], turn_id: int, decision_id: str) -> dict[str, Any]:
        return self.roles.call(role, data, schema, self.generation, turn_id=turn_id, decision_id=decision_id)


class OneShotEngine(_BaseDecisionEngine):
    mode = "one_shot"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        decision = self._call("one-shot", context, DECISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("player_proposal", {"mode": self.mode, "decision": decision, "final": True}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "one-shot", decision)
        return DecisionTrace(decision_id, self.mode, decision, (decision,))


class CritiqueReviseEngine(_BaseDecisionEngine):
    mode = "critique_revise"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        proposal = self._call("proposal", context, DECISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("player_proposal", {"mode": self.mode, "decision": proposal, "final": False}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "proposal", proposal)
        revision = self._call("revision", {"context": context, "proposal": proposal}, REVISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("critique", {"critique": revision["critique"]}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "critic", revision["critique"])
        self.store.append_event("revision", {"decision": revision["final_decision"], "final": True}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "revision", revision["final_decision"])
        return DecisionTrace(decision_id, self.mode, revision["final_decision"], (proposal, revision))


class FullHegelEngine(_BaseDecisionEngine):
    mode = "full_hegel"

    def decide(self, context: Mapping[str, Any], *, turn_id: int, decision_id: str) -> DecisionTrace:
        thesis = self._call("thesis", context, DECISION_SCHEMA, turn_id, decision_id)
        self.store.append_event("thesis", {"decision": thesis}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "thesis", thesis)
        antithesis = self._call("antithesis", {"context": context, "thesis": thesis}, CRITIQUE_SCHEMA, turn_id, decision_id)
        self.store.append_event("antithesis", {"critique": antithesis}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "antithesis", antithesis)
        synthesis = self._call(
            "synthesis",
            {"context": context, "thesis": thesis, "antithesis": antithesis},
            SYNTHESIS_SCHEMA,
            turn_id,
            decision_id,
        )
        self.store.append_event("synthesis", {"choice": synthesis["choice"], "rationale": synthesis["rationale"], "decision": synthesis["final_decision"]}, turn_id=turn_id, decision_id=decision_id)
        self.observer(decision_id, "synthesis", synthesis)
        return DecisionTrace(decision_id, self.mode, synthesis["final_decision"], (thesis, antithesis, synthesis))


def create_engine(
    mode: str,
    roles: ModelRoleRunner,
    generation: GenerationConfig,
    store: RunStore,
    observer: Callable[[str, str, Mapping[str, Any]], None] | None = None,
) -> DecisionEngine:
    engines = {
        "one_shot": OneShotEngine,
        "critique_revise": CritiqueReviseEngine,
        "full_hegel": FullHegelEngine,
    }
    try:
        return engines[mode](roles, generation, store, observer)
    except KeyError as error:
        raise ValueError(f"unknown decision mode: {mode}") from error


def format_decision_stage(decision_id: str, stage: str, payload: Mapping[str, Any]) -> str:
    """Format one validated decision role for the live terminal."""
    title = stage.replace("-", " ").upper()
    lines = [f"\n=== DECISION · {decision_id} · {title} ==="]
    if stage in {"critic", "antithesis"}:
        lines.extend(
            [
                f"Verdict: {payload['verdict']}",
                f"Risk: {payload['identified_risk'] or '<none>'}",
                *_format_evidence(payload.get("evidence", [])),
                f"Recommendation: {payload.get('recommended_change') or '<none>'}",
            ]
        )
    elif stage == "synthesis":
        lines.extend(
            [
                f"Choice: {payload['choice']}",
                f"Rationale: {payload['rationale']}",
                "Final decision:",
                *_format_decision(payload["final_decision"], indent="  "),
            ]
        )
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
