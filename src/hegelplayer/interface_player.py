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
    rf"\bpress\s+[\"']?(?P<key>{_KEY_TOKEN})[\"']?\s+to\s+"
    r"(?P<action>[^;\]\n]+)",
    re.IGNORECASE,
)
_PRESS_KEY_ONLY = re.compile(
    rf"^\s*\[?\s*(?:please\s+)?press\s+[\"']?(?P<key>{_KEY_TOKEN})[\"']?"
    r"\s*[.!]?\s*\]?\s*$",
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
_PARENT_MENU_WORDS = re.compile(r"\b(?:previous|parent|prior)\s+menu\b", re.IGNORECASE)
_NUMBERED_CHOICE = re.compile(r"^\s*(?P<key>[1-9])\)\s*(?P<label>\S.*?)\s*$")
_WORD_CHOICE_PROMPT = re.compile(
    r"\btype\s+(?:\[\s*)?(?P<choices>[A-Z][A-Z0-9_-]*"
    r"(?:\s*,\s*[A-Z][A-Z0-9_-]*)*\s+or\s+[A-Z][A-Z0-9_-]*)",
    re.IGNORECASE,
)
_ARROW_NAVIGATION = re.compile(
    r"(?:↑.*↓|\bup\b.*\bdown\b).{0,80}\b(?:key|keys|arrow|arrows)\b|"
    r"\b(?:key|keys|arrow|arrows)\b.{0,80}(?:↑.*↓|\bup\b.*\bdown\b)",
    re.IGNORECASE,
)
_RETURN_SELECTION = re.compile(
    r"(?:type|press)\s*\[?(?:return|enter)\]?\s+(?:to\s+)?(?:continue|select|choose|confirm)",
    re.IGNORECASE,
)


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
    terminal_buffer_row_id = next(
        (
            str(row.get("source_row_id"))
            for row in reversed(rows)
            if row.get("source") == "buffer"
        ),
        None,
    )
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
        for match in (
            _PRESS_KEY_ONLY.finditer(scan_text)
            if row["source_row_id"] == terminal_buffer_row_id
            else ()
        ):
            key = _normalize_key(match.group("key"))
            reserved.add(key)
            raw.append({
                "key": key,
                "action_text": "continue at the explicit key prompt",
                "authority": "explicit_key_continuation_prompt",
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

    prompt_controls = [
        item for item in raw
        if item["authority"] == "explicit_key_continuation_prompt"
    ]
    if prompt_controls:
        # A complete terminal prompt describes the current character request.
        # Earlier key mentions may merely be instructional or narrative prose.
        raw = prompt_controls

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
            "action_text": "attempt to advance an unlabeled character-input screen",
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
            or only["authority"] == "explicit_key_continuation_prompt"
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
    if _PARENT_MENU_WORDS.search(text):
        return "other"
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


def _requested_input_kind(presentation: Mapping[str, Any]) -> str | None:
    requests = presentation.get("input_requests")
    if not isinstance(requests, list):
        return None
    kinds = {
        item.get("type") for item in requests
        if isinstance(item, Mapping) and item.get("type") in {"line", "char"}
    }
    return next(iter(kinds)) if len(kinds) == 1 else None


def _numbered_choice_controls(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    buffer_rows = [item for item in rows if item.get("source") == "buffer"]
    if len(buffer_rows) < 2:
        return []
    suffix: list[tuple[Mapping[str, Any], re.Match[str]]] = []
    for row in reversed(buffer_rows):
        match = _NUMBERED_CHOICE.match(str(row.get("text") or ""))
        if match:
            suffix.append((row, match))
        elif suffix:
            break
    suffix.reverse()
    if not 2 <= len(suffix) <= 9:
        return []
    keys = [int(match.group("key")) for _, match in suffix]
    if keys != list(range(keys[0], keys[0] + len(keys))):
        return []
    return [
        {
            "control_id": f"C{index}",
            "key": match.group("key"),
            "input_kind": "line",
            "action_text": f"select {match.group('label')}",
            "operation": "select",
            "authority": "explicit_terminal_numbered_choice_block",
            "source_row_id": row.get("source_row_id"),
        }
        for index, (row, match) in enumerate(suffix, start=1)
    ]


def _word_choice_controls(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    buffer_rows = [row for row in rows if row.get("source") == "buffer"]
    # A permitted-input prompt must be the terminal buffer row. This excludes
    # incidental prose such as "Type HELP or ABOUT" in an opening description.
    for row in buffer_rows[-1:]:
        match = _WORD_CHOICE_PROMPT.search(str(row.get("text") or ""))
        if match:
            choices = [
                item.upper()
                for item in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", match.group("choices"))
                if item.casefold() != "or"
            ]
        else:
            choices = []
        if not 2 <= len(choices) <= 6 or len(set(choices)) != len(choices):
            continue
        return [
            {
                "control_id": f"C{index}",
                "key": choice,
                "input_kind": "line",
                "action_text": f"submit {choice}",
                "operation": "select",
                "authority": "explicit_enumerated_word_choice_prompt",
                "source_row_id": row.get("source_row_id"),
            }
            for index, choice in enumerate(choices, start=1)
        ]
    return []


def _styled_selection(presentation: Mapping[str, Any]) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for window in presentation.get("windows", []):
        if not isinstance(window, Mapping) or window.get("type") != "grid":
            continue
        nonempty_lines = 0
        styled: list[dict[str, Any]] = []
        for line in window.get("lines", []):
            if not isinstance(line, Mapping):
                continue
            content = [item for item in line.get("content", []) if isinstance(item, Mapping)]
            full_text = "".join(str(item.get("text") or "") for item in content).strip()
            if full_text:
                nonempty_lines += 1
            alert_text = " ".join(
                str(item.get("text") or "").strip()
                for item in content
                if item.get("style") == "alert" and str(item.get("text") or "").strip()
            ).strip()
            if alert_text:
                styled.append({
                    "source_row_id": f"W{window.get('id')}R{int(line.get('line', 0)) + 1}",
                    "text": alert_text,
                    "selection_evidence": "unique_remglk_alert_style_in_menu_block",
                })
        if nonempty_lines >= 3:
            selected.extend(styled)
    return selected if len(selected) == 1 else []


def _has_alert_style(presentation: Mapping[str, Any]) -> bool:
    return any(
        part.get("style") == "alert" and str(part.get("text") or "").strip()
        for window in presentation.get("windows", []) if isinstance(window, Mapping)
        for line in window.get("lines", []) if isinstance(line, Mapping)
        for part in line.get("content", []) if isinstance(part, Mapping)
    )


def _arrow_controls(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    texts = [(item, str(item.get("text") or "")) for item in rows]
    navigation = next(((item, text) for item, text in texts if _ARROW_NAVIGATION.search(text)), None)
    selection = next(((item, text) for item, text in texts if _RETURN_SELECTION.search(text)), None)
    if navigation is None or selection is None:
        return []
    return [
        {
            "control_id": "C1", "key": "UP", "input_kind": "key",
            "action_text": "move the highlight up", "operation": "move_selection",
            "authority": "explicit_arrow_navigation_instruction",
            "source_row_id": navigation[0].get("source_row_id"),
        },
        {
            "control_id": "C2", "key": "DOWN", "input_kind": "key",
            "action_text": "move the highlight down", "operation": "move_selection",
            "authority": "explicit_arrow_navigation_instruction",
            "source_row_id": navigation[0].get("source_row_id"),
        },
        {
            "control_id": "C3", "key": "ENTER", "input_kind": "key",
            "action_text": "select the highlighted item", "operation": "select",
            "authority": "explicit_return_selection_instruction",
            "source_row_id": selection[0].get("source_row_id"),
        },
    ]


def adapt_interface_intake(
    buffer_output: str,
    presentation: Mapping[str, Any],
) -> dict[str, Any]:
    """Conservatively adapt explicit current display controls without choosing one."""
    input_kind = _requested_input_kind(presentation)
    # Delay the unlabeled SPACE fallback until richer current-interface evidence
    # has been ruled out. Otherwise an arrow menu whose selection is expressed
    # only through style looks like an empty continuation screen.
    extracted = extract_interface_controls(
        buffer_output, presentation, allow_protocol_continuation=False,
    )
    base = {
        "rows": extracted["rows"],
        "selected_items": extracted["selected_items"],
        "required_input_kind": input_kind,
        "controls": [],
        "deterministic_control_id": None,
    }
    if input_kind is None:
        return {**base, "status": "declined", "family": None,
                "decline_reasons": ["no_unique_line_or_character_input_request"]}
    if input_kind == "char" and extracted["readiness"] == "ready":
        controls = controls_with_deterministic_operations(extracted["controls"])
        controls = [{**item, "input_kind": "key"} for item in controls]
        deterministic_id = extracted["deterministic_control_id"]
        return {
            **base,
            "status": "deterministic" if deterministic_id else "ready",
            "family": (
                "character_continuation" if deterministic_id
                else "explicit_character_bindings"
            ),
            "controls": controls,
            "deterministic_control_id": deterministic_id,
            "decline_reasons": [],
        }
    if input_kind == "line":
        controls = _numbered_choice_controls(extracted["rows"])
        family = "terminal_numbered_line_choices"
        if not controls:
            controls = _word_choice_controls(extracted["rows"])
            family = "enumerated_word_line_choices"
        if controls:
            return {
                **base, "status": "ready", "family": family,
                "controls": controls, "decline_reasons": [],
            }
        return {
            **base, "status": "declined", "family": None,
            "decline_reasons": ["no_conservative_line_choice_pattern"],
        }
    selected = _styled_selection(presentation)
    controls = _arrow_controls(extracted["rows"])
    if controls and selected:
        return {
            **base, "status": "ready", "family": "styled_arrow_character_menu",
            "controls": controls, "selected_items": selected, "decline_reasons": [],
        }
    if (
        not controls
        and not selected
        and not _has_alert_style(presentation)
        and extracted["readiness"] == "no_bindings"
    ):
        continuation = extract_interface_controls(
            buffer_output, presentation, allow_protocol_continuation=True,
        )
        if continuation["deterministic_control_id"]:
            continuation_controls = controls_with_deterministic_operations(
                continuation["controls"]
            )
            continuation_controls = [
                {**item, "input_kind": "key"} for item in continuation_controls
            ]
            return {
                **base,
                "status": "deterministic",
                "family": "unlabeled_character_input_fallback",
                "controls": continuation_controls,
                "deterministic_control_id": continuation["deterministic_control_id"],
                "decline_reasons": [],
            }
    reasons = []
    if extracted["readiness"] == "partial_bindings":
        reasons.append("partial_explicit_bindings")
    if controls and not selected:
        reasons.append("arrow_controls_without_unique_styled_selection")
    elif selected and not controls:
        reasons.append("styled_row_without_explicit_arrow_and_selection_controls")
    if not reasons:
        reasons.append("no_conservative_character_interface_pattern")
    return {**base, "status": "declined", "family": None, "decline_reasons": reasons}


def _presentation_structure(presentation: Mapping[str, Any]) -> tuple[Any, ...]:
    windows = []
    for item in presentation.get("windows", []):
        if not isinstance(item, Mapping):
            continue
        windows.append(tuple(item.get(key) for key in (
            "type", "rock", "left", "top", "width", "height", "gridwidth", "gridheight",
        )))
    return (_requested_input_kind(presentation), tuple(windows))


class InterfaceIntakeTracker:
    """Retain explicit arrow bindings across updates of the same structural menu."""

    def __init__(self) -> None:
        self._arrow_structure: tuple[Any, ...] | None = None
        self._arrow_controls: list[dict[str, Any]] | None = None

    def observe(self, buffer_output: str, presentation: Mapping[str, Any]) -> dict[str, Any]:
        result = adapt_interface_intake(buffer_output, presentation)
        structure = _presentation_structure(presentation)
        if result["family"] == "styled_arrow_character_menu" and result["status"] == "ready":
            self._arrow_structure = structure
            self._arrow_controls = [dict(item) for item in result["controls"]]
            return result
        if (
            result["status"] == "declined"
            and self._arrow_structure == structure
            and self._arrow_controls
        ):
            selected = _styled_selection(presentation)
            if selected:
                return {
                    **result,
                    "status": "ready",
                    "family": "styled_arrow_character_menu",
                    "controls": [dict(item) for item in self._arrow_controls],
                    "selected_items": selected,
                    "decline_reasons": [],
                    "retained_binding_evidence": True,
                }
        if _requested_input_kind(presentation) != "char" or structure != self._arrow_structure:
            self._arrow_structure = None
            self._arrow_controls = None
        return result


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
