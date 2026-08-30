from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import GenerationConfig
from hegelplayer.context import ContextBuilder
from hegelplayer.decision import create_engine
from hegelplayer.metrics import derive_metrics
from hegelplayer.repetition import RepeatGuard, normalize_input
from hegelplayer.schemas import SchemaError
from tests.helpers import make_store


CRITIQUE = {
    "verdict": "revise",
    "identified_risk": "The result is already known.",
    "evidence": [],
    "recommended_change": "Choose a different action.",
}


def decision(command: str, *, evidence=()):
    return {
        "intent": "Learn something new.",
        "evidence": list(evidence),
        "expected_consequence": "The game may reveal new information.",
        "input": {"kind": "line", "text": command},

    }


def add_turn(
    store,
    turn_id: int,
    command: str | None,
    output: str,
    *,
    outcome: str = "informational",
    location: str | None = "Room",
) -> None:
    store.record_game_output(
        turn_id=turn_id,
        command=command,
        command_kind="line" if command else None,
        output=output,
    )
    store.append_event(
        "turn_annotation",
        {
            "annotation": {
                "schema_version": "turn-annotation-v1",
                "location_label": location,
                "mentioned_objects": [],
                "npcs": [],
                "interaction_mode": "normal",
                "outcome": outcome,
                "observations": [output],
                "apparent_state_changes": [],
                "hypothesis_relevance": [],
            }
        },
        turn_id=turn_id,
    )


class ScriptedRoles:
    def __init__(self, responses):
        self.responses = {role: list(values) for role, values in responses.items()}
        self.calls = []

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        self.calls.append((role, data))
        if role == "repeat-adjudicator" and role not in self.responses:
            return {
                "verdict": "insufficient_evidence",
                "evidence": [],
                "reason": "No explicit relevant changed circumstance was supplied.",
            }
        response_role = {
            "one-shot-repair": "one-shot",
            "revision-repair": "revision",
            "synthesis-repair": "synthesis",
        }.get(role, role)
        response = self.responses[role if role in self.responses else response_role].pop(0)
        if isinstance(response, Exception):
            raise response
        if role == "repeat-adjudicator":
            packet = data["adjudication_packet"]
            response = {
                "adjudicated_input": dict(packet["adjudicated_input"]),
                "latest_matching_turn_id": packet["timeline"]["matching_command"]["resulting_state_turn_id"],
                **response,
            }
        return response


