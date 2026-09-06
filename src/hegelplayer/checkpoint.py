"""Human comment and command-override checkpoint."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable, Mapping

from .interpreter import InterpreterError, InterpreterInput


@dataclass(frozen=True)
class CheckpointResult:
    model_proposed_input: InterpreterInput
    comment: str | None
    override_input: InterpreterInput | None
    actual_input: InterpreterInput | None
    enabled: bool
    end_run_requested: bool = False

    def as_dict(self) -> dict[str, object]:
        def value(item: InterpreterInput | None) -> dict[str, str] | None:
            return {"kind": item.kind, "text": item.text} if item else None
        return {
            "model_proposed_input": value(self.model_proposed_input),
            "comment": self.comment,
            "override_input": value(self.override_input),
            "actual_input": value(self.actual_input),
            "enabled": self.enabled,
            "end_run_requested": self.end_run_requested,
        }


class ConsoleCheckpoint:
    def __init__(self, enabled: bool = True, input_function: Callable[[str], str] = input) -> None:
        self.enabled = enabled
        self.input_function = input_function

    def review(self, proposed: InterpreterInput) -> CheckpointResult:
        proposed.validate()
        if not self.enabled:
            return CheckpointResult(proposed, None, None, proposed, False)
        print(f"\nModel proposes: [{proposed.kind}] {proposed.text}")
        comment_raw = self.input_function("Comment [optional]: ")
        override_raw = self.input_function(
            "Command [Enter = accept; plain text = line input; [KEY] = key input; quit = end run]: "
        )
        comment = comment_raw if comment_raw else None
        override = self._parse_override(override_raw) if override_raw else None
        if override is not None and override.kind == "line" and override.text.strip().casefold() == "quit":
            return CheckpointResult(proposed, comment, override, None, True, True)
        actual = override or proposed
        actual.validate()
        return CheckpointResult(proposed, comment, override, actual, True)

    def wait_for_viewer_detach(self, message: str) -> None:
        """Pause an interactive run so a blocking read-only viewer can detach."""
        if not self.enabled:
            raise RuntimeError(message)
        self.input_function(message)

    @staticmethod
    def _parse_override(value: str) -> InterpreterInput:
        match = re.fullmatch(r"\[([^\[\]]+)\]", value.strip())
        if match:
            token = match.group(1)
            key_text = token if len(token) == 1 else token.upper()
            candidate = InterpreterInput(key_text, "key")
            try:
                candidate.validate()
            except InterpreterError:
                pass
            else:
                return candidate
        return InterpreterInput(value, "line")
