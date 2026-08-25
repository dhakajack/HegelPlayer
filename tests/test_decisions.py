from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import GenerationConfig
from hegelplayer.decision import create_engine, format_decision_stage
from tests.helpers import make_store


DECISION = {
    "intent": "Inspect.", "evidence": [], "expected_consequence": "The game may describe nearby details.",
    "repeat_justification": None,
    "input": {"kind": "line", "text": "look"}, "hypothesis_operations": [],
}
CRITIQUE = {"verdict": "keep", "identified_risk": "No material risk.", "evidence": [], "recommended_change": None}


class FakeRoles:
    def __init__(self):
        self.calls = []

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        self.calls.append(role)
        if role in {"one-shot", "proposal", "thesis"}:
            return dict(DECISION)
        if role in {"critique", "antithesis"}:
            return dict(CRITIQUE)
        if role == "revision":
            return {"critique": dict(CRITIQUE), "final_decision": dict(DECISION)}
        if role == "synthesis":
            return {"choice": "retain", "rationale": "The proposal is supported.", "final_decision": dict(DECISION)}
        raise AssertionError(role)


class DecisionTests(unittest.TestCase):
    def test_modes_make_exactly_one_two_and_three_calls(self) -> None:
        expected = {
            "one_shot": ["one-shot"],
            "critique_revise": ["proposal", "revision"],
            "full_hegel": ["thesis", "antithesis", "synthesis"],
        }
        for mode, calls in expected.items():
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                store = make_store(Path(temporary), f"run-{mode}")
                roles = FakeRoles()
                observed = []
                engine = create_engine(
                    mode,
                    roles,
                    GenerationConfig(),
                    store,
                    lambda decision_id, stage, payload: observed.append((decision_id, stage, payload)),
                )
                result = engine.decide({}, turn_id=0, decision_id="D0000")
                self.assertEqual(calls, roles.calls)
                self.assertEqual("look", result.final_decision["input"]["text"])
                self.assertEqual("D0000", observed[0][0])
                expected_stages = {
                    "one_shot": ["one-shot"],
                    "critique_revise": ["proposal", "critic", "revision"],
                    "full_hegel": ["thesis", "antithesis", "synthesis"],
                }
                self.assertEqual(expected_stages[mode], [item[1] for item in observed])

    def test_live_stage_format_includes_decision_critique_and_synthesis_fields(self) -> None:
        decision = {
            **DECISION,
            "evidence": [{"turn_id": 3, "fact": "The hatch is visibly open."}],
        }
        thesis = format_decision_stage("D0003", "thesis", decision)
        self.assertIn("DECISION · D0003 · THESIS", thesis)
        self.assertIn("Intent: Inspect.", thesis)
        self.assertIn("Turn 3: The hatch is visibly open.", thesis)
        self.assertIn("Expected consequence: The game may describe nearby details.", thesis)
        self.assertIn("Repeat justification: <not a repeat>", thesis)
        self.assertIn("Proposed input: look [line]", thesis)

        critic = format_decision_stage("D0003", "antithesis", CRITIQUE)
        self.assertIn("Verdict: keep", critic)
        self.assertIn("Risk: No material risk.", critic)
        self.assertIn("Evidence: <none>", critic)
        self.assertIn("Recommendation: <none>", critic)

        synthesis = format_decision_stage(
            "D0003",
            "synthesis",
            {"choice": "retain", "rationale": "The evidence supports it.", "final_decision": decision},
        )
        self.assertIn("Choice: retain", synthesis)
        self.assertIn("Rationale: The evidence supports it.", synthesis)
        self.assertIn("Final decision:", synthesis)
        self.assertIn("  Intent: Inspect.", synthesis)

        forbidden = format_decision_stage(
            "D0003",
            "repeat-forbidden",
            {
                "input": {"kind": "line", "text": "look"},
                "reason": "no relevant newer evidence",
                "latest_matching_turn_id": 2,
            },
        )
        self.assertIn("Forbidden for this turn: look [line]", forbidden)
        self.assertIn("Latest matching attempt: turn 2", forbidden)

        adjudication = format_decision_stage(
            "D0003",
            "repeat-adjudication",
            {
                "verdict": "justified",
                "evidence": [{"turn_id": 3, "fact": "The hatch is now open."}],
                "reason": "The newer turn removes the prior obstacle.",
            },
        )
        self.assertIn("REPEAT ADJUDICATION", adjudication)
        self.assertIn("Verdict: justified", adjudication)
        self.assertIn("Turn 3: The hatch is now open.", adjudication)


if __name__ == "__main__":
    unittest.main()
