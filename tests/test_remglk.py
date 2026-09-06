from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hegelplayer.config import InterpreterConfig
from hegelplayer.interpreter import InterpreterError, InterpreterInput
from hegelplayer.remglk import (
    RemGlkFramer,
    RemGlkSession,
    RemGlkState,
    location_window_comparisons,
    project_presentation,
    render_presentation,
    story_vm,
    window_context_for_annotation,
)


OPENING = {
    "type": "update",
    "gen": 1,
    "windows": [
        {
            "id": 25,
            "type": "grid",
            "rock": 202,
            "gridwidth": 80,
            "gridheight": 1,
            "left": 0,
            "top": 0,
            "width": 80,
            "height": 1,
        },
        {
            "id": 22,
            "type": "buffer",
            "rock": 201,
            "left": 0,
            "top": 1,
            "width": 80,
            "height": 23,
        },
    ],
    "content": [
        {
            "id": 25,
            "lines": [{
                "line": 0,
                "content": [{"style": "normal", "text": " Gallery   Score: 0 Moves: 1 "}],
            }],
        },
        {
            "id": 22,
            "clear": True,
            "text": [
                {"content": [{"style": "header", "text": "A SMALL GAME"}]},
                {},
                {"content": [{"style": "normal", "text": "You are in a gallery."}]},
                {"content": [{"style": "normal", "text": ">"}]},
            ],
        },
    ],
    "input": [{"id": 22, "gen": 1, "type": "line", "maxlen": 256}],
}


