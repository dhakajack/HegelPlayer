from __future__ import annotations

import unittest

from hegelplayer.interpreter import InterpreterError, InterpreterInput


class InterpreterTests(unittest.TestCase):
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

    def test_line_input_is_bounded_and_printable(self) -> None:
        for value in ("", "   ", "look\x00", "x" * 201):
            with self.subTest(value=value[:20]):
                with self.assertRaises(InterpreterError):
                    InterpreterInput(value).validate()
        InterpreterInput("examine brass lantern").validate()

    def test_input_kind_is_explicit(self) -> None:
        with self.assertRaisesRegex(InterpreterError, "line or key"):
            InterpreterInput("look", "terminal").validate()


if __name__ == "__main__":
    unittest.main()
