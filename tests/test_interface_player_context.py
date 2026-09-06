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
        self.assertEqual("approved_for_model_calls", manifest["review_status"])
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

    def test_experiment_uses_exact_production_prompt_without_coaching(self) -> None:
        prompt = (ROOT / "prompts/one-shot-v1.system.txt").read_text(encoding="utf-8")
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(prompt.encode()).hexdigest(), manifest["prompt_sha256"])
        self.assertEqual("prompts/one-shot-v1.system.txt", json.loads(
            (FIXTURE_ROOT / "locked-corpus-v1.json").read_text(encoding="utf-8")
        )["prompt_path"])
        self.assertNotIn("current_interface_display", prompt)


if __name__ == "__main__":
    unittest.main()
