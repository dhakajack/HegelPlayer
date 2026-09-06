from __future__ import annotations

import unittest

from hegelplayer.context import ContextBuilder
from hegelplayer.presentation import PresentationEpochTracker
from hegelplayer.presentation_context import compact_interface_display, compact_interface_text_block
from hegelplayer.store import TurnRecord, sha256_text


def _turn(turn_id: int, presentation=None) -> TurnRecord:
    output = f"buffer output {turn_id}"
    return TurnRecord(
        turn_id=turn_id,
        command="look",
        command_kind="line",
        output=output,
        output_sha256=sha256_text(output),
        timestamp_utc=f"t{turn_id}",
        presentation=presentation,
    )


def _presentation(*, grid_text: str = "Atrium  Score: 7  Turns: 12") -> dict:
    return {
        "windows": [
            {
                "id": 2, "type": "buffer", "rock": 20,
                "left": 0, "top": 1, "width": 80, "height": 23,
            },
            {
                "id": 1, "type": "grid", "rock": 10, "text": grid_text,
                "left": 0, "top": 0, "width": 80, "height": 1,
                "gridwidth": 80, "gridheight": 1,
            },
        ],
        "changes": [{"id": 1, "text": grid_text}, {"id": 2, "text": "buffer output 1"}],
        "input_requests": [{"id": 2, "type": "line", "maxlen": 120}],
    }


class CurrentPresentationContextTests(unittest.TestCase):
    def test_off_mode_preserves_context_shape_and_excludes_all_presentations(self) -> None:
        presentation = _presentation()
        turns = [_turn(0, presentation), _turn(1, presentation)]
        context = ContextBuilder(2).build(
            turns=turns, retrieved=[], hypotheses=[], previous_decision=None,
        )
        self.assertNotIn("current_presentation", context)
        self.assertNotIn("presentation", context["current_turn"])
        self.assertNotIn("presentation", context["immediate_history"][0])

    def test_current_mode_adds_exact_nonbuffer_rows_routing_and_counters(self) -> None:
        presentation = _presentation()
        epoch = PresentationEpochTracker("game").observe(presentation)
        context = ContextBuilder(2, presentation_mode="current").build(
            turns=[_turn(1, presentation)], retrieved=[], hypotheses=[], previous_decision=None,
            presentation_epoch=epoch,
        )
        current = context["current_presentation"]
        display = current["nonbuffer_display"]
        self.assertEqual("exact_current_game_display_evidence", current["authority"])
        self.assertEqual("gameplay_lane", current["routing"]["lane"])
        self.assertEqual(None, current["routing"]["semantic_claim"])
        self.assertEqual([1], [window["id"] for window in display["windows"]])
        self.assertEqual("W1R1", display["windows"][0]["rows"][0]["row_id"])
        self.assertNotIn("buffer output", str(display))
        self.assertEqual(
            [("score", "7"), ("moves_or_turns", "12")],
            [(item["kind"], item["value"]) for item in current["deterministic_display_fields"]],
        )
        self.assertEqual("line", context["interpreter_input_requirement"]["kind"])

    def test_truncates_only_between_rows_and_reports_omissions(self) -> None:
        presentation = _presentation(grid_text="alpha\nbeta beta\ngamma")
        context = ContextBuilder(
            0, presentation_mode="current", presentation_max_characters=10,
        ).build(
            turns=[_turn(0, presentation)], retrieved=[], hypotheses=[], previous_decision=None,
        )
        display = context["current_presentation"]["nonbuffer_display"]
        self.assertEqual(["alpha"], [row["text"] for row in display["windows"][0]["rows"]])
        self.assertEqual(5, display["characters_included"])
        self.assertTrue(display["truncated"])
        self.assertEqual(2, display["omitted_rows"])

    def test_character_input_routes_to_interface_without_claiming_menu(self) -> None:
        presentation = _presentation(grid_text="Press SPACE to continue")
        presentation["input_requests"] = [{"id": 1, "type": "char"}]
        epoch = PresentationEpochTracker("game").observe(presentation)
        context = ContextBuilder(0, presentation_mode="current").build(
            turns=[_turn(0, presentation)], retrieved=[], hypotheses=[], previous_decision=None,
            presentation_epoch=epoch,
        )
        current = context["current_presentation"]
        self.assertEqual("interface_lane", current["routing"]["lane"])
        self.assertIsNone(current["routing"]["semantic_claim"])
        self.assertTrue(current["nonbuffer_display"]["windows"][0]["input_requested"])

    def test_current_mode_omits_field_when_no_nonbuffer_rows_exist(self) -> None:
        presentation = _presentation()
        presentation["windows"] = [presentation["windows"][0]]
        presentation["changes"] = [{"id": 2, "text": "buffer output 0"}]
        context = ContextBuilder(0, presentation_mode="current").build(
            turns=[_turn(0, presentation)], retrieved=[], hypotheses=[], previous_decision=None,
        )
        self.assertNotIn("current_presentation", context)
        self.assertEqual("line", context["interpreter_input_requirement"]["kind"])

    def test_locked_evaluation_corpus_is_bounded_and_excludes_history_projection(self) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        corpus = json.loads(
            (root / "fixtures/current-presentation-decisions/locked-corpus-v1.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(48, corpus["fixture_count"])
        self.assertEqual(40, sum(
            fixture["source"]["kind"] == "recorded_run" for fixture in corpus["fixtures"]
        ))
        self.assertEqual(8, sum(
            fixture["source"]["kind"] == "locked_menu_survey" for fixture in corpus["fixtures"]
        ))
        for fixture in corpus["fixtures"]:
            treatment = fixture["treatment_context"]
            current = treatment["current_presentation"]
            display = current["nonbuffer_display"]
            self.assertLessEqual(display["characters_included"], 1000)
            self.assertNotIn("current_presentation", str(treatment["immediate_history"]))
            self.assertNotIn("current_presentation", str(treatment["retrieved_history"]))

    def test_compact_interface_display_flattens_nonempty_rows_without_semantics(self) -> None:
        display = compact_interface_display(
            _presentation(grid_text="Instructions\n\nN = Next  ENTER = Select"),
            max_characters=100,
        )
        self.assertIsNotNone(display)
        self.assertEqual(
            ["Instructions", "N = Next ENTER = Select"],
            [row["text"] for row in display["rows"]],
        )
        self.assertEqual(["W1R1", "W1R3"], [row["row_id"] for row in display["rows"]])
        self.assertNotIn("routing", display)
        self.assertNotIn("geometry", str(display))

    def test_compact_interface_text_block_preserves_rows_without_json_keys(self) -> None:
        block = compact_interface_text_block(
            _presentation(grid_text="Instructions\n\nN = Next  ENTER = Select"),
            max_characters=100,
        )
        self.assertEqual(
            "W1R1 | Instructions\nW1R3 | N = Next ENTER = Select",
            block,
        )
        self.assertNotIn("window_id", block)
        self.assertNotIn("row_id", block)

    def test_compact_interface_text_block_marks_complete_row_omissions(self) -> None:
        block = compact_interface_text_block(
            _presentation(grid_text="alpha\nbeta beta\ngamma"),
            max_characters=10,
        )
        self.assertEqual(
            "W1R1 | alpha\n[application omitted 2 additional rows]",
            block,
        )


if __name__ == "__main__":
    unittest.main()
