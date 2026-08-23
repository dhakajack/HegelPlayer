from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from hegelplayer.config import InterpreterConfig
from hegelplayer.interpreter import InterpreterError, InterpreterInput, SubprocessRunner, TmuxDfrotzSession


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
            completed(), completed(), completed(stdout=after), completed(), completed(stdout="0"),
            completed(), completed(),
        ])
        with tempfile.TemporaryDirectory() as temporary, patch("hegelplayer.interpreter.shutil.which", return_value="/bin/tool"):
            story = Path(temporary) / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            session = TmuxDfrotzSession(InterpreterConfig(), "test-session", runner)
            session.start(story)
            response = session.submit(InterpreterInput("; $(touch /tmp/nope)"))
            session.close()
        send_call = runner.calls[6]
        self.assertEqual(["tmux", "send-keys", "-t", "test-session", "-l", "--", "; $(touch /tmp/nope)"], send_call)
        self.assertEqual("Nothing happens.", response.text)

    def test_input_validator_rejects_control_characters_and_arbitrary_keys(self) -> None:
        with self.assertRaises(InterpreterError):
            InterpreterInput("look\nquit").validate()
        with self.assertRaises(InterpreterError):
            InterpreterInput("F12", "key").validate()
        InterpreterInput("SPACE", "key").validate()

    def test_overlap_delta_handles_trimmed_scrollback(self) -> None:
        self.assertEqual("four", TmuxDfrotzSession._overlap_delta("one\ntwo\nthree", "threefour"))


if __name__ == "__main__":
    unittest.main()
