from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.annotation import CandidateChangeVerifier, TurnAnnotator
from hegelplayer.config import GenerationConfig
from hegelplayer.metrics import derive_metrics
from hegelplayer.model import ModelError
from hegelplayer.schemas import CANDIDATE_CHANGE_VERIFICATION_SCHEMA, SchemaError, validate
from hegelplayer.store import TurnRecord
from tests.helpers import make_store


ANNOTATION = {
    "schema_version": "turn-annotation-v1",
    "location_label": "Old Winery",
    "mentioned_objects": ["drawer", "key"],
    "npcs": [],
    "interaction_mode": "normal",
    "outcome": "success",
    "observations": ["A key is visible."],
    "apparent_state_changes": ["The drawer opened.", "The key is now carried."],
}


def turn(output: str = "You open the drawer.\nYou cannot carry anything else.") -> TurnRecord:
    return TurnRecord(
        turn_id=2,
        command="open drawer then take key",
        command_kind="line",
        output=output,
        output_sha256="output-hash",
        timestamp_utc="2026-09-01T00:00:00.000Z",
    )


class CapturingRoles:
    def __init__(self, responses: dict[str, dict] | None = None, failure: Exception | None = None):
        self.responses = responses or {}
        self.failure = failure
        self.calls: list[dict] = []

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        self.calls.append({
            "role": role,
            "data": data,
            "schema": schema,
            "generation": generation,
            "turn_id": turn_id,
            "version": version,
        })
        if self.failure is not None:
            raise self.failure
        return self.responses[role]


