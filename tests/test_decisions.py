from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import GenerationConfig
from hegelplayer.decision import create_engine
from tests.helpers import make_store


DECISION = {
    "intent": "Inspect.", "evidence": [], "expected_consequence": "Learn more.",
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
                result = create_engine(mode, roles, GenerationConfig(), store).decide({}, turn_id=0, decision_id="D0000")
                self.assertEqual(calls, roles.calls)
                self.assertEqual("look", result.final_decision["input"]["text"])


if __name__ == "__main__":
    unittest.main()

