"""Exact-command repeat assessment derived from canonical turns and events."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from .store import RunStore, TurnRecord


def normalize_input(kind: str, text: str) -> tuple[str, str]:
    """Normalize conservatively without treating parser aliases as equivalent."""
    return kind.casefold().strip(), re.sub(r"\s+", " ", text.casefold().strip())


@dataclass(frozen=True)
class RepeatAssessment:
    input_kind: str
    input_text: str
    normalized_kind: str
    normalized_text: str
    repeated: bool
    justified: bool
    reason: str
    latest_attempt: TurnRecord | None
    repeat_justification: str | None
    cited_evidence: tuple[Mapping[str, Any], ...]
    newer_evidence_turn_ids: tuple[int, ...]

    def as_dict(self, *, include_latest_turn: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "input": {"kind": self.input_kind, "text": self.input_text},
            "normalized_input": {"kind": self.normalized_kind, "text": self.normalized_text},
            "repeated": self.repeated,
            "justified": self.justified,
            "reason": self.reason,
            "latest_attempt_turn_id": self.latest_attempt.turn_id if self.latest_attempt else None,
            "repeat_justification": self.repeat_justification,
            "cited_evidence": [dict(item) for item in self.cited_evidence],
            "newer_evidence_turn_ids": list(self.newer_evidence_turn_ids),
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
        raw_justification = decision.get("repeat_justification")
        justification = str(raw_justification).strip() if isinstance(raw_justification, str) else None
        cited_evidence = tuple(
            dict(item)
            for item in decision.get("evidence", [])
            if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
        )
        if latest is None:
            return RepeatAssessment(
                kind, text, normalized_kind, normalized_text, False, True,
                "input has not previously been submitted", None, justification, cited_evidence, (),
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
        reasons: list[str] = []
        if not justification:
            reasons.append("repeat_justification is missing")
        if not newer_evidence:
            reasons.append(f"no cited evidence is newer than the latest matching attempt at turn {latest.turn_id}")
        justified = not reasons
        return RepeatAssessment(
            kind,
            text,
            normalized_kind,
            normalized_text,
            True,
            justified,
            "repeat is structurally justified" if justified else "; ".join(reasons),
            latest,
            justification,
            cited_evidence,
            newer_evidence,
        )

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