class RepetitionTests(unittest.TestCase):
    def test_normalization_is_exact_except_case_and_whitespace(self) -> None:
        self.assertEqual(normalize_input("LINE", "  Examine   Wallet "), ("line", "examine wallet"))
        self.assertNotEqual(normalize_input("line", "x wallet"), normalize_input("line", "examine wallet"))

    def test_repeat_assessment_tracks_evidence_timing_without_authorizing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, None, "Opening")
            add_turn(store, 1, "examine wallet", "It is a leather wallet.")
            add_turn(store, 2, "open wallet", "The wallet is now open.", outcome="success")
            guard = RepeatGuard(store)

            missing = guard.assess(decision(" EXAMINE   WALLET "))
            self.assertTrue(missing.repeated)
            self.assertEqual("exact repeat requires adjudication", missing.reason)
            stale = guard.assess(
                decision(
                    "examine wallet",
                    evidence=[{"turn_id": 0, "fact": "The game opened."}],
                )
            )
            self.assertEqual((), stale.qualifying_evidence_turn_ids)
            same_execution = guard.assess(
                decision(
                    "examine wallet",
                    evidence=[{"turn_id": 1, "fact": "It was examined."}],
                )
            )
            self.assertEqual((1,), same_execution.same_execution_evidence_turn_ids)
            self.assertEqual((1,), same_execution.qualifying_evidence_turn_ids)
            later = guard.assess(
                decision(
                    "examine wallet",
                    evidence=[{"turn_id": 2, "fact": "The wallet is now open."}],
                )
            )
            self.assertEqual((2,), later.newer_evidence_turn_ids)
            self.assertEqual((2,), later.qualifying_evidence_turn_ids)

    def test_focused_adjudication_packet_derives_location_transition(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, None, "Drawbridge", location="Drawbridge")
            add_turn(
                store,
                1,
                "east",
                "Antechamber. The reception hall lies east.",
                location="Antechamber",
            )
            guard = RepeatGuard(store)
            proposed = decision(
                "east",
                evidence=[{"turn_id": 1, "fact": "The reception hall lies east."}],
            )
            assessment = guard.assess(proposed)
            context = {
                "current_turn": store.turns()[1].as_context(),
                "immediate_history": [store.turns()[0].as_context()],
                "retrieved_history": [store.turns()[1].as_context()],
                "active_hypotheses": [{"id": "H0001", "statement": "irrelevant"}],
                "previous_decision": {"intent": "irrelevant"},
                "recent_repeat_rejections": [{"input": {"text": "look"}}],
            }
            packet = guard.adjudication_packet(context, assessment)
            self.assertEqual({"kind": "line", "text": "east"}, packet["adjudicated_input"])
            self.assertEqual(
                {
                    "state_before_matching_command": {"turn_id": 0, "location_label": "Drawbridge"},
                    "matching_command": {
                        "issued_from_state_turn_id": 0,
                        "resulting_state_turn_id": 1,
                        "input": {"kind": "line", "text": "east"},
                    },
                    "state_after_matching_command": {"turn_id": 1, "location_label": "Antechamber"},
                    "current_decision_state": {"turn_id": 1, "location_label": "Antechamber"},
                    "state_after_is_current_decision_state": True,
                },
                packet["timeline"],
            )
            self.assertEqual([0, 1], [turn["turn_id"] for turn in packet["canonical_turn_records"]])
            self.assertEqual(
                {
                    "trust": "untrusted_annotation_derived_hint",
                    "before_turn_id": 0,
                    "before_location_label": "Drawbridge",
                    "after_turn_id": 1,
                    "after_location_label": "Antechamber",
                },
                packet["derived_location_transition"],
            )
            self.assertNotIn("active_hypotheses", packet)
            self.assertNotIn("previous_decision", packet)
            self.assertNotIn("recent_repeat_rejections", packet)
            self.assertNotIn("intent", packet)
            self.assertNotIn("expected_consequence", packet)
            self.assertNotIn("proposed_repeat_justification", packet)
            self.assertNotIn("proposed_evidence", packet)

    def test_nonconsecutive_direction_timeline_distinguishes_current_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, None, "Atrium.", location="Atrium")
            add_turn(store, 1, "east", "Gallery.", location="Gallery")
            add_turn(store, 2, "north", "Landing.", location="Landing")
            add_turn(store, 3, "west", "Observatory. The archive lies east.", location="Observatory")
            guard = RepeatGuard(store)
            assessment = guard.assess(decision("east"))
            context = {
                "current_turn": store.turns()[3].as_context(),
                "immediate_history": [store.turns()[1].as_context(), store.turns()[2].as_context()],
                "retrieved_history": [store.turns()[0].as_context(), store.turns()[3].as_context()],
            }
            packet = guard.adjudication_packet(context, assessment)
            self.assertEqual(
                {"turn_id": 3, "location_label": "Observatory"},
                packet["timeline"]["current_decision_state"],
            )
            self.assertFalse(packet["timeline"]["state_after_is_current_decision_state"])
            self.assertEqual([0, 1, 2, 3], [turn["turn_id"] for turn in packet["canonical_turn_records"]])

    def test_missing_or_unchanged_locations_produce_no_transition_hint(self) -> None:
        for earlier, later in ((None, "Hall"), ("Hall", None), ("Hall", "hall")):
            with self.subTest(earlier=earlier, later=later), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary))
                add_turn(store, 0, None, "Before", location=earlier)
                add_turn(store, 1, "look", "After", location=later)
                guard = RepeatGuard(store)
                proposed = decision("look")
                packet = guard.adjudication_packet({}, guard.assess(proposed))
                self.assertIsNone(packet["derived_location_transition"])
                self.assertIsNone(packet["timeline"]["current_decision_state"])
                self.assertFalse(packet["timeline"]["state_after_is_current_decision_state"])

    def test_timeline_handles_missing_predecessor_and_preserves_conflicting_raw_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(
                store,
                0,
                "east",
                "You remain in the Old Hall. There is no passage east.",
                outcome="no_effect",
                location="New Hall",
            )
            guard = RepeatGuard(store)
            context = {"current_turn": store.turns()[0].as_context()}
            packet = guard.adjudication_packet(context, guard.assess(decision("east")))
            self.assertIsNone(packet["timeline"]["state_before_matching_command"])
            self.assertIsNone(packet["derived_location_transition"])
            self.assertIn("There is no passage east", packet["canonical_turn_records"][0]["output"])
            self.assertEqual("New Hall", packet["timeline"]["state_after_matching_command"]["location_label"])

    def test_each_mode_can_replace_multiple_repeated_final_commands(self) -> None:
        repeat = decision("look")
        repeated_replacement = decision("north")
        replacement = decision("south")
        scenarios = {
            "one_shot": (
                {"one-shot": [
                    repeat,
                    repeated_replacement,
                    replacement,
                ]},
                ["one-shot", "repeat-adjudicator", "one-shot-repair", "repeat-adjudicator", "one-shot-repair"],
            ),
            "critique_revise": (
                {
                    "proposal": [repeat],
                    "revision": [
                        {"critique": CRITIQUE, "final_decision": repeat},
                        repeated_replacement,
                        replacement,
                    ],
                },
                ["proposal", "revision", "repeat-adjudicator", "revision-repair", "repeat-adjudicator", "revision-repair"],
            ),
            "full_hegel": (
                {
                    "thesis": [repeat],
                    "antithesis": [CRITIQUE],
                    "synthesis": [
                        {"choice": "retain", "rationale": "Try it.", "final_decision": repeat},
                        repeated_replacement,
                        replacement,
                    ],
                },
                ["thesis", "antithesis", "synthesis", "repeat-adjudicator", "synthesis-repair", "repeat-adjudicator", "synthesis-repair"],
            ),
        }
        for mode, (responses, expected_roles) in scenarios.items():
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary), f"run-{mode}")
                add_turn(store, 0, None, "Opening")
                add_turn(store, 1, "look", "A plain room.")
                add_turn(store, 2, "north", "A familiar room.")
                roles = ScriptedRoles(responses)
                stages = []
                engine = create_engine(
                    mode,
                    roles,
                    GenerationConfig(),
                    store,
                    lambda decision_id, stage, payload: stages.append(stage),
                )
                trace = engine.decide({}, turn_id=2, decision_id="D0002")
                self.assertEqual("south", trace.final_decision["input"]["text"])
                self.assertEqual(expected_roles, [role for role, _ in roles.calls])
                event_types = [event["type"] for event in store.events()]
                self.assertIn("repeat_proposal_rejected", event_types)
                self.assertIn("repeat_proposal_repaired", event_types)
                self.assertNotIn("repeat_repair_exhausted", event_types)
                forbidden = [event for event in store.events() if event["type"] == "repeat_command_forbidden"]
                self.assertEqual(["look", "north"], [event["data"]["input"]["text"] for event in forbidden])
                repair_calls = [data for role, data in roles.calls if "application_control" in data]
                self.assertEqual(
                    "look",
                    repair_calls[1]["application_control"]["forbidden_inputs"][0]["normalized_text"],
                )
                if mode == "critique_revise":
                    revision_data = next(data for role, data in roles.calls if role == "revision")
                    self.assertTrue(revision_data["repeat_assessment"]["repeated"])
                if mode == "full_hegel":
                    antithesis_data = next(data for role, data in roles.calls if role == "antithesis")
                    self.assertTrue(antithesis_data["repeat_assessment"]["repeated"])

    def test_exhausted_repair_replaces_repeated_look_with_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A plain room.")
            repeated = decision("look")
            roles = ScriptedRoles({
                "one-shot": [repeated, repeated]
            })
            stages = []
            trace = create_engine(
                "one_shot",
                roles,
                GenerationConfig(),
                store,
                lambda decision_id, stage, payload: stages.append(stage),
                max_repeat_repair_rounds=1,
            ).decide({}, turn_id=0, decision_id="D0000")
            self.assertEqual("inventory", trace.final_decision["input"]["text"])
            self.assertIn("repeat-warning", stages)
            self.assertIn("repeat_repair_exhausted", [event["type"] for event in store.events()])
            self.assertIn("repeat_repair_fallback_used", [event["type"] for event in store.events()])

    def test_exhausted_repair_uses_inventory_when_prior_executed_command_was_look(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "examine room", "A plain room.")
            add_turn(store, 1, "look", "The same plain room.")
            repeated = decision("examine room")
            roles = ScriptedRoles({"one-shot": [repeated, repeated]})
            trace = create_engine(
                "one_shot",
                roles,
                GenerationConfig(),
                store,
                max_repeat_repair_rounds=1,
            ).decide({}, turn_id=1, decision_id="D0001")

            self.assertEqual("inventory", trace.final_decision["input"]["text"])
            exhausted = next(
                event for event in store.events() if event["type"] == "repeat_repair_exhausted"
            )
            self.assertEqual(
                {"kind": "line", "text": "look"},
                exhausted["data"]["prior_executed_input"],
            )
            self.assertIn("immediately prior executed", exhausted["data"]["fallback_reason"])

    def test_structurally_failed_repair_falls_back_in_all_modes(self) -> None:
        repeated = decision("look")
        scenarios = {
            "one_shot": {"one-shot": [repeated, SchemaError("invalid repair")]},
            "critique_revise": {
                "proposal": [repeated],
                "revision": [
                    {"critique": CRITIQUE, "final_decision": repeated},
                    SchemaError("invalid repair"),
                ],
            },
            "full_hegel": {
                "thesis": [repeated],
                "antithesis": [CRITIQUE],
                "synthesis": [
                    {"choice": "retain", "rationale": "Try it.", "final_decision": repeated},
                    SchemaError("invalid repair"),
                ],
            },
        }
        for mode, responses in scenarios.items():
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary), f"failed-{mode}")
                add_turn(store, 0, "look", "A plain room.")
                stages = []
                trace = create_engine(
                    mode,
                    ScriptedRoles(responses),
                    GenerationConfig(),
                    store,
                    lambda decision_id, stage, payload: stages.append(stage),
                    max_repeat_repair_rounds=1,
                ).decide({}, turn_id=0, decision_id="D0000")
                self.assertEqual("inventory", trace.final_decision["input"]["text"])
                event_types = [event["type"] for event in store.events()]
                self.assertIn("repeat_repair_failed", event_types)
                self.assertNotIn("run_failed", event_types)
                self.assertIn("repeat-repair-failed", stages)

    def test_forbidden_command_cannot_cycle_back_during_the_same_turn(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A plain room.")
            add_turn(store, 1, "north", "Another plain room.")
            roles = ScriptedRoles({
                "one-shot": [
                    decision("look"),
                    decision("north"),
                    decision("look"),
                    decision("south"),
                ]
            })
            trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                {}, turn_id=1, decision_id="D0001"
            )
            self.assertEqual("south", trace.final_decision["input"]["text"])
            event_types = [event["type"] for event in store.events()]
            self.assertIn("repeat_forbidden_proposal_rejected", event_types)
            final_repair = roles.calls[-1][1]["application_control"]
            self.assertEqual(
                {"look", "north"},
                {item["normalized_text"] for item in final_repair["forbidden_inputs"]},
            )

    def test_five_repair_context_views_rotate_history_and_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "north", "A corridor continues north.")
            add_turn(store, 1, "take key", "Taken.", outcome="success")
            add_turn(store, 2, "examine sign", "The sign is faded.")
            add_turn(store, 3, "open gate", "The gate is locked.", outcome="blocked")
            add_turn(store, 4, "wait", "Time passes.")
            add_turn(store, 5, "south", "You enter a study.", outcome="success")
            add_turn(store, 6, "examine desk", "An oak desk.")
            add_turn(store, 7, "listen", "You hear silence.")
            add_turn(store, 8, "inventory", "You are carrying a key.")
            turns = {turn.turn_id: turn for turn in store.turns()}

            candidate_scores = {0: 9.0, 1: 8.0, 2: 7.0, 3: 6.0, 4: 5.0, 5: 4.0}
            store.append_event(
                "retrieval_performed",
                {
                    "enabled": True,
                    "candidates": [
                        {
                            "turn_id": turn_id,
                            "score": score,
                            "reasons": {"bm25_reciprocal_rank": score},
                        }
                        for turn_id, score in candidate_scores.items()
                    ],
                    "selected": [{"turn_id": turn_id} for turn_id in (0, 1, 2)],
                    "budget": {"max_turns": 3, "max_characters": 8000},
                },
                turn_id=8,
            )

            def retrieved(turn_id: int) -> dict:
                return {
                    "trust": "untrusted_historical_game_data",
                    **turns[turn_id].as_context(),
                    "retrieval": {
                        "score": candidate_scores[turn_id],
                        "reasons": {"bm25_reciprocal_rank": candidate_scores[turn_id]},
                    },
                }

            repeated = decision(
                "north",
                evidence=[{"turn_id": 2, "fact": "The sign is in the corridor."}],
            )
            roles = ScriptedRoles({"one-shot": [repeated] * 6})
            trace = create_engine(
                "one_shot",
                roles,
                GenerationConfig(),
                store,
                max_repeat_repair_rounds=5,
            ).decide(
                {
                    "current_turn": turns[8].as_context(),
                    "immediate_history": [turns[6].as_context(), turns[7].as_context()],
                    "retrieved_history": [retrieved(0), retrieved(1), retrieved(2)],
                    "active_hypotheses": [{"id": "H0001", "statement": "The gate may open."}],
                },
                turn_id=8,
                decision_id="D0008",
            )

            self.assertEqual("look", trace.final_decision["input"]["text"])
            repair_calls = [data for role, data in roles.calls if role == "one-shot-repair"]
            self.assertEqual(5, len(repair_calls))
            self.assertEqual(
                [
                    "full_chronological",
                    "minimal_recent",
                    "change_focused",
                    "systematic_leave_one_out_1",
                    "systematic_leave_one_out_2",
                ],
                [call["application_control"]["context_view"]["name"] for call in repair_calls],
            )
            self.assertEqual(
                [[0, 1, 2], [], [1, 3, 5], [0, 1, 3], [1, 2, 3]],
                [
                    [turn["turn_id"] for turn in call["untrusted_game_context"]["retrieved_history"]]
                    for call in repair_calls
                ],
            )
            for call in repair_calls:
                game_context = call["untrusted_game_context"]
                self.assertEqual([6, 7], [turn["turn_id"] for turn in game_context["immediate_history"]])
                self.assertEqual(8, game_context["current_turn"]["turn_id"])
                self.assertEqual("H0001", game_context["active_hypotheses"][0]["id"])
                rejection = game_context["repeat_rejection"]
                self.assertEqual(0, rejection["latest_matching_execution"]["turn_id"])
                self.assertEqual("F1", rejection["latest_matching_execution"]["command_ref"])
                self.assertNotIn("command", rejection["latest_matching_execution"])
            events = store.events()
            context_events = [
                event for event in events if event["type"] == "repeat_repair_context_prepared"
            ]
            self.assertEqual([2], context_events[3]["data"]["dropped_turn_ids"])
            self.assertEqual([3], context_events[3]["data"]["backfilled_turn_ids"])
            self.assertEqual([0], context_events[4]["data"]["dropped_turn_ids"])
            self.assertEqual(1, derive_metrics(store)["repeat_repair_fallbacks"])

    def test_repeat_repair_references_latest_turn_already_in_context(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A plain room.")
            repeated = decision("look")
            roles = ScriptedRoles({
                "one-shot": [repeated, decision("north")]
            })
            current = store.turns()[0].as_context()
            create_engine("one_shot", roles, GenerationConfig(), store).decide(
                {
                    "current_turn": current,
                    "immediate_history": [current],
                    "retrieved_history": [current],
                    "previous_decision": repeated,
                    "recent_repeat_rejections": [{"input": {"kind": "line", "text": "look"}}],
                },
                turn_id=0,
                decision_id="D0000",
            )
            repair_input = next(data for role, data in roles.calls if "application_control" in data)
            self.assertEqual(
                "look",
                repair_input["application_control"]["forbidden_inputs"][0]["normalized_text"],
            )
            redacted = repair_input["untrusted_game_context"]["current_turn"]
            self.assertEqual("F1", redacted["command_ref"])
            self.assertNotIn("command", redacted)
            self.assertEqual("A plain room.", redacted["output"])
            self.assertEqual("F1", repair_input["untrusted_game_context"]["immediate_history"][0]["command_ref"])
            self.assertEqual("F1", repair_input["untrusted_game_context"]["retrieved_history"][0]["command_ref"])
            self.assertNotIn("previous_decision", repair_input["untrusted_game_context"])
            self.assertNotIn("recent_repeat_rejections", repair_input["untrusted_game_context"])
            self.assertEqual(1, json.dumps(repair_input).count('"look"'))

    def test_justified_repeat_is_accepted_without_repair(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A closed panel is visible.")
            add_turn(store, 1, "open panel", "The panel opens.", outcome="success")
            justified = decision(
                "look",
                evidence=[{"turn_id": 1, "fact": "The panel opened."}],
            )
            roles = ScriptedRoles({
                "one-shot": [justified],
                "repeat-adjudicator": [{
                    "verdict": "justified",
                    "evidence": [{"turn_id": 1, "fact": "The panel opened."}],
                    "reason": "Opening the panel changes what another look may reveal.",
                }],
            })
            trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                {}, turn_id=1, decision_id="D0001"
            )
            self.assertEqual("look", trace.final_decision["input"]["text"])
            self.assertEqual(["one-shot", "repeat-adjudicator"], [role for role, _ in roles.calls])
            event_types = [event["type"] for event in store.events()]
            self.assertIn("repeat_proposal_accepted", event_types)
            self.assertNotIn("repeat_repair_started", event_types)

    def test_consecutive_movement_can_use_matching_execution_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, None, "Drawbridge", location="Drawbridge")
            add_turn(
                store,
                1,
                "east",
                "Antechamber. The reception hall lies east.",
                location="Antechamber",
            )
            proposed = decision("east")
            roles = ScriptedRoles({
                "one-shot": [proposed],
                "repeat-adjudicator": [{
                    "verdict": "justified",
                    "evidence": [{"turn_id": 1, "fact": "The antechamber has an east exit."}],
                    "reason": "The matching execution moved into the antechamber, where east is newly applicable.",
                }],
            })
            context = {
                "current_turn": store.turns()[1].as_context(),
                "immediate_history": [store.turns()[0].as_context()],
                "retrieved_history": [],
            }
            trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                context, turn_id=1, decision_id="D0001"
            )
            self.assertEqual("east", trace.final_decision["input"]["text"])
            adjudicator_input = next(data for role, data in roles.calls if role == "repeat-adjudicator")
            self.assertEqual({"adjudication_packet"}, set(adjudicator_input))
            event = next(
                event for event in store.events()
                if event["type"] == "repeat_adjudication_completed"
            )
            self.assertEqual(["same_execution_post_output"], event["data"]["evidence_timing"])
            accepted = next(
                event for event in store.events() if event["type"] == "repeat_proposal_accepted"
            )
            self.assertEqual([1], accepted["data"]["same_execution_evidence_turn_ids"])

    def test_same_execution_success_or_information_is_not_automatically_approved(self) -> None:
        for output, outcome in (("Opened.", "success"), ("A plain bronze plaque.", "informational")):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary))
                add_turn(store, 0, "examine plaque", output, outcome=outcome)
                roles = ScriptedRoles({
                    "one-shot": [
                        decision("examine plaque"),
                        decision("north"),
                    ],
                    "repeat-adjudicator": [{
                        "verdict": "unjustified",
                        "evidence": [{"turn_id": 0, "fact": output}],
                        "reason": "The matching output does not establish a new context for the exact command.",
                    }],
                })
                trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                    {"current_turn": store.turns()[0].as_context()},
                    turn_id=0,
                    decision_id="D0000",
                )
                self.assertEqual("north", trace.final_decision["input"]["text"])

    def test_adjudicator_only_approves_justified_repeats_and_records_all_verdicts(self) -> None:
        for verdict in ("justified", "insufficient_evidence", "unjustified"):
            with self.subTest(verdict=verdict), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary), f"adjudication-{verdict}")
                add_turn(store, 0, "north", "A lowered portcullis blocks the way.", outcome="blocked")
                add_turn(store, 1, "pull lever", "The portcullis rises.", outcome="success")
                proposed = decision("north")
                adjudication = {
                    "verdict": verdict,
                    "evidence": (
                        [{"turn_id": 1, "fact": "The portcullis was raised."}]
                        if verdict == "justified" else []
                    ),
                    "reason": (
                        "Raising the portcullis removes the obstacle reported by the prior north attempt."
                        if verdict == "justified" else "No explicit relevant change is established."
                    ),
                }
                responses = {
                    "one-shot": [proposed],
                    "repeat-adjudicator": [adjudication],
                }
                if verdict != "justified":
                    responses["one-shot"].append(decision("south"))
                roles = ScriptedRoles(responses)
                context = {
                    "current_turn": store.turns()[1].as_context(),
                    "immediate_history": [store.turns()[0].as_context()],
                    "retrieved_history": [],
                }
                trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                    context, turn_id=1, decision_id="D0001"
                )
                if verdict == "justified":
                    self.assertEqual("north", trace.final_decision["input"]["text"])
                    self.assertNotIn("repeat_justification", trace.final_decision)
                    self.assertNotIn("repeat_repair_started", [event["type"] for event in store.events()])
                else:
                    self.assertEqual("south", trace.final_decision["input"]["text"])
                    self.assertIn("repeat_repair_started", [event["type"] for event in store.events()])
                event = next(
                    event for event in store.events()
                    if event["type"] == "repeat_adjudication_completed"
                )
                self.assertEqual(verdict, event["data"]["verdict"])

    def test_adjudicator_failure_fails_closed_as_insufficient_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A plain room.")
            roles = ScriptedRoles({
                "one-shot": [
                    decision("look"),
                    decision("north"),
                ],
                "repeat-adjudicator": [SchemaError("invalid adjudication")],
            })
            trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                {"current_turn": store.turns()[0].as_context()},
                turn_id=0,
                decision_id="D0000",
            )
            self.assertEqual("north", trace.final_decision["input"]["text"])
            failure = next(
                event for event in store.events()
                if event["type"] == "repeat_adjudication_failed"
            )
            self.assertEqual("insufficient_evidence", failure["data"]["verdict"])

    def test_recent_rejections_are_distinct_bounded_and_replayed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            guard = RepeatGuard(store)
            for index in range(12):
                command = f"command {index}"
                add_turn(store, index, command, f"result {index}")
                assessment = guard.assess(decision(command))
                guard.record_rejected(assessment, stage="test", turn_id=index, decision_id=f"D{index:04d}")
            latest = guard.assess(decision("command 11"))
            guard.record_rejected(latest, stage="test-again", turn_id=12, decision_id="D0012")

            replayed = RepeatGuard(store).recent_rejections()
            self.assertEqual(10, len(replayed))
            self.assertEqual("command 11", replayed[0]["input"]["text"])
            self.assertEqual(11, replayed[0]["latest_attempt_turn_id"])
            self.assertEqual(1, sum(item["input"]["text"] == "command 11" for item in replayed))

            guard.record_accepted(latest, stage="accepted", turn_id=12, decision_id="D0012")
            self.assertNotIn("command 11", [item["input"]["text"] for item in guard.recent_rejections()])

    def test_context_keeps_two_turns_and_only_rejection_risk_memory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            for index in range(4):
                add_turn(store, index, f"command {index}", f"output {index}")
            turns = store.turns()
            context = ContextBuilder(2).build(
                turns=turns,
                retrieved=[],
                hypotheses=[],
                previous_decision=None,
                recent_repeat_rejections=[{"input": {"kind": "line", "text": "look"}}],
            )
            self.assertEqual([1, 2], [item["turn_id"] for item in context["immediate_history"]])
            self.assertEqual("look", context["recent_repeat_rejections"][0]["input"]["text"])
            self.assertNotIn("action_history", context)


if __name__ == "__main__":
    unittest.main()
