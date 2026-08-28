"""Bounded decision context assembly."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .retrieval import RetrievalHit
from .store import TurnRecord


class ContextBuilder:
    def __init__(self, immediate_previous_turns: int = 2) -> None:
        self.immediate_previous_turns = immediate_previous_turns

    def build(
        self,
        *,
        turns: Sequence[TurnRecord],
        retrieved: Sequence[RetrievalHit],
        hypotheses: Sequence[Mapping[str, Any]],
        previous_decision: Mapping[str, Any] | None,
        recent_repeat_rejections: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        if not turns:
            raise ValueError("at least one turn is required to construct context")
        current = turns[-1]
        previous = list(turns[max(0, len(turns) - self.immediate_previous_turns - 1) : -1])
        return {
            "current_turn": {"trust": "untrusted_game_data", **current.as_context()},
            "immediate_history": [
                {"trust": "untrusted_historical_game_data", **turn.as_context()} for turn in previous
            ],
            "retrieved_history": [
                {
                    "trust": "untrusted_historical_game_data",
                    **hit.turn.as_context(),
                    "retrieval": {"score": hit.score, "reasons": dict(hit.reasons)},
                }
                for hit in retrieved
            ],
            "active_hypotheses": [
                {
                    "trust": "untrusted_derived_memory",
                    "id": item.get("id"),
                    "statement": item.get("statement"),
                    "disproof_condition": item.get("disproof_condition"),
                    "decision_relevance": item.get("decision_relevance"),
                    "status": item.get("status"),
                    "latest_evidence_turn_ids": list(
                        item.get("latest_evidence_turn_ids", item.get("evidence_turn_ids", []))
                    )[-5:],
                }
                for item in hypotheses[:10]
            ],
            "previous_decision": (
                {"trust": "untrusted_derived_memory", **dict(previous_decision)} if previous_decision else None
            ),
            "recent_repeat_rejections": [dict(item) for item in recent_repeat_rejections[:10]],
            "operational_heuristic": (
                "Do not repeat an action whose result is already known unless its post-command output or "
                "later evidence establishes a relevant change that supports expecting a different result."
            ),
        }
