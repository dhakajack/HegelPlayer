from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import GenerationConfig
from hegelplayer.context import ContextBuilder
from hegelplayer.decision import create_engine
from hegelplayer.repetition import RepeatGuard, normalize_input
from hegelplayer.schemas import SchemaError
from tests.helpers import make_store


CRITIQUE = {
    "verdict": "revise",
    "identified_risk": "The result is already known.",
    "evidence": [],
    "recommended_change": "Choose a different action.",
}


def decision(command: str, *, justification: str | None = None, evidence=()):
    return {
        "intent": "Learn something new.",
        "evidence": list(evidence),
        "expected_consequence": "The game may reveal new information.",
        "repeat_justification": justification,
        "input": {"kind": "line", "text": command},
        "hypothesis_operations": [],
    }


def add_turn(store, turn_id: int, command: str | None, output: str, *, outcome: str = "informational") -> None:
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
                "location_label": "Room",
                "entities": [],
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
        response = self.responses[role].pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class RepetitionTests(unittest.TestCase):
    def test_normalization_is_exact_except_case_and_whitespace(self) -> None:
        self.assertEqual(normalize_input("LINE", "  Examine   Wallet "), ("line", "examine wallet"))
        self.assertNotEqual(normalize_input("line", "x wallet"), normalize_input("line", "examine wallet"))

    def test_repeat_requires_justification_and_newer_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, None, "Opening")
            add_turn(store, 1, "examine wallet", "It is a leather wallet.")
            add_turn(store, 2, "open wallet", "The wallet is now open.", outcome="success")
            guard = RepeatGuard(store)

            missing = guard.assess(decision(" EXAMINE   WALLET "))
            self.assertTrue(missing.repeated)
            self.assertFalse(missing.justified)
            stale = guard.assess(
                decision(
                    "examine wallet",
                    justification="The wallet changed.",
                    evidence=[{"turn_id": 1, "fact": "It was examined."}],
                )
            )
            self.assertFalse(stale.justified)
            justified = guard.assess(
                decision(
                    "examine wallet",
                    justification="It has since been opened, so examination may reveal contents.",
                    evidence=[{"turn_id": 2, "fact": "The wallet is now open."}],
                )
            )
            self.assertTrue(justified.justified)
            self.assertEqual((2,), justified.newer_evidence_turn_ids)

    def test_each_mode_repairs_only_its_final_role_once(self) -> None:
        repeat = decision("look")
        replacement = decision("north")
        scenarios = {
            "one_shot": (
                {"one-shot": [repeat, {"resolution": "replace", "final_decision": replacement}]},
                ["one-shot", "one-shot"],
            ),
            "critique_revise": (
                {
                    "proposal": [repeat],
                    "revision": [
                        {"critique": CRITIQUE, "final_decision": repeat},
                        {"resolution": "replace", "critique": CRITIQUE, "final_decision": replacement},
                    ],
                },
                ["proposal", "revision", "revision"],
            ),
            "full_hegel": (
                {
                    "thesis": [repeat],
                    "antithesis": [CRITIQUE],
                    "synthesis": [
                        {"choice": "retain", "rationale": "Try it.", "final_decision": repeat},
                        {"resolution": "replace", "choice": "new", "rationale": "Avoid repetition.", "final_decision": replacement},
                    ],
                },
                ["thesis", "antithesis", "synthesis", "synthesis"],
            ),
        }
        for mode, (responses, expected_roles) in scenarios.items():
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary), f"run-{mode}")
                add_turn(store, 0, None, "Opening")
                add_turn(store, 1, "look", "A plain room.")
                roles = ScriptedRoles(responses)
                stages = []
                engine = create_engine(
                    mode,
                    roles,
                    GenerationConfig(),
                    store,
                    lambda decision_id, stage, payload: stages.append(stage),
                )
                trace = engine.decide({}, turn_id=1, decision_id="D0001")
                self.assertEqual("north", trace.final_decision["input"]["text"])
                self.assertEqual(expected_roles, [role for role, _ in roles.calls])
                event_types = [event["type"] for event in store.events()]
                self.assertIn("repeat_proposal_rejected", event_types)
                self.assertIn("repeat_proposal_repaired", event_types)
                self.assertNotIn("repeat_repair_exhausted", event_types)
                if mode == "critique_revise":
                    revision_data = next(data for role, data in roles.calls if role == "revision")
                    self.assertTrue(revision_data["repeat_assessment"]["repeated"])
                if mode == "full_hegel":
                    antithesis_data = next(data for role, data in roles.calls if role == "antithesis")
                    self.assertTrue(antithesis_data["repeat_assessment"]["repeated"])

    def test_exhausted_repair_warns_but_returns_the_command(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A plain room.")
            repeated = decision("look")
            roles = ScriptedRoles({
                "one-shot": [repeated, {"resolution": "justify", "final_decision": repeated}]
            })
            stages = []
            trace = create_engine(
                "one_shot",
                roles,
                GenerationConfig(),
                store,
                lambda decision_id, stage, payload: stages.append(stage),
            ).decide({}, turn_id=0, decision_id="D0000")
            self.assertEqual("look", trace.final_decision["input"]["text"])
            self.assertIn("repeat-warning", stages)
            self.assertIn("repeat_repair_exhausted", [event["type"] for event in store.events()])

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
                ).decide({}, turn_id=0, decision_id="D0000")
                self.assertEqual("look", trace.final_decision["input"]["text"])
                event_types = [event["type"] for event in store.events()]
                self.assertIn("repeat_repair_failed", event_types)
                self.assertNotIn("run_failed", event_types)
                self.assertIn("repeat-repair-failed", stages)

    def test_repeat_repair_references_latest_turn_already_in_context(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A plain room.")
            repeated = decision("look")
            roles = ScriptedRoles({
                "one-shot": [repeated, {"resolution": "replace", "final_decision": decision("north")}]
            })
            current = store.turns()[0].as_context()
            create_engine("one_shot", roles, GenerationConfig(), store).decide(
                {"current_turn": current}, turn_id=0, decision_id="D0000"
            )
            repair_input = roles.calls[1][1]
            assessment = repair_input["repeat_repair"]["assessment"]
            self.assertEqual("context.current_turn", assessment["latest_attempt_reference"])
            self.assertNotIn("latest_attempt", assessment)
            self.assertEqual("A plain room.", repair_input["context"]["current_turn"]["output"])

    def test_justified_repeat_is_accepted_without_repair(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            add_turn(store, 0, "look", "A closed panel is visible.")
            add_turn(store, 1, "open panel", "The panel opens.", outcome="success")
            justified = decision(
                "look",
                justification="The panel opened after the last look, so the room description may differ.",
                evidence=[{"turn_id": 1, "fact": "The panel opened."}],
            )
            roles = ScriptedRoles({"one-shot": [justified]})
            trace = create_engine("one_shot", roles, GenerationConfig(), store).decide(
                {}, turn_id=1, decision_id="D0001"
            )
            self.assertEqual("look", trace.final_decision["input"]["text"])
            self.assertEqual(1, len(roles.calls))
            event_types = [event["type"] for event in store.events()]
            self.assertIn("repeat_proposal_accepted", event_types)
            self.assertNotIn("repeat_repair_started", event_types)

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
