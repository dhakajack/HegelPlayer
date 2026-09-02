#!/usr/bin/env python3
"""Compare isolated annotation prompt/context variants on partial-gold fixtures."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
from typing import Any, Iterable, Mapping

from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("baseline", "prior_location", "prior_location_output")
EXPERIMENTAL_VARIANTS = ("actor_identity",)
ACTOR_IDENTITY_ADDITION = (
    ROOT / "fixtures" / "annotation-actor-identity" / "prompt-v1.addition.txt"
).read_text(encoding="utf-8")
CONTEXT_PROMPT = """

The user data may also contain prior_turn_context. It describes the state immediately before the current command. It is historical context, not part of the current response. Use it only to interpret whether the current command changed location or state. Do not copy its objects, NPCs, observations, events, or state changes into the current annotation unless the current output independently establishes them. The current turn output remains authoritative. If prior context conflicts with current output, prefer current output.
"""
OUTPUT_CONTEXT_PROMPT = """
The prior output may help verify what location or state preceded the current command, but facts appearing only in prior output are not current-turn observations, mentioned objects, NPCs, or current-turn state changes.
"""


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "annotation-context-gold")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--seed-start", type=int, default=2401)
    parser.add_argument(
        "--variant", action="append", choices=(*VARIANTS, *EXPERIMENTAL_VARIANTS), default=[]
    )
    parser.add_argument(
        "--category",
        action="append",
        default=[],
        help="Run only fixtures carrying at least one selected category (repeatable).",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--progress-every", type=int, default=5)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def normalize(value: object) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value).casefold()))


def exact_member(expected: str, values: Iterable[object]) -> bool:
    wanted = normalize(expected)
    return any(normalize(value) == wanted for value in values)


def matches_fact(assertion: Mapping[str, Any], texts: Iterable[object]) -> bool:
    words = [normalize(word) for word in assertion.get("contains_all", [])]
    return any(all(word in normalize(text) for word in words) for text in texts)


def check_result(fixture: Mapping[str, Any], annotation: Mapping[str, Any]) -> dict[str, bool]:
    expected = fixture["expected"]
    observations = list(annotation.get("observations", []))
    changes = list(annotation.get("apparent_state_changes", []))
    facts = [*observations, *changes]
    objects = list(annotation.get("mentioned_objects", []))
    npcs = list(annotation.get("npcs", []))
    checks: dict[str, bool] = {
        "location": normalize(annotation.get("location_label")) == normalize(expected["location_label"]),
        "outcome": annotation.get("outcome") == expected["outcome"],
        "interaction_mode": annotation.get("interaction_mode") == expected["interaction_mode"],
    }
    for index, value in enumerate(expected["required_objects"]):
        checks[f"required_object:{index}:{value}"] = exact_member(value, objects)
    for index, value in enumerate(expected["forbidden_objects"]):
        checks[f"forbidden_object:{index}:{value}"] = not exact_member(value, objects)
    for index, value in enumerate(expected["required_npcs"]):
        checks[f"required_npc:{index}:{value}"] = exact_member(value, npcs)
    for index, value in enumerate(expected["forbidden_npcs"]):
        checks[f"forbidden_npc:{index}:{value}"] = not exact_member(value, npcs)
    for index, assertion in enumerate(expected["required_facts"]):
        checks[f"required_fact:{index}"] = matches_fact(assertion, facts)
    for index, assertion in enumerate(expected["required_state_changes"]):
        checks[f"required_change:{index}"] = matches_fact(assertion, changes)
    for index, assertion in enumerate(expected["forbidden_facts"]):
        checks[f"forbidden_fact:{index}"] = not matches_fact(assertion, facts)
    for index, assertion in enumerate(expected["forbidden_context_facts"]):
        checks[f"context_leak:{index}"] = not matches_fact(assertion, [*facts, *objects, *npcs])
    return checks


def load_fixtures(directory: Path) -> list[dict[str, Any]]:
    fixtures = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"))
        if path.name != "manifest.json"
    ]
    if not fixtures:
        raise SystemExit(f"no fixtures found in {directory}")
    identifiers = [fixture.get("id") for fixture in fixtures]
    if len(set(identifiers)) != len(identifiers):
        raise SystemExit("fixture identifiers are not unique")
    return fixtures


def prompt_for(base: str, variant: str) -> str:
    prior_doctrine = "" if "prior_turn_context" in base else CONTEXT_PROMPT
    if variant == "baseline":
        return base
    if variant == "prior_location":
        return base + prior_doctrine
    if variant == "actor_identity":
        return base + prior_doctrine + "\n\n" + ACTOR_IDENTITY_ADDITION
    return base + prior_doctrine + OUTPUT_CONTEXT_PROMPT


def data_for(fixture: Mapping[str, Any], variant: str) -> dict[str, Any]:
    current = fixture["current_turn"]
    data: dict[str, Any] = {
        "turn": {
            "trust": "untrusted_game_data",
            "turn_id": current["turn_id"],
            "command": current["command"],
            "command_kind": current["command_kind"],
            "output": current["output"],
        }
    }
    if variant != "baseline":
        prior = fixture["prior_turn"]
        context: dict[str, Any] = {
            "trust": "untrusted_prior_turn_context",
            "location_label": prior["annotation_location_label"],
        }
        if variant == "prior_location_output":
            context["output"] = prior["output"]
        data["prior_turn_context"] = context
    return data


def mean(values: Iterable[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    return round(statistics.mean(numbers), 3) if numbers else None


def pct(passed: int, total: int) -> float | None:
    return round(100.0 * passed / total, 1) if total else None


def summarize(trials: list[dict[str, Any]], fixtures: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [trial for trial in trials if trial["status"] == "valid"]
    checks = [(name, passed) for trial in valid for name, passed in trial["checks"].items()]
    grouped: dict[str, list[bool]] = defaultdict(list)
    for name, passed in checks:
        family = name.split(":", 1)[0]
        grouped[family].append(bool(passed))

    movement_ids = {
        fixture["id"] for fixture in fixtures
        if any(str(category).startswith("movement_") for category in fixture["categories"])
    }
    movement = [trial for trial in valid if trial["fixture_id"] in movement_ids]
    controls = [trial for trial in valid if trial["fixture_id"] not in movement_ids]

    def selected_rate(selected: list[dict[str, Any]], names: set[str]) -> float | None:
        values = [trial["checks"][name] for trial in selected for name in names if name in trial["checks"]]
        return pct(sum(values), len(values))

    signatures: dict[str, set[str]] = defaultdict(set)
    for trial in valid:
        signatures[trial["fixture_id"]].add(json.dumps(trial["annotation"], sort_keys=True, ensure_ascii=False))
    fully_passing = sum(all(trial["checks"].values()) for trial in valid)
    return {
        "trials": len(trials),
        "valid": len(valid),
        "failed": len(trials) - len(valid),
        "failure_types": dict(Counter(trial.get("error_type", "unknown") for trial in trials if trial["status"] != "valid")),
        "fully_passing_trials": fully_passing,
        "fully_passing_rate": pct(fully_passing, len(valid)),
        "all_assertions_rate": pct(sum(passed for _, passed in checks), len(checks)),
        "check_family_rates": {
            family: pct(sum(values), len(values)) for family, values in sorted(grouped.items())
        },
        "movement_core_rate": selected_rate(movement, {"location", "outcome", "required_change:0"}),
        "nonmovement_core_rate": selected_rate(controls, {"location", "outcome", "interaction_mode"}),
        "context_leak_checks": len(grouped.get("context_leak", [])),
        "context_leak_pass_rate": pct(sum(grouped.get("context_leak", [])), len(grouped.get("context_leak", []))),
        "mean_unique_responses_per_fixture": mean(len(values) for values in signatures.values()),
        "fixtures_with_variable_responses": sum(len(values) > 1 for values in signatures.values()),
        "mean_prompt_tokens": mean(trial.get("prompt_tokens") for trial in valid),
        "mean_completion_tokens": mean(trial.get("completion_tokens") for trial in valid),
        "mean_duration_seconds": mean(trial.get("duration_seconds") for trial in valid),
    }


def main() -> None:
    args = arguments()
    if args.trials < 1 or args.progress_every < 1:
        raise SystemExit("trials and progress-every must be positive")
    fixtures = load_fixtures(args.fixtures.resolve())
    if args.category:
        selected_categories = set(args.category)
        fixtures = [
            fixture for fixture in fixtures
            if selected_categories.intersection(map(str, fixture["categories"]))
        ]
        if not fixtures:
            raise SystemExit(
                "no fixtures matched categories: " + ", ".join(sorted(selected_categories))
            )
    variants = args.variant or list(VARIANTS)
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
    all_results: dict[str, Any] = {}
    try:
        for variant in variants:
            prompt = prompt_for(base_prompt, variant)
            trials: list[dict[str, Any]] = []
            total = len(fixtures) * args.trials
            print(f"Starting {variant}: {total} calls", flush=True)
            completed = 0
            for repeat in range(args.trials):
                for index, fixture in enumerate(fixtures):
                    seed = args.seed_start + repeat * len(fixtures) + index
                    generation = GenerationConfig(
                        temperature=config.model.annotation.temperature,
                        max_tokens=config.model.annotation.max_tokens,
                        max_attempts=1,
                        extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                    )
                    trial: dict[str, Any] = {
                        "fixture_id": fixture["id"],
                        "source": fixture["source"],
                        "categories": fixture["categories"],
                        "repeat": repeat + 1,
                        "seed": seed,
                    }
                    completion = None
                    try:
                        data = data_for(fixture, variant)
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
                            "checks": check_result(fixture, completion.content),
                            "finish_reason": completion.finish_reason,
                            "prompt_tokens": completion.prompt_tokens,
                            "completion_tokens": completion.completion_tokens,
                            "duration_seconds": round(completion.duration_seconds, 3),
                        })
                    except (ModelError, SchemaError, OSError, ValueError) as error:
                        trial.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                        if completion is not None:
                            trial["raw_response"] = completion.raw_content
                        elif isinstance(error, StructuredModelError):
                            trial["raw_response"] = error.raw_content
                    trials.append(trial)
                    completed += 1
                    if completed % args.progress_every == 0 or trial["status"] != "valid":
                        failures = sum(item["status"] != "valid" for item in trials)
                        passed = sum(bool(item.get("checks")) and all(item["checks"].values()) for item in trials)
                        print(f"  {variant} {completed}/{total}: full_pass={passed} failed={failures}", flush=True)
            all_results[variant] = {
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "summary": summarize(trials, fixtures),
                "trial_details": trials,
            }
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    result = {
        "benchmark_version": 1,
        "fixture_directory": str(args.fixtures.resolve()),
        "fixture_count": len(fixtures),
        "model_id": config.model.model_id,
        "temperature": config.model.annotation.temperature,
        "max_tokens": config.model.annotation.max_tokens,
        "trials_per_fixture": args.trials,
        "seed_start": args.seed_start,
        "category_filter": list(args.category),
        "variants": all_results,
    }
    if "actor_identity" in variants:
        result["actor_identity_addition"] = {
            "path": str(
                (ROOT / "fixtures" / "annotation-actor-identity" / "prompt-v1.addition.txt").resolve()
            ),
            "sha256": hashlib.sha256(ACTOR_IDENTITY_ADDITION.encode()).hexdigest(),
        }
    output = args.output.resolve()
    atomic_write_text(output, json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = deepcopy(result)
    for value in display["variants"].values():
        value.pop("trial_details", None)
    print("ANNOTATION CONTEXT SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
