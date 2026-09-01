from __future__ import annotations

import unittest

from hegelplayer.text import normalize_wrapped_text_for_matching


class WrappedTextNormalizationTests(unittest.TestCase):
    def test_unwraps_single_hyphenated_line_break_and_collapses_whitespace(self) -> None:
        self.assertEqual(
            "the three-legged device",
            normalize_wrapped_text_for_matching("the  three-\n  legged\tdevice"),
        )

    def test_does_not_cross_blank_lines_or_remove_punctuation(self) -> None:
        self.assertEqual(
            "north- New Room",
            normalize_wrapped_text_for_matching("north-\n\nNew Room"),
        )
        self.assertEqual("well-known", normalize_wrapped_text_for_matching("well-known"))

    def test_does_not_casefold_or_rewrite_quotes(self) -> None:
        self.assertNotEqual(
            normalize_wrapped_text_for_matching("‘Hello’"),
            normalize_wrapped_text_for_matching("'hello'"),
        )


if __name__ == "__main__":
    unittest.main()
