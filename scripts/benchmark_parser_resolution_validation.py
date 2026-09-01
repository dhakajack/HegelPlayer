#!/usr/bin/env python3
"""Run the scaffolded parser resolver on the expanded validation set."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from typing import Any

from benchmark_annotation_context import data_for, load_fixtures
from benchmark_parser_resolution import gold_resolution, mean, metrics
from benchmark_parser_resolution_scaffolded import (
    SCAFFOLDED_PROMPT,
    SCAFFOLDED_SCHEMA,
    validate_response,
)
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "parser-resolution-validation")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def baseline_resolution(fixture: dict[str, Any]) -> str:
    outcome = fixture["validation_metadata"]["first_annotation_outcome"]
    return "unresolved" if outcome == "parser_error" else "resolved"


def game_name(fixture: dict[str, Any]) -> str:
    return str(fixture["source"]["run_id"]).split("-2026", 1)[0]


def main() -> None:
    args = arguments()
    if args.trials < 1 or args.progress_every < 1:
        raise SystemExit("trials and progress-every must be positive")
    fixtures = load_fixtures(args.fixtures.resolve())
    config = load_config(args.config.resolve())
    runtime = OMLXRuntime(config.model.base_url, config.model.timeout_seconds)
    if not args.no_manage_model:
        runtime.preflight(config.model.model_id)
        print(f"Loading {config.model.model_id}...", flush=True)
        runtime.load(config.model.model_id)
    client = OpenAICompatibleClient(
        config.model.base_url,
        config.model.model_id,
        config.model.timeout_seconds,
        require_native_schema_enforcement=True,
    )
    records: list[dict[str, Any]] = []
    total = len(fixtures) * args.trials
    try:
        print(f"Starting expanded parser-resolution validation: {total} calls", flush=True)
        for repeat in range(1, args.trials + 1):
            for fixture in fixtures:
                seed = 510000 + repeat
                record: dict[str, Any] = {
                    "fixture_id": fixture["id"],
                    "source": fixture["source"],
                    "game": game_name(fixture),
                    "repeat": repeat,
                    "seed": seed,
                    "diagnostic_subtype": fixture.get("diagnostic_subtype"),
                    "gold_resolution": gold_resolution(fixture),
                    "baseline_resolution": baseline_resolution(fixture),
                }
                completion = None
                try:
                    data = data_for(fixture, "prior_location")
                    data["annotation_evidence_proposal"] = fixture["first_annotation_evidence"]
                    completion = client.complete_structured(
                        system_prompt=SCAFFOLDED_PROMPT,
                        data=data,
                        schema=SCAFFOLDED_SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=min(config.model.annotation.max_tokens, 180),
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        ),
                    )
                    value = dict(completion.content)
                    grounding = validate_response(value, fixture["current_turn"]["output"])
                    record.update({
                        "status": "valid",
                        "resolution": value["resolution"],
                        "action_resolution": value["action_resolution"],
                        "referent_resolution": value["referent_resolution"],
                        "evidence_excerpt": value["evidence_excerpt"],
                        "evidence_grounding": grounding,
                        "prompt_tokens": completion.prompt_tokens,
                        "completion_tokens": completion.completion_tokens,
                        "duration_seconds": round(completion.duration_seconds, 3),
                        "finish_reason": completion.finish_reason,
                    })
                except (ModelError, OSError, ValueError) as error:
                    record.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                    if completion is not None:
                        record.update({
                            "raw_response": completion.raw_content,
                            "prompt_tokens": completion.prompt_tokens,
                            "completion_tokens": completion.completion_tokens,
                            "duration_seconds": round(completion.duration_seconds, 3),
                            "finish_reason": completion.finish_reason,
                        })
                    elif isinstance(error, StructuredModelError):
                        record["raw_response"] = error.raw_content
                records.append(record)
                if len(records) % args.progress_every == 0 or record["status"] != "valid":
                    valid = [item for item in records if item["status"] == "valid"]
                    correct = sum(item["resolution"] == item["gold_resolution"] for item in valid)
                    print(
                        f"  validation {len(records)}/{total}: correct={correct}/{len(valid)} "
                        f"failed={len(records) - len(valid)}",
                        flush=True,
                    )
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    valid = [record for record in records if record["status"] == "valid"]
    baseline = metrics(records, "baseline_resolution")
    resolver = metrics(records, "resolution")
    by_game = {
        game: metrics([record for record in records if record["game"] == game], "resolution")
        for game in sorted({record["game"] for record in records})
    }
    signatures: dict[str, set[str]] = defaultdict(set)
    for record in valid:
        signatures[record["fixture_id"]].add(str(record["resolution"]))
    unstable = sorted(fixture_id for fixture_id, values in signatures.items() if len(values) > 1)
    unresolved = resolver["per_class"]["unresolved"]
    resolved = resolver["per_class"]["resolved"]
    criteria = {
        "validity_at_least_98pct": len(valid) / len(records) >= 0.98,
        "macro_f1_at_least_0_90": resolver["macro_f1"] >= 0.90,
        "unresolved_precision_at_least_0_90": unresolved["precision"] >= 0.90,
        "unresolved_recall_at_least_0_90": unresolved["recall"] >= 0.90,
        "resolved_recall_at_least_0_90": resolved["recall"] >= 0.90,
        "no_cross_repeat_instability": not unstable,
    }
    result = {
        "benchmark_version": 1,
        "model_id": config.model.model_id,
        "temperature": config.model.annotation.temperature,
        "production_changed": False,
        "fixture_directory": str(args.fixtures.resolve()),
        "fixture_count": len(fixtures),
        "trials_per_fixture": args.trials,
        "trials": len(records),
        "gold_fixture_counts": dict(Counter(gold_resolution(fixture) for fixture in fixtures)),
        "game_fixture_counts": dict(Counter(game_name(fixture) for fixture in fixtures)),
        "baseline_metrics": baseline,
        "resolver_metrics": resolver,
        "resolver_metrics_by_game": by_game,
        "comparison": {
            "success": all(criteria.values()),
            "criteria": criteria,
            "accuracy_change_vs_first_annotation_pp": round(resolver["accuracy"] - baseline["accuracy"], 1),
            "macro_f1_change_vs_first_annotation": round(resolver["macro_f1"] - baseline["macro_f1"], 3),
            "unstable_fixtures": unstable,
        },
        "valid": len(valid),
        "failed": len(records) - len(valid),
        "failure_types": dict(Counter(record.get("error_type", "unknown") for record in records if record["status"] != "valid")),
        "evidence_grounding": dict(Counter(record["evidence_grounding"] for record in valid)),
        "mean_prompt_tokens": mean(record.get("prompt_tokens") for record in valid),
        "mean_completion_tokens": mean(record.get("completion_tokens") for record in valid),
        "mean_duration_seconds": mean(record.get("duration_seconds") for record in valid),
        "trial_details": records,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = dict(result)
    display.pop("trial_details")
    print("EXPANDED PARSER RESOLUTION VALIDATION SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
