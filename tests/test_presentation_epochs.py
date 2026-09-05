from __future__ import annotations

import json
from pathlib import Path
import unittest

from hegelplayer.presentation import (
    PresentationEpochTracker, presentation_signature, route_presentation_epoch,
)


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "presentation-menu-survey"


def _presentation(
    location: str,
    generation: int,
    *,
    grid_id: int = 20,
    buffer_id: int = 17,
    input_type: str = "line",
    grid_height: int = 1,
    grid_text: str | None = None,
) -> dict:
    return {
        "generation": generation,
        "windows": [
            {
                "id": grid_id, "type": "grid", "rock": 2,
                "left": 0, "top": 0, "width": 100, "height": grid_height,
                "gridwidth": 100, "gridheight": grid_height,
                "text": grid_text if grid_text is not None else f"{location}  Score: 0",
            },
            {
                "id": buffer_id, "type": "buffer", "rock": 1,
                "left": 0, "top": grid_height, "width": 100,
                "height": 40 - grid_height,
            },
        ],
        "changes": [{"id": buffer_id, "type": "buffer", "text": location}],
        "input_requests": [{"id": buffer_id, "type": input_type, "gen": generation}],
        "flat_text": location,
    }


class PresentationEpochTests(unittest.TestCase):
    def test_router_preserves_candidate_status_without_claiming_menu_truth(self) -> None:
        routed = route_presentation_epoch({
            "epoch_id": "P0002", "classification": "interface_candidate",
        })
        self.assertEqual("interface_lane", routed["lane"])
        self.assertEqual("deterministic_routing_only", routed["authority"])
        self.assertIsNone(routed["semantic_claim"])

    def test_signature_ignores_object_ids_but_uses_rocks_layout_and_input(self) -> None:
        left = presentation_signature(_presentation("Gallery", 1))
        right = presentation_signature(_presentation("Gallery", 2, grid_id=30, buffer_id=31))
        self.assertEqual(left["signature_sha256"], right["signature_sha256"])
        self.assertNotEqual(left["object_ids"], right["object_ids"])

        changed_rock = _presentation("Gallery", 3)
        changed_rock["windows"][0]["rock"] = 99
        self.assertNotEqual(
            left["signature_sha256"],
            presentation_signature(changed_rock)["signature_sha256"],
        )

    def test_modal_help_suspends_and_same_ids_resume_prior_signature(self) -> None:
        survey = json.loads((FIXTURE_ROOT / "locked-survey.json").read_text(encoding="utf-8"))
        anchor = next(item for item in survey["scenarios"] if item["name"].startswith("anchor-"))
        phases = {item["phase"]: item for item in anchor["exchanges"]}
        tracker = PresentationEpochTracker(anchor["game_sha256"])

        normal = tracker.observe(phases["normal_snapshot"]["presentation"])
        menu = tracker.observe(phases["enter_help"]["presentation"])
        menu_calibration = tracker.record_location(
            phases["enter_help"]["presentation"],
            "Things you might like to know",
            comparison_id="menu",
        )
        restored = tracker.observe(phases["restored_snapshot"]["presentation"])

        self.assertEqual("gameplay_candidate", normal["classification"])
        self.assertEqual("interface_candidate", menu["classification"])
        self.assertEqual("suspended_interface_or_unclassified", menu_calibration["status"])
        self.assertEqual(normal["epoch_id"], restored["resumed_from_epoch_id"])
        self.assertTrue(restored["same_object_ids_as_resumed_epoch"])
        self.assertFalse(restored["requires_fresh_location_agreement"])

    def test_violet_inline_help_does_not_split_structural_epoch(self) -> None:
        survey = json.loads((FIXTURE_ROOT / "locked-survey.json").read_text(encoding="utf-8"))
        violet = next(item for item in survey["scenarios"] if item["name"] == "violet-inline-help")
        phases = {item["phase"]: item for item in violet["exchanges"]}
        tracker = PresentationEpochTracker(violet["game_sha256"])
        normal = tracker.observe(phases["normal_snapshot"]["presentation"])
        help_output = tracker.observe(phases["enter_help"]["presentation"])
        self.assertEqual(normal["epoch_id"], help_output["epoch_id"])
        self.assertFalse(help_output["transition"])
        self.assertEqual("gameplay_candidate", help_output["classification"])

    def test_missing_zero_height_grid_is_absent_evidence(self) -> None:
        presentation = _presentation("Gallery", 1, grid_height=0, grid_text="")
        tracker = PresentationEpochTracker("game")
        epoch = tracker.observe(presentation)
        calibration = tracker.record_location(presentation, "Gallery", comparison_id=1)
        self.assertEqual(["buffer"], [
            item["type"] for item in epoch["signature"]["windows"]
        ])
        self.assertEqual("missing_grid_evidence", calibration["status"])

    def test_false_menu_location_match_is_never_compared(self) -> None:
        menu = _presentation(
            "Gallery", 2, input_type="char", grid_height=40,
            grid_text="HELP\nGallery\nN = next topic   Q = resume game",
        )
        menu["windows"] = [menu["windows"][0]]
        menu["input_requests"] = [{"id": 20, "type": "char", "gen": 2}]
        tracker = PresentationEpochTracker("game")
        epoch = tracker.observe(menu)
        result = tracker.record_location(menu, "Gallery", comparison_id=2)
        self.assertEqual("interface_candidate", epoch["classification"])
        self.assertEqual([], result["comparisons"])

    def test_calibration_requires_ten_comparisons_three_transitions_and_95_percent(self) -> None:
        tracker = PresentationEpochTracker("game")
        locations = ["A", "A", "B", "B", "C", "C", "D", "D", "D", "D"]
        final = None
        for generation, location in enumerate(locations, 1):
            presentation = _presentation(location, generation)
            tracker.observe(presentation)
            final = tracker.record_location(
                presentation, location, comparison_id=generation
            )["comparisons"][0]
        assert final is not None
        self.assertEqual(10, final["independent_comparisons"])
        self.assertEqual(3, final["location_transitions"])
        self.assertEqual(1.0, final["agreement_rate"])
        self.assertTrue(final["strong_secondary_evidence"])

    def test_calibration_isolated_by_material_layout_and_conflict_resets_segment(self) -> None:
        tracker = PresentationEpochTracker("game")
        ordinary = _presentation("Gallery", 1)
        tracker.observe(ordinary)
        first = tracker.record_location(ordinary, "Gallery", comparison_id=1)["comparisons"][0]

        changed = _presentation("Gallery", 2, grid_height=3, grid_text="Gallery\nScore: 0")
        tracker.observe(changed)
        separate = tracker.record_location(changed, "Gallery", comparison_id=2)["comparisons"][0]
        self.assertNotEqual(first["source_signature_sha256"], separate["source_signature_sha256"])
        self.assertEqual(1, separate["independent_comparisons"])

        reset = tracker.record_location(
            changed, "Other Room", comparison_id=3, explicit_buffer_conflict=True
        )["comparisons"][0]
        self.assertEqual("reset_after_explicit_buffer_conflict", reset["status"])
        self.assertEqual(2, reset["segment"])
        self.assertEqual(0, reset["independent_comparisons"])

    def test_recreated_ids_require_and_accept_one_fresh_agreement(self) -> None:
        document = json.loads(
            (FIXTURE_ROOT / "synthetic-layout-transitions.json").read_text(encoding="utf-8")
        )
        before, menu, restored = document["cases"][0]["snapshots"]
        tracker = PresentationEpochTracker("game")
        initial = tracker.observe(before)
        tracker.record_location(before, "Gallery", comparison_id=1)
        tracker.observe(menu)
        resumed = tracker.observe(restored)
        self.assertEqual(initial["epoch_id"], resumed["resumed_from_epoch_id"])
        self.assertTrue(resumed["requires_fresh_location_agreement"])
        comparison = tracker.record_location(
            restored, "Gallery", comparison_id=3
        )["comparisons"][0]
        self.assertTrue(comparison["fresh_reassociation_confirmed"])
        self.assertFalse(comparison["provisional_reassociation"])


if __name__ == "__main__":
    unittest.main()
