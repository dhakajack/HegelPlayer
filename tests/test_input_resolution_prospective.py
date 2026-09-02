from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from materialize_input_resolution_prospective import LOCKED_CASES  # noqa: E402


class InputResolutionProspectiveCorpusTests(unittest.TestCase):
    def test_locked_corpus_size_balance_and_provenance(self) -> None:
        self.assertEqual(45, len(LOCKED_CASES))
        self.assertEqual(len(LOCKED_CASES), len({(item[0], item[1]) for item in LOCKED_CASES}))
        self.assertEqual(Counter({"resolved": 24, "unresolved": 21}), Counter(item[2] for item in LOCKED_CASES))
        self.assertEqual(
            Counter({"savoir-faire": 15, "weather": 20, "sutwin": 10}),
            Counter(item[0].split("-2026", 1)[0] for item in LOCKED_CASES),
        )

    def test_resolution_kinds_match_binary_gold(self) -> None:
        for _, _, resolution, kind, _ in LOCKED_CASES:
            if resolution == "resolved":
                self.assertEqual("none", kind)
            else:
                self.assertIn(
                    kind,
                    {"action_not_understood", "referent_unresolved", "clarification_requested"},
                )


if __name__ == "__main__":
    unittest.main()
