from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import RetrievalConfig
from hegelplayer.context import ContextBuilder
from hegelplayer.hypotheses import HypothesisError, HypothesisManager
from hegelplayer.retrieval import RetrievalIndex
from hegelplayer.store import TurnRecord, sha256_text
from tests.helpers import make_store


def turn(index: int, command: str | None, output: str, *, location: str, mentioned_objects=(), outcome="informational") -> TurnRecord:
    annotation = {
        "location_label": location,
        "mentioned_objects": list(mentioned_objects),
        "npcs": [],
        "interaction_mode": "normal",
        "outcome": outcome,
        "observations": [],
        "apparent_state_changes": [],
        "hypothesis_relevance": [],
    }
    return TurnRecord(index, command, "line" if command else None, output, sha256_text(output), f"t{index}", annotation)


class MemoryTests(unittest.TestCase):
    def test_hypotheses_replay_with_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            for index in range(2):
                store.record_game_output(turn_id=index, command=None, command_kind=None, output=f"turn {index}")
            manager = HypothesisManager(store)
            manager.apply_operations(
                [{
                    "operation": "create", "hypothesis_id": None,
                    "statement": "The brass key may open the cellar door.",
                    "disproof_condition": "The game explicitly says the brass key does not fit the cellar door.",
                    "decision_relevance": "Determines whether another route through the cellar is needed.",
                    "reason": "Both objects were observed.", "evidence_turn_ids": [1],
                }],
                turn_id=1,
                decision_id="D0001",
                known_turn_ids=[0, 1],
            )
            selected = manager.select(text="brass key", limit=10)
            context = ContextBuilder(2).build(
                turns=[turn(1, "unlock door", "The door opened.", location="Cellar")],
                retrieved=[],
                hypotheses=selected,
                previous_decision=None,
            )
            self.assertEqual("H0001", context["active_hypotheses"][0]["id"])
            self.assertEqual([1], context["active_hypotheses"][0]["latest_evidence_turn_ids"])
            self.assertIn("does not fit", context["active_hypotheses"][0]["disproof_condition"])
            self.assertIn("another route", context["active_hypotheses"][0]["decision_relevance"])
            self.assertNotIn("history", context["active_hypotheses"][0])
            self.assertNotIn("created_turn_id", context["active_hypotheses"][0])
            manager.apply_operations(
                [{
                    "operation": "resolve", "hypothesis_id": "H0001",
                    "reason": "The door opened.", "evidence_turn_ids": [1],
                }],
                turn_id=1,
                decision_id="D0001",
                known_turn_ids=[0, 1],
            )
            replayed = HypothesisManager(store).all()[0]
            self.assertEqual("resolved", replayed.status)
            self.assertEqual([1], replayed.evidence_turn_ids)
            self.assertEqual(2, len(replayed.history))
            self.assertEqual([], HypothesisManager(store).active())

    def test_hypothesis_operation_shapes_are_semantically_checked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.record_game_output(turn_id=0, command=None, command_kind=None, output="turn")
            manager = HypothesisManager(store)
            with self.assertRaisesRegex(HypothesisError, "null hypothesis_id"):
                manager.apply_operations(
                    [{
                        "operation": "create", "hypothesis_id": "H9999",
                        "statement": "A grounded testable idea.",
                        "disproof_condition": "The game explicitly contradicts the proposed relationship.",
                        "decision_relevance": "Determines which nearby object to investigate.",
                        "reason": "Observed.", "evidence_turn_ids": [0],
                    }],
                    turn_id=0, decision_id="D0000", known_turn_ids=[0],
                )

    def test_invalid_second_hypothesis_operation_is_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.record_game_output(turn_id=0, command=None, command_kind=None, output="turn")
            manager = HypothesisManager(store)
            create = {
                "operation": "create", "hypothesis_id": None,
                "statement": "The copper lever controls the outer gate.",
                "disproof_condition": "The game explicitly says the lever is disconnected from the gate.",
                "decision_relevance": "Determines whether the lever is useful for leaving the courtyard.",
                "reason": "The lever and gate are both described.", "evidence_turn_ids": [0],
            }
            manager.apply_operations([create], turn_id=0, decision_id="D0000", known_turn_ids=[0])
            store.record_game_output(turn_id=1, command="look", command_kind="line", output="another turn")
            valid_first = {
                "operation": "retire", "hypothesis_id": "H0001",
                "reason": "The route is no longer relevant.", "evidence_turn_ids": [1],
            }
            invalid_second = {
                "operation": "retire", "hypothesis_id": "H9999",
                "reason": "No longer useful.", "evidence_turn_ids": [1],
            }
            events_before = len(store.events())
            with self.assertRaisesRegex(HypothesisError, "unknown hypothesis ID"):
                manager.apply_operations(
                    [valid_first, invalid_second], turn_id=1, decision_id="D0001", known_turn_ids=[0, 1]
                )
            self.assertEqual("active", manager.all()[0].status)
            self.assertEqual(events_before, len(store.events()))

    def test_two_existing_lifecycle_transitions_consume_the_operation_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            manager = HypothesisManager(store)
            for turn_id, statement in ((0, "The red token opens the gate."), (1, "The bell controls the bridge.")):
                store.record_game_output(
                    turn_id=turn_id, command=None, command_kind=None, output=f"turn {turn_id}"
                )
                manager.apply_operations([{
                    "operation": "create", "hypothesis_id": None, "statement": statement,
                    "disproof_condition": f"The game explicitly contradicts: {statement}",
                    "decision_relevance": "Determines which available route should be investigated.",
                    "reason": "A possible relationship is described.", "evidence_turn_ids": [turn_id],
                }], turn_id=turn_id, decision_id=f"D{turn_id:04d}", known_turn_ids=range(turn_id + 1))
            store.record_game_output(turn_id=2, command="look", command_kind="line", output="turn 2")
            applied = manager.apply_operations([
                {
                    "operation": "falsify", "hypothesis_id": "H0001",
                    "reason": "The game explicitly says the token does not fit.", "evidence_turn_ids": [2],
                },
                {
                    "operation": "retire", "hypothesis_id": "H0002",
                    "reason": "The bridge route is no longer available.", "evidence_turn_ids": [2],
                },
            ], turn_id=2, decision_id="D0002", known_turn_ids=[0, 1, 2])
            self.assertEqual(["falsify", "retire"], [item["operation"] for item in applied])
            self.assertEqual(["falsified", "retired"], [item.status for item in manager.all()])
            self.assertEqual([], manager.active())
            event_types = [event["type"] for event in store.events()]
            self.assertIn("hypothesis_falsified", event_types)
            self.assertIn("hypothesis_retired", event_types)

    def test_legacy_hypothesis_events_remain_replayable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.append_event("hypothesis_created", {"hypothesis": {
                "id": "H0001", "statement": "Legacy proposition.", "created_turn_id": 0,
                "status": "active", "evidence_turn_ids": [0], "history": [],
            }}, turn_id=0)
            store.append_event("hypothesis_status_changed", {
                "hypothesis_id": "H0001", "change": {
                    "turn_id": 1, "from": "active", "to": "confirmed",
                    "reason": "Legacy result.", "evidence_turn_ids": [1],
                },
            }, turn_id=1)
            replayed = HypothesisManager(store).all()[0]
            self.assertEqual("confirmed", replayed.status)
            self.assertIsNone(replayed.disproof_condition)
            self.assertIsNone(replayed.decision_relevance)

    def test_fts_retrieves_complete_old_turn_and_respects_immediate_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            index = RetrievalIndex(store.retrieval_path, RetrievalConfig(max_turns=3, max_characters=10000))
            old = turn(0, "unlock cellar door", "The brass key turns but the cellar door sticks.", location="Cellar", mentioned_objects=("brass key", "cellar door"), outcome="blocked")
            immediate = turn(1, "look", "The cellar door is here.", location="Cellar", mentioned_objects=("cellar door",))
            current = turn(2, "take key", "Taken.", location="Cellar", mentioned_objects=("brass key",), outcome="success")
            for item in (old, immediate, current):
                index.index_turn(item)
            result = index.search(
                current_turn_id=2,
                current_command=current.command,
                current_output="The brass key is now held near the cellar door.",
                annotation=current.annotation,
                hypotheses=[],
                excluded_turn_ids={1, 2},
            )
            self.assertEqual([0], [hit.turn.turn_id for hit in result.hits])
            self.assertEqual("unlock cellar door", result.hits[0].turn.command)
            self.assertIn("sticks", result.hits[0].turn.output)
            self.assertIn("object_npc_overlap", result.hits[0].reasons)
            index.close()

    def test_retrieval_uses_only_hypothesis_statement_terms(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            index = RetrievalIndex(Path(temporary) / "retrieval.sqlite", RetrievalConfig())
            result = index.search(
                current_turn_id=1,
                current_command="wait",
                current_output="Time passes.",
                annotation={},
                hypotheses=[{
                    "statement": "The amber mechanism controls the portcullis.",
                    "disproof_condition": "A violet inscription explicitly denies the connection.",
                    "decision_relevance": "An ultraviolet route choice depends on it.",
                }],
                excluded_turn_ids=(),
            )
            self.assertIn("amber", result.query_term_sources["hypotheses"])
            self.assertNotIn("violet", result.query_terms)
            self.assertNotIn("ultraviolet", result.query_terms)
            index.close()

    def test_context_has_current_plus_two_previous_and_retrieval_separate(self) -> None:
        turns = [turn(index, "look", f"output {index}", location="Room") for index in range(4)]
        context = ContextBuilder(2).build(turns=turns, retrieved=[], hypotheses=[], previous_decision={"intent": "continue"})
        self.assertEqual(3, context["current_turn"]["turn_id"])
        self.assertEqual([1, 2], [item["turn_id"] for item in context["immediate_history"]])
        self.assertEqual("untrusted_game_data", context["current_turn"]["trust"])

    def test_index_rebuilds_from_canonical_events_and_latest_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            for index, (command, output) in enumerate([(None, "A brass lantern is here."), ("take lantern", "Taken.")]):
                store.record_game_output(turn_id=index, command=command, command_kind="line" if command else None, output=output)
                annotation = turn(index, command, output, location="Cave", mentioned_objects=("brass lantern",), outcome="success" if index else "informational").annotation
                store.append_event("turn_annotation", {"annotation": annotation}, turn_id=index)
            index = RetrievalIndex(store.retrieval_path, RetrievalConfig())
            self.assertEqual(2, index.rebuild(store))
            count = index.connection.execute("SELECT count(*) FROM turns").fetchone()[0]
            index.close()
            self.assertEqual(2, count)

    def test_legacy_entities_annotations_remain_rebuildable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.record_game_output(turn_id=0, command=None, command_kind=None, output="A brass lantern is here.")
            legacy = dict(turn(0, None, "A brass lantern is here.", location="Cave").annotation or {})
            legacy["entities"] = ["brass lantern"]
            legacy.pop("mentioned_objects")
            store.append_event("turn_annotation", {"annotation": legacy}, turn_id=0)
            index = RetrievalIndex(store.retrieval_path, RetrievalConfig())
            self.assertEqual(1, index.rebuild(store))
            row = index.connection.execute("SELECT mentioned_objects FROM turn_fts WHERE rowid = 0").fetchone()
            index.close()
            self.assertEqual("brass lantern", row[0])

    def test_lexical_only_ablation_does_not_match_annotation_only_terms(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            config = RetrievalConfig(use_annotations=False, max_characters=10000)
            index = RetrievalIndex(store.retrieval_path, config)
            prior = turn(0, "look", "An ordinary room.", location="Vault", mentioned_objects=("sapphire",))
            index.index_turn(prior)
            current_annotation = turn(2, "look", "Another room.", location="Vault", mentioned_objects=("sapphire",)).annotation
            result = index.search(
                current_turn_id=2,
                current_command="examine",
                current_output="Nothing unusual is visible.",
                annotation=current_annotation,
                hypotheses=[],
                excluded_turn_ids={1, 2},
            )
            index.close()
            self.assertEqual((), result.hits)

    def test_query_filters_dfrotz_startup_and_prioritizes_bounded_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            index = RetrievalIndex(store.retrieval_path, RetrievalConfig(max_characters=10000))
            output = (
                "Using normal formatting.\n"
                "Loading /Users/test/games/story.z5.\n"
                "A very spare room contains a telephone, wallet, keys, and dresser."
            )
            annotation = {
                "location_label": "Bedroom in bed",
                "mentioned_objects": [
                    "telephone", "wallet", "keys", "dresser", "laundry", "door", "table",
                    "clothing", "floor", "watch", "shoes", "lamp", "mirror", "window",
                ],
                "npcs": ["Hadley"],
                "observations": ["The telephone is ringing very loudly."],
                "apparent_state_changes": ["The east door is open."],
            }
            current = TurnRecord(0, None, None, output, sha256_text(output), "t0", annotation)
            index.index_turn(current)
            result = index.search(
                current_turn_id=0,
                current_command=None,
                current_output=output,
                annotation=annotation,
                hypotheses=[{"statement": "The phone call may explain the urgent presentation."}],
                excluded_turn_ids={0},
            )
            stored_output = index.connection.execute("SELECT output FROM turns WHERE turn_id = 0").fetchone()[0]
            index.close()

            self.assertEqual(output, stored_output)
            self.assertEqual(
                ("Using normal formatting.", "Loading /Users/test/games/story.z5."),
                result.suppressed_query_lines,
            )
            self.assertEqual(12, len(result.query_term_sources["objects_and_npcs"]))
            self.assertLessEqual(len(result.query_terms), 32)
            self.assertEqual("telephone", result.query_terms[0])
            for noise in ("using", "normal", "formatting", "loading", "users", "test", "games", "very"):
                self.assertNotIn(noise, result.query_terms)


if __name__ == "__main__":
    unittest.main()
