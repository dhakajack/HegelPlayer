"""Model-free preparation and validation helpers for a routed interface player."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from .presentation_context import bounded_nonbuffer_projection


_KEY_TOKEN = r"(?:RETURN|ENTER|SPACE|BACKSPACE|UP|DOWN|LEFT|RIGHT|[A-Za-z0-9])"
_KEY_EQUALS = re.compile(
    rf"\b(?P<key>{_KEY_TOKEN})\s*=\s*(?P<action>.*?)"
    rf"(?=\s{{2,}}|\s+{_KEY_TOKEN}\s*=|$)",
    re.IGNORECASE,
)
_PRESS_KEY = re.compile(
    rf"\bpress\s+[\"']?(?P<key>{_KEY_TOKEN})[\"']?\s+(?:to\s+)?"
    r"(?P<action>[^;\]\n]+)",
    re.IGNORECASE,
)
_ANY_KEY = re.compile(
    r"\bany\s+(?:other\s+)?key\s+(?:to\s+)?(?P<action>[^;\]\n]+)",
    re.IGNORECASE,
)
_MENU_MARKER = re.compile(r"^>\s*(?P<label>\S.*)$")
_CONTINUE_WORDS = re.compile(r"\b(?:continue|begin|start|proceed|advance)\b", re.IGNORECASE)
_MOVE_SELECTION_WORDS = re.compile(r"\b(?:next|previous|prev)\b", re.IGNORECASE)
_SELECT_WORDS = re.compile(r"\b(?:select|read|open|choose)\b", re.IGNORECASE)
_EXIT_WORDS = re.compile(r"\b(?:quit|resume|return|back|exit|leave)\b", re.IGNORECASE)
_ANSWER_WORDS = re.compile(r"\b(?:answer|submit|confirm)\b", re.IGNORECASE)


def _normalize_key(value: str) -> str:
    value = value.upper()
    return "ENTER" if value == "RETURN" else value


def _rows(buffer_output: str, presentation: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for index, text in enumerate(buffer_output.splitlines(), start=1):
        normalized = " ".join(text.strip().split())
        if normalized:
            rows.append({
                "source_row_id": f"B{index}", "text": normalized,
                "source": "buffer", "_scan_text": text.strip(),
            })
    projection = bounded_nonbuffer_projection(presentation, max_characters=600)
    originals = {
        item.get("id"): str(item.get("text") or "").splitlines()
        for item in presentation.get("windows", [])
        if isinstance(item, Mapping)
    }
    for window in projection["windows"]:
        for row in window.get("rows", []):
            text = str(row.get("text") or "")
            if text.strip():
                row_id = str(row.get("row_id") or "")
                match = re.search(r"R(\d+)$", row_id)
                line_index = int(match.group(1)) - 1 if match else -1
                source_lines = originals.get(window.get("id"), [])
                rows.append({
                    "source_row_id": row_id,
                    "text": text,
                    "source": "nonbuffer",
                    "_scan_text": (
                        source_lines[line_index].strip()
                        if 0 <= line_index < len(source_lines) else text
                    ),
                })
    return rows


def extract_interface_controls(
    buffer_output: str,
    presentation: Mapping[str, Any],
    *,
    allow_protocol_continuation: bool = True,
) -> dict[str, Any]:
    """Extract only literal bindings plus a labeled character-screen continuation fallback."""
    rows = _rows(buffer_output, presentation)
    raw: list[dict[str, Any]] = []
    reserved: set[str] = set()
    for row in rows:
        text = row["text"]
        scan_text = row["_scan_text"]
        for match in _KEY_EQUALS.finditer(scan_text):
            key = _normalize_key(match.group("key"))
            reserved.add(key)
            raw.append({
                "key": key,
                "action_text": match.group("action").strip(" .]"),
                "authority": "explicit_display_binding",
                "source_row_id": row["source_row_id"],
                "source_text": text,
            })
        for match in _PRESS_KEY.finditer(scan_text):
            key = _normalize_key(match.group("key"))
            reserved.add(key)
            raw.append({
                "key": key,
                "action_text": match.group("action").strip(" .]"),
                "authority": "explicit_display_binding",
                "source_row_id": row["source_row_id"],
                "source_text": text,
            })
        for match in _ANY_KEY.finditer(scan_text):
            key = next(
                candidate for candidate in ("SPACE", "ENTER", "A")
                if candidate not in reserved
            )
            raw.append({
                "key": key,
                "action_text": match.group("action").strip(" .]"),
                "authority": "explicit_any_key_binding",
                "source_row_id": row["source_row_id"],
                "source_text": text,
            })

    deduplicated: list[dict[str, Any]] = []
    seen: set[tuple[str, str, object]] = set()
    for item in raw:
        identity = (item["key"], item["action_text"].casefold(), item["source_row_id"])
        if identity in seen:
            continue
        seen.add(identity)
        deduplicated.append(item)

    selected = []
    for row in rows:
        match = _MENU_MARKER.match(row["text"])
        if match:
            selected.append({
                "source_row_id": row["source_row_id"],
                "text": match.group("label"),
            })

    requests = presentation.get("input_requests", [])
    char_request = any(
        isinstance(item, Mapping) and item.get("type") == "char"
        for item in requests if isinstance(requests, list)
    )
    if not deduplicated and allow_protocol_continuation and char_request and not selected:
        deduplicated.append({
            "key": "SPACE",
            "action_text": "continue from an otherwise unlabeled character-input screen",
            "authority": "protocol_continuation_fallback",
            "source_row_id": None,
            "source_text": None,
        })

    controls = [
        {"control_id": f"C{index}", **item}
        for index, item in enumerate(deduplicated, start=1)
    ]
    for row in rows:
        row.pop("_scan_text", None)
    keys = {item["key"] for item in controls}
    has_selection_controls = bool(
        keys.intersection({"N", "P", "UP", "DOWN"})
        and keys.intersection({"ENTER", "SPACE"})
    )
    if selected and not has_selection_controls:
        readiness = "partial_bindings"
    elif controls:
        readiness = "ready"
    else:
        readiness = "no_bindings"
    deterministic_control = None
    if len(controls) == 1 and not selected:
        only = controls[0]
        if (
            only["authority"] == "protocol_continuation_fallback"
            or _CONTINUE_WORDS.search(str(only["action_text"]))
        ):
            deterministic_control = only
    return {
        "rows": rows,
        "controls": controls,
        "selected_items": selected,
        "readiness": readiness,
        "deterministic_control_id": (
            deterministic_control["control_id"] if deterministic_control else None
        ),
    }


def interface_response_schema(controls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Build a strict schema whose selected control must be application supplied."""
    ids = [item.get("control_id") for item in controls if isinstance(item.get("control_id"), str)]
    if not ids:
        raise ValueError("at least one interface control is required")
    return {
        "name": "interface_decision_v1",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "interface_objective": {"type": "string"},
                "objective_basis": {
                    "type": "string",
                    "enum": [
                        "entry_intent",
                        "continued_objective",
                        "current_interface",
                        "gameplay_context",
                        "uncertain",
                    ],
                },
                "operation": {
                    "type": "string",
                    "enum": ["continue", "move_selection", "select", "exit", "answer", "other"],
                },
                "selected_control_id": {"type": "string", "enum": ids},
                "expected_interface_effect": {"type": "string"},
            },
            "required": [
                "interface_objective",
                "objective_basis",
                "operation",
                "selected_control_id",
                "expected_interface_effect",
            ],
        },
    }


