"""Narrow interpreter session contract shared by HegelPlayer runtimes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol


class InterpreterError(RuntimeError):
    """The interpreter session could not be safely created or used."""


NAMED_KEYS = {"SPACE", "ENTER", "BACKSPACE", "UP", "DOWN", "LEFT", "RIGHT"}


@dataclass(frozen=True)
class InterpreterInput:
    text: str
    kind: str = "line"

    def validate(self) -> None:
        if self.kind == "line":
            if not self.text.strip():
                raise InterpreterError("line input must not be blank")
            if len(self.text) > 200:
                raise InterpreterError("line input exceeds 200 characters")
            if any(ord(character) < 32 for character in self.text):
                raise InterpreterError("line input must contain printable characters only")
        elif self.kind == "key":
            is_ascii_letter = len(self.text) == 1 and self.text.isascii() and self.text.isalpha()
            is_digit = len(self.text) == 1 and self.text.isascii() and self.text.isdigit()
            if self.text not in NAMED_KEYS and not is_ascii_letter and not is_digit:
                raise InterpreterError(
                    "key input must be one ASCII letter or digit, or SPACE, ENTER, BACKSPACE, UP, DOWN, LEFT, or RIGHT"
                )
        else:
            raise InterpreterError("input kind must be line or key")


@dataclass(frozen=True)
class InterpreterOutput:
    text: str
    ready_reason: str
    presentation: Mapping[str, Any]


class InterpreterSession(Protocol):
    def start(self, game_path: Path) -> InterpreterOutput: ...
    def submit(self, value: InterpreterInput) -> InterpreterOutput: ...
    def is_alive(self) -> bool: ...
    def close(self) -> None: ...
