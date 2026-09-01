#!/usr/bin/env python3
"""Rescore a validation run against the currently materialized fixture set."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from typing import Any

from benchmark_annotation_context import load_fixtures
from benchmark_parser_resolution import metrics
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "parser-resolution-validation")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = arguments()
    source = json.loads(args.input.resolve().read_text(encoding="utf-8"))
    fixtures = load_fixtures(args.fixtures.resolve())
    fixture_ids = {str(fixture["id"]) for fixture in fixtures}
    records = [record for record in source["trial_details"] if record["fixture_id"] in fixture_ids]
    observed = {str(record["fixture_id"]) for record in records}
    if observed != fixture_ids:
        raise SystemExit(f"source artifact lacks fixtures: {sorted(fixture_ids - observed)}")
    valid = [record for record in records if record["status"] == "valid"]
    baseline = metrics(records, "baseline_resolution")
    resolver = metrics(records, "resolution")
    signatures: dict[str, set[str]] = defaultdict(set)
    for record in valid:
        signatures[str(record["fixture_id"])].add(str(record["resolution"]))
    unstable = sorted(fixture_id for fixture_id, values in signatures.items() if len(values) > 1)
    unresolved = resolver["per_class"]["unresolved"]
    resolved = resolver["per_class"]["resolved"]
    criteria = {
        "validity_at_least_98pct": len(valid) / len(records) >= 0.98,
        "macro_f1_at_least_0_90": resolver["macro_f1"] >= 0.90,
        "unresolved_precision_at_least_0_90": unresolved["precision"] >= 0.90,
        "unresolved_recall_at_least_0_90": unresolved["recall"] >= 0.90,
        "resolved_recall_at_least_0_90": resolved["recall"] >= 0.90,
        "accuracy_at_least_first_annotation": resolver["accuracy"] >= baseline["accuracy"],
        "no_cross_repeat_instability": not unstable,
    }
    semantic_errors = Counter(
        record["fixture_id"]
        for record in valid
        if record["resolution"] != record["gold_resolution"]
    )
    structural_failures = Counter(
        record["fixture_id"] for record in records if record["status"] != "valid"
    )
    result: dict[str, Any] = {
        "benchmark_version": 1,
        "derived_from_superset_artifact": str(args.input.resolve()),
        "derivation": (
            "No additional model calls. Trials for fixtures excluded after the raw-output ambiguity audit "
            "were removed; every currently materialized fixture retains all three original matched calls."
        ),
        "fixture_directory": str(args.fixtures.resolve()),
        "fixture_count": len(fixtures),
        "trials_per_fixture": len(records) // len(fixtures),
        "trials": len(records),
        "valid": len(valid),
        "failed": len(records) - len(valid),
        "validity_percent": round(100 * len(valid) / len(records), 1),
        "gold_fixture_counts": dict(Counter(fixture["validation_metadata"]["gold_resolution"] for fixture in fixtures)),
        "baseline_metrics": baseline,
        "resolver_metrics": resolver,
        "comparison": {
            "success": all(criteria.values()),
            "criteria": criteria,
            "accuracy_change_vs_first_annotation_pp": round(resolver["accuracy"] - baseline["accuracy"], 1),
            "macro_f1_change_vs_first_annotation": round(resolver["macro_f1"] - baseline["macro_f1"], 3),
            "unstable_fixtures": unstable,
        },
        "semantic_errors_by_fixture": dict(sorted(semantic_errors.items())),
        "structural_failures_by_fixture": dict(sorted(structural_failures.items())),
        "failure_types": dict(Counter(record.get("error_type", "unknown") for record in records if record["status"] != "valid")),
        "trial_details": records,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = dict(result)
    display.pop("trial_details")
    print(json.dumps(display, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
