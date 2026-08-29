"""Exact-command repeat assessment derived from canonical turns and events."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from .store import RunStore, TurnRecord


def normalize_input(kind: str, text: str) -> tuple[str, str]:
    """Normalize conservatively without treating parser aliases as equivalent."""
    return kind.casefold().strip(), re.sub(r"\s+", " ", text.casefold().strip())


def _context_turns(context: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    result: list[Mapping[str, Any]] = []
    current = context.get("current_turn")
    if isinstance(current, Mapping):
        result.append(current)
    for field in ("immediate_history", "retrieved_history"):
        values = context.get(field)
        if isinstance(values, list):
            result.extend(item for item in values if isinstance(item, Mapping))
    return result


def _location_label(turn: TurnRecord | None) -> str | None:
    if turn is None or not isinstance(turn.annotation, Mapping):
        return None
    value = turn.annotation.get("location_label")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _location_transition(before: TurnRecord | None, after: TurnRecord) -> dict[str, Any] | None:
    before_label = _location_label(before)
    after_label = _location_label(after)
    if (
        before is None
        or before_label is None
        or after_label is None
        or before_label.casefold() == after_label.casefold()
    ):
        return None
    return {
        "trust": "untrusted_annotation_derived_hint",
        "before_turn_id": before.turn_id,
        "before_location_label": before_label,
        "after_turn_id": after.turn_id,
        "after_location_label": after_label,
    }


def _context_location_label(turn: Mapping[str, Any] | None) -> str | None:
    if not isinstance(turn, Mapping):
        return None
    annotation = turn.get("annotation")
    if not isinstance(annotation, Mapping):
        return None
    value = annotation.get("location_label")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _turn_reference(turn: TurnRecord | Mapping[str, Any] | None) -> dict[str, Any] | None:
    if turn is None:
        return None
    if isinstance(turn, TurnRecord):
        turn_id = turn.turn_id
        location = _location_label(turn)
    else:
        turn_id = turn.get("turn_id")
        location = _context_location_label(turn)
    if not isinstance(turn_id, int):
        return None
    return {"turn_id": turn_id, "location_label": location}


def _focused_turn(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        name: value[name]
        for name in ("turn_id", "command", "command_kind", "output", "annotation")
        if name in value
    }


@dataclass(frozen=True)
class RepeatAssessment:
    input_kind: str
    input_text: str
    normalized_kind: str
    normalized_text: str
    repeated: bool
    reason: str
    latest_attempt: TurnRecord | None
    cited_evidence: tuple[Mapping[str, Any], ...]
    newer_evidence_turn_ids: tuple[int, ...]
    same_execution_evidence_turn_ids: tuple[int, ...]
    qualifying_evidence_turn_ids: tuple[int, ...]

    def as_dict(self, *, include_latest_turn: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "input": {"kind": self.input_kind, "text": self.input_text},
            "normalized_input": {"kind": self.normalized_kind, "text": self.normalized_text},
            "repeated": self.repeated,
            "reason": self.reason,
            "latest_attempt_turn_id": self.latest_attempt.turn_id if self.latest_attempt else None,
            "cited_evidence": [dict(item) for item in self.cited_evidence],
            "newer_evidence_turn_ids": list(self.newer_evidence_turn_ids),
            "same_execution_evidence_turn_ids": list(self.same_execution_evidence_turn_ids),
            "qualifying_evidence_turn_ids": list(self.qualifying_evidence_turn_ids),
        }
        if include_latest_turn and self.latest_attempt is not None:
            data["latest_attempt"] = {
                "trust": "untrusted_historical_game_data",
                **self.latest_attempt.as_context(),
            }
        return data


class RepeatGuard:
    """Assess model proposals without building a second action-state store."""

    def __init__(self, store: RunStore) -> None:
        self.store = store

    def assess(self, decision: Mapping[str, Any]) -> RepeatAssessment:
        proposed = decision["input"]
        kind = str(proposed["kind"])
        text = str(proposed["text"])
        normalized_kind, normalized_text = normalize_input(kind, text)
        turns = self.store.turns()
        matches = [
            turn
            for turn in turns
            if turn.command is not None
            and normalize_input(str(turn.command_kind or "line"), turn.command)
            == (normalized_kind, normalized_text)
        ]
        latest = max(matches, key=lambda turn: turn.turn_id) if matches else None
        cited_evidence = tuple(
            dict(item)
            for item in decision.get("evidence", [])
            if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
        )
        if latest is None:
            return RepeatAssessment(
                kind, text, normalized_kind, normalized_text, False,
                "input has not previously been submitted", None, cited_evidence, (), (), (),
            )
        known_turn_ids = {turn.turn_id for turn in turns}
        newer_evidence = tuple(
            sorted(
                {
                    int(item["turn_id"])
                    for item in cited_evidence
                    if int(item["turn_id"]) in known_turn_ids
                    and int(item["turn_id"]) > latest.turn_id
                }
            )
        )
        same_execution_evidence = tuple(
            sorted(
                {
                    int(item["turn_id"])
                    for item in cited_evidence
                    if int(item["turn_id"]) in known_turn_ids
                    and int(item["turn_id"]) == latest.turn_id
                }
            )
        )
        qualifying_evidence = tuple(sorted({*same_execution_evidence, *newer_evidence}))
        return RepeatAssessment(
            kind,
            text,
            normalized_kind,
            normalized_text,
            True,
            "exact repeat requires adjudication",
            latest,
            cited_evidence,
            newer_evidence,
            same_execution_evidence,
            qualifying_evidence,
        )

    def adjudication_packet(
        self,
        context: Mapping[str, Any],
        assessment: RepeatAssessment,
    ) -> dict[str, Any]:
        """Build a bounded, planning-free view of canonical repeat evidence."""
        latest = assessment.latest_attempt
        if latest is None:
            raise ValueError("repeat adjudication requires a latest matching execution")
        turns = self.store.turns()
        previous = next(
            (
                turns[index - 1]
                for index, turn in enumerate(turns)
                if turn.turn_id == latest.turn_id and index > 0
            ),
            None,
        )
        current = context.get("current_turn")
        current = current if isinstance(current, Mapping) else None
        records: dict[int, dict[str, Any]] = {}
        if previous is not None:
            records[previous.turn_id] = {
                "trust": "untrusted_historical_game_data",
                **previous.as_context(),
            }
        records[latest.turn_id] = {
            "trust": "untrusted_historical_game_data",
            **latest.as_context(),
        }
        for value in _context_turns(context):
            turn_id = value.get("turn_id")
            if isinstance(turn_id, int) and turn_id >= latest.turn_id:
                records.setdefault(turn_id, {
                    "trust": "untrusted_historical_game_data",
                    **_focused_turn(value),
                })
        current_reference = _turn_reference(current)
        return {
            "adjudicated_input": {"kind": assessment.input_kind, "text": assessment.input_text},
            "normalized_input": {"kind": assessment.normalized_kind, "text": assessment.normalized_text},
            "timeline": {
                "state_before_matching_command": _turn_reference(previous),
                "matching_command": {
                    "issued_from_state_turn_id": previous.turn_id if previous is not None else None,
                    "resulting_state_turn_id": latest.turn_id,
                    "input": {
                        "kind": str(latest.command_kind or assessment.input_kind),
                        "text": str(latest.command or assessment.input_text),
                    },
                },
                "state_after_matching_command": _turn_reference(latest),
                "current_decision_state": current_reference,
                "state_after_is_current_decision_state": bool(
                    current_reference is not None
                    and current_reference["turn_id"] == latest.turn_id
                ),
            },
            "derived_location_transition": _location_transition(previous, latest),
            "canonical_turn_records": [records[key] for key in sorted(records)],
        }

    def record_detected(self, assessment: RepeatAssessment, *, stage: str, turn_id: int, decision_id: str) -> None:
        if assessment.repeated:
            self.store.append_event(
                "repeat_proposal_detected",
                {"stage": stage, **assessment.as_dict(include_latest_turn=False)},
                turn_id=turn_id,
                decision_id=decision_id,
            )

    def record_rejected(
        self,
        assessment: RepeatAssessment,
        *,
        stage: str,
        turn_id: int,
        decision_id: str,
        reason_override: str | None = None,
        adjudication: Mapping[str, Any] | None = None,
    ) -> None:
        data = assessment.as_dict(include_latest_turn=False)
        if reason_override is not None:
            data["reason"] = reason_override
        if adjudication is not None:
            data["adjudication"] = dict(adjudication)
        self.store.append_event(
            "repeat_proposal_rejected",
            {"stage": stage, **data},
            turn_id=turn_id,
            decision_id=decision_id,
        )

    def record_accepted(self, assessment: RepeatAssessment, *, stage: str, turn_id: int, decision_id: str) -> None:
        if assessment.repeated:
            self.store.append_event(
                "repeat_proposal_accepted",
                {"stage": stage, **assessment.as_dict(include_latest_turn=False)},
                turn_id=turn_id,
                decision_id=decision_id,
            )

    def recent_rejections(self, *, limit: int = 10) -> list[dict[str, Any]]:
        active: dict[tuple[str, str], Mapping[str, Any]] = {}
        for event in self.store.events():
            event_type = event.get("type")
            if event_type not in {"repeat_proposal_rejected", "repeat_proposal_accepted"}:
                continue
            data = event.get("data", {})
            normalized = data.get("normalized_input", {})
            key = (str(normalized.get("kind", "")), str(normalized.get("text", "")))
            if event_type == "repeat_proposal_accepted":
                active.pop(key, None)
            else:
                active[key] = event
        turns = self.store.turns()
        result: list[dict[str, Any]] = []
        for event in sorted(active.values(), key=lambda item: int(item.get("sequence", 0)), reverse=True)[:limit]:
            data = event.get("data", {})
            normalized = data.get("normalized_input", {})
            key = (str(normalized.get("kind", "")), str(normalized.get("text", "")))
            matches = [
                turn
                for turn in turns
                if turn.command is not None
                and normalize_input(str(turn.command_kind or "line"), turn.command) == key
            ]
            latest = max(matches, key=lambda turn: turn.turn_id) if matches else None
            annotation = dict(latest.annotation or {}) if latest else {}
            observations = annotation.get("observations")
            result.append(
                {
                    "trust": "untrusted_derived_memory",
                    "input": dict(data.get("input", {})),
                    "rejected_turn_id": event.get("turn_id"),
                    "reason": data.get("reason"),
                    "latest_attempt_turn_id": latest.turn_id if latest else None,
                    "latest_outcome": annotation.get("outcome"),
                    "latest_observation": observations[0] if isinstance(observations, list) and observations else None,
                }
            )
        return result
