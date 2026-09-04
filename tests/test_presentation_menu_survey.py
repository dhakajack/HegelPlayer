from __future__ import annotations

import json
from pathlib import Path
import unittest


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "presentation-menu-survey"


def _window_signature(exchange):
    return [
        (window.get("type"), window.get("rock"), window.get("top"), window.get("height"))
        for window in exchange["presentation"]["windows"]
    ]


class PresentationMenuSurveyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.survey = json.loads((FIXTURE_ROOT / "locked-survey.json").read_text(encoding="utf-8"))

    def test_locked_survey_covers_six_scenarios_and_both_vms(self) -> None:
        scenarios = self.survey["scenarios"]
        self.assertEqual(6, len(scenarios))
        self.assertEqual({"zmachine", "glulx"}, {item["vm"] for item in scenarios})
        self.assertTrue(all(len(item["game_sha256"]) == 64 for item in scenarios))

    def test_modal_menus_expand_grid_switch_input_and_restore_signature(self) -> None:
        modal = [item for item in self.survey["scenarios"] if item["name"] != "violet-inline-help"]
        self.assertEqual(5, len(modal))
        for scenario in modal:
            phases = {item["phase"]: item for item in scenario["exchanges"]}
            normal = phases["normal_snapshot"]
            help_menu = phases["enter_help"]
            restored = phases["restored_snapshot"]
            self.assertEqual("line_input", normal["ready_reason"])
            self.assertEqual("char_input", help_menu["ready_reason"])
            self.assertEqual("line_input", restored["ready_reason"])
            self.assertEqual(_window_signature(normal), _window_signature(restored))
            self.assertGreater(
                help_menu["presentation"]["windows"][0]["height"],
                normal["presentation"]["windows"][0]["height"],
            )
            self.assertEqual("grid", help_menu["projection"]["windows"][0]["type"])
            self.assertIn("navigate", phases)
            self.assertIn("exit_help", phases)

    def test_anchor_observes_temporary_status_absence_without_new_window_ids(self) -> None:
        anchor = next(
            item for item in self.survey["scenarios"]
            if item["name"] == "anchor-startup-and-help-menu"
        )
        phases = {item["phase"]: item for item in anchor["exchanges"]}
        absent = phases["startup_1"]
        grid = next(item for item in absent["presentation"]["windows"] if item["type"] == "grid")
        self.assertEqual(0, grid["height"])
        self.assertEqual(["buffer"], [item["type"] for item in absent["projection"]["windows"]])
        normal_ids = {item["id"] for item in phases["normal_snapshot"]["presentation"]["windows"]}
        help_ids = {item["id"] for item in phases["enter_help"]["presentation"]["windows"]}
        self.assertEqual(normal_ids, help_ids)

    def test_violet_help_is_inline_and_does_not_change_layout_or_input_kind(self) -> None:
        violet = next(
            item for item in self.survey["scenarios"] if item["name"] == "violet-inline-help"
        )
        phases = {item["phase"]: item for item in violet["exchanges"]}
        normal = phases["normal_snapshot"]
        help_text = phases["enter_help"]
        self.assertEqual("line_input", help_text["ready_reason"])
        self.assertEqual(_window_signature(normal), _window_signature(help_text))
        self.assertIn("type ABOUT", help_text["buffer_output"])

    def test_synthetic_fixture_covers_recreated_equivalent_gameplay_windows(self) -> None:
        document = json.loads(
            (FIXTURE_ROOT / "synthetic-layout-transitions.json").read_text(encoding="utf-8")
        )
        snapshots = document["cases"][0]["snapshots"]
        before, help_menu, restored = snapshots
        self.assertTrue(set(item["id"] for item in before["windows"]).isdisjoint(
            item["id"] for item in restored["windows"]
        ))
        self.assertEqual(
            [(item["type"], item["rock"], item["top"], item["height"]) for item in before["windows"]],
            [(item["type"], item["rock"], item["top"], item["height"]) for item in restored["windows"]],
        )
        self.assertEqual(["grid"], [item["type"] for item in help_menu["windows"]])


if __name__ == "__main__":
    unittest.main()
