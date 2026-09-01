from __future__ import annotations

from pathlib import Path
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from benchmark_parser_error_binary import (  # noqa: E402
    apply_classification,
    resolver_data,
    should_invoke,
    validate_resolver_response,
)


class ParserErrorBinaryTests(unittest.TestCase):
    def fixture(self) -> dict:
        return {
            "prior_turn": {
                "turn_id": 4,
                "command": "look",
                "output": "Attic\nA dusty room.",
                "annotation_location_label": "Attic",
            },
            "current_turn": {
                "turn_id": 5,
                "command": "take zephyr",
                "command_kind": "line",
                "output": "You can't see any such thing.",
            },
        }

    def test_only_nonsuccess_annotations_trigger_resolver(self) -> None:
        self.assertFalse(should_invoke({"outcome": "success"}))
        for outcome in ("parser_error", "blocked", "no_effect", "informational"):
            self.assertTrue(should_invoke({"outcome": outcome}))

    def test_resolver_receives_raw_turns_and_prior_location_but_no_annotation_conclusion(self) -> None:
        data = resolver_data(self.fixture())
        self.assertEqual("Attic", data["previous_turn"]["annotated_location_label"])
        self.assertEqual("look", data["previous_turn"]["command"])
        self.assertEqual("take zephyr", data["current_turn"]["command"])
        self.assertNotIn("annotation", data)
        self.assertNotIn("outcome", data["current_turn"])

    def test_response_contract_is_binary(self) -> None:
        self.assertEqual(
            "parser_error",
            validate_resolver_response({"classification": "parser_error"}),
        )
        self.assertEqual(
            "no_parser_error",
            validate_resolver_response({"classification": "no_parser_error"}),
        )
        with self.assertRaisesRegex(ValueError, "classification"):
            validate_resolver_response({"classification": "uncertain"})

    def test_parser_error_overrides_only_outcome(self) -> None:
        annotation = {"outcome": "no_effect", "location_label": "Attic", "observations": ["dust"]}
        changed = apply_classification(annotation, "parser_error")
        self.assertEqual("parser_error", changed["outcome"])
        self.assertEqual("Attic", changed["location_label"])
        self.assertEqual(["dust"], changed["observations"])
        self.assertEqual(annotation, apply_classification(annotation, "no_parser_error"))
        self.assertEqual("no_effect", annotation["outcome"])

        original_error = {"outcome": "parser_error", "observations": []}
        self.assertEqual(
            "parser_error",
            apply_classification(original_error, "no_parser_error")["outcome"],
        )


if __name__ == "__main__":
    unittest.main()
