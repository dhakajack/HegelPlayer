#!/usr/bin/env python3
"""Compare retained candidate-change prompt runs under one validation contract."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any

from benchmark_annotation_context import load_fixtures, mean
from benchmark_candidate_change_verification import class_metrics, validate_response
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--treatment", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "candidate-change-verification")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def source_key(value: dict[str, Any]) -> tuple[str, int]:
    return str(value["source"]["run_id"]), int(value["source"]["turn_id"])


def response_value(call: dict[str, Any]) -> dict[str, Any]:
    if call["status"] == "valid":
        return {
            "verdicts": [
                {
                    "candidate_id": verdict["candidate_id"],
                    "verdict": verdict["verdict"],
                    "reason_code": verdict["reason_code"],
                    "current_output_line_ids": verdict["current_output_line_ids"],
                    "uses_prior_location_comparison": verdict["uses_prior_location_comparison"],
                }
                for verdict in call["verdicts"]
            ]
        }
    raw = call.get("raw_response")
    if not isinstance(raw, str):
        raise ValueError("failed call has no raw response")
    return json.loads(raw)


def summarize(path: Path, by_source: dict[tuple[str, int], dict[str, Any]]) -> dict[str, Any]:
    artifact = json.loads(path.resolve().read_text(encoding="utf-8"))
    calls = artifact["call_details"]
    valid_candidates: list[dict[str, Any]] = []
    raw_candidates: list[dict[str, Any]] = []
    failures: Counter[str] = Counter()
    valid_calls = 0
    for call in calls:
        fixture = by_source[source_key(call)]
        expected = {item["candidate_id"]: item["verdict"] for item in fixture["expected"]}
        try:
            value = response_value(call)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            failures[f"response_decode:{type(error).__name__}"] += 1
            continue
        verdicts = list(value.get("verdicts", []))
        for verdict in verdicts:
            if verdict.get("candidate_id") in expected and verdict.get("verdict") in {
                "supported", "unsupported", "uncertain"
            }:
                raw_candidates.append({
                    "verdict": verdict["verdict"],
                    "gold_verdict": expected[verdict["candidate_id"]],
                })
        try:
            validated = validate_response(value, fixture)
        except ValueError as error:
            failures[str(error)] += 1
            continue
        valid_calls += 1
        valid_candidates.extend({
            "verdict": verdict["verdict"],
            "gold_verdict": expected[verdict["candidate_id"]],
        } for verdict in validated)
    candidate_count = sum(len(fixture["candidate_changes"]) for fixture in by_source.values())
    trials = int(artifact["trials_per_fixture"])
    total_candidates = candidate_count * trials
    metrics = class_metrics(valid_candidates)
    raw_metrics = class_metrics(raw_candidates)
    return {
        "artifact": str(path.resolve()),
        "prompt_sha256": artifact["prompt_sha256"],
        "calls": len(calls),
        "valid_calls_under_shared_contract": valid_calls,
        "call_validity_percent": round(100 * valid_calls / len(calls), 1),
        "validation_failures": dict(sorted(failures.items())),
        "strict_metrics": metrics,
        "strict_end_to_end_candidate_accuracy": round(100 * metrics["correct"] / total_candidates, 1),
        "raw_decision_metrics_before_evidence_validation": raw_metrics,
        "raw_decision_coverage_percent": round(100 * raw_metrics["total"] / total_candidates, 1),
        "mean_prompt_tokens_all_calls": mean(call.get("prompt_tokens") for call in calls),
        "mean_completion_tokens_all_calls": mean(call.get("completion_tokens") for call in calls),
        "mean_duration_seconds_all_calls": mean(call.get("duration_seconds") for call in calls),
    }


def main() -> None:
    args = arguments()
    fixtures = load_fixtures(args.fixtures.resolve())
    by_source = {source_key(fixture): fixture for fixture in fixtures}
    if len(by_source) != len(fixtures):
        raise SystemExit("fixtures must have unique source turns")
    baseline = summarize(args.baseline, by_source)
    treatment = summarize(args.treatment, by_source)
    result = {
        "comparison_version": 2,
        "shared_validation_contract": (
            "turn-local current-output line IDs; empty evidence only for unsupported absent_support; "
            "explicit declaration of prior-location comparison"
        ),
        "production_changed": False,
        "baseline": baseline,
        "treatment": treatment,
        "difference_treatment_minus_baseline": {
            "call_validity_pp": round(treatment["call_validity_percent"] - baseline["call_validity_percent"], 1),
            "strict_end_to_end_accuracy_pp": round(
                treatment["strict_end_to_end_candidate_accuracy"]
                - baseline["strict_end_to_end_candidate_accuracy"], 1
            ),
            "mean_prompt_tokens": round(
                treatment["mean_prompt_tokens_all_calls"] - baseline["mean_prompt_tokens_all_calls"], 3
            ),
            "mean_completion_tokens": round(
                treatment["mean_completion_tokens_all_calls"] - baseline["mean_completion_tokens_all_calls"], 3
            ),
            "mean_duration_seconds": round(
                treatment["mean_duration_seconds_all_calls"] - baseline["mean_duration_seconds_all_calls"], 3
            ),
        },
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
