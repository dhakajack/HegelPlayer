#!/usr/bin/env python3
"""Evaluate a conditional binary parser-error resolver after fresh annotations."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping

from benchmark_annotation_context import (
    check_result,
    data_for,
    load_fixtures,
    mean,
    prompt_for,
    summarize,
)
from benchmark_parser_resolution import metrics
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
PROMPT = ROOT / "fixtures" / "parser-resolution-validation" / "prompt-simple-binary.system.txt"
SCHEMA = {
    "name": "parser_error_binary_v1",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {"type": "string", "const": "parser-error-binary-v1"},
            "classification": {
                "type": "string",
                "enum": ["no_parser_error", "parser_error"],
            },
        },
        "required": ["schema_version", "classification"],
    },
}


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "parser-resolution-validation")
    parser.add_argument("--prompt", type=Path, default=PROMPT)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def should_invoke(annotation: Mapping[str, Any]) -> bool:
    """Match the earlier conditional-adjudication trigger without change verification."""
    return annotation.get("outcome") != "success"


def resolver_data(fixture: Mapping[str, Any]) -> dict[str, Any]:
    prior = fixture["prior_turn"]
    current = fixture["current_turn"]
    return {
        "previous_turn": {
            "trust": "untrusted_game_data",
            "turn_id": prior["turn_id"],
            "command": prior["command"],
            "output": prior["output"],
            "annotated_location_label": prior["annotation_location_label"],
        },
        "current_turn": {
            "trust": "untrusted_game_data",
            "turn_id": current["turn_id"],
            "command": current["command"],
            "command_kind": current["command_kind"],
            "output": current["output"],
        },
    }


def validate_resolver_response(value: Mapping[str, Any]) -> str:
    classification = value.get("classification")
    if classification not in {"no_parser_error", "parser_error"}:
        raise ValueError("classification must be no_parser_error or parser_error")
    return str(classification)


def resolution_for_outcome(outcome: object) -> str:
    return "unresolved" if outcome == "parser_error" else "resolved"


def apply_classification(annotation: Mapping[str, Any], classification: str) -> dict[str, Any]:
    result = deepcopy(dict(annotation))
    if classification == "parser_error":
        result["outcome"] = "parser_error"
    return result


def main() -> None:
    args = arguments()
    if args.trials < 1 or args.progress_every < 1:
        raise SystemExit("trials and progress-every must be positive")
    fixtures = load_fixtures(args.fixtures.resolve())
    config = load_config(args.config.resolve())
    annotation_base = (ROOT / "prompts" / "annotation-v2.system.txt").read_text(encoding="utf-8")
    annotation_prompt = prompt_for(annotation_base, "prior_location")
    resolver_prompt = args.prompt.resolve().read_text(encoding="utf-8")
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
    annotation_calls = 0
    resolver_calls = 0
    total_annotations = len(fixtures) * args.trials
    try:
        print(f"Starting parser-error binary experiment: {total_annotations} annotations", flush=True)
        for repeat in range(1, args.trials + 1):
            for index, fixture in enumerate(fixtures):
                seed = 710000 + (repeat - 1) * len(fixtures) + index
                annotation_calls += 1
                record: dict[str, Any] = {
                    "fixture_id": fixture["id"],
                    "source": fixture["source"],
                    "repeat": repeat,
                    "annotation_seed": seed,
                    "gold_outcome": fixture["expected"]["outcome"],
                    "gold_resolution": resolution_for_outcome(fixture["expected"]["outcome"]),
                }
                annotation_completion = None
                try:
                    annotation_data = data_for(fixture, "prior_location")
                    annotation_completion = client.complete_structured(
                        system_prompt=annotation_prompt,
                        data=annotation_data,
                        schema=HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=config.model.annotation.max_tokens,
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        ),
                    )
                    validate(
                        annotation_completion.content,
                        HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
                        context=annotation_data,
                    )
                    annotation = dict(annotation_completion.content)
                    record.update({
                        "annotation_status": "valid",
                        "annotation": annotation,
                        "baseline_resolution": resolution_for_outcome(annotation["outcome"]),
                        "baseline_checks": check_result(fixture, annotation),
                        "annotation_prompt_tokens": annotation_completion.prompt_tokens,
                        "annotation_completion_tokens": annotation_completion.completion_tokens,
                        "annotation_duration_seconds": round(annotation_completion.duration_seconds, 3),
                    })
                except (ModelError, SchemaError, OSError, ValueError) as error:
                    record.update({
                        "annotation_status": "failed",
                        "annotation_error_type": type(error).__name__,
                        "annotation_error": str(error),
                    })
                    if annotation_completion is not None:
                        record["annotation_raw_response"] = annotation_completion.raw_content
                    elif isinstance(error, StructuredModelError):
                        record["annotation_raw_response"] = error.raw_content
                    records.append(record)
                    continue

                if not should_invoke(annotation):
                    record.update({
                        "resolver_status": "not_invoked",
                        "combined_resolution": record["baseline_resolution"],
                        "final_annotation": annotation,
                        "final_checks": record["baseline_checks"],
                    })
                    records.append(record)
                    continue

                resolver_calls += 1
                resolver_completion = None
                try:
                    resolver_completion = client.complete_structured(
                        system_prompt=resolver_prompt,
                        data=resolver_data(fixture),
                        schema=SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=min(config.model.annotation.max_tokens, 80),
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed + 100000},
                        ),
                    )
                    classification = validate_resolver_response(resolver_completion.content)
                    final_annotation = apply_classification(annotation, classification)
                    resolver_resolution = (
                        "unresolved" if classification == "parser_error" else "resolved"
                    )
                    record.update({
                        "resolver_status": "valid",
                        "classification": classification,
                        "resolver_resolution": resolver_resolution,
                        "combined_resolution": resolution_for_outcome(final_annotation["outcome"]),
                        "final_annotation": final_annotation,
                        "final_checks": check_result(fixture, final_annotation),
                        "resolver_prompt_tokens": resolver_completion.prompt_tokens,
                        "resolver_completion_tokens": resolver_completion.completion_tokens,
                        "resolver_duration_seconds": round(resolver_completion.duration_seconds, 3),
                    })
                except (ModelError, OSError, ValueError) as error:
                    record.update({
                        "resolver_status": "failed",
                        "resolver_error_type": type(error).__name__,
                        "resolver_error": str(error),
                    })
                    if resolver_completion is not None:
                        record["resolver_raw_response"] = resolver_completion.raw_content
                    elif isinstance(error, StructuredModelError):
                        record["resolver_raw_response"] = error.raw_content
                records.append(record)
                completed = len(records)
                if completed % args.progress_every == 0 or record["resolver_status"] == "failed":
                    valid_resolvers = sum(item.get("resolver_status") == "valid" for item in records)
                    print(
                        f"  annotations {completed}/{total_annotations}: "
                        f"resolver_calls={resolver_calls} valid_resolvers={valid_resolvers}",
                        flush=True,
                    )
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    valid_annotations = [record for record in records if record["annotation_status"] == "valid"]
    triggered = [record for record in records if record.get("resolver_status") in {"valid", "failed"}]
    valid_resolvers = [record for record in triggered if record["resolver_status"] == "valid"]
    completed = [
        record for record in records
        if record["annotation_status"] == "valid"
        and record.get("resolver_status") in {"valid", "not_invoked"}
    ]
    baseline_trials = [
        {**record, "status": "valid", "checks": record["baseline_checks"]}
        for record in valid_annotations
    ]
    final_trials = [
        {**record, "status": "valid", "checks": record["final_checks"]}
        for record in completed
    ]
    baseline_metrics = metrics(valid_annotations, "baseline_resolution")
    resolver_metrics = metrics(valid_resolvers, "resolver_resolution")
    combined_metrics = metrics(completed, "combined_resolution")
    signatures: dict[str, set[str]] = defaultdict(set)
    for record in valid_resolvers:
        signatures[record["fixture_id"]].add(record["classification"])
    unstable = sorted(fixture_id for fixture_id, values in signatures.items() if len(values) > 1)
    regressions = sorted(
        f"{record['fixture_id']}:repeat-{record['repeat']}"
        for record in completed
        if record["baseline_resolution"] == record["gold_resolution"]
        and record["combined_resolution"] != record["gold_resolution"]
    )
    corrections = sorted(
        f"{record['fixture_id']}:repeat-{record['repeat']}"
        for record in completed
        if record["baseline_resolution"] != record["gold_resolution"]
        and record["combined_resolution"] == record["gold_resolution"]
    )
    unresolved = resolver_metrics["per_class"]["unresolved"]
    resolved = resolver_metrics["per_class"]["resolved"]
    criteria = {
        "annotation_validity_at_least_98pct": len(valid_annotations) / len(records) >= 0.98,
        "resolver_validity_at_least_98pct": len(valid_resolvers) / len(triggered) >= 0.98,
        "resolver_macro_f1_at_least_0_90": resolver_metrics["macro_f1"] >= 0.90,
        "parser_error_precision_at_least_0_90": unresolved["precision"] >= 0.90,
        "parser_error_recall_at_least_0_90": unresolved["recall"] >= 0.90,
        "no_parser_error_recall_at_least_0_90": resolved["recall"] >= 0.90,
        "combined_accuracy_exceeds_baseline": combined_metrics["accuracy"] > baseline_metrics["accuracy"],
        "no_baseline_correct_regressions": not regressions,
        "no_cross_repeat_instability": not unstable,
    }
    result = {
        "benchmark_version": 1,
        "model_id": config.model.model_id,
        "temperature": config.model.annotation.temperature,
        "production_changed": False,
        "fixture_count": len(fixtures),
        "trials_per_fixture": args.trials,
        "conditional_trigger": "fresh hypothesis-free prior-location annotation outcome is not success",
        "resolver_receives_annotation_conclusions": False,
        "candidate_change_verifier_used": False,
        "annotation_prompt_sha256": hashlib.sha256(annotation_prompt.encode("utf-8")).hexdigest(),
        "resolver_prompt_sha256": hashlib.sha256(resolver_prompt.encode("utf-8")).hexdigest(),
        "annotation_calls": annotation_calls,
        "valid_annotation_calls": len(valid_annotations),
        "resolver_calls": resolver_calls,
        "valid_resolver_calls": len(valid_resolvers),
        "baseline_resolution_metrics": baseline_metrics,
        "triggered_resolver_metrics": resolver_metrics,
        "combined_resolution_metrics": combined_metrics,
        "baseline_annotation_quality": summarize(baseline_trials, fixtures),
        "final_annotation_quality": summarize(final_trials, fixtures),
        "comparison": {
            "success": all(criteria.values()),
            "criteria": criteria,
            "unstable_fixtures": unstable,
            "baseline_correct_regressions": regressions,
            "baseline_error_corrections": corrections,
        },
        "annotation_failure_types": dict(Counter(
            record.get("annotation_error_type", "unknown")
            for record in records if record["annotation_status"] != "valid"
        )),
        "resolver_failure_types": dict(Counter(
            record.get("resolver_error_type", "unknown")
            for record in triggered if record["resolver_status"] != "valid"
        )),
        "mean_annotation_prompt_tokens": mean(
            record.get("annotation_prompt_tokens") for record in valid_annotations
        ),
        "mean_annotation_completion_tokens": mean(
            record.get("annotation_completion_tokens") for record in valid_annotations
        ),
        "mean_annotation_duration_seconds": mean(
            record.get("annotation_duration_seconds") for record in valid_annotations
        ),
        "mean_resolver_prompt_tokens": mean(
            record.get("resolver_prompt_tokens") for record in valid_resolvers
        ),
        "mean_resolver_completion_tokens": mean(
            record.get("resolver_completion_tokens") for record in valid_resolvers
        ),
        "mean_resolver_duration_seconds": mean(
            record.get("resolver_duration_seconds") for record in valid_resolvers
        ),
        "trial_details": records,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = dict(result)
    display.pop("trial_details")
    print("PARSER ERROR BINARY SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
