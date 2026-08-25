from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hegelplayer.annotation import TurnAnnotator
from hegelplayer.config import GenerationConfig
from hegelplayer.model import ModelRoleRunner, OpenAICompatibleClient
from hegelplayer.prompts import PromptRepository
from hegelplayer.schemas import ANNOTATION_SCHEMA
from hegelplayer.schemas import DECISION_SCHEMA, REPEAT_ADJUDICATION_SCHEMA, REPEAT_DECISION_SCHEMA
from hegelplayer.store import TurnRecord
from tests.helpers import make_store


ROOT = Path(__file__).resolve().parents[1]
VALID_ANNOTATION = {
    "schema_version": "turn-annotation-v1",
    "location_label": "Bedroom",
    "mentioned_objects": ["identification card"],
    "npcs": [],
    "interaction_mode": "normal",
    "outcome": "informational",
    "observations": ["The card was examined."],
    "apparent_state_changes": [],
    "hypothesis_relevance": [],
}


def response(content: str, *, completion_tokens: int) -> dict[str, object]:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": completion_tokens,
            "total_tokens": 100 + completion_tokens,
        },
    }


class ModelResilienceTests(unittest.TestCase):
    def test_repeat_repair_contract_retries_unchanged_unjustified_response(self) -> None:
        rejected = {
            "intent": "Leave the room.", "evidence": [],
            "expected_consequence": "The game may report movement east.",
            "repeat_justification": None,
            "input": {"kind": "line", "text": "go east"}, "hypothesis_operations": [],
        }
        invalid = {"resolution": "replace", "final_decision": rejected}
        replacement = {
            **rejected,
            "intent": "Inspect another exit.",
            "input": {"kind": "line", "text": "look north"},
        }
        valid = {"resolution": "replace", "final_decision": replacement}
        repair_input = {
            "context": {
                "current_turn": {"turn_id": 3, "output": "The portcullis rises."},
                "immediate_history": [],
                "retrieved_history": [],
            },
            "repeat_repair": {
                "rejected_decision": rejected,
                "assessment": {"latest_attempt_turn_id": 2},
            },
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([invalid, valid])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            result = roles.call(
                "one-shot", repair_input, REPEAT_DECISION_SCHEMA,
                GenerationConfig(max_attempts=2), turn_id=3,
            )

            self.assertEqual(valid, result)
            failed, completed = list(store.events())[-2:]
            self.assertEqual("model_call_failed", failed["type"])
            self.assertIn("must change the rejected input", failed["data"]["error"])
            self.assertEqual(2, completed["data"]["attempt"])

    def test_repeat_repair_accepts_justification_from_newer_supplied_turn(self) -> None:
        rejected = {
            "intent": "Leave the room.", "evidence": [],
            "expected_consequence": "The game may report movement east.",
            "repeat_justification": None,
            "input": {"kind": "line", "text": "go east"}, "hypothesis_operations": [],
        }
        justified = {
            **rejected,
            "evidence": [{"turn_id": 3, "fact": "The portcullis was raised."}],
            "repeat_justification": "The raised portcullis removes the obstruction, so movement may now succeed.",
        }
        repair_input = {
            "context": {
                "current_turn": {"turn_id": 3, "output": "The portcullis rises."},
                "immediate_history": [],
                "retrieved_history": [],
            },
            "repeat_repair": {
                "rejected_decision": rejected,
                "assessment": {"latest_attempt_turn_id": 2},
            },
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([{"resolution": "justify", "final_decision": justified}])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            result = roles.call(
                "one-shot", repair_input, REPEAT_DECISION_SCHEMA,
                GenerationConfig(max_attempts=1), turn_id=3,
            )
            self.assertEqual("justify", result["resolution"])

    def test_repeat_repair_rejects_newer_evidence_not_supplied_to_role(self) -> None:
        rejected = {
            "intent": "Leave.", "evidence": [], "expected_consequence": "Movement may succeed.",
            "repeat_justification": None, "input": {"kind": "line", "text": "east"},
            "hypothesis_operations": [],
        }
        invented = {
            **rejected,
            "evidence": [{"turn_id": 99, "fact": "The obstruction changed."}],
            "repeat_justification": "The obstruction changed.",
        }
        repair_input = {
            "context": {"current_turn": {"turn_id": 3, "output": "Still here."}},
            "repeat_repair": {
                "rejected_decision": rejected,
                "assessment": {"latest_attempt_turn_id": 2},
            },
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = ModelRoleRunner(
                QueueClient([{"resolution": "justify", "final_decision": invented}]),
                PromptRepository(ROOT / "prompts"), store,
            )
            with self.assertRaisesRegex(Exception, "post-command output or a supplied later turn"):
                roles.call(
                    "one-shot", repair_input, REPEAT_DECISION_SCHEMA,
                    GenerationConfig(max_attempts=1), turn_id=3,
                )

    def test_repeat_adjudicator_retries_target_or_turn_mismatch(self) -> None:
        packet = {
            "adjudicated_input": {"kind": "line", "text": "east"},
            "normalized_input": {"kind": "line", "text": "east"},
            "proposed_repeat_justification": None,
            "proposed_evidence": [],
            "latest_matching_execution": {"turn_id": 2, "command": "east", "output": "Antechamber."},
            "execution_predecessor": {"turn_id": 1, "output": "Drawbridge."},
            "derived_location_transition": None,
            "candidate_evidence_turns": [{"turn_id": 2, "output": "Antechamber."}],
        }
        invalid = {
            "adjudicated_input": {"kind": "line", "text": "west"},
            "latest_matching_turn_id": 1,
            "verdict": "unjustified",
            "evidence": [],
            "reason": "No relevant change.",
        }
        valid = {
            **invalid,
            "adjudicated_input": {"kind": "line", "text": "east"},
            "latest_matching_turn_id": 2,
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([invalid, valid])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            result = roles.call(
                "repeat-adjudicator",
                {"adjudication_packet": packet},
                REPEAT_ADJUDICATION_SCHEMA,
                GenerationConfig(max_attempts=2),
                turn_id=2,
            )
            self.assertEqual(valid, result)
            self.assertEqual(2, len(client.calls))
            self.assertIn(
                "does not match the requested repeat target",
                client.calls[1]["validation_feedback"]["error"],
            )

    def test_length_failure_doubles_only_the_retry_output_allowance(self) -> None:
        bodies = []
        replies = iter(
            [
                response("[]", completion_tokens=400) | {"choices": [{"message": {"content": "[]"}, "finish_reason": "length"}]},
                response(json.dumps({
                    "intent": "Inspect.", "evidence": [], "expected_consequence": "The game describes the room.",
                    "repeat_justification": None, "input": {"kind": "line", "text": "look"},
                    "hypothesis_operations": [],
                }), completion_tokens=80),
            ]
        )

        def fake_request(method, url, *, body, timeout):
            bodies.append(body)
            return next(replies)

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = OpenAICompatibleClient("http://127.0.0.1:1/v1", "test")
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            with patch.object(client, "_request", side_effect=fake_request):
                roles.call("one-shot", {}, DECISION_SCHEMA, GenerationConfig(max_tokens=400), turn_id=0)
            self.assertEqual([400, 800], [body["max_tokens"] for body in bodies])
            failed, completed = list(store.events())[-2:]
            self.assertEqual(800, failed["data"]["next_attempt_max_tokens"])
            self.assertEqual(800, completed["data"]["effective_max_tokens"])
            self.assertEqual(400, completed["data"]["configured_max_tokens"])

    def test_invalid_hypothesis_operation_is_retried_at_response_boundary(self) -> None:
        base_decision = {
            "intent": "Test the brass key.",
            "evidence": [{"turn_id": 0, "fact": "A brass key was found."}],
            "expected_consequence": "The game may report whether the key fits.",
            "repeat_justification": None,
            "input": {"kind": "line", "text": "unlock door with brass key"},
            "hypothesis_operations": [],
        }
        invalid = {
            **base_decision,
            "hypothesis_operations": [
                {
                    "operation": "create",
                    "hypothesis_id": "h1",
                    "statement": "The brass key may open the door.",
                    "status": "active",
                    "reason": "The key and door were observed.",
                    "evidence_turn_ids": [0],
                }
            ],
        }
        valid = {
            **base_decision,
            "hypothesis_operations": [
                {
                    "operation": "create",
                    "hypothesis_id": None,
                    "statement": "The brass key may open the door.",
                    "status": None,
                    "reason": "The key and door were observed.",
                    "evidence_turn_ids": [0],
                }
            ],
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([invalid, valid])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            result = roles.call(
                "one-shot", {}, DECISION_SCHEMA, GenerationConfig(max_attempts=2), turn_id=0
            )
            self.assertEqual(valid, result)
            events = list(store.events())
            self.assertEqual("model_call_failed", events[-2]["type"])
            self.assertIn("hypothesis_id must have type null", events[-2]["data"]["error"])
            feedback = events[-2]["data"]["next_validation_feedback"]
            self.assertEqual("SchemaError", feedback["error_type"])
            self.assertEqual(json.dumps(invalid), feedback["previous_response"])
            self.assertEqual(2, events[-1]["data"]["attempt"])
            self.assertEqual(feedback, events[-1]["data"]["validation_feedback"])
            self.assertIsNone(client.calls[0]["validation_feedback"])
            self.assertEqual(feedback, client.calls[1]["validation_feedback"])
            self.assertEqual(400, client.calls[1]["generation"].max_tokens)

    def test_truncated_json_is_retained_with_metadata_then_retried(self) -> None:
        truncated = '{"schema_version":"turn-annotation-v1","location_label":"Bedroom","mentioned_objects":['
        replies = iter(
            [
                response(truncated, completion_tokens=18),
                response(json.dumps(VALID_ANNOTATION), completion_tokens=72),
            ]
        )

        def fake_request(method, url, *, body, timeout):
            return next(replies)

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = OpenAICompatibleClient("http://127.0.0.1:1/v1", "test")
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            with patch.object(client, "_request", side_effect=fake_request):
                annotation = roles.call(
                    "annotation", {}, ANNOTATION_SCHEMA, GenerationConfig(max_attempts=2), turn_id=15
                )

            self.assertEqual(VALID_ANNOTATION, annotation)
            events = list(store.events())
            failed = events[-2]
            completed = events[-1]
            self.assertEqual("model_call_failed", failed["type"])
            self.assertEqual(truncated, failed["data"]["raw_response"])
            self.assertEqual("stop", failed["data"]["finish_reason"])
            self.assertEqual(18, failed["data"]["completion_tokens"])
            self.assertEqual(1, failed["data"]["attempt"])
            self.assertTrue(failed["data"]["will_retry"])
            self.assertEqual("model_call_completed", completed["type"])
            self.assertEqual(2, completed["data"]["attempt"])

    def test_exhausted_annotation_failures_create_degraded_advisory_record(self) -> None:
        truncated = '{"schema_version":"turn-annotation-v1","mentioned_objects":['

        def fake_request(method, url, *, body, timeout):
            return response(truncated, completion_tokens=12)

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = OpenAICompatibleClient("http://127.0.0.1:1/v1", "test")
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            annotator = TurnAnnotator(roles, GenerationConfig(max_attempts=2), store)
            turn = TurnRecord(15, "examine id card", "line", "A plastic card.", "sha", "now")
            with patch.object(client, "_request", side_effect=fake_request):
                annotation = annotator.annotate(turn, [])

            self.assertEqual("unknown", annotation["outcome"])
            self.assertEqual([], annotation["mentioned_objects"])
            events = list(store.events())
            self.assertEqual(2, sum(event["type"] == "model_call_failed" for event in events))
            degraded = next(event for event in events if event["type"] == "annotation_degraded")
            self.assertEqual(15, degraded["turn_id"])
            final = events[-1]
            self.assertEqual("turn_annotation", final["type"])
            self.assertTrue(final["data"]["degraded"])


if __name__ == "__main__":
    unittest.main()
