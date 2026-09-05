from __future__ import annotations

import unittest

from hegelplayer.presentation_annotation import (
    bounded_nonbuffer_projection,
    extract_deterministic_presentation_counters,
    presentation_annotation_input,
    presentation_annotation_schema,
    validate_presentation_annotation,
)
from hegelplayer.schemas import SchemaError


def presentation() -> dict:
    return {
        "windows": [
            {
                "id": 3, "type": "grid", "rock": 2, "top": 0, "left": 0,
                "width": 80, "height": 2, "gridheight": 2,
                "text": "Gallery   Score: 4\nMoves: 12",
            },
            {"id": 4, "type": "buffer", "rock": 1, "top": 2, "left": 0, "width": 80, "height": 22},
        ],
        "changes": [{"id": 3, "type": "grid", "text": "Gallery Score: 4\nMoves: 12"}],
        "input_requests": [{"id": 4, "type": "line", "gen": 1}],
    }


class PresentationAnnotationTests(unittest.TestCase):
    def test_projection_excludes_buffer_and_truncates_only_between_rows(self) -> None:
        complete = bounded_nonbuffer_projection(presentation(), max_characters=100)
        self.assertEqual([3], [item["id"] for item in complete["windows"]])
        self.assertEqual(["W3R1", "W3R2"], [
            row["row_id"] for row in complete["windows"][0]["rows"]
        ])
        bounded = bounded_nonbuffer_projection(presentation(), max_characters=18)
        self.assertEqual(["W3R1"], [row["row_id"] for row in bounded["windows"][0]["rows"]])
        self.assertTrue(bounded["truncated"])
        self.assertEqual(1, bounded["omitted_rows"])

    def test_input_marks_epoch_as_provisional_and_annotation_as_derived(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        data = presentation_annotation_input(
            projection=projection,
            epoch={"epoch_id": "P0001", "classification": "gameplay_candidate"},
            command="look", command_kind="line", buffer_output="Gallery",
            effective_annotation={"location_label": "Gallery"},
        )
        self.assertEqual(
            "provisional_structural_context_not_semantic_truth",
            data["application_control"]["epoch_metadata_is"],
        )
        annotation = data["untrusted_game_context"]["effective_turn_annotation"]
        self.assertEqual("derived_context_without_presentation_authority", annotation["trust"])

    def test_v2_input_uses_clear_prompt_facing_display_name(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        data = presentation_annotation_input(
            projection=projection,
            epoch={"epoch_id": "P0001", "classification": "gameplay_candidate"},
            command="look", command_kind="line", buffer_output="Gallery",
            effective_annotation={"location_label": "Gallery"}, contract_version="v2",
        )
        context = data["untrusted_game_context"]
        self.assertIn("current_nonbuffer_window_display", context)
        self.assertNotIn("current_nonbuffer_projection", context)
        self.assertEqual(
            "presentation-annotation-v2",
            presentation_annotation_schema("v2")["schema"]["properties"]["schema_version"]["const"],
        )

    def test_validator_accepts_grounded_cues_and_rejects_wrong_rows_or_paraphrase(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        value = {
            "schema_version": "presentation-annotation-v1",
            "windows": [{
                "window_id": 3, "primary_window_role": "status", "confidence": "high",
                "cues": [
                    {"kind": "displayed_location_candidate", "value": "Gallery", "source_row_ids": ["W3R1"]},
                    {"kind": "moves_or_turns", "value": "12", "source_row_ids": ["W3R2"]},
                ],
            }],
        }
        self.assertEqual(1, len(validate_presentation_annotation(value, projection)))
        value["windows"][0]["cues"][0]["source_row_ids"] = ["W4R1"]
        with self.assertRaises(SchemaError):
            validate_presentation_annotation(value, projection)
        value["windows"][0]["cues"][0].update(
            {"source_row_ids": ["W3R1"], "value": "art gallery"}
        )
        with self.assertRaises(SchemaError):
            validate_presentation_annotation(value, projection)

    def test_validator_requires_exact_window_coverage_and_order(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        with self.assertRaises(SchemaError):
            validate_presentation_annotation(
                {"schema_version": "presentation-annotation-v1", "windows": []}, projection
            )

    def test_v2_validator_accepts_multiple_kinds_but_only_one_cue_per_kind(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        value = {
            "schema_version": "presentation-annotation-v2",
            "windows": [{
                "window_id": 3, "primary_window_role": "game_status", "confidence": "high",
                "cues": [
                    {"kind": "displayed_location_candidate", "value": "Gallery", "source_row_ids": ["W3R1"]},
                    {"kind": "score", "value": "4", "source_row_ids": ["W3R1"]},
                    {"kind": "moves_or_turns", "value": "12", "source_row_ids": ["W3R2"]},
                ],
            }],
        }
        self.assertEqual(3, len(validate_presentation_annotation(value, projection)[0]["cues"]))
        value["windows"][0]["cues"].append(
            {"kind": "score", "value": "Score: 4", "source_row_ids": ["W3R1"]}
        )
        with self.assertRaises(SchemaError):
            validate_presentation_annotation(value, projection)

    def test_v2_validator_allows_multiple_explicit_directions(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        projection["windows"][0]["rows"][0]["text"] = "Gallery N E"
        value = {
            "schema_version": "presentation-annotation-v2",
            "windows": [{
                "window_id": 3, "primary_window_role": "spatial_display", "confidence": "high",
                "cues": [
                    {"kind": "explicit_direction", "value": "N", "source_row_ids": ["W3R1"]},
                    {"kind": "explicit_direction", "value": "E", "source_row_ids": ["W3R1"]},
                ],
            }],
        }
        self.assertEqual(2, len(validate_presentation_annotation(value, projection)[0]["cues"]))

    def test_v3_separates_roles_and_requires_cue_level_confidence_and_relation(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        value = {
            "schema_version": "presentation-annotation-v3",
            "windows": [{
                "window_id": 3,
                "interaction_role": "passive_display",
                "interaction_confidence": "high",
                "content_domain": "game_status",
                "content_confidence": "high",
                "cues": [
                    {
                        "kind": "displayed_location_candidate", "value": "Gallery",
                        "confidence": "medium", "context_relation": "consistent",
                        "source_row_ids": ["W3R1"],
                    },
                    {
                        "kind": "score", "value": "4", "confidence": "high",
                        "context_relation": "not_applicable", "source_row_ids": ["W3R1"],
                    },
                ],
            }],
        }
        self.assertEqual(2, len(validate_presentation_annotation(value, projection)[0]["cues"]))
        value["windows"][0]["cues"][1]["context_relation"] = "consistent"
        with self.assertRaises(SchemaError):
            validate_presentation_annotation(value, projection)

    def test_v3_location_relation_cannot_be_not_applicable(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        value = {
            "schema_version": "presentation-annotation-v3",
            "windows": [{
                "window_id": 3,
                "interaction_role": "passive_display", "interaction_confidence": "high",
                "content_domain": "game_status", "content_confidence": "high",
                "cues": [{
                    "kind": "displayed_location_candidate", "value": "Gallery",
                    "confidence": "high", "context_relation": "not_applicable",
                    "source_row_ids": ["W3R1"],
                }],
            }],
        }
        with self.assertRaises(SchemaError):
            validate_presentation_annotation(value, projection)

    def test_v4_uses_presentation_menu_state_and_reduced_window_contract(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        value = {
            "schema_version": "presentation-annotation-v4",
            "menu_state": "not_menu",
            "windows": [{
                "window_id": 3,
                "content_domain": "game_status",
                "cues": [{
                    "kind": "displayed_location_candidate", "value": "Gallery",
                    "confidence": "high", "context_relation": "consistent",
                    "source_row_ids": ["W3R1"],
                }],
            }],
        }
        self.assertEqual(1, len(validate_presentation_annotation(value, projection)))
        self.assertNotIn("interaction_confidence", value["windows"][0])
        self.assertEqual(
            "presentation-annotation-v4",
            presentation_annotation_schema("v4")["schema"]["properties"]["schema_version"]["const"],
        )

    def test_deterministic_counters_require_recognized_labels_or_day_forms(self) -> None:
        projection = bounded_nonbuffer_projection(presentation())
        projection["windows"][0]["rows"].extend([
            {"row_id": "W3R3", "text": "Rooms visited: 5/31"},
            {"row_id": "W3R4", "text": "Time remaining: 12 minutes"},
            {"row_id": "W3R5", "text": "* THE FIRST DAY *"},
        ])
        extracted = extract_deterministic_presentation_counters(projection)
        self.assertEqual(
            [
                ("score", "4", "W3R1"),
                ("moves_or_turns", "12", "W3R2"),
                ("time", "12 minutes", "W3R4"),
                ("time", "THE FIRST DAY", "W3R5"),
            ],
            [(item["kind"], item["value"], item["source_row_ids"][0]) for item in extracted],
        )


if __name__ == "__main__":
    unittest.main()
