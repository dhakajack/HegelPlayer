from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "presentation-annotation-gold"


def _canonical_hash(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold(), flags=re.UNICODE))


class PresentationAnnotationGoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
        cls.corpus = json.loads((FIXTURES / "locked-corpus.json").read_text(encoding="utf-8"))

    def test_corpus_is_locked_stratified_and_within_planned_size(self) -> None:
        fixtures = self.corpus["fixtures"]
        self.assertEqual(73, len(fixtures))
        self.assertEqual(73, len({item["id"] for item in fixtures}))
        self.assertEqual(self.manifest["locked_corpus_sha256"], _canonical_hash(self.corpus))
        kinds = Counter(item["source"]["kind"] for item in fixtures)
        self.assertEqual(48, kinds["retained_run"])
        self.assertEqual(22, kinds["locked_menu_survey"])
        self.assertEqual(3, kinds["synthetic_protocol_realizable"] + kinds["constructed_conflict"])

    def test_prompt_snapshot_is_exact_and_defines_provisional_epoch_boundary(self) -> None:
        prompt = (FIXTURES / "prompt-v1.system.txt").read_text(encoding="utf-8")
        self.assertEqual(
            self.manifest["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        )
        self.assertIn("provisional structural context", prompt)
        self.assertIn("Do not classify or rewrite parser outcome", prompt)

    def test_inputs_obey_budget_and_gold_cues_are_grounded_in_exact_rows(self) -> None:
        for fixture in self.corpus["fixtures"]:
            context = fixture["input"]["untrusted_game_context"]
            projection = context["current_nonbuffer_projection"]
            self.assertLessEqual(projection["characters_included"], projection["max_characters"])
            rows = {
                window["id"]: {row["row_id"]: row["text"] for row in window["rows"]}
                for window in projection["windows"]
            }
            self.assertEqual(
                [window["id"] for window in projection["windows"]],
                [window["window_id"] for window in fixture["gold"]["windows"]],
            )
            for window in fixture["gold"]["windows"]:
                for cue in window["expected_cues"]:
                    cited = " ".join(rows[window["window_id"]][row_id] for row_id in cue["accepted_source_row_ids"])
                    self.assertTrue(any(
                        _normalized(value) in _normalized(cited) for value in cue["accepted_values"]
                    ), fixture["id"])

    def test_contains_modal_inline_help_negative_and_conflict_controls(self) -> None:
        by_id = {item["id"]: item for item in self.corpus["fixtures"]}
        self.assertEqual(
            "other",
            by_id["survey-violet-enter-help"]["gold"]["windows"][0]["primary_window_role"],
        )
        self.assertTrue(by_id["synthetic-explicit-buffer-conflict"]["gold"]["constructed_conflict"])
        self.assertTrue(any(
            window["primary_window_role"] == "menu"
            for fixture in self.corpus["fixtures"] for window in fixture["gold"]["windows"]
        ))
        self.assertGreaterEqual(self.manifest["gold_role_counts"]["player_status"], 5)


if __name__ == "__main__":
    unittest.main()
