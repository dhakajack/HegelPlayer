from __future__ import annotations

from pathlib import Path
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from benchmark_candidate_change_verification import numbered_output_lines, validate_response, verifier_data  # noqa: E402


class CandidateChangeVerificationTests(unittest.TestCase):
    def fixture(self) -> dict:
        return {
            "prior_turn_context": {"location_label": "Attic"},
            "current_turn": {
                "turn_id": 4,
                "command": "north",
                "command_kind": "line",
                "output": "Old Winery\nYou enter a dusty room.",
            },
            "candidate_changes": [
                {"candidate_id": "C1", "claim": "The player is now in the Old Winery."}
            ],
        }

    def test_supported_response_requires_valid_line_ids_and_exact_candidate_order(self) -> None:
        response = {
            "verdicts": [{
                "candidate_id": "C1",
                "verdict": "supported",
                "reason_code": "movement_transition",
                "current_output_line_ids": ["L1"],
                "uses_prior_location_comparison": True,
            }]
        }
        self.assertEqual("supported", validate_response(response, self.fixture())[0]["verdict"])
        response["verdicts"][0]["candidate_id"] = "C2"
        with self.assertRaisesRegex(ValueError, "candidate IDs/order"):
            validate_response(response, self.fixture())

    def test_any_unsupported_verdict_may_have_no_line_ids(self) -> None:
        response = {
            "verdicts": [{
                "candidate_id": "C1",
                "verdict": "unsupported",
                "reason_code": "absent_support",
                "current_output_line_ids": [],
                "uses_prior_location_comparison": False,
            }]
        }
        validate_response(response, self.fixture())
        response["verdicts"][0]["reason_code"] = "description_or_action_only"
        validate_response(response, self.fixture())
        response["verdicts"][0]["reason_code"] = "preexisting_or_unchanged"
        validate_response(response, self.fixture())

    def test_supported_and_uncertain_require_line_ids(self) -> None:
        response = {
            "verdicts": [{
                "candidate_id": "C1",
                "verdict": "supported",
                "reason_code": "explicit_change",
                "current_output_line_ids": [],
                "uses_prior_location_comparison": False,
            }]
        }
        with self.assertRaisesRegex(ValueError, "supported and uncertain"):
            validate_response(response, self.fixture())
        response["verdicts"][0].update({"verdict": "uncertain", "reason_code": "uncertain_evidence"})
        with self.assertRaisesRegex(ValueError, "supported and uncertain"):
            validate_response(response, self.fixture())

    def test_unknown_and_duplicate_line_ids_are_rejected(self) -> None:
        response = {
            "verdicts": [{
                "candidate_id": "C1",
                "verdict": "supported",
                "reason_code": "explicit_change",
                "current_output_line_ids": ["L3"],
                "uses_prior_location_comparison": False,
            }]
        }
        with self.assertRaisesRegex(ValueError, "unknown current_output_line_ids"):
            validate_response(response, self.fixture())
        response["verdicts"][0]["current_output_line_ids"] = ["L2", "L2"]
        with self.assertRaisesRegex(ValueError, "must not contain duplicates"):
            validate_response(response, self.fixture())

    def test_movement_requires_prior_location_comparison(self) -> None:
        response = {
            "verdicts": [{
                "candidate_id": "C1",
                "verdict": "supported",
                "reason_code": "movement_transition",
                "current_output_line_ids": ["L1"],
                "uses_prior_location_comparison": False,
            }]
        }
        with self.assertRaisesRegex(ValueError, "movement_transition requires"):
            validate_response(response, self.fixture())

    def test_numbered_lines_preserve_raw_line_boundaries(self) -> None:
        fixture = self.fixture()
        fixture["current_turn"]["output"] = "You hold the three-\nlegged device.\n\nDone."
        self.assertEqual([
            {"line_id": "L1", "text": "You hold the three-"},
            {"line_id": "L2", "text": "legged device."},
            {"line_id": "L3", "text": ""},
            {"line_id": "L4", "text": "Done."},
        ], numbered_output_lines(fixture))

    def test_verifier_input_withholds_outcome_and_gold(self) -> None:
        data = verifier_data(self.fixture())
        self.assertEqual("Attic", data["prior_turn_context"]["location_label"])
        self.assertEqual("C1", data["candidate_changes"][0]["candidate_id"])
        self.assertEqual("Old Winery", data["current_turn"]["output_lines"][0]["text"])
        self.assertNotIn("output", data["current_turn"])
        self.assertNotIn("expected", data)
        self.assertNotIn("outcome", data["current_turn"])


if __name__ == "__main__":
    unittest.main()
