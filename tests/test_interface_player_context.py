from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player-context"


class InterfacePlayerContextTests(unittest.TestCase):
    def test_corpus_is_locked_before_calls_and_treatment_is_interface_only(self) -> None:
        corpus = json.loads((FIXTURE_ROOT / "locked-corpus-v1.json").read_text(encoding="utf-8"))
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(18, corpus["fixture_count"])
        self.assertEqual(17, manifest["interface_lane_fixtures"])
        self.assertEqual(12, manifest["treatment_applied_fixtures"])
        self.assertEqual(6, manifest["identical_context_controls"])
        self.assertFalse(manifest["model_calls_made"])
        self.assertEqual("awaiting_prompt_approval", manifest["review_status"])
        for fixture in corpus["fixtures"]:
            display = fixture["treatment_context"].get("current_interface_display")
            self.assertEqual(display is not None, fixture["treatment_applied"])
            if display is None:
                self.assertEqual(fixture["control_context"], fixture["treatment_context"])
                continue
            self.assertEqual("interface_lane", fixture["routing"]["lane"])
            self.assertLessEqual(display["characters_included"], 600)
            self.assertTrue(display["rows"])
            self.assertNotIn("geometry", str(display))
            self.assertNotIn("counter", str(display))

    def test_prompt_defines_interface_boundary_precedence_and_input_kind(self) -> None:
        prompt = (FIXTURE_ROOT / "prompt-v1.system.txt").read_text(encoding="utf-8")
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(prompt.encode()).hexdigest(), manifest["prompt_sha256"])
        self.assertIn("presence does not itself prove which", prompt)
        self.assertIn("Do not treat interface-navigation letters as game-world directions", prompt)
        self.assertIn("Explicit current buffer prose takes precedence", prompt)
        self.assertIn("BACKSPACE", prompt)
        self.assertIn("response schema also restricts the permitted kind", prompt)


if __name__ == "__main__":
    unittest.main()
