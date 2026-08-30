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
from hegelplayer.schemas import ANNOTATION_SCHEMA, HYPOTHESIS_FREE_ANNOTATION_SCHEMA
from hegelplayer.schemas import DECISION_SCHEMA, HYPOTHESIS_MAINTENANCE_SCHEMA, REPEAT_ADJUDICATION_SCHEMA, REPLACEMENT_DECISION_SCHEMA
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
    def test_replacement_contract_retries_forbidden_response_without_echoing_it(self) -> None:
        rejected = {
            "intent": "Leave the room.", "evidence": [],
            "expected_consequence": "The game may report movement east.",
            "input": {"kind": "line", "text": "go east"}
        }
        invalid = rejected
        replacement = {
            **rejected,
            "intent": "Inspect another exit.",
            "input": {"kind": "line", "text": "look north"},
        }
        valid = replacement
        repair_input = {
            "application_control": {
                "required_action": "choose_replacement",
                "forbidden_inputs": [
                    {"id": "F1", "kind": "line", "normalized_text": "go east"},
                ],
            },
            "untrusted_game_context": {
                "current_turn": {"turn_id": 3, "output": "The portcullis rises."},
                "immediate_history": [],
                "retrieved_history": [],
            },
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([invalid, valid])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            result = roles.call(
                "one-shot-repair", repair_input, REPLACEMENT_DECISION_SCHEMA,
                GenerationConfig(max_attempts=2), turn_id=3,
            )

            self.assertEqual(valid, result)
            failed, completed = list(store.events())[-2:]
            self.assertEqual("model_call_failed", failed["type"])
            self.assertIn("forbidden input F1", failed["data"]["error"])
            feedback = client.calls[1]["validation_feedback"]
            self.assertNotIn("previous_response", feedback)
            self.assertIn("Return a different input", feedback["required_correction"])
            self.assertEqual(2, completed["data"]["attempt"])

    def test_replacement_contract_rejects_removed_repeat_justification_field(self) -> None:
        rejected = {
            "intent": "Leave the room.", "evidence": [],
            "expected_consequence": "The game may report movement east.",
            "input": {"kind": "line", "text": "go east"}
        }
        invalid = {
            **rejected,
            "input": {"kind": "line", "text": "north"},
            "repeat_justification": "Try it anyway.",
        }
        repair_input = {
            "application_control": {
                "required_action": "choose_replacement",
                "forbidden_inputs": [
                    {"id": "F1", "kind": "line", "normalized_text": "go east"},
                ],
            },
            "untrusted_game_context": {},
        }
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([invalid])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            with self.assertRaisesRegex(Exception, "unexpected fields: repeat_justification"):
                roles.call(
                    "one-shot-repair", repair_input, REPLACEMENT_DECISION_SCHEMA,
                    GenerationConfig(max_attempts=1), turn_id=3,
                )

    def test_repeat_adjudicator_retries_target_or_turn_mismatch(self) -> None:
        packet = {
            "adjudicated_input": {"kind": "line", "text": "east"},
            "normalized_input": {"kind": "line", "text": "east"},
            "timeline": {
                "state_before_matching_command": {"turn_id": 1, "location_label": "Drawbridge"},
                "matching_command": {
                    "issued_from_state_turn_id": 1,
                    "resulting_state_turn_id": 2,
                    "input": {"kind": "line", "text": "east"},
                },
                "state_after_matching_command": {"turn_id": 2, "location_label": "Antechamber"},
                "current_decision_state": {"turn_id": 2, "location_label": "Antechamber"},
                "state_after_is_current_decision_state": True,
            },
            "derived_location_transition": None,
            "canonical_turn_records": [
                {"turn_id": 1, "output": "Drawbridge."},
                {"turn_id": 2, "command": "east", "output": "Antechamber."},
            ],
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
                    "input": {"kind": "line", "text": "look"},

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
        invalid = {
            "operations": [
                {
                    "operation": "create",
                    "hypothesis_id": "h1",
                    "statement": "The brass key may open the door.",
                    "disproof_condition": "The game explicitly says the brass key does not fit the door.",
                    "decision_relevance": "Determines whether another route through the door is needed.",
                    "reason": "The key and door were observed.",
                    "evidence_turn_ids": [0],
                }
            ],
        }
        valid = {
            "operations": [
                {
                    "operation": "create",
                    "hypothesis_id": None,
                    "statement": "The brass key may open the door.",
                    "disproof_condition": "The game explicitly says the brass key does not fit the door.",
                    "decision_relevance": "Determines whether another route through the door is needed.",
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
                "hypothesis-maintenance",
                {"current_turn": {"turn_id": 0}, "active_hypotheses": []},
                HYPOTHESIS_MAINTENANCE_SCHEMA,
                GenerationConfig(max_attempts=2),
                turn_id=0,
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

    def test_hypothesis_transition_must_match_current_annotation(self) -> None:
        invalid = {"operations": [{
            "operation": "falsify", "hypothesis_id": "H0001",
            "reason": "The test was inconclusive.", "evidence_turn_ids": [4],
        }]}
        valid = {"operations": []}
        from tests.helpers import QueueClient

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            client = QueueClient([invalid, valid])
            roles = ModelRoleRunner(client, PromptRepository(ROOT / "prompts"), store)
            context = {
                "current_turn": {
                    "turn_id": 4,
                    "annotation": {"hypothesis_relevance": [{
                        "hypothesis_id": "H0001", "relation": "neutral",
                        "evidence": "The parser did not understand the command.",
                    }]},
                },
                "active_hypotheses": [{"id": "H0001"}],
            }
            result = roles.call(
                "hypothesis-maintenance", context, HYPOTHESIS_MAINTENANCE_SCHEMA,
                GenerationConfig(max_attempts=2), turn_id=4,
            )
            self.assertEqual(valid, result)
            failed = [event for event in store.events() if event["type"] == "model_call_failed"]
            self.assertEqual(1, len(failed))
            self.assertIn("requires current annotation relation disproves", failed[0]["data"]["error"])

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

    def test_disabled_hypotheses_select_the_hypothesis_free_annotation_path(self) -> None:
        class CapturingRoles:
            def __init__(self) -> None:
                self.call_data = None

            def call(
                self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"
            ):
                self.call_data = (role, data, schema, version)
                return {
                    "schema_version": "turn-annotation-v1",
                    "location_label": "Lantern Gallery",
                    "mentioned_objects": [],
                    "npcs": [],
                    "interaction_mode": "normal",
                    "outcome": "success",
                    "observations": [],
                    "apparent_state_changes": ["The player is now in the Lantern Gallery."],
                }

        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = CapturingRoles()
            annotator = TurnAnnotator(
                roles,
                GenerationConfig(),
                store,
                hypotheses_enabled=False,
            )
            turn = TurnRecord(2, "north", "line", "Lantern Gallery", "sha", "now")
            annotation = annotator.annotate(turn, [{"id": "H0001"}])

        role, data, schema, version = roles.call_data
        self.assertEqual("annotation", role)
        self.assertEqual({"turn"}, set(data))
        self.assertIs(schema, HYPOTHESIS_FREE_ANNOTATION_SCHEMA)
        self.assertEqual("v2", version)
        self.assertNotIn("hypothesis_relevance", annotation)


if __name__ == "__main__":
    unittest.main()
