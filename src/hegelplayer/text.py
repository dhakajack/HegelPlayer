"""Derived text representations for comparison without altering canonical evidence."""

from __future__ import annotations

import re


_HYPHENATED_LINE_WRAP = re.compile(r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=\w)")


def normalize_wrapped_text_for_matching(value: str) -> str:
    """Normalize presentation-only wrapping while retaining words and punctuation.

    Canonical output must remain untouched.  This representation exists only
    for comparisons such as grounding a short model-supplied evidence excerpt.
    A single line break immediately after a word hyphen is removed while the
    hyphen itself is retained; blank lines and other punctuation are not
    rewritten.  Remaining whitespace runs collapse to one space.
    """

    unwrapped = _HYPHENATED_LINE_WRAP.sub("-", value)
    return " ".join(unwrapped.split())
