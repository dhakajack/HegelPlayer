from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest

from hegelplayer.interface_player import (
    ApplicationInterfaceObjectiveTracker,
    InterfaceIntakeTracker,
    InterfaceObjectiveTracker,
    adapt_interface_intake,
    classify_interface_control_operation,
    controls_with_deterministic_operations,
    extract_interface_controls,
    interface_response_schema,
    interface_response_schema_v11,
    interface_response_schema_v12,
    selected_interface_key,
)
from hegelplayer.schemas import SchemaError, validate


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player"


def _presentation(text: str, *, char: bool = True) -> dict:
    return {
        "windows": [{
            "id": 20, "type": "grid", "text": text,
            "left": 0, "top": 0, "width": 80, "height": 10,
            "gridwidth": 80, "gridheight": 10,
        }],
        "changes": [{"id": 20, "text": text}],
        "input_requests": [{"id": 20, "type": "char" if char else "line"}],
    }


class InterfacePlayerTests(unittest.TestCase):
    @staticmethod
    def _unusual_exchange(scenario_name: str, phase: str) -> dict:
        survey = json.loads(
            (FIXTURE_ROOT / "locked-unusual-survey-v1.json").read_text(encoding="utf-8")
        )
        scenario = next(item for item in survey["scenarios"] if item["name"] == scenario_name)
        return next(item for item in scenario["exchanges"] if item["phase"] == phase)

    def test_extracts_split_explicit_controls_and_normalizes_return(self) -> None:
        result = extract_interface_controls(
            " > About\n   Instructions",
            _presentation(
                "Menu\n N = next subject                 Title                 P = previous\n"
                " RETURN = read subject                                      Q = resume game"
            ),
        )
        self.assertEqual("ready", result["readiness"])
        self.assertEqual(
            [("N", "next subject"), ("P", "previous"),
             ("ENTER", "read subject"), ("Q", "resume game")],
            [(item["key"], item["action_text"]) for item in result["controls"]],
        )
        self.assertEqual("About", result["selected_items"][0]["text"])

    def test_any_other_key_excludes_reserved_restore_key(self) -> None:
        result = extract_interface_controls(
            "[Press 'R' to restore; any other key to begin]", _presentation("")
        )
        self.assertEqual(["R", "SPACE"], [item["key"] for item in result["controls"]])
        self.assertEqual("begin", result["controls"][1]["action_text"])

    def test_unlabeled_char_screen_has_deterministic_space_but_partial_menu_does_not(self) -> None:
        continuation = extract_interface_controls("A quotation", _presentation(""))
        self.assertEqual("C1", continuation["deterministic_control_id"])
        self.assertEqual("SPACE", continuation["controls"][0]["key"])
        partial = extract_interface_controls(
            "", _presentation("> About\n  Instructions\n[press BACKSPACE to return]")
        )
        self.assertEqual("partial_bindings", partial["readiness"])
        self.assertIsNone(partial["deterministic_control_id"])
        self.assertEqual(["BACKSPACE"], [item["key"] for item in partial["controls"]])

    def test_bare_explicit_space_prompt_overrides_unrelated_alert_heading(self) -> None:
        presentation = _presentation("Instructions")
        presentation["windows"][0]["lines"] = [{
            "line": 0,
            "content": [{"style": "alert", "text": "Instructions"}],
        }]
        result = adapt_interface_intake("[Please press SPACE.]", presentation)
        self.assertEqual("deterministic", result["status"])
        self.assertEqual("character_continuation", result["family"])
        self.assertEqual("SPACE", result["controls"][0]["key"])
        self.assertEqual(
            "explicit_key_continuation_prompt",
            result["controls"][0]["authority"],
        )
        prose = adapt_interface_intake(
            "In frustration, you press A. Nothing happens.", presentation,
        )
        self.assertEqual("declined", prose["status"])

    def test_terminal_key_prompt_excludes_instructional_key_mentions(self) -> None:
        result = adapt_interface_intake(
            "Whenever text fills the screen, it will wait until you press ENTER or some "
            "other key, so that you can read it.\n\n[Please press SPACE.]",
            _presentation("Getting Started"),
        )
        self.assertEqual("deterministic", result["status"])
        self.assertEqual(["SPACE"], [item["key"] for item in result["controls"]])
        unsupported = extract_interface_controls(
            "Press N next topic.", _presentation(""),
            allow_protocol_continuation=False,
        )
        self.assertEqual([], unsupported["controls"])

    def test_unlabeled_character_request_is_labeled_as_a_fallback(self) -> None:
        result = adapt_interface_intake("A cinematic page.", _presentation(""))
        self.assertEqual("deterministic", result["status"])
        self.assertEqual("unlabeled_character_input_fallback", result["family"])
        self.assertIn("attempt", result["controls"][0]["action_text"])

    def test_word_choice_prompt_accepts_lowercase_but_requires_terminal_row(self) -> None:
        active = adapt_interface_intake(
            "Is this compatible?\nPlease type yes or no.",
            _presentation("", char=False),
        )
        self.assertEqual("ready", active["status"])
        self.assertEqual(["YES", "NO"], [item["key"] for item in active["controls"]])
        incidental = adapt_interface_intake(
            "Type HELP or ABOUT for details.\nYou are standing in a cellar.",
            _presentation("", char=False),
        )
        self.assertEqual("declined", incidental["status"])

    def test_dynamic_schema_and_translation_prevent_invented_keys(self) -> None:
        controls = extract_interface_controls(
            "> About\n  Instructions",
            _presentation("N = Next Q = Quit\nP = Previous ENTER = Select"),
        )["controls"]
        schema = interface_response_schema(controls)
        response = {
            "interface_objective": "Read instructions.",
            "objective_basis": "entry_intent",
            "operation": "move_selection",
            "selected_control_id": "C1",
            "expected_interface_effect": "The highlight will move to the next item.",
        }
        validate(response, schema)
        self.assertEqual("N", selected_interface_key(response, controls))
        with self.assertRaises(SchemaError):
            validate({**response, "selected_control_id": "DOWN"}, schema)

    def test_objective_persists_across_interface_epochs_and_clears_on_gameplay(self) -> None:
        tracker = InterfaceObjectiveTracker()
        state = tracker.observe("interface_lane", {"intent": "Read instructions."})
        self.assertEqual("Read instructions.", state.entry_intent)
        tracker.record({
            "interface_objective": "Read instructions.",
            "operation": "move_selection", "selected_control_id": "C1",
        })
        same = tracker.observe("interface_lane", {"intent": "Move highlight."})
        self.assertIs(state, same)
        self.assertEqual("Read instructions.", same.continued_objective)
        self.assertIsNone(tracker.observe("gameplay_lane", None))
        fresh = tracker.observe("interface_lane", {"intent": "Resume gameplay."})
        self.assertNotEqual(state.session_id, fresh.session_id)
        self.assertEqual("Resume gameplay.", fresh.entry_intent)

    def test_locked_corpus_routes_and_covers_gold_controls_before_calls(self) -> None:
        corpus = json.loads((FIXTURE_ROOT / "locked-corpus-v1.json").read_text(encoding="utf-8"))
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(22, corpus["fixture_count"])
        self.assertEqual(13, manifest["model_path_fixtures"])
        self.assertEqual(6, manifest["deterministic_continuations"])
        self.assertEqual(3, manifest["ordinary_fallbacks"])
        self.assertEqual(4, manifest["constructed_objective_variants"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual("complete_gate_failed", manifest["review_status"])
        prompt = (FIXTURE_ROOT / "INTERFACE-PLAYER-v1.system.txt").read_bytes()
        self.assertEqual(hashlib.sha256(prompt).hexdigest(), manifest["interface_prompt_sha256"])
        for key, name in (
            ("result_repeat_1_sha256", "RESULTS-repeat-1.json"),
            ("result_repeat_2_sha256", "RESULTS-repeat-2.json"),
            ("result_repeat_3_sha256", "RESULTS-repeat-3.json"),
        ):
            self.assertEqual(
                hashlib.sha256((FIXTURE_ROOT / name).read_bytes()).hexdigest(),
                manifest[key],
            )
        for fixture in corpus["fixtures"]:
            controls = fixture["interface_context"]["current_interface"]["controls"]
            if fixture["pathway"] == "interface_player_model":
                self.assertIn(fixture["gold"]["selected_key"], [item["key"] for item in controls])

    def test_v11_schema_has_application_owned_objective_relation(self) -> None:
        controls = [{"control_id": "C1", "key": "N"}]
        schema = interface_response_schema_v11(controls)
        response = {
            "objective_relation": "advances_objective",
            "operation": "move_selection",
            "selected_control_id": "C1",
            "expected_interface_effect": "The highlight will move once.",
        }
        validate(response, schema)
        with self.assertRaises(SchemaError):
            validate({**response, "interface_objective": "Replace the objective."}, schema)

    def test_v11_tracker_does_not_accept_model_objective_replacement(self) -> None:
        tracker = ApplicationInterfaceObjectiveTracker()
        state = tracker.observe("interface_lane", {"intent": "Read the guide."})
        tracker.record({
            "interface_objective": "Read the highlighted topic instead.",
            "operation": "move_selection",
            "selected_control_id": "C1",
        })
        same = tracker.observe("interface_lane", {"intent": "Move once."})
        self.assertIs(state, same)
        self.assertEqual("Read the guide.", same.statement)
        self.assertEqual("persisted_objective", same.source)

    def test_v12_classifies_literal_control_operations(self) -> None:
        cases = {
            "next subject": "move_selection",
            "previous": "move_selection",
            "previous menu": "other",
            "read subject": "select",
            "select": "select",
            "resume game": "exit",
            "Quit Menu": "exit",
            "return": "exit",
            "begin": "start_or_continue",
            "continue": "start_or_continue",
            "answer question": "answer",
            "restore": "other",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, classify_interface_control_operation(text))
        self.assertEqual(
            "start_or_continue",
            classify_interface_control_operation(
                "unlabeled", authority="protocol_continuation_fallback",
            ),
        )

    def test_intake_adapter_recognizes_terminal_numbered_line_choices(self) -> None:
        exchange = self._unusual_exchange("zozzled-numbered-opening", "opening")
        result = adapt_interface_intake(exchange["buffer_output"], exchange["presentation"])
        self.assertEqual("ready", result["status"])
        self.assertEqual("terminal_numbered_line_choices", result["family"])
        self.assertEqual(["1", "2"], [item["key"] for item in result["controls"]])
        self.assertTrue(all(item["input_kind"] == "line" for item in result["controls"]))

    def test_intake_adapter_recognizes_enumerated_words(self) -> None:
        exchange = self._unusual_exchange("beyond-zork-character-setup", "startup_1")
        result = adapt_interface_intake(exchange["buffer_output"], exchange["presentation"])
        self.assertEqual("enumerated_word_line_choices", result["family"])
        self.assertEqual(
            ["BEGIN", "RESTORE", "QUIT"],
            [item["key"] for item in result["controls"]],
        )

    def test_intake_tracker_retains_arrow_bindings_and_updates_styled_selection(self) -> None:
        initial = self._unusual_exchange("beyond-zork-character-setup", "startup_4")
        moved = self._unusual_exchange("beyond-zork-character-setup", "down_1")
        tracker = InterfaceIntakeTracker()
        first = tracker.observe(initial["buffer_output"], initial["presentation"])
        self.assertEqual("styled_arrow_character_menu", first["family"])
        self.assertEqual("Begin using a preset character", first["selected_items"][0]["text"])
        second = tracker.observe(moved["buffer_output"], moved["presentation"])
        self.assertEqual("styled_arrow_character_menu", second["family"])
        self.assertTrue(second["retained_binding_evidence"])
        self.assertEqual("Select a preset character", second["selected_items"][0]["text"])
        self.assertEqual(["UP", "DOWN", "ENTER"], [item["key"] for item in second["controls"]])

    def test_intake_adapter_declines_ordinary_line_input_and_unanchored_style(self) -> None:
        ordinary = _presentation("Kitchen\nScore: 0", char=False)
        result = adapt_interface_intake("A plain room.", ordinary)
        self.assertEqual("declined", result["status"])
        self.assertEqual(["no_conservative_line_choice_pattern"], result["decline_reasons"])
        styled = _presentation("Choice A\nChoice B")
        styled["windows"][0]["lines"] = [{
            "line": 0,
            "content": [{"style": "alert", "text": "Choice A"}],
        }]
        result = adapt_interface_intake("", styled)
        self.assertEqual("declined", result["status"])
        self.assertFalse(result["controls"])

    def test_v12_schema_exposes_only_control_and_effect(self) -> None:
        controls = controls_with_deterministic_operations([
            {"control_id": "C1", "key": "N", "action_text": "next subject"},
            {"control_id": "C2", "key": "ENTER", "action_text": "read subject"},
        ])
        schema = interface_response_schema_v12(controls)
        response = {
            "selected_control_id": "C2",
            "expected_interface_effect": "The highlighted subject will open.",
        }
        validate(response, schema)
        with self.assertRaises(SchemaError):
            validate({**response, "operation": "select"}, schema)
        with self.assertRaises(SchemaError):
            validate({**response, "objective_relation": "completes_objective"}, schema)

    def test_v11_corpus_changes_only_objective_contract_before_calls(self) -> None:
        corpus = json.loads((FIXTURE_ROOT / "locked-corpus-v1.1.json").read_text(encoding="utf-8"))
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.1.json").read_text(encoding="utf-8"))
        self.assertEqual(22, corpus["fixture_count"])
        self.assertEqual(13, manifest["model_path_fixtures"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual(1, manifest["completed_repetitions"])
        self.assertEqual(3, manifest["planned_repetitions"])
        self.assertEqual("early_stopped_gate_failed", manifest["review_status"])
        prompt = (FIXTURE_ROOT / "INTERFACE-PLAYER-v1.1.system.txt").read_bytes()
        self.assertEqual(hashlib.sha256(prompt).hexdigest(), manifest["interface_prompt_sha256"])
        result = (FIXTURE_ROOT / "RESULTS-v1.1-repeat-1.json").read_bytes()
        self.assertEqual(hashlib.sha256(result).hexdigest(), manifest["result_repeat_1_sha256"])
        for fixture in corpus["fixtures"]:
            session = fixture["interface_context"]["interface_session"]
            self.assertIn("current_objective", session)
            self.assertNotIn("entry_intent", session)
            self.assertNotIn("continued_objective", session)
            self.assertNotIn("interface_objective", fixture["gold"])
            operation = fixture["gold"]["operation"]
            if operation is not None:
                self.assertIn(
                    fixture["gold"]["objective_relation"],
                    {"advances_objective", "completes_objective"},
                )

    def test_v12_corpus_has_deterministic_operations_and_locked_result(self) -> None:
        corpus = json.loads((FIXTURE_ROOT / "locked-corpus-v1.2.json").read_text(encoding="utf-8"))
        manifest = json.loads((FIXTURE_ROOT / "manifest-v1.2.json").read_text(encoding="utf-8"))
        self.assertEqual(22, corpus["fixture_count"])
        self.assertEqual(13, manifest["model_path_fixtures"])
        self.assertEqual(6, manifest["deterministic_continuations"])
        self.assertEqual(3, manifest["ordinary_fallbacks"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual(1, manifest["completed_repetitions"])
        self.assertEqual(3, manifest["planned_repetitions"])
        self.assertEqual("early_stopped_gate_failed", manifest["review_status"])
        prompt = (FIXTURE_ROOT / "INTERFACE-PLAYER-v1.2.system.txt").read_bytes()
        self.assertEqual(hashlib.sha256(prompt).hexdigest(), manifest["interface_prompt_sha256"])
        result = (FIXTURE_ROOT / "RESULTS-v1.2-repeat-1.json").read_bytes()
        self.assertEqual(hashlib.sha256(result).hexdigest(), manifest["result_repeat_1_sha256"])
        for fixture in corpus["fixtures"]:
            session = fixture["interface_context"]["interface_session"]
            self.assertIn("current_objective", session)
            self.assertNotIn("objective_relation", fixture["gold"])
            controls = fixture["interface_context"]["current_interface"]["controls"]
            self.assertTrue(all("operation" in item for item in controls))
            if fixture["pathway"] == "interface_player_model":
                selected = [
                    item for item in controls
                    if item["key"] == fixture["gold"]["selected_key"]
                ]
                self.assertEqual(1, len(selected))
                self.assertEqual(
                    fixture["gold"]["deterministic_operation"],
                    selected[0]["operation"],
                )

    def test_v12_expanded_corpus_adds_games_and_marks_ambiguous_choices(self) -> None:
        corpus = json.loads(
            (FIXTURE_ROOT / "locked-corpus-v1.2-expanded.json").read_text(encoding="utf-8")
        )
        manifest = json.loads(
            (FIXTURE_ROOT / "manifest-v1.2-expanded.json").read_text(encoding="utf-8")
        )
        self.assertEqual(25, corpus["fixture_count"])
        self.assertEqual(8, manifest["game_count"])
        self.assertEqual(13, manifest["original_fixture_count"])
        self.assertEqual(12, manifest["new_fixture_count"])
        self.assertEqual(2, manifest["ambiguous_fixture_count"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual(3, manifest["completed_repetitions"])
        self.assertEqual("complete_exploratory", manifest["review_status"])
        for index, expected in enumerate((
            "bc66ec83e02167792b3b263c1dad9bd8b4134264fd15d5ff9933eb17e2a62efd",
            "ffbb1e1bf1d9f7f25486fb4f0cdfd1e6c3e8d84cf4ff1ff7f5f48e4966646594",
            "3263703c7c429e976caefddb9d91671cab4fc5a13ea1dde0a4e8fe71c62f2c9e",
        ), start=1):
            result = (FIXTURE_ROOT / f"RESULTS-v1.2-expanded-repeat-{index}.json").read_bytes()
            self.assertEqual(expected, hashlib.sha256(result).hexdigest())
            self.assertEqual(expected, manifest[f"result_repeat_{index}_sha256"])
        ambiguous = [
            item for item in corpus["fixtures"]
            if item["gold"]["interpretation"] != "clear"
        ]
        self.assertEqual(
            {
                "hoosegow-help-menu--navigate",
                "rover-help-menu--enter_help",
            },
            {item["fixture_id"] for item in ambiguous},
        )
        for fixture in corpus["fixtures"]:
            controls = fixture["interface_context"]["current_interface"]["controls"]
            keys = {item["key"] for item in controls}
            self.assertIn(fixture["gold"]["primary_key"], keys)
            self.assertTrue(set(fixture["gold"]["acceptable_keys"]).issubset(keys))

    def test_unusual_interface_corpus_separates_adapter_from_current_routing(self) -> None:
        corpus = json.loads(
            (FIXTURE_ROOT / "locked-corpus-v1.2-unusual.json").read_text(encoding="utf-8")
        )
        manifest = json.loads(
            (FIXTURE_ROOT / "manifest-v1.2-unusual.json").read_text(encoding="utf-8")
        )
        self.assertEqual(21, corpus["fixture_count"])
        self.assertEqual(10, manifest["line_choice_fixture_count"])
        self.assertEqual(11, manifest["styled_arrow_fixture_count"])
        self.assertEqual(2, manifest["deterministic_continuation_count"])
        self.assertTrue(manifest["model_calls_made"])
        self.assertEqual(3, manifest["completed_repetitions"])
        self.assertEqual("complete_adapter_supported", manifest["review_status"])
        for index, expected in enumerate((
            "5f9b56a356ad7013c708a4a48f6dc84f28cd4772b3e752190eaea5f00f1f176f",
            "9c754f0b4ea90869229173a96e64b9ae71f91bed7edebd65569cefa9d3f5dbfd",
            "1d5ddf610ce0c09549ef05eef1449b6f4f80f2be94c1a999baa323875ff67eaf",
        ), start=1):
            result = (FIXTURE_ROOT / f"RESULTS-v1.2-unusual-repeat-{index}.json").read_bytes()
            self.assertEqual(expected, hashlib.sha256(result).hexdigest())
            self.assertEqual(expected, manifest[f"result_repeat_{index}_sha256"])
        self.assertEqual(len(corpus["fixtures"]), len(corpus["current_system_baseline"]))
        self.assertTrue(all(
            item["current_route"] == "ordinary_player_fallback"
            for item in corpus["current_system_baseline"]
        ))
        self.assertEqual(
            ["SPACE", "SPACE"],
            [item["key"] for item in corpus["deterministic_continuations"]],
        )
        for fixture in corpus["fixtures"]:
            controls = fixture["interface_context"]["current_interface"]["controls"]
            self.assertIn(fixture["gold"]["selected_key"], {item["key"] for item in controls})
            if fixture["source"]["interface_family"] == "styled_arrow_character_menu":
                self.assertEqual(
                    1,
                    len(fixture["interface_context"]["current_interface"]["selected_items"]),
                )


if __name__ == "__main__":
    unittest.main()