def interface_response_schema_v11(controls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Build the v1.1 contract with application-owned objective state."""
    ids = [item.get("control_id") for item in controls if isinstance(item.get("control_id"), str)]
    if not ids:
        raise ValueError("at least one interface control is required")
    return {
        "name": "interface_decision_v1_1",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "objective_relation": {
                    "type": "string",
                    "enum": [
                        "advances_objective",
                        "completes_objective",
                        "no_available_progress",
                    ],
                },
                "operation": {
                    "type": "string",
                    "enum": [
                        "start_or_continue", "move_selection", "select",
                        "exit", "answer", "other",
                    ],
                },
                "selected_control_id": {"type": "string", "enum": ids},
                "expected_interface_effect": {"type": "string"},
            },
            "required": [
                "objective_relation", "operation", "selected_control_id",
                "expected_interface_effect",
            ],
        },
    }


def classify_interface_control_operation(
    action_text: str,
    *,
    authority: str | None = None,
) -> str:
    """Assign a coarse operation from literal binding text without model inference."""
    text = " ".join(str(action_text).casefold().split())
    if authority == "protocol_continuation_fallback" or _CONTINUE_WORDS.search(text):
        return "start_or_continue"
    if _MOVE_SELECTION_WORDS.search(text):
        return "move_selection"
    if _SELECT_WORDS.search(text):
        return "select"
    if _EXIT_WORDS.search(text):
        return "exit"
    if _ANSWER_WORDS.search(text):
        return "answer"
    return "other"


def controls_with_deterministic_operations(
    controls: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Copy extracted controls and attach their deterministic coarse operations."""
    return [
        {
            **dict(item),
            "operation": classify_interface_control_operation(
                str(item.get("action_text") or ""),
                authority=str(item.get("authority") or "") or None,
            ),
        }
        for item in controls
    ]


def interface_response_schema_v12(controls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Build the minimal v1.2 contract over application-supplied control IDs."""
    ids = [item.get("control_id") for item in controls if isinstance(item.get("control_id"), str)]
    if not ids:
        raise ValueError("at least one interface control is required")
    return {
        "name": "interface_decision_v1_2",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "selected_control_id": {"type": "string", "enum": ids},
                "expected_interface_effect": {"type": "string"},
            },
            "required": ["selected_control_id", "expected_interface_effect"],
        },
    }


def selected_interface_key(
    response: Mapping[str, Any], controls: Sequence[Mapping[str, Any]],
) -> str:
    """Translate a schema-selected control ID to the application-dispatched key."""
    selected = response.get("selected_control_id")
    matches = [item for item in controls if item.get("control_id") == selected]
    if len(matches) != 1:
        raise ValueError("response does not select exactly one supplied interface control")
    return str(matches[0]["key"])


@dataclass
class InterfaceObjectiveState:
    session_id: int
    entry_intent: str | None
    continued_objective: str | None = None
    last_operation: str | None = None
    last_control_id: str | None = None

    def as_context(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "entry_intent": self.entry_intent,
            "continued_objective": self.continued_objective,
            "last_operation": self.last_operation,
            "last_control_id": self.last_control_id,
        }


class InterfaceObjectiveTracker:
    """Persist one model-stated objective across consecutive interface epochs."""

    def __init__(self) -> None:
        self._next_session_id = 1
        self._active: InterfaceObjectiveState | None = None

    def observe(
        self, lane: str, previous_decision: Mapping[str, Any] | None,
    ) -> InterfaceObjectiveState | None:
        if lane != "interface_lane":
            self._active = None
            return None
        if self._active is None:
            intent = previous_decision.get("intent") if isinstance(previous_decision, Mapping) else None
            self._active = InterfaceObjectiveState(
                session_id=self._next_session_id,
                entry_intent=str(intent) if intent else None,
            )
            self._next_session_id += 1
        return self._active

    def record(self, response: Mapping[str, Any]) -> None:
        if self._active is None:
            raise ValueError("cannot record an interface response without an active session")
        self._active.continued_objective = str(response.get("interface_objective") or "") or None
        self._active.last_operation = str(response.get("operation") or "") or None
        self._active.last_control_id = str(response.get("selected_control_id") or "") or None


@dataclass
class ApplicationInterfaceObjectiveState:
    session_id: int
    statement: str
    source: str
    last_operation: str | None = None
    last_control_id: str | None = None

    def as_context(self) -> dict[str, Any]:
        return {
            "current_objective": {
                "statement": self.statement,
                "source": self.source,
                "authority": "application_selected_interface_task",
            },
            "last_operation": self.last_operation,
            "last_control_id": self.last_control_id,
        }


class ApplicationInterfaceObjectiveTracker:
    """Carry an application-owned objective without accepting model replacement text."""

    def __init__(self) -> None:
        self._next_session_id = 1
        self._active: ApplicationInterfaceObjectiveState | None = None

    def observe(
        self,
        lane: str,
        previous_decision: Mapping[str, Any] | None,
        *,
        default_objective: str | None = None,
    ) -> ApplicationInterfaceObjectiveState | None:
        if lane != "interface_lane":
            self._active = None
            return None
        if self._active is None:
            intent = previous_decision.get("intent") if isinstance(previous_decision, Mapping) else None
            statement = str(intent or default_objective or "").strip()
            if not statement:
                raise ValueError("a new interface session requires an entry or default objective")
            self._active = ApplicationInterfaceObjectiveState(
                session_id=self._next_session_id,
                statement=statement,
                source="entry_intent" if intent else "application_default",
            )
            self._next_session_id += 1
        elif self._active.source != "application_default":
            self._active.source = "persisted_objective"
        return self._active

    def record(self, response: Mapping[str, Any]) -> None:
        if self._active is None:
            raise ValueError("cannot record an interface response without an active session")
        self._active.last_operation = str(response.get("operation") or "") or None
        self._active.last_control_id = str(response.get("selected_control_id") or "") or None
