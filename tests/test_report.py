from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

from hegelplayer.config import RetrievalConfig
from hegelplayer.cli import report_main
from hegelplayer.report import capture_run_snapshot, render_mechanics_report, write_mechanics_report
from hegelplayer.retrieval import RetrievalIndex
from hegelplayer.store import atomic_write_json
from tests.helpers import make_store


ANNOTATION = {
    "schema_version": "turn-annotation-v1",
    "location_label": "Hall",
    "mentioned_objects": ["wallet"],
    "npcs": [],
    "interaction_mode": "normal",
    "outcome": "informational",
    "observations": ["A name is visible."],
    "apparent_state_changes": [],
    "hypothesis_relevance": [],
}


class ReportTests(unittest.TestCase):
    def _populated_store(self, root: Path):
        store = make_store(root)
        hostile = "Wallet contents.\n```md\n</details><script>bad()</script>\n```"
        store.append_event("run_started", {"game_path": "/ignored/story.z5"})
        store.record_game_output(turn_id=0, command=None, command_kind=None, output=hostile)
        store.append_event(
            "model_call_completed",
            {
                "role": "annotation", "attempt": 1, "max_attempts": 2,
                "prompt_sha256": "abc", "input": {"turn": {"output": hostile}},
                "parsed_response": ANNOTATION, "raw_response": json.dumps(ANNOTATION),
                "validation_feedback": {"error": "prior response was invalid", "previous_response": "{}"},
                "duration_seconds": 0.2, "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                "schema_enforcement": "omlx_native_structured_outputs",
                "http_diagnostics": {"x-request-id": "request-123"},
            },
            turn_id=0,
        )
        store.append_event(
            "turn_annotation",
            {"annotation": ANNOTATION, "source_output_sha256": store.turns()[0].output_sha256, "degraded": False},
            turn_id=0,
        )
        store.append_event(
            "retrieval_performed",
            {"enabled": True, "query_terms": ["wallet"], "candidates": [], "selected": [],
             "exclusions": [], "characters_used": 0, "budget": {"max_turns": 4, "max_characters": 1000}},
            turn_id=0,
        )
        store.append_event(
            "hypothesis_created",
            {"hypothesis": {"id": "H0001", "statement": "The wallet identifies the protagonist.",
             "disproof_condition": "The game explicitly identifies the wallet as belonging to someone else.",
             "decision_relevance": "Determines whether the wallet can establish the protagonist's identity.",
             "created_turn_id": 0, "status": "active", "evidence_turn_ids": [0], "history": []}},
            turn_id=0,
            decision_id="D0000",
        )
        store.append_event(
            "hypothesis_created",
            {"hypothesis": {"id": "H0002", "statement": "The silver seal opens the archive.",
             "disproof_condition": "The game explicitly says the silver seal does not fit the archive lock.",
             "decision_relevance": "Determines whether another archive key must be found.",
             "created_turn_id": 0, "status": "active", "evidence_turn_ids": [0], "history": []}},
            turn_id=0,
            decision_id="D0000",
        )
        store.append_event(
            "hypothesis_resolved",
            {"hypothesis_id": "H0002", "change": {
                "turn_id": 0, "operation": "resolve", "from": "active", "to": "resolved",
                "reason": "The archive opens.", "evidence_turn_ids": [0],
            }},
            turn_id=0,
            decision_id="D0000",
        )
        decision = {
            "intent": "Learn the protagonist's identity.", "evidence": [{"turn_id": 0, "claim": "wallet"}],
            "expected_consequence": "The game describes identifying contents.",
            "input": {"kind": "line", "text": "examine wallet"}, "hypothesis_operations": [],
        }
        store.append_event("player_proposal", {"mode": "one_shot", "decision": decision, "final": True}, turn_id=0, decision_id="D0000")
        store.append_event(
            "repeat_adjudication_completed",
            {
                "stage": "one-shot",
                "input": decision["input"],
                "adjudicated_input": decision["input"],
                "latest_matching_turn_id": 0,
                "timeline": {
                    "state_before_matching_command": None,
                    "matching_command": {
                        "issued_from_state_turn_id": None,
                        "resulting_state_turn_id": 0,
                        "input": decision["input"],
                    },
                    "state_after_matching_command": {"turn_id": 0, "location_label": "Hall"},
                    "current_decision_state": {"turn_id": 0, "location_label": "Hall"},
                    "state_after_is_current_decision_state": True,
                },
                "canonical_evidence_turn_ids": [0],
                "evidence_timing": [],
                "derived_location_transition": None,
                "verdict": "insufficient_evidence",
                "evidence": [],
                "reason": "No relevant newer change was supplied.",
            },
            turn_id=0,
            decision_id="D0000",
        )
        store.append_event("human_checkpoint", {"model_proposed_input": decision["input"], "comment": None,
                           "override_input": None, "actual_input": decision["input"]}, turn_id=0, decision_id="D0000")
        store.append_event("command_executed", {"input": decision["input"], "ready_reason": "prompt"}, turn_id=1, decision_id="D0000")
        store.append_event("future_event", {"opaque": hostile}, turn_id=0)
        index = RetrievalIndex(store.retrieval_path, RetrievalConfig())
        index.rebuild(store)
        index.close()
        return store

    def test_deterministic_complete_chronicle_escapes_untrusted_text(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = self._populated_store(Path(temporary))
            first = render_mechanics_report(capture_run_snapshot(store))
            second = render_mechanics_report(capture_run_snapshot(store))
            self.assertEqual(first, second)
            self.assertIn("Manifest status: created", first)
            self.assertIn("Point-in-time active-run snapshot", first)
            self.assertIn("Exact model input/context", first)
            self.assertIn("Trusted structured-retry feedback", first)
            self.assertIn("Structured-output enforcement: omlx_native_structured_outputs", first)
            self.assertIn("Selected HTTP diagnostics", first)
            self.assertIn("Post-turn active hypotheses", first)
            self.assertIn("H0001", first)
            self.assertIn("Resolved H0002", first)
            self.assertNotIn("- H0002: The silver seal", first)
            self.assertIn("verdict **insufficient_evidence**", first)
            self.assertNotIn("Repeat justification:", first)
            self.assertIn("Derived location transition (non-authoritative)", first)
            self.assertIn("Labeled repeat-adjudication timeline", first)
            self.assertIn("Canonical evidence turn records: [0]", first)
            self.assertIn("future_event", first)
            self.assertEqual(1, first.count("<summary>Complete event data</summary>"))
            self.assertIn("Unknown event type; the complete canonical event follows.", first)
            model_section = first[first.index("### model_call_completed"):first.index("### turn_annotation")]
            self.assertNotIn("Complete event data", model_section)
            self.assertIn("SQLite comparison: **match**", first)
            self.assertNotIn("<script>bad()", first)
            self.assertIn("&lt;script&gt;bad()&lt;/script&gt;", first)
            self.assertIn("```md", first)

    def test_snapshot_reads_the_active_event_boundary_once(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = self._populated_store(Path(temporary))
            with patch.object(store, "events", wraps=store.events) as events:
                snapshot = capture_run_snapshot(store)
            self.assertEqual(1, events.call_count)
            self.assertEqual(snapshot.events[-1]["event_id"], "E00000013")

    def test_report_renders_candidate_change_verification_as_known_event(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            effective = {**ANNOTATION, "apparent_state_changes": ["The drawer opened."]}
            store.append_event(
                "candidate_change_verification",
                {
                    "status": "verified",
                    "source_output_sha256": "abc123",
                    "candidates": [
                        {"candidate_id": "C1", "claim": "The drawer opened."},
                        {"candidate_id": "C2", "claim": "The key is carried."},
                    ],
                    "verdicts": [
                        {"candidate_id": "C1", "verdict": "supported", "current_output_line_ids": ["L1"]},
                        {"candidate_id": "C2", "verdict": "unsupported", "current_output_line_ids": []},
                    ],
                    "supported_state_changes": ["The drawer opened."],
                    "effective_annotation": effective,
                },
                turn_id=1,
            )

            report = render_mechanics_report(capture_run_snapshot(store))

            self.assertIn("1 supported, 1 unsupported, 0 uncertain", report)
            self.assertIn("Verification verdicts and line citations", report)
            self.assertIn("Supported changes exposed downstream", report)
            self.assertNotIn("Unknown event type", report)

    def test_report_renders_offline_hypothesis_quality_signals(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            annotation = {
                **ANNOTATION,
                "location_label": "Tower",
                "hypothesis_relevance": [],
            }
            store.append_event(
                "turn_annotation",
                {"annotation": annotation, "degraded": False},
                turn_id=3,
            )
            store.append_event(
                "hypothesis_created",
                {"hypothesis": {
                    "id": "H0007",
                    "statement": "The player is in the tower and needs to find a door or a rope.",
                    "disproof_condition": "The player finds a door.",
                    "decision_relevance": "Determines what the player should search for.",
                    "created_turn_id": 3,
                    "status": "active",
                    "evidence_turn_ids": [3],
                    "history": [],
                }},
                turn_id=3,
            )
            store.append_event(
                "hypothesis_retired",
                {"hypothesis_id": "H0007", "change": {
                    "turn_id": 4,
                    "operation": "retire",
                    "from": "active",
                    "to": "retired",
                    "reason": "The location changed.",
                    "evidence_turn_ids": [4],
                }},
                turn_id=4,
            )

            snapshot = capture_run_snapshot(store)
            signals = snapshot.metrics["offline_hypothesis_diagnostic_signals"]
            self.assertEqual(1, snapshot.metrics["offline_hypotheses_with_signals"])
            self.assertEqual(1, signals["statement_contains_and"])
            self.assertEqual(1, signals["statement_contains_or"])
            self.assertEqual(1, signals["player_action_prescription"])
            self.assertEqual(1, signals["mentions_creation_turn_location"])
            self.assertEqual(1, signals["disproof_describes_player_task_completion"])
            self.assertEqual(1, signals["retired_within_two_turns"])
            self.assertEqual(1, signals["retired_without_decisive_relationship"])

            report = render_mechanics_report(snapshot)
            self.assertIn("Offline hypothesis diagnostics", report)
            self.assertIn("human review only", report)
            self.assertIn("H0007", report)
            self.assertIn("`statement_contains_or`", report)
            self.assertIn("The player finds a door.", report)

    def test_prompt_snapshot_and_verified_old_run_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = make_store(root / "runs")
            text = "Exact role prompt.\n"
            digest = hashlib.sha256(text.encode()).hexdigest()
            manifest = store.read_manifest()
            manifest["prompts"] = {
                "one-shot": {"filename": "one-shot-v1.system.txt", "version": "v1", "sha256": digest,
                             "snapshot": "prompts/one-shot-v1.system.txt"}
            }
            atomic_write_json(store.manifest_path, manifest)
            snapshot_path = store.directory / "prompts" / "one-shot-v1.system.txt"
            snapshot_path.parent.mkdir()
            snapshot_path.write_text(text, encoding="utf-8")
            evidence = capture_run_snapshot(store).prompts[0]
            self.assertEqual(text, evidence.text)
            self.assertEqual("SHA-256 match", evidence.verification)
            self.assertEqual(
                ["decision_v1"],
                [schema["name"] for schema in evidence.schemas],
            )
            self.assertIn("exact historical contracts were not recorded", evidence.schema_source)
            report = render_mechanics_report(capture_run_snapshot(store))
            self.assertLess(report.index("Exact system prompt"), report.index("Structured response schema: decision_v1"))

            snapshot_path.unlink()
            manifest = store.read_manifest()
            del manifest["prompts"]["one-shot"]["snapshot"]
            atomic_write_json(store.manifest_path, manifest)
            fallback = root / "old-prompts"
            fallback.mkdir()
            (fallback / "one-shot-v1.system.txt").write_text(text, encoding="utf-8")
            evidence = capture_run_snapshot(store, fallback).prompts[0]
            self.assertIn("verified fallback", evidence.source)
            (fallback / "one-shot-v1.system.txt").write_text("changed", encoding="utf-8")
            evidence = capture_run_snapshot(store, fallback).prompts[0]
            self.assertIsNone(evidence.text)
            self.assertIn("hash mismatch", evidence.verification)

    def test_report_prefers_exact_schemas_recorded_with_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            manifest = store.read_manifest()
            manifest["prompts"] = {
                "annotation": {
                    "filename": "annotation-v1.system.txt",
                    "version": "v1",
                    "sha256": "missing",
                    "schemas": [{"name": "historical_annotation", "strict": True, "schema": {"type": "object"}}],
                }
            }
            atomic_write_json(store.manifest_path, manifest)
            evidence = capture_run_snapshot(store).prompts[0]
            self.assertEqual("historical_annotation", evidence.schemas[0]["name"])
            self.assertIn("exact contracts recorded", evidence.schema_source)
            report = render_mechanics_report(capture_run_snapshot(store))
            self.assertIn("Structured response schema: historical_annotation", report)

    def test_report_renders_per_turn_forbidden_repeat_mechanics(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.append_event(
                "repeat_command_forbidden",
                {
                    "stage": "one-shot-repair",
                    "input": {"kind": "line", "text": "look"},
                    "reason": "no relevant newer evidence",
                    "latest_matching_turn_id": 1,
                    "forbidden_count": 1,
                },
                turn_id=2,
                decision_id="D0002",
            )
            store.append_event(
                "repeat_forbidden_proposal_rejected",
                {
                    "repair_round": 2,
                    "decision": {"input": {"kind": "line", "text": "look"}},
                    "forbidden_commands": [{"input": {"kind": "line", "text": "look"}}],
                },
                turn_id=2,
                decision_id="D0002",
            )
            store.append_event(
                "repeat_repair_context_prepared",
                {
                    "repair_round": 4,
                    "context_view": "systematic_leave_one_out_1",
                    "current_turn_id": 2,
                    "immediate_turn_ids": [0, 1],
                    "retrieved_turn_ids": [3],
                    "dropped_turn_ids": [4],
                    "backfilled_turn_ids": [3],
                },
                turn_id=2,
                decision_id="D0002",
            )
            store.append_event(
                "repeat_repair_fallback_used",
                {
                    "fallback_source": "deterministic_repeat_repair_fallback",
                    "fallback_decision": {"input": {"kind": "line", "text": "inventory"}},
                    "fallback_assessment": {"repeated": False},
                    "replaced_decision": {"input": {"kind": "line", "text": "look"}},
                },
                turn_id=2,
                decision_id="D0002",
            )
            report = render_mechanics_report(capture_run_snapshot(store))
            self.assertIn("Forbidden for this decision turn", report)
            self.assertIn("proposed a command already forbidden", report)
            self.assertIn("systematic_leave_one_out_1", report)
            self.assertIn("Dropped turns [4]; backfilled turns [3]", report)
            self.assertIn("deterministic_repeat_repair_fallback", report)

    def test_sqlite_match_mismatch_missing_and_absent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = self._populated_store(root)
            self.assertEqual("match", capture_run_snapshot(store).index_verification[0]["status"])
            connection = sqlite3.connect(store.retrieval_path)
            connection.execute("UPDATE turns SET outcome = 'blocked' WHERE turn_id = 0")
            connection.commit()
            connection.close()
            self.assertEqual("mismatch", capture_run_snapshot(store).index_verification[0]["status"])
            connection = sqlite3.connect(store.retrieval_path)
            connection.execute("DELETE FROM turn_fts WHERE rowid = 0")
            connection.commit()
            connection.close()
            self.assertEqual("missing row", capture_run_snapshot(store).index_verification[0]["status"])
            store.retrieval_path.unlink()
            snapshot = capture_run_snapshot(store)
            self.assertEqual("verification unavailable", snapshot.index_verification[0]["status"])
            self.assertIn("index absent", snapshot.index_note)

    def test_locked_index_is_best_effort_and_cli_supports_custom_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = self._populated_store(root)
            connection = sqlite3.connect(store.retrieval_path)
            connection.execute("BEGIN EXCLUSIVE")
            try:
                snapshot = capture_run_snapshot(store)
                self.assertEqual("verification unavailable", snapshot.index_verification[0]["status"])
                self.assertIn("unavailable", snapshot.index_note)
            finally:
                connection.rollback()
                connection.close()

            output = root / "custom.md"
            stdout = __import__("io").StringIO()
            with patch("sys.argv", ["hegel-report", str(store.directory), "--output", str(output)]):
                with redirect_stdout(stdout):
                    self.assertEqual(0, report_main())
            self.assertTrue(output.is_file())
            self.assertEqual(str(output.resolve()), json.loads(stdout.getvalue())["report"])

    def test_atomic_output_replaces_existing_report(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = self._populated_store(Path(temporary))
            store.mechanics_path.write_text("old", encoding="utf-8")
            path = write_mechanics_report(store)
            self.assertEqual(store.mechanics_path, path)
            self.assertTrue(path.read_text(encoding="utf-8").startswith("# HegelPlayer"))
            self.assertEqual([], list(store.directory.glob(".mechanics.md.*.tmp")))


if __name__ == "__main__":
    unittest.main()
