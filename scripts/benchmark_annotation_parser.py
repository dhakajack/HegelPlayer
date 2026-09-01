#!/usr/bin/env python3
"""Compare current and expanded parser guidance with prior-location context."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import statistics
import sys
from typing import Any, Iterable, Mapping

from benchmark_annotation_context import check_result, data_for, load_fixtures, prompt_for as context_prompt_for
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("current_guidance", "expanded_parser_guidance")
BOUNDARY_CLASSES = ("parser_error", "blocked", "no_effect", "informational")
PARSER_GUIDANCE = """

Treat parser_error as an umbrella for all cases where the parser has not yet produced one fully resolved action for the game world to accept, refuse, or perform. This includes:
- whole-command failure: the sentence or intended action is not understood;
- partial-command failure: only part of the sentence is understood;
- target-resolution failure: the action is recognized but its intended noun or target is unknown, unavailable, absent, or not visible;
- argument-resolution failure: a required grammatical role or noun is missing or unresolved.

Once the response demonstrates that the action and target were resolved, do not use parser_error. A resolved action prevented by a game-world condition is blocked. A resolved action that reports an unchanged or unhelpful result is no_effect. A resolved examination or observation that establishes descriptive information is informational. A request asking the player to choose among possible targets is a disambiguation interaction rather than a final parser_error outcome.
"""


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boundary-fixtures", type=Path, default=ROOT / "fixtures" / "annotation-parser-gold")
    parser.add_argument("--regression-fixtures", type=Path, default=ROOT / "fixtures" / "annotation-context-gold")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--seed-start", type=int, default=7601)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def pct(part: float, whole: float) -> float | None:
    return round(100.0 * part / whole, 1) if whole else None


def mean(values: Iterable[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    return round(statistics.mean(numbers), 3) if numbers else None


def prompt_for(base: str, variant: str) -> str:
    prompt = context_prompt_for(base, "prior_location")
    return prompt if variant == "current_guidance" else prompt + PARSER_GUIDANCE


def classification_metrics(records: list[Mapping[str, Any]]) -> dict[str, Any]:
    valid = [record for record in records if record["status"] == "valid"]
    confusion = {gold: Counter() for gold in BOUNDARY_CLASSES}
    for record in valid:
        confusion[str(record["gold_outcome"])][str(record["annotation"]["outcome"])] += 1
    per_class: dict[str, Any] = {}
    f1s: list[float] = []
    for label in BOUNDARY_CLASSES:
        tp = confusion[label][label]
        actual = sum(confusion[label].values())
        predicted = sum(row[label] for row in confusion.values())
        precision = tp / predicted if predicted else 0.0
        recall = tp / actual if actual else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        f1s.append(f1)
        per_class[label] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "support": actual,
        }
    correct = sum(record["annotation"]["outcome"] == record["gold_outcome"] for record in valid)
    by_repeat: dict[str, Any] = {}
    for repeat in sorted({int(record["repeat"]) for record in valid}):
        selected = [record for record in valid if record["repeat"] == repeat]
        passed = sum(record["annotation"]["outcome"] == record["gold_outcome"] for record in selected)
        by_repeat[str(repeat)] = {"correct": passed, "total": len(selected), "accuracy": pct(passed, len(selected))}
    return {
        "valid": len(valid),
        "correct": correct,
        "errors": len(valid) - correct,
        "accuracy": pct(correct, len(valid)),
        "macro_f1": round(statistics.mean(f1s), 3),
        "per_class": per_class,
        "confusion": {gold: dict(sorted(row.items())) for gold, row in confusion.items()},
        "by_repeat": by_repeat,
    }


def regression_metrics(records: list[Mapping[str, Any]]) -> dict[str, Any]:
    valid = [record for record in records if record["status"] == "valid"]
    checks = [passed for record in valid for passed in record["checks"].values()]
    families: dict[str, list[bool]] = {}
    for record in valid:
        for name, passed in record["checks"].items():
            families.setdefault(name.split(":", 1)[0], []).append(bool(passed))
    full = sum(all(record["checks"].values()) for record in valid)
    return {
        "valid": len(valid),
        "all_assertions_rate": pct(sum(checks), len(checks)),
        "fully_passing_rate": pct(full, len(valid)),
        "check_family_rates": {
            family: pct(sum(values), len(values)) for family, values in sorted(families.items())
        },
    }


def majority_outcomes(records: list[Mapping[str, Any]]) -> dict[str, str]:
    by_fixture: dict[str, Counter[str]] = {}
    for record in records:
        if record["status"] == "valid":
            by_fixture.setdefault(str(record["fixture_id"]), Counter())[str(record["annotation"]["outcome"])] += 1
    return {fixture: counts.most_common(1)[0][0] for fixture, counts in by_fixture.items()}


def compare(results: Mapping[str, Any], boundary_fixtures: list[Mapping[str, Any]]) -> dict[str, Any]:
    control = results["current_guidance"]
    treatment = results["expanded_parser_guidance"]
    cm = control["boundary_metrics"]
    tm = treatment["boundary_metrics"]
    gold = {str(fixture["id"]): str(fixture["expected"]["outcome"]) for fixture in boundary_fixtures}
    control_majority = majority_outcomes(control["boundary_trials"])
    treatment_majority = majority_outcomes(treatment["boundary_trials"])
    gains = [key for key in gold if control_majority.get(key) != gold[key] and treatment_majority.get(key) == gold[key]]
    losses = [key for key in gold if control_majority.get(key) == gold[key] and treatment_majority.get(key) != gold[key]]
    baseline_majority_errors = sum(control_majority.get(key) != value for key, value in gold.items())
    error_reduction = (cm["errors"] - tm["errors"]) / cm["errors"] if cm["errors"] else 0.0
    macro_gain = tm["macro_f1"] - cm["macro_f1"]
    control_parser = cm["per_class"]["parser_error"]
    treatment_parser = tm["per_class"]["parser_error"]
    repeat_wins = sum(
        tm["by_repeat"][key]["accuracy"] > cm["by_repeat"][key]["accuracy"]
        for key in cm["by_repeat"]
    )
    control_reg = control["regression_metrics"]
    treatment_reg = treatment["regression_metrics"]
    assertion_decline = control_reg["all_assertions_rate"] - treatment_reg["all_assertions_rate"]
    validity_control = control["valid_calls"] / control["total_calls"] if control["total_calls"] else 0.0
    validity_treatment = treatment["valid_calls"] / treatment["total_calls"] if treatment["total_calls"] else 0.0
    prompt_growth = (
        treatment["mean_prompt_tokens"] / control["mean_prompt_tokens"] - 1.0
        if control["mean_prompt_tokens"] else 0.0
    )
    latency_growth = (
        treatment["mean_duration_seconds"] / control["mean_duration_seconds"] - 1.0
        if control["mean_duration_seconds"] else 0.0
    )
    criteria = {
        "boundary_error_reduction_at_least_25pct": error_reduction >= 0.25,
        "macro_f1_gain_at_least_0_10": macro_gain >= 0.10,
        "parser_precision_and_recall_at_least_0_80": (
            treatment_parser["precision"] >= 0.80 and treatment_parser["recall"] >= 0.80
        ),
        "parser_precision_and_recall_not_lower": (
            treatment_parser["precision"] >= control_parser["precision"]
            and treatment_parser["recall"] >= control_parser["recall"]
        ),
        "at_least_half_majority_errors_corrected": (
            len(gains) >= baseline_majority_errors / 2 if baseline_majority_errors else True
        ),
        "at_most_one_new_majority_error": len(losses) <= 1,
        "wins_at_least_four_of_five_repeats": repeat_wins >= 4,
        "regression_assertion_decline_at_most_2pp": assertion_decline <= 2.0,
        "validity_decline_at_most_2pp": validity_control - validity_treatment <= 0.02,
        "prompt_growth_at_most_10pct": prompt_growth <= 0.10,
        "latency_growth_at_most_10pct": latency_growth <= 0.10,
    }
    return {
        "success": all(criteria.values()),
        "criteria": criteria,
        "boundary_error_reduction": round(error_reduction, 3),
        "macro_f1_gain": round(macro_gain, 3),
        "majority_gains": gains,
        "majority_losses": losses,
        "repeat_wins": repeat_wins,
        "regression_assertion_decline_pp": round(assertion_decline, 1),
        "validity_decline_pp": round(100.0 * (validity_control - validity_treatment), 1),
        "prompt_token_growth": round(prompt_growth, 3),
        "latency_growth": round(latency_growth, 3),
    }


def main() -> None:
    args = arguments()
    if args.trials < 1 or args.progress_every < 1:
        raise SystemExit("trials and progress-every must be positive")
    boundary = load_fixtures(args.boundary_fixtures.resolve())
    regression = load_fixtures(args.regression_fixtures.resolve())
    config = load_config(args.config.resolve())
    base_prompt = (ROOT / "prompts" / "annotation-v2.system.txt").read_text(encoding="utf-8")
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
    results: dict[str, Any] = {}
    try:
        for variant_index, variant in enumerate(VARIANTS):
            prompt = prompt_for(base_prompt, variant)
            group_trials: dict[str, list[dict[str, Any]]] = {"boundary": [], "regression": []}
            total = (len(boundary) + len(regression)) * args.trials
            completed = 0
            print(f"Starting {variant}: {total} calls", flush=True)
            for repeat in range(1, args.trials + 1):
                for group_name, fixtures in (("boundary", boundary), ("regression", regression)):
                    for index, fixture in enumerate(fixtures):
                        seed = args.seed_start + (repeat - 1) * 1000 + index
                        generation = GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=config.model.annotation.max_tokens,
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        )
                        trial: dict[str, Any] = {
                            "fixture_id": fixture["id"],
                            "source": fixture["source"],
                            "repeat": repeat,
                            "seed": seed,
                            "gold_outcome": fixture["expected"]["outcome"],
                        }
                        completion = None
                        try:
                            data = data_for(fixture, "prior_location")
                            completion = client.complete_structured(
                                system_prompt=prompt,
                                data=data,
                                schema=HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
                                generation=generation,
                            )
                            validate(completion.content, HYPOTHESIS_FREE_ANNOTATION_SCHEMA, context=data)
                            trial.update({
                                "status": "valid",
                                "annotation": dict(completion.content),
                                "prompt_tokens": completion.prompt_tokens,
                                "completion_tokens": completion.completion_tokens,
                                "duration_seconds": round(completion.duration_seconds, 3),
                                "finish_reason": completion.finish_reason,
                            })
                            if group_name == "regression":
                                trial["checks"] = check_result(fixture, completion.content)
                        except (ModelError, SchemaError, OSError, ValueError) as error:
                            trial.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                            if completion is not None:
                                trial["raw_response"] = completion.raw_content
                            elif isinstance(error, StructuredModelError):
                                trial["raw_response"] = error.raw_content
                        group_trials[group_name].append(trial)
                        completed += 1
                        if completed % args.progress_every == 0 or trial["status"] != "valid":
                            boundary_valid = [item for item in group_trials["boundary"] if item["status"] == "valid"]
                            boundary_correct = sum(
                                item["annotation"]["outcome"] == item["gold_outcome"] for item in boundary_valid
                            )
                            failures = sum(
                                item["status"] != "valid" for values in group_trials.values() for item in values
                            )
                            print(
                                f"  {variant} {completed}/{total}: boundary={boundary_correct}/{len(boundary_valid)} "
                                f"failed={failures}",
                                flush=True,
                            )
            all_trials = [item for values in group_trials.values() for item in values]
            valid = [item for item in all_trials if item["status"] == "valid"]
            results[variant] = {
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "total_calls": len(all_trials),
                "valid_calls": len(valid),
                "failure_types": dict(Counter(
                    item.get("error_type", "unknown") for item in all_trials if item["status"] != "valid"
                )),
                "mean_prompt_tokens": mean(item.get("prompt_tokens") for item in valid),
                "mean_completion_tokens": mean(item.get("completion_tokens") for item in valid),
                "mean_duration_seconds": mean(item.get("duration_seconds") for item in valid),
                "boundary_metrics": classification_metrics(group_trials["boundary"]),
                "regression_metrics": regression_metrics(group_trials["regression"]),
                "boundary_trials": group_trials["boundary"],
                "regression_trials": group_trials["regression"],
            }
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()
    result = {
        "benchmark_version": 1,
        "model_id": config.model.model_id,
        "temperature": config.model.annotation.temperature,
        "trials_per_fixture": args.trials,
        "boundary_fixture_count": len(boundary),
        "regression_fixture_count": len(regression),
        "production_changed": False,
        "variants": results,
        "comparison": compare(results, boundary),
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = deepcopy(result)
    for variant in display["variants"].values():
        variant.pop("boundary_trials", None)
        variant.pop("regression_trials", None)
    print("ANNOTATION PARSER SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
