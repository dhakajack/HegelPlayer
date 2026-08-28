"""Event-sourced lightweight hypotheses with explicit provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterable, Mapping, Sequence

from .store import RunStore


class HypothesisError(ValueError):
    """A requested hypothesis operation is unsupported or ungrounded."""


@dataclass
class Hypothesis:
    id: str
    statement: str
    disproof_condition: str | None
    decision_relevance: str | None
    created_turn_id: int
    status: str
    evidence_turn_ids: list[int]
    history: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "statement": self.statement,
            "disproof_condition": self.disproof_condition,
            "decision_relevance": self.decision_relevance,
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
            "disproof_condition": self.disproof_condition,
            "decision_relevance": self.decision_relevance,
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
        prepared = self._validate_operations(operations, turn_id=turn_id, known_turn_ids=known)
        applied: list[dict[str, Any]] = []
        for operation in prepared:
            evidence = list(operation["evidence_turn_ids"])
            reason = str(operation["reason"]).strip()
            kind = operation.get("operation")
            if kind == "create":
                statement = str(operation.get("statement") or "").strip()
                disproof_condition = str(operation.get("disproof_condition") or "").strip()
                decision_relevance = str(operation.get("decision_relevance") or "").strip()
                identifier = f"H{self._next_id():04d}"
                history = {
                    "turn_id": turn_id,
                    "operation": "create",
                    "from": None,
                    "to": "active",
                    "reason": reason,
                    "evidence_turn_ids": evidence,
                }
                item = Hypothesis(
                    identifier,
                    statement,
                    disproof_condition,
                    decision_relevance,
                    turn_id,
                    "active",
                    evidence,
                    [history],
                )
                self._items[identifier] = item
                data = {"hypothesis": item.as_dict()}
                self.store.append_event("hypothesis_created", data, turn_id=turn_id, decision_id=decision_id)
                applied.append({"operation": "create", **data})
            else:
                identifier = str(operation["hypothesis_id"])
                status = {"falsify": "falsified", "resolve": "resolved", "retire": "retired"}[str(kind)]
                item = self._items[identifier]
                previous = item.status
                item.status = status
                item.evidence_turn_ids = list(dict.fromkeys([*item.evidence_turn_ids, *evidence]))
                history = {
                    "turn_id": turn_id,
                    "operation": kind,
                    "from": previous,
                    "to": status,
                    "reason": reason,
                    "evidence_turn_ids": evidence,
                }
                item.history.append(history)
                data = {"hypothesis_id": identifier, "change": history}
                self.store.append_event(f"hypothesis_{status}", data, turn_id=turn_id, decision_id=decision_id)
                applied.append({"operation": kind, **data})
        return applied

    def _validate_operations(
        self,
        operations: Sequence[Mapping[str, Any]],
        *,
        turn_id: int,
        known_turn_ids: set[int],
    ) -> list[Mapping[str, Any]]:
        prepared = list(operations)
        if len(prepared) > 2:
            raise HypothesisError("hypothesis maintenance permits at most two operations")
        create_indexes = [index for index, item in enumerate(prepared) if item.get("operation") == "create"]
        if len(create_indexes) > 1:
            raise HypothesisError("hypothesis maintenance permits at most one create operation")
        if create_indexes and create_indexes[0] != len(prepared) - 1:
            raise HypothesisError("create must be the final hypothesis operation")
        targets = [str(item.get("hypothesis_id") or "") for item in prepared if item.get("operation") != "create"]
        if len(targets) != len(set(targets)):
            raise HypothesisError("one hypothesis cannot be transitioned more than once per turn")

        for operation in prepared:
            evidence = operation.get("evidence_turn_ids")
            if evidence != [turn_id] or turn_id not in known_turn_ids:
                raise HypothesisError("hypothesis operations must cite only the existing current turn")
            if not str(operation.get("reason") or "").strip():
                raise HypothesisError("hypothesis operation requires a reason")
            kind = operation.get("operation")
            if kind == "create":
                if operation.get("hypothesis_id") is not None:
                    raise HypothesisError("create must use null hypothesis_id")
                for field, label in (
                    ("statement", "statement"),
                    ("disproof_condition", "disproof condition"),
                    ("decision_relevance", "decision relevance"),
                ):
                    value = str(operation.get(field) or "").strip()
                    if len(value) < 5 or len(value) > 300:
                        raise HypothesisError(f"new hypothesis {label} must contain 5 to 300 characters")
            elif kind in {"falsify", "resolve", "retire"}:
                identifier = str(operation.get("hypothesis_id") or "")
                if identifier not in self._items:
                    raise HypothesisError(f"unknown hypothesis ID: {identifier}")
                if self._items[identifier].status != "active":
                    raise HypothesisError(f"hypothesis is not active: {identifier}")
            else:
                raise HypothesisError(f"unknown hypothesis operation: {kind}")
        return prepared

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
                        disproof_condition=(
                            str(raw["disproof_condition"]) if raw.get("disproof_condition") is not None else None
                        ),
                        decision_relevance=(
                            str(raw["decision_relevance"]) if raw.get("decision_relevance") is not None else None
                        ),
                        created_turn_id=int(raw["created_turn_id"]),
                        status=str(raw["status"]),
                        evidence_turn_ids=list(raw.get("evidence_turn_ids", [])),
                        history=list(raw.get("history", [])),
                    )
                    result[item.id] = item
            elif event.get("type") in {
                "hypothesis_status_changed", "hypothesis_falsified", "hypothesis_resolved", "hypothesis_retired",
            }:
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