class RemGlkProtocolTests(unittest.TestCase):
    def test_projection_is_screen_ordered_bounded_and_does_not_mutate_canonical_data(self) -> None:
        presentation = {
            "windows": [
                {"id": 2, "type": "buffer", "top": 2, "left": 0, "width": 80, "height": 20},
                {"id": 1, "type": "grid", "top": 0, "left": 0, "width": 80, "height": 2,
                 "text": "  Gallery   Score: 0  \n\n  Moves: 1  "},
                {"id": 5, "type": "grid", "top": 0, "left": 0, "height": 1, "text": "Tied"},
                {"id": 3, "type": "grid", "text": "Unpositioned menu"},
                {"id": 4, "type": "grid", "top": 1, "height": 0, "gridheight": 0, "text": "Hidden"},
                {"id": 6, "type": "grid", "top": 1, "height": 1, "text": "   "},
            ],
            "changes": [
                {"id": 1, "type": "grid", "text": "Gallery Score: 0"},
                {"id": 2, "type": "buffer", "text": "You are in a gallery."},
            ],
            "input_requests": [{"id": 2, "type": "line", "gen": 1}],
            "flat_text": "You are in a gallery.",
        }
        before = json.dumps(presentation, sort_keys=True)
        projection = project_presentation(presentation, presentation["flat_text"])
        self.assertEqual([1, 5, 2, 3], [item["id"] for item in projection["windows"]])
        self.assertEqual(
            ["Gallery Score: 0", "", "Moves: 1"],
            [row["text"] for row in projection["windows"][0]["rows"]],
        )
        self.assertTrue(projection["windows"][0]["changed"])
        self.assertFalse(projection["windows"][1]["changed"])
        self.assertTrue(projection["windows"][2]["input_requested"])
        self.assertEqual("game_display_text_projection", projection["evidence_kind"])
        self.assertEqual("exact_game_display", projection["source_evidence"])
        rendered = render_presentation(presentation, presentation["flat_text"])
        self.assertLess(rendered.index("WINDOW 1"), rendered.index("WINDOW 5"))
        self.assertLess(rendered.index("WINDOW 5"), rendered.index("WINDOW 2"))
        self.assertLess(rendered.index("WINDOW 2"), rendered.index("WINDOW 3"))
        bounded = render_presentation(presentation, presentation["flat_text"], max_characters=150)
        self.assertIn("game display truncated for terminal", bounded)
        self.assertTrue(bounded.endswith("line input in window 2"))
        self.assertLessEqual(len(bounded), 150)
        self.assertEqual(before, json.dumps(presentation, sort_keys=True))

    def test_story_suffix_routing_is_explicit(self) -> None:
        self.assertEqual("zmachine", story_vm(Path("game.z5")))
        self.assertEqual("zmachine", story_vm(Path("game.zblorb")))
        self.assertEqual("glulx", story_vm(Path("game.ulx")))
        self.assertEqual("glulx", story_vm(Path("game.gblorb")))
        with self.assertRaisesRegex(InterpreterError, "ambiguous"):
            story_vm(Path("game.blorb"))
        with self.assertRaisesRegex(InterpreterError, "unsupported"):
            story_vm(Path("game.t3"))

    def test_framer_decodes_fragmented_utf8_and_multiple_updates(self) -> None:
        framer = RemGlkFramer()
        first = '{"type":"update","gen":1,"debugoutput":["café"]}\n\n'.encode()
        second = b'{"type":"update","gen":2,"exit":true}\r\n\r\n'
        self.assertEqual([], framer.feed(first[:17]))
        updates = framer.feed(first[17:] + second)
        self.assertEqual([1, 2], [item["gen"] for item in updates])
        self.assertEqual("café", updates[0]["debugoutput"][0])
        self.assertTrue(updates[1]["exit"])
        with self.assertRaisesRegex(InterpreterError, "invalid RemGlk JSON"):
            RemGlkFramer().feed(b"{bad}\n\n")

    def test_state_reduces_grid_and_buffer_updates_without_flattening_status(self) -> None:
        state = RemGlkState()
        first = state.apply(OPENING)
        self.assertEqual("A SMALL GAME\n\nYou are in a gallery.", first["flat_text"])
        self.assertEqual(" Gallery   Score: 0 Moves: 1", first["windows"][0]["text"])
        self.assertEqual("line", first["input_requests"][0]["type"])

        second = state.apply({
            "type": "update",
            "gen": 2,
            "content": [
                {
                    "id": 22,
                    "text": [
                        {"append": True, "content": [{"style": "input", "text": "north"}]},
                        {"content": [{"style": "normal", "text": "You enter the observatory."}]},
                        {"content": [{"style": "normal", "text": ">"}]},
                    ],
                },
                {
                    "id": 25,
                    "lines": [{
                        "line": 0,
                        "content": [{"style": "normal", "text": " Observatory Score: 0 Moves: 2"}],
                    }],
                },
            ],
            "input": [{"id": 22, "gen": 2, "type": "char"}],
        })
        self.assertEqual("You enter the observatory.", second["flat_text"])
        self.assertIn("north", state.windows[22].text())
        self.assertEqual(" Observatory Score: 0 Moves: 2", second["windows"][0]["text"])
        self.assertEqual("char", second["input_requests"][0]["type"])

    def test_windows_array_replaces_visible_set_and_generation_cannot_regress(self) -> None:
        state = RemGlkState()
        state.apply(OPENING)
        result = state.apply({"type": "update", "gen": 2, "windows": [], "input": [], "exit": True})
        self.assertEqual([], result["windows"])
        with self.assertRaisesRegex(InterpreterError, "generation"):
            state.apply({"type": "update", "gen": 1, "exit": True})

    def test_grid_resize_discards_rows_outside_the_new_geometry(self) -> None:
        state = RemGlkState()
        state.apply({
            "type": "update",
            "gen": 1,
            "windows": [{
                "id": 4, "type": "grid", "rock": 2, "gridwidth": 80, "gridheight": 3,
                "left": 0, "top": 0, "width": 80, "height": 3,
            }],
            "content": [{
                "id": 4,
                "lines": [
                    {"line": 0, "content": [{"text": "New status"}]},
                    {"line": 1, "content": [{"text": "Old quote line one"}]},
                    {"line": 2, "content": [{"text": "Old quote line two"}]},
                ],
            }],
            "input": [{"id": 4, "gen": 1, "type": "char"}],
        })
        result = state.apply({
            "type": "update",
            "gen": 2,
            "windows": [{
                "id": 4, "type": "grid", "rock": 2, "gridwidth": 80, "gridheight": 1,
                "left": 0, "top": 0, "width": 80, "height": 1,
            }],
            "content": [{
                "id": 4,
                "lines": [{"line": 0, "content": [{"text": "Current room"}]}],
            }],
            "input": [],
            "exit": True,
        })
        self.assertEqual("Current room", result["windows"][0]["text"])

    def test_location_comparison_is_grid_only_and_nonfuzzy(self) -> None:
        presentation = RemGlkState().apply(OPENING)
        matches = location_window_comparisons(presentation, "Gallery")
        self.assertEqual(1, len(matches))
        self.assertTrue(matches[0]["whole_label_contained"])
        self.assertFalse(
            location_window_comparisons(presentation, "Galley")[0]["whole_label_contained"]
        )
        context = window_context_for_annotation(presentation)
        self.assertEqual("untrusted_game_presentation", context["trust"])
        self.assertIn("must not override", context["guidance"])
        self.assertEqual({"grid", "buffer"}, {item["type"] for item in context["windows"]})

        empty_grid = {
            "windows": [{
                "id": 9, "type": "grid", "gridheight": 0, "height": 0,
                "text": "",
            }],
        }
        self.assertEqual([], location_window_comparisons(empty_grid, "Gallery"))

    def test_exact_outbound_wire_json_is_attached_to_the_resulting_exchange(self) -> None:
        session = RemGlkSession(InterpreterConfig())
        stream = io.BytesIO()
        session._process = SimpleNamespace(stdin=stream)
        event = {"type": "char", "gen": 1, "window": 22, "value": " "}
        session._write_event(event)
        self.assertEqual(b'{"type":"char","gen":1,"window":22,"value":" "}\n', stream.getvalue())
        self.assertEqual(event, session.last_outbound_protocol_events[0]["event"])

        with patch.object(session, "is_alive", return_value=False):
            output = session._consume_update({
                "type": "update", "gen": 1, "windows": [], "input": [], "exit": True,
            })
        retained = output.presentation["outbound_protocol_events"]
        self.assertEqual(event, retained[0]["event"])
        self.assertEqual('{"type":"char","gen":1,"window":22,"value":" "}', retained[0]["wire_json"])
        self.assertEqual([], session.last_outbound_protocol_events)

    def test_session_binds_validated_input_to_the_exact_request(self) -> None:
        session = RemGlkSession(InterpreterConfig())
        followup = {
            "type": "update",
            "gen": 2,
            "content": [{
                "id": 22,
                "text": [{"content": [{"style": "normal", "text": "Continued."}]}],
            }],
            "input": [{"id": 22, "gen": 2, "type": "line", "maxlen": 20}],
        }
        sent = []
        with (
            patch.object(session, "is_alive", return_value=True),
            patch.object(session, "_write_event", side_effect=lambda value: sent.append(value)),
            patch.object(session, "_read_update", return_value=followup),
        ):
            opening = session._consume_update(dict(OPENING))
            session._opened = True
            result = session.submit(InterpreterInput("look"))
        self.assertEqual("line_input", opening.ready_reason)
        self.assertEqual(
            {"type": "line", "gen": 1, "window": 22, "value": "look"},
            sent[0],
        )
        self.assertEqual("Continued.", result.text)

    def test_session_maps_named_character_keys_and_rejects_kind_mismatch(self) -> None:
        session = RemGlkSession(InterpreterConfig())
        session._opened = True
        session._pending_request = {"id": 9, "gen": 4, "type": "char"}
        update = {"type": "update", "gen": 5, "input": [], "exit": True}
        sent = []
        with (
            patch.object(session, "_write_event", side_effect=lambda value: sent.append(value)),
            patch.object(session, "_read_update", return_value=update),
        ):
            result = session.submit(InterpreterInput("ENTER", "key"))
        self.assertEqual("return", sent[0]["value"])
        self.assertEqual("terminated", result.ready_reason)

        session._pending_request = {"id": 9, "gen": 5, "type": "char"}
        with (
            patch.object(session, "_write_event", side_effect=lambda value: sent.append(value)),
            patch.object(session, "_read_update", return_value=update),
        ):
            session.submit(InterpreterInput("BACKSPACE", "key"))
        self.assertEqual("delete", sent[1]["value"])

        session._pending_request = {"id": 9, "gen": 5, "type": "char"}
        with self.assertRaisesRegex(InterpreterError, "requests char"):
            session.submit(InterpreterInput("look", "line"))

    def test_unsupported_input_state_is_rejected_with_raw_update_retained(self) -> None:
        session = RemGlkSession(InterpreterConfig())
        update = {
            "type": "update",
            "gen": 1,
            "windows": [],
            "input": [
                {"id": 1, "gen": 1, "type": "line", "maxlen": 20},
                {"id": 2, "gen": 1, "type": "char"},
            ],
            "future_extension": {"retained": True},
        }
        with patch.object(session, "is_alive", return_value=True):
            with self.assertRaisesRegex(InterpreterError, "multiple simultaneous"):
                session._consume_update(update)
        self.assertEqual(update, session.last_presentation["protocol_updates"][0])

        special = {
            "type": "update",
            "gen": 2,
            "input": [],
            "specialinput": {"type": "fileref_prompt", "filemode": "read"},
        }
        with patch.object(session, "is_alive", return_value=True):
            with self.assertRaisesRegex(InterpreterError, "special input"):
                session._consume_update(special)


if __name__ == "__main__":
    unittest.main()
