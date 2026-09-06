"""Bounded decision context assembly."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .retrieval import RetrievalHit
from .presentation import route_presentation_epoch
from .presentation_context import (
    bounded_nonbuffer_projection,
    extract_deterministic_presentation_counters,
)
from .store import TurnRecord, sha256_json


class ContextBuilder:
    def __init__(
        self,
        immediate_previous_turns: int = 2,
        *,
        presentation_mode: str = "off",
        presentation_max_characters: int = 1000,
    ) -> None:
        self.immediate_previous_turns = immediate_previous_turns
        if presentation_mode not in {"off", "current"}:
            raise ValueError("presentation_mode must be off or current")
        if presentation_max_characters < 1:
            raise ValueError("presentation_max_characters must be positive")
        self.presentation_mode = presentation_mode
        self.presentation_max_characters = presentation_max_characters

    def build(
        self,
        *,
        turns: Sequence[TurnRecord],
        retrieved: Sequence[RetrievalHit],
        hypotheses: Sequence[Mapping[str, Any]],
        previous_decision: Mapping[str, Any] | None,
        recent_repeat_rejections: Sequence[Mapping[str, Any]] = (),
        presentation_epoch: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not turns:
            raise ValueError("at least one turn is required to construct context")
        current = turns[-1]
        previous = list(turns[max(0, len(turns) - self.immediate_previous_turns - 1) : -1])
        result = {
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
        if self.presentation_mode == "current" and isinstance(current.presentation, Mapping):
            current_presentation = build_current_presentation_context(
                current.presentation,
                presentation_epoch,
                max_characters=self.presentation_max_characters,
            )
            if current_presentation["nonbuffer_display"]["windows"]:
                result["current_presentation"] = current_presentation
        return result


def build_current_presentation_context(
    presentation: Mapping[str, Any],
    epoch: Mapping[str, Any] | None,
    *,
    max_characters: int,
) -> dict[str, Any]:
    projection = bounded_nonbuffer_projection(
        presentation,
        max_characters=max_characters,
    )
    # A window with no included rows carries no display evidence. Omitting it also
    # prevents a truncation boundary from looking like an empty visible window.
    windows = [
        dict(window)
        for window in projection["windows"]
        if isinstance(window, Mapping) and window.get("rows")
    ]
    omitted_window_ids = [
        window.get("id")
        for window in projection["windows"]
        if isinstance(window, Mapping) and not window.get("rows")
    ]
    display = {**projection, "windows": windows}
    routing = (
        route_presentation_epoch(epoch)
        if isinstance(epoch, Mapping)
        else {
            "lane": "unclassified",
            "authority": "deterministic_routing_only",
            "epoch_id": None,
            "epoch_classification": None,
            "semantic_claim": None,
        }
    )
    return {
        "trust": "untrusted_game_data",
        "authority": "exact_current_game_display_evidence",
        "source_presentation_sha256": sha256_json(presentation),
        "routing": routing,
        "nonbuffer_display": display,
        "deterministic_display_fields": extract_deterministic_presentation_counters(display),
        "omitted_window_ids": omitted_window_ids,
        "guidance": (
            "Interpret these exact current-turn non-buffer rows together with current_turn.output. "
            "Window routing is structural only and assigns no semantic role. Explicit buffer prose "
            "overrides an inferred meaning of non-buffer text when they conflict."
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
            "one ASCII letter or digit, or SPACE, ENTER, BACKSPACE, UP, DOWN, LEFT, or RIGHT"
        )
    elif isinstance(request.get("maxlen"), int):
        result["max_length"] = request["maxlen"]
    return result
