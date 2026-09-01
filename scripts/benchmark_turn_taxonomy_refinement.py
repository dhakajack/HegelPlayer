#!/usr/bin/env python3
"""Benchmark the reviewed turn-taxonomy refinement contract without changing production."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics
import sys
from typing import Any, Iterable, Mapping

from benchmark_annotation_context import data_for, load_fixtures, prompt_for
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError, strict_schema, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURES = ROOT / "fixtures" / "turn-taxonomy-gold"
DEFAULT_PROMPT = DEFAULT_FIXTURES / "prompt-v1.system.txt"
CLASSIFICATIONS = [
    "success",
    "blocked",
    "no_effect",
    "informational",
    "command_not_understood",
    "referent_unresolved",
    "clarification_requested",
    "input_requested",
    "ambiguous",
]
INTERACTION_MODES = [
    "normal",
    "clarification",
    "disambiguation",
    "confirmation",
    "menu",
    "continue",
    "text_entry",
    "other",
    "uncertain",
]
TRIGGERS = ["all", "parser_error", "nonsuccess", "parser_or_nonnormal", "nonsuccess_or_nonnormal"]

REFINEMENT_SCHEMA = strict_schema(
    "turn_taxonomy_refinement_v1",
    {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {"type": "string", "const": "turn-taxonomy-refinement-v1"},
            "classification": {"type": "string", "enum": CLASSIFICATIONS},
            "interaction_mode_after": {"type": "string", "enum": INTERACTION_MODES},
            "requested_input": {
                "anyOf": [
                    {"type": "string", "minLength": 1, "maxLength": 160},
                    {"type": "null"},
                ]
            },
            "rationale": {"type": "string", "minLength": 1, "maxLength": 300},
        },
        "required": [
            "schema_version",
            "classification",
            "interaction_mode_after",
            "requested_input",
            "rationale",
        ],
    },
)

MODE_NORMALIZATION = {
    "yes_no": "confirmation",
    "menu": "menu",
    "continue": "continue",
    "disambiguation": "disambiguation",
    "normal": "normal",
    "other": "other",
    "uncertain": "uncertain",
}


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def validate_refinement(value: Mapping[str, Any]) -> None:
    validate(value, REFINEMENT_SCHEMA["schema"])
    classification = value["classification"]
    mode = value["interaction_mode_after"]
    requested = value["requested_input"]
    if mode == "normal" and requested is not None:
        raise SchemaError("requested_input must be null in normal mode")
    if mode not in {"normal", "uncertain"} and not isinstance(requested, str):
        raise SchemaError("a known non-normal mode requires requested_input")
    if classification == "clarification_requested" and mode not in {"clarification", "disambiguation"}:
        raise SchemaError("clarification_requested requires clarification or disambiguation mode")
    if classification == "input_requested" and mode not in {"confirmation", "menu", "continue", "text_entry", "other"}:
        raise SchemaError("input_requested requires a non-clarification input mode")


def refinement_data(fixture: Mapping[str, Any], annotation: Mapping[str, Any]) -> dict[str, Any]:
    current = fixture["current_turn"]
    prior = fixture["prior_turn"]
    return {
        "current_turn": {
            "trust": "untrusted_game_data",
            "turn_id": current["turn_id"],
            "command": current["command"],
            "command_kind": current["command_kind"],
            "output": current["output"],
        },
        "prior_turn_context": {
            "trust": "untrusted_prior_turn_context",
            "location_label": prior.get("annotation_location_label"),
        },
        "annotation_candidate": {
            "trust": "untrusted_derived_annotation",
            "location_label": annotation.get("location_label"),
            "mentioned_objects": list(annotation.get("mentioned_objects", [])),
            "npcs": list(annotation.get("npcs", [])),
            "observations": list(annotation.get("observations", [])),
            "apparent_state_changes": list(annotation.get("apparent_state_changes", [])),
            "outcome": annotation.get("outcome"),
            "interaction_mode": annotation.get("interaction_mode"),
        },
    }


def trigger_applies(name: str, annotation: Mapping[str, Any]) -> bool:
    outcome = annotation.get("outcome")
    mode = annotation.get("interaction_mode")
    nonnormal = mode not in {None, "normal", "uncertain"}
    if name == "all":
        return True
    if name == "parser_error":
        return outcome == "parser_error"
    if name == "nonsuccess":
        return outcome != "success"
    if name == "parser_or_nonnormal":
        return outcome == "parser_error" or nonnormal
    if name == "nonsuccess_or_nonnormal":
        return outcome != "success" or nonnormal
    raise ValueError(f"unknown trigger {name}")


def baseline_projection(annotation: Mapping[str, Any]) -> dict[str, Any]:
    outcome = str(annotation.get("outcome"))
    classification = outcome if outcome in CLASSIFICATIONS else "ambiguous"
    mode = MODE_NORMALIZATION.get(str(annotation.get("interaction_mode")), "uncertain")
    return {
        "classification": classification,
        "interaction_mode_after": mode,
        "requested_input": None,
    }


def decision_signature(value: Mapping[str, Any]) -> tuple[str, str, str | None]:
    return (
        str(value["classification"]),
        str(value["interaction_mode_after"]),
        value.get("requested_input") if isinstance(value.get("requested_input"), str) else None,
    )


def mean(values: Iterable[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    return round(statistics.mean(numbers), 3) if numbers else None


def class_metrics(records: list[dict[str, Any]], field: str) -> dict[str, Any]:
    valid = [record for record in records if record.get(field) in CLASSIFICATIONS]
    per_class: dict[str, dict[str, float | int]] = {}
    for label in CLASSIFICATIONS:
        tp = sum(record[field] == label and record["gold_classification"] == label for record in valid)
        fp = sum(record[field] == label and record["gold_classification"] != label for record in valid)
        fn = sum(record[field] != label and record["gold_classification"] == label for record in valid)
        support = sum(record["gold_classification"] == label for record in valid)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {
            "support": support,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
        }
    supported = [metrics for metrics in per_class.values() if metrics["support"]]
    correct = sum(record[field] == record["gold_classification"] for record in valid)
    return {
        "count": len(valid),
        "accuracy": round(correct / len(valid), 3) if valid else 0.0,
        "macro_f1_supported_classes": round(statistics.mean(item["f1"] for item in supported), 3) if supported else 0.0,
        "per_class": per_class,
    }


def summarize_triggers(records: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for trigger in TRIGGERS:
        projected: list[dict[str, Any]] = []
        invoked = 0
        for record in records:
            if record["status"] != "valid":
                continue
            use_refinement = trigger_applies(trigger, record["baseline_annotation"])
            invoked += int(use_refinement)
            projected.append({
                **record,
                "projected_classification": (
                    record["refinement"]["classification"]
                    if use_refinement else record["baseline_classification"]
                ),
                "projected_mode": (
                    record["refinement"]["interaction_mode_after"]
                    if use_refinement else record["baseline_mode"]
                ),
            })
        mode_correct = sum(record["projected_mode"] == record["gold_mode"] for record in projected)
        result[trigger] = {
            "calls": invoked,
            "call_rate": round(invoked / len(projected), 3) if projected else 0.0,
            "classification_metrics": class_metrics(projected, "projected_classification"),
            "interaction_mode_accuracy": round(mode_correct / len(projected), 3) if projected else 0.0,
        }
    return result


def main() -> None:
    args = arguments()
    if args.trials < 1 or args.progress_every < 1:
        raise SystemExit("trials and progress-every must be positive")
    fixtures = load_fixtures(args.fixtures.resolve())
    config = load_config(args.config.resolve())
    annotation_prompt = prompt_for(
        (ROOT / "prompts" / "annotation-v2.system.txt").read_text(encoding="utf-8"),
        "prior_location",
    )
    refinement_prompt = args.prompt.resolve().read_text(encoding="utf-8")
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
        print(f"Starting turn-taxonomy refinement benchmark: {total} paired calls", flush=True)
        for repeat in range(1, args.trials + 1):
            for fixture in fixtures:
                seed = 620000 + repeat
                expected = fixture["expected"]
                record: dict[str, Any] = {
                    "fixture_id": fixture["id"],
                    "provenance": fixture["provenance"],
                    "repeat": repeat,
                    "seed": seed,
                    "gold_classification": expected["classification"],
                    "gold_mode": expected["interaction_mode_after"],
                    "gold_requested_input": expected["requested_input"],
                }
                annotation_completion = None
                refinement_completion = None
                try:
                    annotation_completion = client.complete_structured(
                        system_prompt=annotation_prompt,
                        data=data_for(fixture, "prior_location"),
                        schema=HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=config.model.annotation.max_tokens,
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        ),
                    )
                    annotation = dict(annotation_completion.content)
                    refinement_completion = client.complete_structured(
                        system_prompt=refinement_prompt,
                        data=refinement_data(fixture, annotation),
                        schema=REFINEMENT_SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=min(config.model.annotation.max_tokens, 220),
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        ),
                    )
                    refinement = dict(refinement_completion.content)
                    validate_refinement(refinement)
                    baseline = baseline_projection(annotation)
                    record.update({
                        "status": "valid",
                        "baseline_annotation": annotation,
                        "baseline_classification": baseline["classification"],
                        "baseline_mode": baseline["interaction_mode_after"],
                        "refinement": refinement,
                        "refinement_classification": refinement["classification"],
                        "refinement_mode": refinement["interaction_mode_after"],
                        "classification_correct": refinement["classification"] == expected["classification"],
                        "mode_correct": refinement["interaction_mode_after"] == expected["interaction_mode_after"],
                        "requested_input_present_correctly": (
                            (refinement["requested_input"] is None) == (expected["requested_input"] is None)
                        ),
                        "annotation_prompt_tokens": annotation_completion.prompt_tokens,
                        "refinement_prompt_tokens": refinement_completion.prompt_tokens,
                        "refinement_completion_tokens": refinement_completion.completion_tokens,
                        "refinement_duration_seconds": round(refinement_completion.duration_seconds, 3),
                    })
                except (ModelError, OSError, SchemaError, ValueError) as error:
                    record.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                    completion = refinement_completion or annotation_completion
                    if completion is not None:
                        record["raw_response"] = completion.raw_content
                    elif isinstance(error, StructuredModelError):
                        record["raw_response"] = error.raw_content
                records.append(record)
                if len(records) % args.progress_every == 0 or record["status"] != "valid":
                    valid = [item for item in records if item["status"] == "valid"]
                    correct = sum(item.get("classification_correct", False) for item in valid)
                    print(f"  {len(records)}/{total}: classification={correct}/{len(valid)} failed={len(records)-len(valid)}", flush=True)
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    valid = [record for record in records if record["status"] == "valid"]
    signatures: dict[str, set[tuple[str, str, str | None]]] = defaultdict(set)
    for record in valid:
        signatures[record["fixture_id"]].add(decision_signature(record["refinement"]))
    result = {
        "benchmark_version": 1,
        "production_changed": False,
        "model_id": config.model.model_id,
        "fixture_count": len(fixtures),
        "trials_per_fixture": args.trials,
        "paired_trials": len(records),
        "model_calls": len(records) * 2,
        "valid": len(valid),
        "failed": len(records) - len(valid),
        "validity": round(len(valid) / len(records), 3) if records else 0.0,
        "gold_classification_counts": dict(Counter(record["gold_classification"] for record in records[:len(fixtures)])),
        "gold_mode_counts": dict(Counter(record["gold_mode"] for record in records[:len(fixtures)])),
        "refinement_classification_metrics": class_metrics(valid, "refinement_classification"),
        "refinement_mode_accuracy": round(sum(record["mode_correct"] for record in valid) / len(valid), 3) if valid else 0.0,
        "requested_input_presence_accuracy": round(sum(record["requested_input_present_correctly"] for record in valid) / len(valid), 3) if valid else 0.0,
        "trigger_projections": summarize_triggers(records),
        "unstable_fixtures": sorted(fixture_id for fixture_id, values in signatures.items() if len(values) > 1),
        "failure_types": dict(Counter(record.get("error_type", "unknown") for record in records if record["status"] != "valid")),
        "mean_annotation_prompt_tokens": mean(record.get("annotation_prompt_tokens") for record in valid),
        "mean_refinement_prompt_tokens": mean(record.get("refinement_prompt_tokens") for record in valid),
        "mean_refinement_completion_tokens": mean(record.get("refinement_completion_tokens") for record in valid),
        "mean_refinement_duration_seconds": mean(record.get("refinement_duration_seconds") for record in valid),
        "trial_details": records,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = dict(result)
    display.pop("trial_details")
    print("TURN TAXONOMY REFINEMENT SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
