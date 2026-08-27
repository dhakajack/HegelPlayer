"""Event-sourced lightweight hypotheses with explicit provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterable, Mapping, Sequence

from .schemas import HYPOTHESIS_STATUSES
from .store import RunStore


class HypothesisError(ValueError):
    """A requested hypothesis operation is unsupported or ungrounded."""


@dataclass
class Hypothesis:
    id: str
    statement: str
    created_turn_id: int
    status: str
    evidence_turn_ids: list[int]
    history: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "statement": self.statement,
            "created_turn_id": self.created_turn_id,
            "status": self.status,
            "evidence_turn_ids": list(self.evidence_turn_ids),
            "history": list(self.history),
        }

    def as_context(self) -> dict[str, Any]:
        """Return the bounded projection supplied to model roles."""
        return {
            "id": self.id,
            "statement": self.statement,
            "status": self.status,
            "latest_evidence_turn_ids": self.evidence_turn_ids[-5:],
        }


class HypothesisManager:
    def __init__(self, store: RunStore, enabled: bool = True) -> None:
        self.store = store
        self.enabled = enabled
        self._items = self._replay()

    def all(self) -> list[Hypothesis]:
        return sorted(self._items.values(), key=lambda item: int(item.id[1:]))

    def active(self) -> list[Hypothesis]:
        return [item for item in self.all() if item.status == "active"]

    def active_context(self, limit: int = 10) -> list[dict[str, Any]]:
        return [item.as_context() for item in self.active()[-limit:]]

    def select(self, *, text: str = "", relevant_ids: Sequence[str] = (), limit: int = 10) -> list[dict[str, Any]]:
        relevant = set(relevant_ids)
        tokens = set(_tokens(text))
        ranked = []
        for item in self.active():
            overlap = len(tokens & set(_tokens(item.statement)))
            ranked.append((item.id not in relevant, -overlap, -int(item.id[1:]), item))
        return [item.as_dict() for *_, item in sorted(ranked)[:limit]]

    def apply_operations(
        self,
        operations: Sequence[Mapping[str, Any]],
        *,
        turn_id: int,
        decision_id: str,
        known_turn_ids: Iterable[int],
    ) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        known = set(known_turn_ids)
        applied: list[dict[str, Any]] = []
        for operation in operations[:2]:
            evidence = operation.get("evidence_turn_ids")
            if not isinstance(evidence, list) or not evidence or not all(isinstance(item, int) and item in known for item in evidence):
                raise HypothesisError("hypothesis evidence must reference existing turns")
            reason = str(operation.get("reason", "")).strip()
            if not reason:
                raise HypothesisError("hypothesis operation requires a reason")
            kind = operation.get("operation")
            if kind == "create":
                if operation.get("hypothesis_id") is not None or operation.get("status") is not None:
                    raise HypothesisError("create must use null hypothesis_id and status")
                statement = str(operation.get("statement") or "").strip()
                if len(statement) < 5 or len(statement) > 300:
                    raise HypothesisError("new hypothesis statement must contain 5 to 300 characters")
                identifier = f"H{self._next_id():04d}"
                history = {
                    "turn_id": turn_id,
                    "from": None,
                    "to": "active",
                    "reason": reason,
                    "evidence_turn_ids": evidence,
                }
                item = Hypothesis(identifier, statement, turn_id, "active", list(dict.fromkeys(evidence)), [history])
                self._items[identifier] = item
                data = {"hypothesis": item.as_dict()}
                self.store.append_event("hypothesis_created", data, turn_id=turn_id, decision_id=decision_id)
                applied.append({"operation": "create", **data})
            elif kind == "set_status":
                if operation.get("statement") is not None:
                    raise HypothesisError("set_status must use a null statement")
                identifier = str(operation.get("hypothesis_id") or "")
                if identifier not in self._items:
                    raise HypothesisError(f"unknown hypothesis ID: {identifier}")
                status = operation.get("status")
                if status not in HYPOTHESIS_STATUSES:
                    raise HypothesisError(f"invalid hypothesis status: {status}")
                item = self._items[identifier]
                previous = item.status
                item.status = str(status)
                item.evidence_turn_ids = list(dict.fromkeys([*item.evidence_turn_ids, *evidence]))
                history = {
                    "turn_id": turn_id,
                    "from": previous,
                    "to": item.status,
                    "reason": reason,
                    "evidence_turn_ids": evidence,
                }
                item.history.append(history)
                data = {"hypothesis_id": identifier, "change": history}
                self.store.append_event("hypothesis_status_changed", data, turn_id=turn_id, decision_id=decision_id)
                applied.append({"operation": "set_status", **data})
            else:
                raise HypothesisError(f"unknown hypothesis operation: {kind}")
        return applied

    def _next_id(self) -> int:
        return max((int(identifier[1:]) for identifier in self._items), default=0) + 1

    def _replay(self) -> dict[str, Hypothesis]:
        result: dict[str, Hypothesis] = {}
        for event in self.store.events():
            data = event.get("data", {})
            if event.get("type") == "hypothesis_created":
                raw = data.get("hypothesis")
                if isinstance(raw, dict):
                    item = Hypothesis(
                        id=str(raw["id"]),
                        statement=str(raw["statement"]),
                        created_turn_id=int(raw["created_turn_id"]),
                        status=str(raw["status"]),
                        evidence_turn_ids=list(raw.get("evidence_turn_ids", [])),
                        history=list(raw.get("history", [])),
                    )
                    result[item.id] = item
            elif event.get("type") == "hypothesis_status_changed":
                identifier = data.get("hypothesis_id")
                change = data.get("change")
                if identifier in result and isinstance(change, dict):
                    result[identifier].status = str(change["to"])
                    result[identifier].history.append(dict(change))
                    result[identifier].evidence_turn_ids = list(
                        dict.fromkeys([*result[identifier].evidence_turn_ids, *change.get("evidence_turn_ids", [])])
                    )
        return result


def _tokens(value: str) -> list[str]:
    return [token for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]+", value.casefold()) if len(token) > 2]
