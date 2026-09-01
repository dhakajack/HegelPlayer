#!/usr/bin/env python3
"""Rescore retained candidate-verifier calls against the current audited gold set."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
from typing import Any

from benchmark_annotation_context import load_fixtures
from benchmark_candidate_change_verification import class_metrics
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "candidate-change-verification")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def source_key(value: dict[str, Any]) -> tuple[str, int]:
    return str(value["source"]["run_id"]), int(value["source"]["turn_id"])


def main() -> None:
    args = arguments()
    source = json.loads(args.input.resolve().read_text(encoding="utf-8"))
    fixtures = load_fixtures(args.fixtures.resolve())
    by_source = {source_key(fixture): fixture for fixture in fixtures}
    if len(by_source) != len(fixtures):
        raise SystemExit("current fixtures do not have unique source turns")
    calls = deepcopy(source["call_details"])
    for call in calls:
        fixture = by_source.get(source_key(call))
        if fixture is None:
            raise SystemExit(f"no current fixture for retained source {source_key(call)}")
        call["fixture_id"] = fixture["id"]
        if call["status"] != "valid":
            continue
        candidates = {item["candidate_id"]: item for item in fixture["candidate_changes"]}
        expected = {item["candidate_id"]: item for item in fixture["expected"]}
        if len(call["verdicts"]) != len(candidates):
            raise SystemExit(f"candidate count changed for {fixture['id']}")
        for verdict in call["verdicts"]:
            candidate_id = verdict["candidate_id"]
            if verdict["claim"] != candidates[candidate_id]["claim"]:
                raise SystemExit(f"candidate claim changed for {fixture['id']}:{candidate_id}")
            verdict["gold_verdict"] = expected[candidate_id]["verdict"]

    valid_calls = [call for call in calls if call["status"] == "valid"]
    candidate_records = [verdict for call in valid_calls for verdict in call["verdicts"]]
    metrics = class_metrics(candidate_records)
    signatures: dict[str, set[str]] = defaultdict(set)
    for call in valid_calls:
        for verdict in call["verdicts"]:
            signatures[f"{call['fixture_id']}:{verdict['candidate_id']}"].add(verdict["verdict"])
    unstable = sorted(key for key, values in signatures.items() if len(values) > 1)
    supported = metrics["per_class"]["supported"]
    unsupported = metrics["per_class"]["unsupported"]
    criteria = {
        "call_validity_at_least_98pct": len(valid_calls) / len(calls) >= 0.98,
        "supported_precision_at_least_0_90": supported["precision"] >= 0.90,
        "supported_recall_at_least_0_90": supported["recall"] >= 0.90,
        "unsupported_precision_at_least_0_90": unsupported["precision"] >= 0.90,
        "unsupported_recall_at_least_0_90": unsupported["recall"] >= 0.90,
        "macro_f1_at_least_0_90": metrics["macro_f1"] >= 0.90,
        "no_cross_repeat_instability": not unstable,
    }
    candidates_per_trial = sum(len(fixture["candidate_changes"]) for fixture in fixtures)
    trials = int(source["trials_per_fixture"])
    total_candidates = candidates_per_trial * trials
    supported_gold = sum(
        item["verdict"] == "supported" for fixture in fixtures for item in fixture["expected"]
    ) * trials
    result = {
        "benchmark_version": 1,
        "derived_from_artifact": str(args.input.resolve()),
        "derivation": (
            "No additional model calls. The audited Curses book-acquisition gold label and fixture ID were "
            "corrected from the full retained raw output; all original model responses and validity results remain unchanged."
        ),
        "production_changed": False,
        "fixture_count": len(fixtures),
        "candidate_count_per_trial": candidates_per_trial,
        "trials_per_fixture": trials,
        "calls": len(calls),
        "valid_calls": len(valid_calls),
        "failed_calls": len(calls) - len(valid_calls),
        "call_validity_percent": round(100 * len(valid_calls) / len(calls), 1),
        "verifier_metrics": metrics,
        "end_to_end_candidate_accuracy": round(100 * metrics["correct"] / total_candidates, 1),
        "accept_all_baseline": {
            "accuracy": round(100 * supported_gold / total_candidates, 1),
            "supported_recall": 1.0,
            "unsupported_recall": 0.0,
        },
        "comparison": {"success": all(criteria.values()), "criteria": criteria, "unstable_candidates": unstable},
        "structural_failures_by_fixture": dict(sorted(Counter(
            call["fixture_id"] for call in calls if call["status"] != "valid"
        ).items())),
        "semantic_errors_by_candidate": dict(sorted(Counter(
            f"{call['fixture_id']}:{verdict['candidate_id']}"
            for call in valid_calls
            for verdict in call["verdicts"]
            if verdict["verdict"] != verdict["gold_verdict"]
        ).items())),
        "call_details": calls,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = dict(result)
    display.pop("call_details")
    print(json.dumps(display, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
