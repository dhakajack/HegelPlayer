"""Structured RemGlk protocol state and subprocess transport."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import tempfile
import time
from typing import Any, BinaryIO, Callable, Mapping, Sequence

from .config import InterpreterConfig
from .interpreter import InterpreterError, InterpreterInput, InterpreterOutput


REMGLK_PRESENTATION_VERSION = 1
TERMINAL_PRESENTATION_MAX_CHARACTERS = 2000
_ZCODE_SUFFIX = re.compile(r"\.z[1-8]\Z", re.IGNORECASE)
_MESSAGE_BOUNDARY = re.compile(br"\r?\n\r?\n")
_REMGLK_NAMED_KEYS = {
    "SPACE": " ",
    "ENTER": "return",
    "BACKSPACE": "delete",
    "UP": "up",
    "DOWN": "down",
    "LEFT": "left",
    "RIGHT": "right",
}


def story_vm(game_path: Path) -> str:
    """Return the VM family selected by an unambiguous story suffix."""
    suffix = game_path.suffix.casefold()
    if _ZCODE_SUFFIX.fullmatch(suffix) or suffix == ".zblorb":
        return "zmachine"
    if suffix in {".ulx", ".gblorb"}:
        return "glulx"
    if suffix == ".blorb":
        raise InterpreterError(
            "generic .blorb files are ambiguous; use .zblorb for Z-code or .gblorb for Glulx"
        )
    raise InterpreterError(f"unsupported RemGlk story format: {game_path.suffix or '<none>'}")


def remglk_executable(config: InterpreterConfig, game_path: Path) -> str:
    return config.bocfel_path if story_vm(game_path) == "zmachine" else config.glulxe_path


def _runs_text(runs: object, *, omit_input: bool = False) -> str:
    if not isinstance(runs, list):
        raise InterpreterError("RemGlk line content must be an array")
    parts: list[str] = []
    for run in runs:
        if not isinstance(run, Mapping):
            raise InterpreterError("RemGlk line-data entries must be objects")
        if omit_input and run.get("style") == "input":
            continue
        value = run.get("text")
        if isinstance(value, str):
            parts.append(value)
        elif run.get("special") == "image":
            alt = run.get("alttext")
            parts.append(f"[Image: {alt}]" if isinstance(alt, str) and alt.strip() else "[Image]")
    return "".join(parts)


def _clean_buffer_delta(lines: Sequence[str]) -> str:
    values = list(lines)
    while values and not values[0].strip():
        values.pop(0)
    while values and values[-1].strip() in {"", ">"}:
        values.pop()
    return "\n".join(values).strip("\n")


def _window_sort_key(window: Mapping[str, Any]) -> tuple[float, float, int]:
    return (
        float(window.get("top", 0) or 0),
        float(window.get("left", 0) or 0),
        int(window.get("id", 0) or 0),
    )


@dataclass
class _WindowState:
    descriptor: dict[str, Any]
    buffer_lines: list[list[dict[str, Any]]] = field(default_factory=list)
    grid_lines: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    graphics_updates: list[dict[str, Any]] = field(default_factory=list)

    @property
    def window_id(self) -> int:
        return int(self.descriptor["id"])

    @property
    def window_type(self) -> str:
        return str(self.descriptor["type"])

    def text(self) -> str:
        if self.window_type == "buffer":
            return "\n".join(_runs_text(line) for line in self.buffer_lines)
        if self.window_type == "grid":
            height = max(
                int(self.descriptor.get("gridheight", 0) or 0),
                max(self.grid_lines, default=-1) + 1,
            )
            lines = [_runs_text(self.grid_lines.get(index, [])).rstrip() for index in range(height)]
            while lines and not lines[-1]:
                lines.pop()
            return "\n".join(lines)
        return ""

    def snapshot(self) -> dict[str, Any]:
        result = dict(self.descriptor)
        if self.window_type == "grid":
            result["text"] = self.text()
            result["lines"] = [
                {"line": line, "content": content}
                for line, content in sorted(self.grid_lines.items())
            ]
        elif self.graphics_updates:
            result["graphics_updates"] = list(self.graphics_updates)
        return result


class RemGlkState:
    """Apply GlkOte-style incremental updates and retain the current display."""

    def __init__(self) -> None:
        self.generation = 0
        self.windows: dict[int, _WindowState] = {}
        self.input_requests: list[dict[str, Any]] = []
        self.special_input: dict[str, Any] | None = None
        self.disabled = False
        self.exited = False

    def apply(self, update: Mapping[str, Any]) -> dict[str, Any]:
        if update.get("type") != "update":
            raise InterpreterError(f"expected RemGlk update, received {update.get('type')!r}")
        generation = update.get("gen")
        if not isinstance(generation, int) or generation < self.generation:
            raise InterpreterError(
                f"invalid RemGlk generation {generation!r}; current generation is {self.generation}"
            )
        self.generation = generation

        if "windows" in update:
            descriptors = update["windows"]
            if not isinstance(descriptors, list):
                raise InterpreterError("RemGlk windows must be an array")
            replacement: dict[int, _WindowState] = {}
            for descriptor in descriptors:
                if not isinstance(descriptor, Mapping):
                    raise InterpreterError("RemGlk window descriptors must be objects")
                window_id = descriptor.get("id")
                window_type = descriptor.get("type")
                if not isinstance(window_id, int) or window_type not in {"buffer", "grid", "graphics"}:
                    raise InterpreterError("RemGlk window descriptor has an invalid id or type")
                prior = self.windows.get(window_id)
                if prior is not None and prior.window_type != window_type:
                    raise InterpreterError(f"RemGlk window {window_id} changed type")
                state = prior or _WindowState(dict(descriptor))
                state.descriptor = dict(descriptor)
                if window_type == "grid" and isinstance(descriptor.get("gridheight"), int):
                    height = int(descriptor["gridheight"])
                    state.grid_lines = {
                        line: content for line, content in state.grid_lines.items() if 0 <= line < height
                    }
                replacement[window_id] = state
            self.windows = replacement

        changes: list[dict[str, Any]] = []
        content_updates = update.get("content", [])
        if not isinstance(content_updates, list):
            raise InterpreterError("RemGlk content must be an array")
        for content in content_updates:
            if not isinstance(content, Mapping) or not isinstance(content.get("id"), int):
                raise InterpreterError("RemGlk content entries must have an integer id")
            window_id = int(content["id"])
            window = self.windows.get(window_id)
            if window is None:
                raise InterpreterError(f"RemGlk content refers to unknown window {window_id}")
            change: dict[str, Any] = {"id": window_id, "type": window.window_type}
            if window.window_type == "grid":
                lines = content.get("lines", [])
                if not isinstance(lines, list):
                    raise InterpreterError("RemGlk grid lines must be an array")
                changed_lines: list[int] = []
                for line in lines:
                    if not isinstance(line, Mapping) or not isinstance(line.get("line"), int):
                        raise InterpreterError("RemGlk grid line must have an integer line number")
                    number = int(line["line"])
                    runs = line.get("content", [])
                    _runs_text(runs)
                    window.grid_lines[number] = [dict(run) for run in runs]
                    changed_lines.append(number)
                change.update({"changed_lines": changed_lines, "text": window.text()})
            elif window.window_type == "buffer":
                if bool(content.get("clear")):
                    window.buffer_lines.clear()
                paragraphs = content.get("text", [])
                if not isinstance(paragraphs, list):
                    raise InterpreterError("RemGlk buffer text must be an array")
                delta_lines: list[str] = []
                for paragraph in paragraphs:
                    if not isinstance(paragraph, Mapping):
                        raise InterpreterError("RemGlk buffer paragraphs must be objects")
                    runs = paragraph.get("content", [])
                    _runs_text(runs)
                    copied = [dict(run) for run in runs]
                    text = _runs_text(runs, omit_input=True)
                    if bool(paragraph.get("append")) and window.buffer_lines:
                        window.buffer_lines[-1].extend(copied)
                        if delta_lines:
                            delta_lines[-1] += text
                        else:
                            delta_lines.append(text)
                    else:
                        window.buffer_lines.append(copied)
                        delta_lines.append(text)
                change.update({
                    "clear": bool(content.get("clear")),
                    "text": _clean_buffer_delta(delta_lines),
                })
            else:
                draws = content.get("draw", [])
                if not isinstance(draws, list):
                    raise InterpreterError("RemGlk graphics draw operations must be an array")
                copied_draws = [dict(draw) for draw in draws if isinstance(draw, Mapping)]
                window.graphics_updates.extend(copied_draws)
                change["draw"] = copied_draws
            changes.append(change)

        if "input" in update:
            requests = update["input"]
            if not isinstance(requests, list) or not all(isinstance(item, Mapping) for item in requests):
                raise InterpreterError("RemGlk input must be an array of objects")
            self.input_requests = [dict(item) for item in requests]
        if "specialinput" in update:
            value = update["specialinput"]
            if value is not None and not isinstance(value, Mapping):
                raise InterpreterError("RemGlk specialinput must be an object or null")
            self.special_input = dict(value) if isinstance(value, Mapping) else None
        if "disable" in update:
            self.disabled = bool(update["disable"])
        self.exited = self.exited or bool(update.get("exit"))

        ordered_changes = sorted(
            changes,
            key=lambda item: _window_sort_key(self.windows[int(item["id"])].descriptor),
        )
        flat_text = "\n\n".join(
            str(change.get("text", ""))
            for change in ordered_changes
            if change.get("type") == "buffer" and str(change.get("text", "")).strip()
        )
        return {
            "schema_version": REMGLK_PRESENTATION_VERSION,
            "protocol": "remglk",
            "generation": self.generation,
            "windows": [
                window.snapshot()
                for window in sorted(self.windows.values(), key=lambda item: _window_sort_key(item.descriptor))
            ],
            "changes": ordered_changes,
            "input_requests": list(self.input_requests),
            "special_input": self.special_input,
            "disabled": self.disabled,
            "exit": self.exited,
            "flat_text": flat_text,
        }


class RemGlkFramer:
    """Decode blank-line-delimited UTF-8 JSON objects across arbitrary reads."""

    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, chunk: bytes) -> list[dict[str, Any]]:
        self._buffer += chunk
        result: list[dict[str, Any]] = []
        while match := _MESSAGE_BOUNDARY.search(self._buffer):
            raw = self._buffer[:match.start()].strip()
            self._buffer = self._buffer[match.end():]
            if raw:
                result.append(self._decode(raw))
        return result

    def finish(self) -> list[dict[str, Any]]:
        raw = self._buffer.strip()
        self._buffer = b""
        return [self._decode(raw)] if raw else []

    @staticmethod
    def _decode(raw: bytes) -> dict[str, Any]:
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise InterpreterError(f"invalid RemGlk JSON update: {error}") from error
        if not isinstance(value, dict):
            raise InterpreterError("RemGlk update must be a JSON object")
        return value


class RemGlkSession:
    """Drive a Bocfel or Glulxe executable linked against RemGlk."""

    def __init__(
        self,
        config: InterpreterConfig,
        *,
        popen: Callable[..., subprocess.Popen[bytes]] | None = None,
    ) -> None:
        self.config = config
        self._popen = popen or subprocess.Popen
        self._process: subprocess.Popen[bytes] | None = None
        self._stderr: BinaryIO | None = None
        self._state = RemGlkState()
        self._framer = RemGlkFramer()
        self._queued_updates: deque[dict[str, Any]] = deque()
        self._pending_outbound_protocol_events: list[dict[str, Any]] = []
        self._pending_request: dict[str, Any] | None = None
        self._opened = False
        self.last_presentation: dict[str, Any] | None = None
        self.last_outbound_protocol_events: list[dict[str, Any]] = []
        self.vm: str | None = None
        self.executable: str | None = None

    def start(self, game_path: Path) -> InterpreterOutput:
        if self._opened:
            raise InterpreterError("interpreter session is already open")
        if not game_path.is_file():
            raise InterpreterError(f"game file does not exist: {game_path}")
        self.vm = story_vm(game_path)
        self.executable = remglk_executable(self.config, game_path)
        found = Path(self.executable).is_file() if "/" in self.executable else shutil.which(self.executable)
        if not found:
            raise InterpreterError(f"RemGlk {self.vm} executable was not found: {self.executable}")
        self._stderr = tempfile.TemporaryFile(mode="w+b")
        try:
            self._process = self._popen(
                [self.executable, str(game_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr,
                bufsize=0,
            )
            self._opened = True
            self._write_event({
                "type": "init",
                "gen": 0,
                "metrics": {"width": self.config.width, "height": self.config.height},
                "support": [],
            })
            return self._consume_update(self._read_update())
        except Exception:
            self.close()
            raise

    def submit(self, value: InterpreterInput) -> InterpreterOutput:
        self._require_open()
        value.validate()
        request = self._pending_request
        if request is None:
            raise InterpreterError("RemGlk game is not awaiting supported input")
        expected = request.get("type")
        supplied = "line" if value.kind == "line" else "char"
        if expected != supplied:
            raise InterpreterError(f"RemGlk game requests {expected} input, but {supplied} input was supplied")
        if supplied == "line":
            maximum = request.get("maxlen")
            if isinstance(maximum, int) and len(value.text) > maximum:
                raise InterpreterError(f"line input exceeds the RemGlk maximum of {maximum} characters")
            encoded_value = value.text
        else:
            encoded_value = _REMGLK_NAMED_KEYS.get(value.text, value.text)
        self._write_event({
            "type": supplied,
            "gen": request.get("gen", self._state.generation),
            "window": request["id"],
            "value": encoded_value,
        })
        self._pending_request = None
        return self._consume_update(self._read_update())

    def is_alive(self) -> bool:
        return self._opened and self._process is not None and self._process.poll() is None

    def close(self) -> None:
        process = self._process
        if process is not None:
            if process.stdin is not None:
                try:
                    process.stdin.close()
                except OSError:
                    pass
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            if process.stdout is not None:
                process.stdout.close()
        if self._stderr is not None:
            self._stderr.close()
        self._process = None
        self._stderr = None
        self._opened = False
        self._pending_request = None

    def _consume_update(self, update: dict[str, Any]) -> InterpreterOutput:
        presentation = self._state.apply(update)
        presentation["protocol_updates"] = [update]
        presentation["outbound_protocol_events"] = list(self._pending_outbound_protocol_events)
        self._pending_outbound_protocol_events.clear()
        self.last_outbound_protocol_events = []
        self.last_presentation = presentation
        actionable = [
            request
            for request in self._state.input_requests
            if request.get("type") in {"line", "char"} and isinstance(request.get("id"), int)
        ]
        if self._state.special_input is not None:
            raise InterpreterError(
                f"unsupported RemGlk special input request: {self._state.special_input.get('type', 'unknown')}"
            )
        if self._state.disabled and not self._state.exited:
            raise InterpreterError("RemGlk update disabled all player input")
        if len(actionable) > 1:
            raise InterpreterError("multiple simultaneous RemGlk line/character input requests are unsupported")
        if actionable:
            self._pending_request = dict(actionable[0])
            reason = f"{actionable[0]['type']}_input"
        elif self._state.exited or not self.is_alive():
            self._pending_request = None
            reason = "terminated"
        else:
            passive = [
                request for request in self._state.input_requests
                if request.get("hyperlink") or request.get("mouse")
            ]
            detail = "hyperlink/mouse" if passive else "no supported"
            raise InterpreterError(f"RemGlk update exposes {detail} player input request")
        return InterpreterOutput(str(presentation["flat_text"]), reason, presentation)

    def _write_event(self, value: Mapping[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise InterpreterError("RemGlk process is not running")
        wire_json = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        raw = (wire_json + "\n").encode("utf-8")
        try:
            process.stdin.write(raw)
            process.stdin.flush()
        except (BrokenPipeError, OSError) as error:
            raise InterpreterError(f"could not write RemGlk input: {error}{self._stderr_detail()}") from error
        retained = {"event": dict(value), "wire_json": wire_json}
        self._pending_outbound_protocol_events.append(retained)
        self.last_outbound_protocol_events = [retained]

    def _read_update(self) -> dict[str, Any]:
        if self._queued_updates:
            return self._queued_updates.popleft()
        process = self._process
        if process is None or process.stdout is None:
            raise InterpreterError("RemGlk process is not running")
        deadline = time.monotonic() + self.config.prompt_timeout_seconds
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise InterpreterError(
                        f"timed out waiting {self.config.prompt_timeout_seconds:g} seconds for a RemGlk update"
                    )
                if not selector.select(remaining):
                    raise InterpreterError(
                        f"timed out waiting {self.config.prompt_timeout_seconds:g} seconds for a RemGlk update"
                    )
                try:
                    chunk = os.read(process.stdout.fileno(), 65536)
                except OSError as error:
                    raise InterpreterError(f"could not read RemGlk output: {error}") from error
                updates = self._framer.feed(chunk) if chunk else self._framer.finish()
                self._queued_updates.extend(updates)
                if self._queued_updates:
                    return self._queued_updates.popleft()
                if not chunk:
                    raise InterpreterError(f"RemGlk process ended before an update{self._stderr_detail()}")
        finally:
            selector.close()

    def _stderr_detail(self) -> str:
        if self._stderr is None:
            return ""
        try:
            self._stderr.flush()
            self._stderr.seek(0)
            value = self._stderr.read().decode("utf-8", errors="replace").strip()
            self._stderr.seek(0, os.SEEK_END)
        except OSError:
            return ""
        return f": {value[-2000:]}" if value else ""

    def _require_open(self) -> None:
        if not self._opened:
            raise InterpreterError("interpreter session is not open")


def window_context_for_annotation(presentation: Mapping[str, Any]) -> dict[str, Any]:
    """Return bounded current presentation evidence without assigning semantic window roles."""
    windows = presentation.get("windows", [])
    if not isinstance(windows, list):
        return {"trust": "untrusted_game_presentation", "windows": [], "input_requests": []}
    changes = presentation.get("changes", [])
    changed_text = {
        item.get("id"): str(item.get("text") or "")
        for item in changes
        if isinstance(item, Mapping) and item.get("type") == "buffer"
    } if isinstance(changes, list) else {}
    selected = []
    for window in windows:
        if not isinstance(window, Mapping):
            continue
        item = {
            key: window.get(key)
            for key in (
                "id", "type", "rock", "left", "top", "width", "height",
                "gridwidth", "gridheight", "text",
            )
            if key in window
        }
        if window.get("type") == "buffer":
            item["turn_text"] = changed_text.get(window.get("id"), "")
        selected.append(item)
    requests = presentation.get("input_requests", [])
    return {
        "trust": "untrusted_game_presentation",
        "guidance": (
            "Window type and position are presentation evidence only. Grid text may be a status, menu, map, "
            "or other display and must not override current-turn game evidence."
        ),
        "windows": selected,
        "input_requests": [dict(item) for item in requests if isinstance(item, Mapping)],
    }


def normalized_location_text(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold(), flags=re.UNICODE))


def location_window_comparisons(
    presentation: Mapping[str, Any],
    location_label: str | None,
) -> list[dict[str, Any]]:
    """Compare an understood location to grid text for shadow diagnostics only."""
    if not isinstance(location_label, str) or not normalized_location_text(location_label):
        return []
    normalized_label = normalized_location_text(location_label)
    result = []
    windows = presentation.get("windows", [])
    if not isinstance(windows, list):
        return []
    for window in windows:
        if not isinstance(window, Mapping) or window.get("type") != "grid":
            continue
        text = str(window.get("text") or "")
        normalized_text = normalized_location_text(text)
        heights = [
            window.get(name) for name in ("gridheight", "height")
            if isinstance(window.get(name), int)
        ]
        if not normalized_text or (heights and max(heights) <= 0):
            continue
        result.append({
            "window_id": window.get("id"),
            "window_rock": window.get("rock"),
            "window_geometry": {
                key: window.get(key)
                for key in ("left", "top", "width", "height", "gridwidth", "gridheight")
                if key in window
            },
            "text": text,
            "normalized_location_label": normalized_label,
            "whole_label_contained": bool(
                normalized_text
                and re.search(rf"(?:^|\s){re.escape(normalized_label)}(?:$|\s)", normalized_text)
            ),
        })
    return result


def project_presentation(
    presentation: Mapping[str, Any],
    buffer_output: str = "",
) -> dict[str, Any]:
    """Project exact display evidence into stable screen order without assigning window roles."""
    raw_changes = presentation.get("changes", [])
    if not isinstance(raw_changes, list):
        raw_changes = []
    changes = {
        item.get("id"): item
        for item in raw_changes
        if isinstance(item, Mapping)
    }
    raw_requests = presentation.get("input_requests", [])
    requests = (
        [dict(item) for item in raw_requests if isinstance(item, Mapping)]
        if isinstance(raw_requests, list)
        else []
    )
    request_ids = {item.get("id") for item in requests}
    raw_windows = presentation.get("windows", [])
    if not isinstance(raw_windows, list):
        raw_windows = []
    candidates: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    buffer_count = sum(
        1 for item in raw_windows
        if isinstance(item, Mapping) and item.get("type") == "buffer"
    )
    for protocol_order, window in enumerate(raw_windows):
        if not isinstance(window, Mapping):
            continue
        heights = [
            window.get(name) for name in ("gridheight", "height")
            if isinstance(window.get(name), int)
        ]
        if heights and max(heights) <= 0:
            continue
        window_id = window.get("id")
        window_type = str(window.get("type") or "unknown")
        change = changes.get(window_id)
        if window_type == "buffer":
            text = str(change.get("text") or "") if isinstance(change, Mapping) else ""
            if buffer_count == 1 and buffer_output.strip():
                text = buffer_output
        else:
            text = str(window.get("text") or "")
        if not text.strip():
            continue
        source_lines = list(enumerate(text.splitlines(), 1))
        while source_lines and not source_lines[0][1].strip():
            source_lines.pop(0)
        while source_lines and not source_lines[-1][1].strip():
            source_lines.pop()
        rows = []
        for row_index, value in source_lines:
            normalized = (
                value.rstrip()
                if window_type == "buffer"
                else re.sub(r"[ \t]+", " ", value).strip()
            )
            rows.append({"row_id": f"W{window_id}R{row_index}", "text": normalized})
        geometry = {
            key: window.get(key)
            for key in ("left", "top", "width", "height", "gridwidth", "gridheight")
            if key in window
        }
        projected = {
            "id": window_id,
            "type": window_type,
            "rock": window.get("rock"),
            "geometry": geometry,
            "protocol_order": protocol_order,
            "changed": window_id in changes,
            "input_requested": window_id in request_ids,
            "rows": rows,
        }
        top = window.get("top")
        left = window.get("left")
        sort_key = (
            not isinstance(top, (int, float)),
            float(top) if isinstance(top, (int, float)) else 0.0,
            not isinstance(left, (int, float)),
            float(left) if isinstance(left, (int, float)) else 0.0,
            protocol_order,
            int(window_id) if isinstance(window_id, int) else 0,
        )
        candidates.append((sort_key, projected))
    return {
        "schema_version": 1,
        "trust": "untrusted_game_data",
        "evidence_kind": "game_display_text_projection",
        "source_evidence": "exact_game_display",
        "semantic_roles": "unassigned",
        "windows": [item for _, item in sorted(candidates, key=lambda candidate: candidate[0])],
        "input_requests": requests,
    }


def render_presentation(
    presentation: Mapping[str, Any],
    buffer_output: str = "",
    *,
    max_characters: int | None = None,
) -> str:
    """Render a readable screen-ordered projection; exact JSON remains the audit record."""
    projection = project_presentation(presentation, buffer_output)
    blocks: list[str] = []
    for window in projection["windows"]:
        geometry = window["geometry"]
        position = ", ".join(
            f"{key}={geometry[key]}" for key in ("top", "left", "width", "height") if key in geometry
        ) or "position unavailable"
        state = "changed" if window["changed"] else "unchanged"
        requested = " · input requested" if window["input_requested"] else ""
        header = f"--- WINDOW {window['id']} · {str(window['type']).upper()} · {state}{requested} · {position} ---"
        blocks.append("\n".join([header, *(row["text"] for row in window["rows"])]))
    if not any(window["type"] == "buffer" for window in projection["windows"]) and buffer_output.strip():
        blocks.append(f"--- BUFFER OUTPUT · position unavailable ---\n{buffer_output}")
    requests = projection["input_requests"]
    request_block = ""
    if requests:
        request_lines = [
            f"{item.get('type') or 'none'} input in window {item.get('id')}"
            for item in requests
        ]
        request_block = "--- INPUT REQUEST ---\n" + "\n".join(request_lines)
    window_rendering = "\n\n".join(blocks)
    suffix = f"\n\n{request_block}" if request_block else ""
    rendered = window_rendering + suffix
    if max_characters is None or len(rendered) <= max_characters:
        return rendered
    notice = "\n\n[... game display truncated for terminal; complete presentation is retained ...]"
    available = max(0, max_characters - len(notice) - len(suffix))
    boundary = window_rendering.rfind("\n", 0, available + 1)
    if boundary <= 0:
        boundary = available
    return window_rendering[:boundary].rstrip() + notice + suffix


def render_window_summary(presentation: Mapping[str, Any]) -> str:
    """Compatibility wrapper for callers that need a bounded live presentation."""
    return render_presentation(
        presentation,
        str(presentation.get("flat_text") or ""),
        max_characters=TERMINAL_PRESENTATION_MAX_CHARACTERS,
    )
