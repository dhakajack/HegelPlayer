"""Narrow interpreter session interface and tmux-backed dfrotz implementation."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
from typing import Any, Mapping, Protocol, Sequence

from .config import InterpreterConfig


class InterpreterError(RuntimeError):
    """The interpreter session could not be safely created or used."""


class ReadOnlyTmuxClientError(InterpreterError):
    """A read-only viewer prevents tmux from accepting pane input."""

    def __init__(self, session_name: str, clients: tuple[str, ...]) -> None:
        self.session_name = session_name
        self.clients = clients
        names = ", ".join(clients)
        super().__init__(
            f"read-only tmux client(s) block input to {session_name}: {names}. "
            "Detach them and use 'tmux attach -f ignore-size -t "
            f"{session_name}' instead (without -r)."
        )


NAMED_KEYS = {"SPACE", "ENTER", "BACKSPACE", "UP", "DOWN", "LEFT", "RIGHT"}
TMUX_NAMED_KEYS = {
    "SPACE": "Space",
    "ENTER": "Enter",
    "BACKSPACE": "BSpace",
    "UP": "Up",
    "DOWN": "Down",
    "LEFT": "Left",
    "RIGHT": "Right",
}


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
    presentation: Mapping[str, Any] | None = None


class InterpreterSession(Protocol):
    def start(self, game_path: Path) -> InterpreterOutput: ...
    def submit(self, value: InterpreterInput) -> InterpreterOutput: ...
    def is_alive(self) -> bool: ...
    def close(self) -> None: ...


class CommandRunner(Protocol):
    def run(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]: ...


class SubprocessRunner:
    def run(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        # A process launched inside ``tmux attach -r`` inherits a TMUX value
        # identifying that read-only client.  tmux then rejects mutating
        # commands such as send-keys even when they explicitly target our game
        # session.  Connect as an independent command client instead.  We keep
        # TMUX_TMPDIR, so a configured socket directory is still respected.
        environment = os.environ.copy()
        environment.pop("TMUX", None)
        environment.pop("TMUX_PANE", None)
        return subprocess.run(args, text=True, capture_output=True, check=False, env=environment)


class TmuxDfrotzSession:
    _PROMPT = re.compile(r"(?:^|\n)>[^\n]*\Z")
    _STARTUP_SPACE_DELAY_SECONDS = 10.0

    def __init__(self, config: InterpreterConfig, session_name: str, runner: CommandRunner | None = None) -> None:
        self.config = config
        self.session_name = session_name
        self.runner = runner or SubprocessRunner()
        self._snapshot = ""
        self._opened = False
        self._created = False

    def start(self, game_path: Path) -> InterpreterOutput:
        if self._opened:
            raise InterpreterError("interpreter session is already open")
        if not game_path.is_file():
            raise InterpreterError(f"game file does not exist: {game_path}")
        if shutil.which("tmux") is None:
            raise InterpreterError("tmux was not found on PATH")
        dfrotz = self.config.dfrotz_path
        found = Path(dfrotz).is_file() if "/" in dfrotz else shutil.which(dfrotz) is not None
        if not found:
            raise InterpreterError(f"dfrotz executable was not found: {dfrotz}")
        if self._session_exists():
            raise InterpreterError(f"tmux session already exists: {self.session_name}")
        command = shlex.join(
            [dfrotz, "-m", "-p", "-w", str(self.config.width), "-h", str(self.config.height), str(game_path)]
        )
        self._run(["tmux", "new-session", "-d", "-s", self.session_name, command], "start dfrotz")
        self._run(["tmux", "set-option", "-t", self.session_name, "remain-on-exit", "on"], "retain terminated interpreter pane")
        self._created = True
        self._opened = True
        try:
            return self._read_new(allow_quiet=False, allow_startup_space=True)
        except Exception:
            self.close()
            raise

    def submit(self, value: InterpreterInput) -> InterpreterOutput:
        self._require_open()
        value.validate()
        read_only_clients = self._read_only_clients()
        if read_only_clients:
            raise ReadOnlyTmuxClientError(self.session_name, read_only_clients)
        try:
            if value.kind == "line":
                self._run(["tmux", "send-keys", "-t", self.session_name, "-l", "--", value.text], "send literal input")
                self._run(["tmux", "send-keys", "-t", self.session_name, "Enter"], "submit input")
            elif len(value.text) == 1:
                self._run(
                    ["tmux", "send-keys", "-t", self.session_name, "-l", "--", value.text],
                    "send literal key input",
                )
            else:
                self._run(
                    ["tmux", "send-keys", "-t", self.session_name, TMUX_NAMED_KEYS[value.text]],
                    "send named key input",
                )
        except InterpreterError as error:
            if "client is read-only" not in str(error).casefold():
                raise
            clients = self._read_only_clients() or ("<unknown-read-only-client>",)
            raise ReadOnlyTmuxClientError(self.session_name, clients) from error
        return self._read_new(allow_quiet=True, command=value.text if value.kind == "line" else None)

    def is_alive(self) -> bool:
        return self._opened and self._session_exists() and not self._pane_dead()

    def close(self) -> None:
        if self._created and self._session_exists():
            try:
                self._run(["tmux", "kill-session", "-t", self.session_name], "stop dfrotz")
            except InterpreterError:
                pass
        self._snapshot = ""
        self._opened = False
        self._created = False

    def _read_new(
        self,
        *,
        allow_quiet: bool,
        command: str | None = None,
        allow_startup_space: bool = False,
    ) -> InterpreterOutput:
        started_at = time.monotonic()
        deadline = started_at + self.config.prompt_timeout_seconds
        startup_space_at = started_at + self._STARTUP_SPACE_DELAY_SECONDS
        startup_space_sent = False
        last_capture = self._capture()
        last_change = time.monotonic()
        saw_change = last_capture != self._snapshot
        reason = "prompt"
        while True:
            if not self._session_exists():
                if last_capture:
                    reason = "terminated"
                    break
                raise InterpreterError(f"tmux session terminated unexpectedly: {self.session_name}")
            if self._pane_dead():
                reason = "terminated"
                break
            if saw_change and self._PROMPT.search(last_capture):
                reason = "prompt"
                break
            now = time.monotonic()
            if allow_quiet and saw_change and now - last_change >= self.config.quiet_period_seconds:
                reason = "quiet"
                break
            if allow_startup_space and not startup_space_sent and now >= startup_space_at:
                self._run(
                    ["tmux", "send-keys", "-t", self.session_name, "Space", "Enter"],
                    "dismiss possible interpreter startup screen",
                )
                startup_space_sent = True
            if now >= deadline:
                detail = (
                    f" after sending one startup SPACE at {self._STARTUP_SPACE_DELAY_SECONDS:g} seconds"
                    if startup_space_sent
                    else ""
                )
                raise InterpreterError(
                    f"timed out waiting for interpreter input readiness in {self.session_name}{detail}; "
                    "the game never displayed a final '>' prompt"
                )
            time.sleep(min(0.05, self.config.quiet_period_seconds))
            current = self._capture()
            if current != last_capture:
                last_capture = current
                last_change = time.monotonic()
                saw_change = True
        raw = self._overlap_delta(self._snapshot, last_capture)
        self._snapshot = last_capture
        return InterpreterOutput(self._clean(raw, command), reason)

    def _capture(self) -> str:
        result = self._run(
            ["tmux", "capture-pane", "-t", self.session_name, "-p", "-J", "-S", "-10000"],
            "capture interpreter output",
        )
        return result.stdout.rstrip("\n")

    @classmethod
    def _overlap_delta(cls, previous: str, current: str) -> str:
        if not previous:
            return current
        if current.startswith(previous):
            return current[len(previous) :]
        maximum = min(len(previous), len(current))
        for size in range(maximum, 0, -1):
            if previous[-size:] == current[:size]:
                return current[size:]
        return current

    @classmethod
    def _clean(cls, output: str, command: str | None) -> str:
        value = output.lstrip("\n")
        if command and value[: len(command)].casefold() == command.casefold():
            value = value[len(command) :].lstrip("\n")
        value = cls._PROMPT.sub("", value)
        return value.strip("\n")

    def _session_exists(self) -> bool:
        return self.runner.run(["tmux", "has-session", "-t", self.session_name]).returncode == 0

    def _pane_dead(self) -> bool:
        result = self.runner.run(["tmux", "display-message", "-p", "-t", self.session_name, "#{pane_dead}"])
        return result.returncode == 0 and result.stdout.strip() == "1"

    def _read_only_clients(self) -> tuple[str, ...]:
        result = self.runner.run(
            [
                "tmux",
                "list-clients",
                "-t",
                self.session_name,
                "-F",
                "#{client_name}|#{client_flags}",
            ]
        )
        if result.returncode != 0:
            return ()
        clients = []
        for line in result.stdout.splitlines():
            name, separator, flags = line.partition("|")
            if separator and "read-only" in {flag.strip() for flag in flags.split(",")}:
                clients.append(name or "<unnamed-client>")
        return tuple(clients)

    def _run(self, args: Sequence[str], action: str) -> subprocess.CompletedProcess[str]:
        result = self.runner.run(args)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise InterpreterError(f"could not {action}{': ' + detail if detail else ''}")
        return result

    def _require_open(self) -> None:
        if not self._opened:
            raise InterpreterError("interpreter session is not open")
