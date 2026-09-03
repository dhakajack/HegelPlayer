#!/usr/bin/env python3
"""Exercise the RemGlk transport without loading a model or creating a run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.config import InterpreterConfig
from hegelplayer.interpreter import InterpreterInput
from hegelplayer.remglk import RemGlkSession


def _input(value: str) -> InterpreterInput:
    kind, separator, text = value.partition(":")
    if not separator or kind not in {"line", "key"}:
        raise argparse.ArgumentTypeError("input must have the form line:COMMAND or key:KEY")
    return InterpreterInput(text, kind)


def _summary(index: int, command: InterpreterInput | None, result: Any) -> dict[str, Any]:
    presentation = result.presentation if isinstance(result.presentation, Mapping) else {}
    windows = presentation.get("windows", [])
    changes = presentation.get("changes", [])
    changed_text = {
        item.get("id"): str(item.get("text") or "")
        for item in changes
        if isinstance(item, Mapping) and item.get("type") == "buffer"
    } if isinstance(changes, list) else {}
    return {
        "exchange": index,
        "input": {"kind": command.kind, "text": command.text} if command else None,
        "ready_reason": result.ready_reason,
        "text": result.text,
        "generation": presentation.get("generation"),
        "windows": [
            ({
                key: window.get(key)
                for key in ("id", "type", "rock", "left", "top", "width", "height", "text")
                if key in window
            } | ({"turn_text": changed_text.get(window.get("id"), "")} if window.get("type") == "buffer" else {}))
            for window in windows
            if isinstance(window, Mapping)
        ] if isinstance(windows, list) else [],
        "input_requests": presentation.get("input_requests", []),
        "outbound_protocol_events": presentation.get("outbound_protocol_events", []),
        "exit": presentation.get("exit", False),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--input", action="append", default=[], type=_input)
    parser.add_argument("--bocfel", default="build/remglk-stack/bin/bocfel")
    parser.add_argument("--glulxe", default="build/remglk-stack/bin/glulxe")
    parser.add_argument("--width", type=int, default=100)
    parser.add_argument("--height", type=int, default=40)
    args = parser.parse_args()

    session = RemGlkSession(InterpreterConfig(
        backend="remglk",
        bocfel_path=args.bocfel,
        glulxe_path=args.glulxe,
        width=args.width,
        height=args.height,
    ))
    summaries = []
    try:
        result = session.start(args.game.resolve())
        summaries.append(_summary(0, None, result))
        for index, command in enumerate(args.input, 1):
            result = session.submit(command)
            summaries.append(_summary(index, command, result))
            if result.ready_reason == "terminated":
                break
    finally:
        session.close()
    print(json.dumps(summaries, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
