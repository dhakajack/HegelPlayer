from __future__ import annotations

from pathlib import Path
from contextlib import redirect_stdout
import io
import tempfile
import unittest

from hegelplayer.checkpoint import ConsoleCheckpoint
from hegelplayer.interpreter import InterpreterInput
from hegelplayer.metrics import derive_metrics
from tests.helpers import make_store


class CheckpointMetricsTests(unittest.TestCase):
    def test_checkpoint_bracket_syntax_accepts_letters_and_arrow_keys(self) -> None:
        self.assertEqual(InterpreterInput("q", "key"), ConsoleCheckpoint._parse_override("[q]"))
        self.assertEqual(InterpreterInput("LEFT", "key"), ConsoleCheckpoint._parse_override("[left]"))
        self.assertEqual(InterpreterInput("[F12]", "line"), ConsoleCheckpoint._parse_override("[F12]"))

    def test_checkpoint_preserves_exact_comment_proposal_override_and_actual(self) -> None:
        answers = iter(["  Try the other wording.  ", "open red door"])
        checkpoint = ConsoleCheckpoint(True, lambda prompt: next(answers))
        with redirect_stdout(io.StringIO()):
            result = checkpoint.review(InterpreterInput("open door"))
        self.assertEqual("  Try the other wording.  ", result.comment)
        self.assertEqual("open door", result.model_proposed_input.text)
        self.assertEqual("open red door", result.override_input.text)
        self.assertEqual("open red door", result.actual_input.text)
        self.assertFalse(result.end_run_requested)

    def test_checkpoint_prints_the_proposed_input_kind(self) -> None:
        answers = iter(["", ""])
        checkpoint = ConsoleCheckpoint(True, lambda prompt: next(answers))
        output = io.StringIO()
        with redirect_stdout(output):
            checkpoint.review(InterpreterInput("BACKSPACE", "key"))
        self.assertIn("Model proposes: [key] BACKSPACE", output.getvalue())

    def test_quit_override_ends_run_but_an_accepted_model_quit_does_not(self) -> None:
        override_answers = iter(["stop here", "  QuIt  "])
        checkpoint = ConsoleCheckpoint(True, lambda prompt: next(override_answers))
        with redirect_stdout(io.StringIO()):
            stopped = checkpoint.review(InterpreterInput("look"))
        self.assertTrue(stopped.end_run_requested)
        self.assertEqual("  QuIt  ", stopped.override_input.text)
        self.assertIsNone(stopped.actual_input)

        accepted_answers = iter(["", ""])
        checkpoint = ConsoleCheckpoint(True, lambda prompt: next(accepted_answers))
        with redirect_stdout(io.StringIO()):
            accepted = checkpoint.review(InterpreterInput("quit"))
        self.assertFalse(accepted.end_run_requested)
        self.assertEqual(InterpreterInput("quit"), accepted.actual_input)

    def test_metrics_are_derived_from_events(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.append_event("model_call_completed", {"role": "annotation", "attempt": 1, "total_tokens": 12, "duration_seconds": 0.5, "configured_max_tokens": 400, "effective_max_tokens": 400})
            store.append_event("model_call_failed", {"role": "one-shot", "attempt": 1, "will_retry": True, "finish_reason": "length", "configured_max_tokens": 400, "effective_max_tokens": 400})
            store.append_event("model_call_failed", {"role": "one-shot", "attempt": 2, "will_retry": False, "finish_reason": "length", "configured_max_tokens": 400, "effective_max_tokens": 800})
            store.append_event("annotation_degraded", {"error": "invalid JSON"})
            checkpoint = {
                "comment": "help", "override_input": {"kind": "line", "text": "look"},
                "model_proposed_input": {"kind": "line", "text": "wait"}, "actual_input": {"kind": "line", "text": "look"},
            }
            store.append_event("human_checkpoint", checkpoint)
            for _ in range(2):
                store.append_event("command_executed", {"input": {"kind": "line", "text": "look"}})
            store.append_event("repeat_proposal_detected", {})
            store.append_event("repeat_proposal_rejected", {})
            store.append_event("repeat_proposal_repaired", {})
            store.append_event("repeat_repair_started", {})
            store.append_event("repeat_command_forbidden", {})
            store.append_event("repeat_forbidden_proposal_rejected", {})
            store.append_event("repeat_repair_failed", {"error": "$.final_decision must change the rejected input when resolution is replace"})
            store.append_event("repeat_repair_failed", {"error": "$.final_decision.input matches a command forbidden for this turn"})
            store.append_event("repeat_repair_failed", {"error": "$.input matches forbidden input F1; choose a different input"})
            store.append_event("repeat_repair_exhausted", {})
            store.append_event("repeat_adjudication_completed", {"verdict": "justified", "evidence_timing": ["same_execution_post_output"]})
            store.append_event("repeat_adjudication_completed", {"verdict": "insufficient_evidence"})
            store.append_event("repeat_adjudication_completed", {"verdict": "unjustified"})
            store.append_event("repeat_adjudication_failed", {"verdict": "insufficient_evidence"})
            store.append_event("hypothesis_created", {})
            store.append_event("hypothesis_falsified", {})
            store.append_event("hypothesis_resolved", {})
            store.append_event("hypothesis_retired", {})
            metrics = derive_metrics(store)
            self.assertEqual(1, metrics["human_overrides"])
            self.assertEqual(0, metrics["human_quit_requests"])
            self.assertEqual(1, metrics["consecutive_exact_command_repeats"])
            self.assertEqual(12, metrics["reported_total_tokens"])
            self.assertEqual(3, metrics["model_attempts"])
            self.assertEqual(1, metrics["model_retries"])
            self.assertEqual(1, metrics["degraded_annotations"])
            self.assertEqual(1, metrics["executed_command_recurrences"])
            self.assertEqual(1, metrics["distinct_repeated_commands"])
            self.assertEqual(2, metrics["maximum_command_frequency"])
            self.assertEqual(1, metrics["repeat_proposals_detected"])
            self.assertEqual(1, metrics["repeat_proposals_rejected"])
            self.assertEqual(1, metrics["repeat_proposals_repaired"])
            self.assertEqual(2, metrics["initial_model_attempts"])
            self.assertEqual(1, metrics["initial_attempt_length_failures"])
            self.assertEqual(0.5, metrics["initial_attempt_length_failure_rate"])
            self.assertEqual({"one-shot": 1}, metrics["initial_attempt_length_failures_by_role"])
            self.assertEqual(1, metrics["retry_attempt_length_failures"])
            self.assertEqual(1, metrics["length_escalated_attempts"])
            self.assertEqual(3, metrics["repeat_repairs_failed"])
            self.assertEqual(1, metrics["repeat_repair_failures_unchanged_input"])
            self.assertEqual(2, metrics["repeat_repair_failures_forbidden_input"])
            self.assertEqual(1, metrics["repeat_repairs_exhausted"])
            self.assertEqual(1, metrics["repeat_repair_rounds_started"])
            self.assertEqual(1, metrics["repeat_commands_forbidden"])
            self.assertEqual(1, metrics["forbidden_repeat_proposals_rejected"])
            self.assertEqual(4, metrics["repeat_adjudications"])
            self.assertEqual(1, metrics["repeat_adjudications_justified"])
            self.assertEqual(1, metrics["repeat_adjudications_justified_same_execution"])
            self.assertEqual(2, metrics["repeat_adjudications_insufficient_evidence"])
            self.assertEqual(1, metrics["repeat_adjudications_unjustified"])
            self.assertEqual(1, metrics["repeat_adjudication_failures"])
            self.assertEqual(1, metrics["hypotheses_created"])
            self.assertEqual(1, metrics["hypotheses_falsified"])
            self.assertEqual(1, metrics["hypotheses_resolved"])
            self.assertEqual(1, metrics["hypotheses_retired"])
            self.assertEqual(3, metrics["hypothesis_status_changes"])
            self.assertEqual(0, metrics["offline_hypothesis_diagnostics_evaluated"])
            self.assertEqual(0, metrics["offline_hypotheses_with_signals"])
            self.assertEqual({}, metrics["offline_hypothesis_diagnostic_signals"])


if __name__ == "__main__":
    unittest.main()
