from __future__ import annotations

import unittest

from hegelplayer.presentation_annotation import (
    bounded_nonbuffer_projection,
    presentation_annotation_input,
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


if __name__ == "__main__":
    unittest.main()
