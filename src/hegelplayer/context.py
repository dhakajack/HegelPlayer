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
            "interpreter_input_requirement": _interpreter_input_requirement(current.presentation),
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


def _interpreter_input_requirement(
    presentation: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """Project a protocol request into a small application-controlled decision constraint."""
    if not isinstance(presentation, Mapping):
        return None
    requests = presentation.get("input_requests")
    if not isinstance(requests, list):
        return None
    actionable = [
        request for request in requests
        if isinstance(request, Mapping) and request.get("type") in {"line", "char"}
    ]
    if len(actionable) != 1:
        return None
    request = actionable[0]
    result: dict[str, Any] = {
        "authority": "application_controlled_protocol_constraint",
        "kind": "key" if request.get("type") == "char" else "line",
        "window_id": request.get("id"),
    }
    if result["kind"] == "key":
        result["allowed_values"] = (
            "one ASCII letter or digit, or SPACE, ENTER, UP, DOWN, LEFT, or RIGHT"
        )
    elif isinstance(request.get("maxlen"), int):
        result["max_length"] = request["maxlen"]
    return result
