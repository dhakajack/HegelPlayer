from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from hegelplayer.config import InterpreterConfig
from hegelplayer.interpreter import (
    InterpreterError,
    InterpreterInput,
    ReadOnlyTmuxClientError,
    SubprocessRunner,
    TmuxDfrotzSession,
)


def completed(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


class FakeRunner:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def run(self, args):
        self.calls.append(list(args))
        if not self.results:
            raise AssertionError(f"unexpected command: {args}")
        return self.results.pop(0)


class InterpreterTests(unittest.TestCase):
    def test_tmux_commands_do_not_inherit_a_read_only_client_identity(self) -> None:
        with patch.dict("hegelplayer.interpreter.os.environ", {"TMUX": "/tmp/tmux/default,1,0", "TMUX_PANE": "%1", "TMUX_TMPDIR": "/tmp/custom"}, clear=True), patch(
            "hegelplayer.interpreter.subprocess.run",
            return_value=completed(),
        ) as run:
            SubprocessRunner().run(["tmux", "send-keys", "-t", "game", "look"])
        environment = run.call_args.kwargs["env"]
        self.assertNotIn("TMUX", environment)
        self.assertNotIn("TMUX_PANE", environment)
        self.assertEqual("/tmp/custom", environment["TMUX_TMPDIR"])

    def test_literal_model_input_is_never_a_shell_command(self) -> None:
        initial = "Banner\n>"
        after = initial + "; $(touch /tmp/nope)\nNothing happens.\n>"
        runner = FakeRunner([
            completed(1), completed(), completed(), completed(stdout=initial), completed(), completed(stdout="0"),
            completed(stdout=""), completed(), completed(), completed(stdout=after), completed(), completed(stdout="0"),
            completed(), completed(),
        ])
        with tempfile.TemporaryDirectory() as temporary, patch("hegelplayer.interpreter.shutil.which", return_value="/bin/tool"):
            story = Path(temporary) / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            session = TmuxDfrotzSession(InterpreterConfig(), "test-session", runner)
            session.start(story)
            response = session.submit(InterpreterInput("; $(touch /tmp/nope)"))
            session.close()
        send_call = runner.calls[7]
        self.assertEqual(["tmux", "send-keys", "-t", "test-session", "-l", "--", "; $(touch /tmp/nope)"], send_call)
        self.assertEqual("Nothing happens.", response.text)

    def test_read_only_attached_client_is_reported_before_send_keys(self) -> None:
        runner = FakeRunner([completed(stdout="/dev/ttys006|attached,ignore-size,read-only,UTF-8\n")])
        session = TmuxDfrotzSession(InterpreterConfig(), "game-session", runner)
        session._opened = True
        with self.assertRaisesRegex(ReadOnlyTmuxClientError, "without -r") as caught:
            session.submit(InterpreterInput("look"))
        self.assertEqual(("/dev/ttys006",), caught.exception.clients)
        self.assertEqual("list-clients", runner.calls[0][1])

    def test_read_only_client_race_is_translated_from_send_keys_error(self) -> None:
        runner = FakeRunner([
            completed(stdout=""),
            completed(1, stderr="client is read-only"),
            completed(stdout="/dev/ttys007|attached,ignore-size,read-only\n"),
        ])
        session = TmuxDfrotzSession(InterpreterConfig(), "game-session", runner)
        session._opened = True
        with self.assertRaises(ReadOnlyTmuxClientError) as caught:
            session.submit(InterpreterInput("look"))
        self.assertEqual(("/dev/ttys007",), caught.exception.clients)

    def test_input_validator_accepts_letters_digits_and_named_keys(self) -> None:
        with self.assertRaises(InterpreterError):
            InterpreterInput("look\nquit").validate()
        with self.assertRaises(InterpreterError):
            InterpreterInput("F12", "key").validate()
        with self.assertRaises(InterpreterError):
            InterpreterInput("?", "key").validate()
        for key in ("a", "Z", "7", "SPACE", "ENTER", "BACKSPACE", "UP", "DOWN", "LEFT", "RIGHT"):
            with self.subTest(key=key):
                InterpreterInput(key, "key").validate()

    def test_key_input_uses_literal_letters_and_explicit_arrow_names(self) -> None:
        for value, expected in (
            ("q", ["tmux", "send-keys", "-t", "game-session", "-l", "--", "q"]),
            ("LEFT", ["tmux", "send-keys", "-t", "game-session", "Left"]),
        ):
            with self.subTest(value=value):
                runner = FakeRunner([completed(stdout=""), completed()])
                session = TmuxDfrotzSession(InterpreterConfig(), "game-session", runner)
                session._opened = True
                with patch.object(session, "_read_new", return_value=None):
                    session.submit(InterpreterInput(value, "key"))
                self.assertEqual(expected, runner.calls[1])

    def test_overlap_delta_handles_trimmed_scrollback(self) -> None:
        self.assertEqual("four", TmuxDfrotzSession._overlap_delta("one\ntwo\nthree", "threefour"))

    def test_startup_sends_one_space_after_ten_seconds_and_waits_for_prompt(self) -> None:
        session = TmuxDfrotzSession(InterpreterConfig(), "game-session", FakeRunner([]))
        opening = "A quotation.\n[Press something to continue.]"
        ready = opening + "\nThe Attic\nA cramped room.\n>"
        with (
            patch.object(session, "_capture", side_effect=[opening, ready]),
            patch.object(session, "_session_exists", return_value=True),
            patch.object(session, "_pane_dead", return_value=False),
            patch.object(session, "_run", return_value=completed()) as run,
            patch("hegelplayer.interpreter.time.monotonic", side_effect=[0.0, 0.0, 10.0, 10.1]),
            patch("hegelplayer.interpreter.time.sleep"),
        ):
            result = session._read_new(allow_quiet=False, allow_startup_space=True)

        run.assert_called_once_with(
            ["tmux", "send-keys", "-t", "game-session", "Space", "Enter"],
            "dismiss possible interpreter startup screen",
        )
        self.assertEqual("prompt", result.ready_reason)
        self.assertIn("A quotation.", result.text)
        self.assertIn("The Attic", result.text)

    def test_startup_reports_failed_space_fallback_without_sending_it_twice(self) -> None:
        session = TmuxDfrotzSession(
            InterpreterConfig(prompt_timeout_seconds=10.1),
            "game-session",
            FakeRunner([]),
        )
        with (
            patch.object(session, "_capture", side_effect=["Splash", "Splash"]),
            patch.object(session, "_session_exists", return_value=True),
            patch.object(session, "_pane_dead", return_value=False),
            patch.object(session, "_run", return_value=completed()) as run,
            patch("hegelplayer.interpreter.time.monotonic", side_effect=[0.0, 0.0, 10.0, 10.2]),
            patch("hegelplayer.interpreter.time.sleep"),
        ):
            with self.assertRaisesRegex(
                InterpreterError,
                "after sending one startup SPACE at 10 seconds.*never displayed a final '>' prompt",
            ):
                session._read_new(allow_quiet=False, allow_startup_space=True)

        self.assertEqual(1, run.call_count)


if __name__ == "__main__":
    unittest.main()
