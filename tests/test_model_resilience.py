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
from hegelplayer.store import TurnRecord
from tests.helpers import make_store


ROOT = Path(__file__).resolve().parents[1]
VALID_ANNOTATION = {
    "schema_version": "turn-annotation-v1",
    "location_label": "Bedroom",
    "entities": ["identification card"],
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
    def test_truncated_json_is_retained_with_metadata_then_retried(self) -> None:
        truncated = '{"schema_version":"turn-annotation-v1","location_label":"Bedroom","entities":['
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
        truncated = '{"schema_version":"turn-annotation-v1","entities":['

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
            self.assertEqual([], annotation["entities"])
            events = list(store.events())
            self.assertEqual(2, sum(event["type"] == "model_call_failed" for event in events))
            degraded = next(event for event in events if event["type"] == "annotation_degraded")
            self.assertEqual(15, degraded["turn_id"])
            final = events[-1]
            self.assertEqual("turn_annotation", final["type"])
            self.assertTrue(final["data"]["degraded"])


if __name__ == "__main__":
    unittest.main()
