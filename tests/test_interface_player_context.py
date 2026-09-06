from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player-context"


class InterfacePlayerContextTests(unittest.TestCase):
    def test_locked_corpus_and_completed_results_are_interface_only(self) -> None:
        corpus = json.loads((FIXTURE_ROOT / "locked-corpus-v1.json").read_text(encoding="utf-8"))
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(18, corpus["fixture_count"])
        self.assertEqual(17, manifest["interface_lane_fixtures"])
        self.assertEqual(12, manifest["treatment_applied_fixtures"])
        self.assertEqual(6, manifest["identical_context_controls"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual("complete_gate_failed", manifest["review_status"])
        for key, name in (
            ("result_initial_sha256", "RESULTS-initial.json"),
            ("result_repeat_1_sha256", "RESULTS-repeat-1.json"),
            ("result_repeat_2_sha256", "RESULTS-repeat-2.json"),
        ):
            result = (FIXTURE_ROOT / name).read_bytes()
            self.assertEqual(hashlib.sha256(result).hexdigest(), manifest[key])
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

    def test_v2_is_locked_for_prompt_review_with_compact_text_blocks(self) -> None:
        corpus = json.loads((FIXTURE_ROOT / "locked-corpus-v2.json").read_text(encoding="utf-8"))
        manifest = json.loads((FIXTURE_ROOT / "manifest-v2.json").read_text(encoding="utf-8"))
        candidate = (FIXTURE_ROOT / "prompt-v2.system.txt").read_bytes()
        production = (ROOT / "prompts/one-shot-v1.system.txt").read_bytes()
        self.assertEqual(18, corpus["fixture_count"])
        self.assertEqual(12, manifest["treatment_applied_fixtures"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual("complete_gate_failed", manifest["review_status"])
        self.assertEqual(hashlib.sha256(candidate).hexdigest(), manifest["candidate_prompt_sha256"])
        self.assertEqual(hashlib.sha256(production).hexdigest(), manifest["production_prompt_sha256"])
        for key, name in (
            ("result_initial_sha256", "RESULTS-v2-initial.json"),
            ("result_repeat_1_sha256", "RESULTS-v2-repeat-1.json"),
            ("result_repeat_2_sha256", "RESULTS-v2-repeat-2.json"),
        ):
            self.assertEqual(
                hashlib.sha256((FIXTURE_ROOT / name).read_bytes()).hexdigest(),
                manifest[key],
            )
        for fixture in corpus["fixtures"]:
            display = fixture["treatment_context"].get("current_interface_display")
            if display is None:
                self.assertEqual(fixture["control_context"], fixture["treatment_context"])
                continue
            self.assertIsInstance(display, str)
            self.assertNotIn("window_id", display)
            self.assertNotIn("row_id", display)
            self.assertTrue(all(" | " in line for line in display.splitlines()))


if __name__ == "__main__":
    unittest.main()
