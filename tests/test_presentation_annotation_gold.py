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


class PresentationAnnotationV2GoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((FIXTURES / "manifest-v2.json").read_text(encoding="utf-8"))
        cls.corpus = json.loads((FIXTURES / "locked-corpus-v2.json").read_text(encoding="utf-8"))

    def test_v2_corpus_and_prompt_are_hashed_before_model_calls(self) -> None:
        prompt = (FIXTURES / "prompt-v2.system.txt").read_text(encoding="utf-8")
        self.assertEqual(73, len(self.corpus["fixtures"]))
        self.assertEqual("v2", self.corpus["annotation_contract_version"])
        self.assertEqual(self.manifest["locked_corpus_sha256"], _canonical_hash(self.corpus))
        self.assertEqual(
            self.manifest["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        )
        self.assertTrue(self.manifest["model_calls_made"])
        self.assertEqual("completed_gate_failed", self.manifest["review_status"])

    def test_v2_uses_clear_display_field_and_reduced_roles(self) -> None:
        allowed = {
            "game_status", "menu", "help_or_information", "spatial_display",
            "other_information", "uncertain",
        }
        for fixture in self.corpus["fixtures"]:
            context = fixture["input"]["untrusted_game_context"]
            self.assertIn("current_nonbuffer_window_display", context)
            self.assertNotIn("current_nonbuffer_projection", context)
            for window in fixture["gold"]["windows"]:
                self.assertIn(window["primary_window_role"], allowed)
                self.assertTrue(set(window["accepted_window_roles"]).issubset(allowed))

    def test_v2_menu_cues_are_sparse_and_rover_can_remain_unexplained(self) -> None:
        by_id = {item["id"]: item for item in self.corpus["fixtures"]}
        for fixture in self.corpus["fixtures"]:
            for window in fixture["gold"]["windows"]:
                kinds = [cue["kind"] for cue in window["expected_cues"]]
                for kind in set(kinds) - {"explicit_direction"}:
                    self.assertEqual(1, kinds.count(kind), (fixture["id"], kind))
                if window["primary_window_role"] == "menu":
                    self.assertLessEqual(len(window["expected_cues"]), 2)
        self.assertEqual(
            "uncertain",
            by_id["survey-rover-normal-snapshot"]["gold"]["windows"][0][
                "primary_window_role"
            ],
        )

    def test_v2_prompt_states_menu_precedence_and_multi_kind_cue_rule(self) -> None:
        prompt = (FIXTURES / "prompt-v2.system.txt").read_text(encoding="utf-8")
        self.assertIn("currently presents or controls a choice among options", prompt)
        self.assertIn("multiple cues of different kinds", prompt)
        self.assertIn("at most one cue of any particular kind", prompt)
        self.assertIn("Unselected entries are not cues", prompt)
        self.assertIn("Rooms visited", prompt)
        self.assertIn("time remaining", prompt)

    def test_v2_result_retains_calls_and_only_conflict_gate_fails(self) -> None:
        result = json.loads((FIXTURES / "RESULTS-v2.json").read_text(encoding="utf-8"))
        self.assertEqual(219, len(result["records"]))
        self.assertEqual(219, result["pooled_metrics"]["valid"])
        self.assertEqual(73, result["exact_response_stability"]["stable_fixtures"])
        failed = {
            name for name, passed in result["comparison"]["criteria"].items() if not passed
        }
        self.assertEqual({"no_high_confidence_buffer_conflict"}, failed)
        self.assertIn("unique fixtures", result["scoring_revision"])


class PresentationAnnotationV3GoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((FIXTURES / "manifest-v3.json").read_text(encoding="utf-8"))
        cls.corpus = json.loads((FIXTURES / "locked-corpus-v3.json").read_text(encoding="utf-8"))

    def test_v3_corpus_is_locked_with_shared_and_supplemental_fixtures(self) -> None:
        prompt = (FIXTURES / "prompt-v3.system.txt").read_text(encoding="utf-8")
        self.assertEqual(74, len(self.corpus["fixtures"]))
        self.assertEqual(73, self.corpus["shared_fixture_count"])
        self.assertEqual(self.manifest["locked_corpus_sha256"], _canonical_hash(self.corpus))
        self.assertEqual(
            self.manifest["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        )
        self.assertTrue(self.manifest["model_calls_made"])
        self.assertEqual("completed_gate_failed", self.manifest["review_status"])

    def test_v3_gold_separates_interaction_content_and_location_relation(self) -> None:
        by_id = {item["id"]: item for item in self.corpus["fixtures"]}
        menu = by_id["survey-anchor-enter-help"]["gold"]["windows"][0]
        self.assertEqual("active_choice", menu["interaction_role"])
        self.assertEqual("help_or_information", menu["content_domain"])
        conflict = by_id["synthetic-explicit-buffer-conflict"]["gold"]["windows"][0]
        location = next(
            cue for cue in conflict["expected_cues"]
            if cue["kind"] == "displayed_location_candidate"
        )
        self.assertEqual(["conflicting"], location["accepted_context_relations"])

    def test_v3_adds_explicit_time_remaining_control(self) -> None:
        fixture = next(
            item for item in self.corpus["fixtures"] if item["id"] == "synthetic-time-remaining"
        )
        cues = fixture["gold"]["windows"][0]["expected_cues"]
        self.assertTrue(any(cue["kind"] == "time" for cue in cues))
        self.assertIn(
            "Time remaining: 12 minutes",
            fixture["input"]["untrusted_game_context"]["current_nonbuffer_window_display"][
                "windows"
            ][0]["rows"][0]["text"],
        )

    def test_v3_result_retains_target_gains_and_gate_failures(self) -> None:
        result = json.loads((FIXTURES / "RESULTS-v3.json").read_text(encoding="utf-8"))
        self.assertEqual(222, len(result["records"]))
        self.assertEqual(216, result["pooled_metrics"]["valid"])
        self.assertTrue(result["pooled_metrics"]["constructed_conflict_explicitly_marked"])
        self.assertEqual(1.0, result["pooled_metrics"]["location_context_relation_accuracy"])
        self.assertTrue(result["pooled_metrics"]["time_remaining_extracted"])
        self.assertFalse(result["comparison"]["success"])


class PresentationAnnotationV31GoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((FIXTURES / "manifest-v3.1.json").read_text(encoding="utf-8"))
        cls.corpus = json.loads((FIXTURES / "locked-corpus-v3.json").read_text(encoding="utf-8"))

    def test_v31_reuses_exact_v3_contract_corpus_and_gates(self) -> None:
        prompt = (FIXTURES / "prompt-v3.1.system.txt").read_text(encoding="utf-8")
        self.assertEqual("v3", self.manifest["annotation_contract_version"])
        self.assertEqual("v3.1", self.manifest["comparison_version"])
        self.assertEqual(74, len(self.corpus["fixtures"]))
        self.assertEqual(
            self.manifest["locked_corpus_canonical_sha256"], _canonical_hash(self.corpus)
        )
        self.assertEqual(
            self.manifest["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        )
        self.assertTrue(self.manifest["model_calls_made"])
        self.assertEqual("completed_gate_failed", self.manifest["review_status"])

    def test_v31_contains_only_the_agreed_prompt_treatment(self) -> None:
        prompt = (FIXTURES / "prompt-v3.1.system.txt").read_text(encoding="utf-8")
        self.assertIn("contains only the controls", prompt)
        self.assertIn("The axes are independent. For example, a conventional status bar", prompt)
        self.assertIn("A cue is a small literal fact", prompt)
        self.assertIn("displayed game-world spatial direction or exit", prompt)
        self.assertNotIn("cannot yet be determined", prompt)
        self.assertIn("interaction_confidence and content_confidence separately", prompt)

    def test_v31_result_records_wording_gains_without_passing(self) -> None:
        result = json.loads((FIXTURES / "RESULTS-v3.1.json").read_text(encoding="utf-8"))
        self.assertEqual(222, len(result["records"]))
        self.assertEqual(222, result["pooled_metrics"]["valid"])
        self.assertEqual(74, result["exact_response_stability"]["stable_fixtures"])
        self.assertEqual(1.0, result["pooled_metrics"]["cue_by_kind"]["explicit_direction"]["precision"])
        self.assertEqual(0.444444, result["pooled_metrics"]["active_choice_recall"])
        self.assertFalse(result["comparison"]["success"])


class PresentationAnnotationV4GoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((FIXTURES / "manifest-v4.json").read_text(encoding="utf-8"))
        cls.corpus = json.loads((FIXTURES / "locked-corpus-v4.json").read_text(encoding="utf-8"))

    def test_v4_corpus_and_approved_prompt_are_locked_before_calls(self) -> None:
        prompt = (FIXTURES / "prompt-v4.system.txt").read_text(encoding="utf-8")
        self.assertEqual(74, len(self.corpus["fixtures"]))
        self.assertEqual("v4", self.corpus["annotation_contract_version"])
        self.assertEqual(self.manifest["locked_corpus_sha256"], _canonical_hash(self.corpus))
        self.assertEqual(
            self.manifest["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        )
        self.assertTrue(self.manifest["model_calls_made"])
        self.assertEqual("completed_gate_failed", self.manifest["review_status"])

    def test_v4_moves_menu_to_presentation_and_counters_out_of_model_gold(self) -> None:
        self.assertEqual({"menu": 9, "not_menu": 65}, self.manifest["gold_menu_state_counts"])
        self.assertEqual(
            {"moves_or_turns": 2, "score": 32, "time": 4},
            self.manifest["gold_deterministic_cue_counts"],
        )
        forbidden = {"score", "moves_or_turns", "time", "explicit_direction"}
        for fixture in self.corpus["fixtures"]:
            self.assertIn(fixture["gold"]["menu_state"], {"menu", "not_menu"})
            for window in fixture["gold"]["windows"]:
                self.assertNotIn("interaction_role", window)
                self.assertNotIn("accepted_interaction_roles", window)
                kinds = {cue["kind"] for cue in window["expected_cues"]}
                self.assertFalse(kinds & forbidden)

    def test_v4_prompt_states_split_menu_and_sparse_evidence_boundaries(self) -> None:
        prompt = (FIXTURES / "prompt-v4.system.txt").read_text(encoding="utf-8")
        self.assertIn("Classify menu_state once for the complete current presentation", prompt)
        self.assertIn("This includes a split menu", prompt)
        self.assertIn("handled separately by deterministic extraction", prompt)
        self.assertIn("displayed_spatial_direction", prompt)
        self.assertIn("cite only the source_row_ids needed", prompt)

    def test_v4_result_records_component_gains_without_passing(self) -> None:
        result = json.loads((FIXTURES / "RESULTS-v4.json").read_text(encoding="utf-8"))
        self.assertEqual(222, len(result["records"]))
        self.assertEqual(219, result["pooled_metrics"]["valid"])
        self.assertEqual(1.0, result["pooled_metrics"]["deterministic_counters"]["precision"])
        self.assertEqual(1.0, result["pooled_metrics"]["deterministic_counters"]["recall"])
        self.assertGreaterEqual(result["pooled_metrics"]["high_confidence_cue_precision"], 0.95)
        self.assertEqual(0.625, result["pooled_metrics"]["menu_state_recall"])
        self.assertFalse(result["comparison"]["success"])


if __name__ == "__main__":
    unittest.main()