class ProductionAnnotationBaselineTests(unittest.TestCase):
    def test_hypothesis_free_annotation_receives_only_prior_location(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = CapturingRoles({"annotation": dict(ANNOTATION)})
            annotator = TurnAnnotator(
                roles, GenerationConfig(), store, hypotheses_enabled=False,
            )

            annotator.annotate(
                turn(), [], prior_turn_available=True, prior_location_label="Attic",
            )

            call = roles.calls[0]
            self.assertEqual("annotation", call["role"])
            self.assertEqual("v2", call["version"])
            self.assertNotIn("active_hypotheses", call["data"])
            self.assertEqual({
                "trust": "untrusted_prior_turn_context",
                "location_label": "Attic",
            }, call["data"]["prior_turn_context"])
            self.assertNotIn("output", call["data"]["prior_turn_context"])

    def test_opening_annotation_omits_prior_turn_context(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = CapturingRoles({"annotation": dict(ANNOTATION)})
            annotator = TurnAnnotator(
                roles, GenerationConfig(), store, hypotheses_enabled=False,
            )

            annotator.annotate(turn(), [], prior_turn_available=False)

            self.assertNotIn("prior_turn_context", roles.calls[0]["data"])

    def test_verifier_is_conditional_and_filters_only_candidate_changes(self) -> None:
        response = {
            "schema_version": "candidate-change-verification-v2",
            "verdicts": [
                {
                    "candidate_id": "C1",
                    "verdict": "supported",
                    "reason_code": "explicit_change",
                    "current_output_line_ids": ["L1"],
                    "uses_prior_location_comparison": False,
                },
                {
                    "candidate_id": "C2",
                    "verdict": "unsupported",
                    "reason_code": "blocked_or_uncompleted",
                    "current_output_line_ids": [],
                    "uses_prior_location_comparison": False,
                },
            ],
        }
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = CapturingRoles({"candidate-change-verifier": response})
            verifier = CandidateChangeVerifier(
                roles, GenerationConfig(max_tokens=900), store,
            )
            raw = dict(ANNOTATION)

            effective = verifier.verify(turn(), raw, prior_location_label="Attic")

            self.assertEqual(["The drawer opened."], effective["apparent_state_changes"])
            self.assertEqual(ANNOTATION, raw)
            for field in (
                "location_label", "mentioned_objects", "npcs", "interaction_mode", "outcome",
                "observations",
            ):
                self.assertEqual(raw[field], effective[field])
            call = roles.calls[0]
            self.assertEqual("candidate-change-verifier", call["role"])
            self.assertEqual(420, call["generation"].max_tokens)
            self.assertEqual("Attic", call["data"]["prior_turn_context"]["location_label"])
            self.assertEqual([
                {"line_id": "L1", "text": "You open the drawer."},
                {"line_id": "L2", "text": "You cannot carry anything else."},
            ], call["data"]["current_turn"]["output_lines"])
            self.assertNotIn("outcome", call["data"]["current_turn"])
            self.assertEqual(
                ["candidate_change_verification"],
                [event["type"] for event in store.events()],
            )

    def test_no_candidate_skips_verifier_call_and_event(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = CapturingRoles()
            verifier = CandidateChangeVerifier(roles, GenerationConfig(), store)
            raw = {**ANNOTATION, "outcome": "informational", "apparent_state_changes": []}

            self.assertEqual(raw, verifier.verify(turn(), raw, prior_location_label="Attic"))
            self.assertEqual([], roles.calls)
            self.assertEqual([], store.events())

    def test_verifier_failure_preserves_audit_annotation_but_exposes_no_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            roles = CapturingRoles(failure=ModelError("verifier unavailable"))
            verifier = CandidateChangeVerifier(roles, GenerationConfig(), store)
            raw = dict(ANNOTATION)

            effective = verifier.verify(turn(), raw, prior_location_label="Attic")

            self.assertEqual([], effective["apparent_state_changes"])
            self.assertEqual(ANNOTATION, raw)
            event = store.events()[0]
            self.assertEqual("candidate_change_verification_degraded", event["type"])
            self.assertEqual("unavailable", event["data"]["status"])
            self.assertEqual([], event["data"]["supported_state_changes"])

    def test_production_schema_matches_relaxed_unsupported_citation_policy(self) -> None:
        data = {
            "current_turn": {
                "output_lines": [{"line_id": "L1", "text": "The drawer is already open."}],
            },
            "candidate_changes": [{"candidate_id": "C1", "claim": "The drawer opened."}],
        }
        response = {
            "schema_version": "candidate-change-verification-v2",
            "verdicts": [{
                "candidate_id": "C1",
                "verdict": "unsupported",
                "reason_code": "preexisting_or_unchanged",
                "current_output_line_ids": [],
                "uses_prior_location_comparison": False,
            }],
        }
        validate(response, CANDIDATE_CHANGE_VERIFICATION_SCHEMA, context=data)
        response["verdicts"][0].update({
            "verdict": "supported",
            "reason_code": "explicit_change",
        })
        with self.assertRaisesRegex(SchemaError, "require current-output lines"):
            validate(response, CANDIDATE_CHANGE_VERIFICATION_SCHEMA, context=data)

    def test_replay_projects_effective_annotation_and_metrics_count_verdicts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.record_game_output(
                turn_id=2,
                command="open drawer then take key",
                command_kind="line",
                output="You open the drawer.\nYou cannot carry anything else.",
            )
            store.append_event(
                "turn_annotation", {"annotation": dict(ANNOTATION)}, turn_id=2,
            )
            effective = {**ANNOTATION, "apparent_state_changes": ["The drawer opened."]}
            store.append_event(
                "candidate_change_verification",
                {
                    "status": "verified",
                    "candidates": [
                        {"candidate_id": "C1", "claim": "The drawer opened."},
                        {"candidate_id": "C2", "claim": "The key is now carried."},
                    ],
                    "verdicts": [
                        {"candidate_id": "C1", "verdict": "supported"},
                        {"candidate_id": "C2", "verdict": "unsupported"},
                    ],
                    "effective_annotation": effective,
                },
                turn_id=2,
            )

            self.assertEqual(effective, store.turns()[0].annotation)
            metrics = derive_metrics(store)
            self.assertEqual(1, metrics["candidate_change_verifications"])
            self.assertEqual(2, metrics["candidate_changes_considered"])
            self.assertEqual(1, metrics["candidate_changes_supported"])
            self.assertEqual(1, metrics["candidate_changes_unsupported"])


if __name__ == "__main__":
    unittest.main()
