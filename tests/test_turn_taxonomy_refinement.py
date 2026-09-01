from __future__ import annotations

import sys
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchmark_turn_taxonomy_refinement import (  # noqa: E402
    baseline_projection,
    refinement_data,
    trigger_applies,
    validate_refinement,
)
from hegelplayer.schemas import SchemaError  # noqa: E402


def response(**changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema_version": "turn-taxonomy-refinement-v1",
        "classification": "informational",
        "interaction_mode_after": "normal",
        "requested_input": None,
        "rationale": "The object is described.",
    }
    value.update(changes)
    return value


class TurnTaxonomyRefinementTests(unittest.TestCase):
    def test_normal_mode_requires_null_requested_input(self) -> None:
        with self.assertRaisesRegex(SchemaError, "normal mode"):
            validate_refinement(response(requested_input="another command"))

    def test_known_nonnormal_mode_requires_requested_input(self) -> None:
        with self.assertRaisesRegex(SchemaError, "requires requested_input"):
            validate_refinement(response(interaction_mode_after="confirmation"))

    def test_clarification_and_interface_requests_use_distinct_modes(self) -> None:
        validate_refinement(response(
            classification="clarification_requested",
            interaction_mode_after="disambiguation",
            requested_input="which key is intended",
        ))
        validate_refinement(response(
            classification="input_requested",
            interaction_mode_after="text_entry",
            requested_input="player name",
        ))
        with self.assertRaisesRegex(SchemaError, "non-clarification"):
            validate_refinement(response(
                classification="input_requested",
                interaction_mode_after="disambiguation",
                requested_input="which key is intended",
            ))

    def test_completed_action_can_enter_nonnormal_mode(self) -> None:
        validate_refinement(response(
            classification="success",
            interaction_mode_after="continue",
            requested_input="continuation key",
        ))

    def test_refinement_input_marks_candidate_untrusted_and_omits_gold(self) -> None:
        fixture = {
            "current_turn": {"turn_id": 2, "command": "look", "command_kind": "line", "output": "Room"},
            "prior_turn": {"annotation_location_label": "Hall"},
            "expected": {"classification": "informational"},
        }
        annotation = {
            "location_label": "Room",
            "mentioned_objects": [],
            "npcs": [],
            "observations": ["A room is described."],
            "apparent_state_changes": [],
            "outcome": "informational",
            "interaction_mode": "normal",
        }
        data = refinement_data(fixture, annotation)
        self.assertEqual(data["annotation_candidate"]["trust"], "untrusted_derived_annotation")
        self.assertNotIn("expected", str(data))
        self.assertNotIn("gold", str(data))

    def test_trigger_variants_are_explicit(self) -> None:
        parser = {"outcome": "parser_error", "interaction_mode": "normal"}
        success_menu = {"outcome": "success", "interaction_mode": "menu"}
        self.assertTrue(trigger_applies("parser_error", parser))
        self.assertFalse(trigger_applies("parser_error", success_menu))
        self.assertTrue(trigger_applies("parser_or_nonnormal", success_menu))
        self.assertTrue(trigger_applies("nonsuccess", parser))
        self.assertFalse(trigger_applies("nonsuccess", success_menu))

    def test_baseline_projection_does_not_invent_requested_input(self) -> None:
        projected = baseline_projection({"outcome": "terminal", "interaction_mode": "yes_no"})
        self.assertEqual(projected, {
            "classification": "ambiguous",
            "interaction_mode_after": "confirmation",
            "requested_input": None,
        })


if __name__ == "__main__":
    unittest.main()
