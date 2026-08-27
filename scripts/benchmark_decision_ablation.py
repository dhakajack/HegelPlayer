#!/usr/bin/env python3
"""Replay one retained decision context across structured-output ablations."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import statistics
import sys
from typing import Any, Mapping

from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import DECISION_SCHEMA, HYPOTHESIS_OPERATION, SchemaError, validate
from hegelplayer.store import RunStore, atomic_write_text


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--config", type=Path, default=Path("hegelplayer.toml"))
    parser.add_argument("--event-id", default=None, help="failed one-shot event to replay")
    parser.add_argument("--trials", type=int, default=10)
    parser.add_argument("--seed-start", type=int, default=1101)
    parser.add_argument("--variant", action="append", default=[], help="run only this named variant; repeatable")
    parser.add_argument("--output", type=Path, default=None, help="write complete JSON results atomically")
    parser.add_argument("--progress-every", type=int, default=1)
    return parser.parse_args()


def _failed_input(store: RunStore, event_id: str | None) -> Mapping[str, Any]:
    candidates = [
        event for event in store.events()
        if event.get("type") == "model_call_failed"
        and event.get("data", {}).get("role") == "one-shot"
        and (event_id is None or event.get("event_id") == event_id)
    ]
    if not candidates:
        raise SystemExit("no matching failed one-shot event")
    value = candidates[0].get("data", {}).get("input")
    if not isinstance(value, Mapping):
        raise SystemExit("matching event has no decision input")
    return value


def _legacy_full_schema() -> dict[str, Any]:
    result = deepcopy(DECISION_SCHEMA)
    result["name"] = "legacy_combined_decision_ablation"
    result["schema"]["properties"]["hypothesis_operations"] = {
        "type": "array", "items": deepcopy(HYPOTHESIS_OPERATION), "maxItems": 2,
    }
    result["schema"]["required"].append("hypothesis_operations")
    return result


def _empty_operations_schema() -> dict[str, Any]:
    result = _legacy_full_schema()
    result["name"] = "decision_empty_hypothesis_operations_ablation"
    result["schema"]["properties"]["hypothesis_operations"] = {
        "type": "array",
        "maxItems": 0,
    }
    return result


def _command_only_schema() -> dict[str, Any]:
    result = deepcopy(DECISION_SCHEMA)
    result["name"] = "command_decision_ablation"
    return result


def _without_hypothesis_prompt(prompt: str) -> str:
    paragraph = (
        "Hypotheses are uncertain, testable propositions about the game, never tasks or \"the player should\" "
        "recommendations. For create use null hypothesis_id and status. For set_status use an existing supplied "
        "hypothesis_id and null statement. Use no operation when no useful hypothesis exists.\n\n"
    )
    return prompt.replace(paragraph, "This call does not perform hypothesis maintenance.\n\n")


def _mean(values: list[float | int | None]) -> float | None:
    usable = [float(value) for value in values if isinstance(value, (int, float))]
    return round(statistics.mean(usable), 3) if usable else None


def main() -> None:
    args = _arguments()
    if args.trials < 1:
        raise SystemExit("--trials must be positive")
    if args.progress_every < 1:
        raise SystemExit("--progress-every must be positive")
    config = load_config(args.config)
    run_directory = args.run_directory.resolve()
    store = RunStore(run_directory)
    context = dict(_failed_input(store, args.event_id))
    prompt = (run_directory / "prompts" / "one-shot-v1.system.txt").read_text(encoding="utf-8")
    no_hypotheses = deepcopy(context)
    no_hypotheses["active_hypotheses"] = []
    legacy_schema = _legacy_full_schema()
    variants = [
        ("legacy_response_format_full", False, context, legacy_schema, prompt),
        ("native_full", True, context, legacy_schema, prompt),
        ("native_no_hypothesis_input", True, no_hypotheses, legacy_schema, prompt),
        ("native_empty_hypothesis_operations", True, context, _empty_operations_schema(), prompt),
        ("native_command_only", True, context, _command_only_schema(), _without_hypothesis_prompt(prompt)),
        (
            "native_outer_object_reminder",
            True,
            context,
            DECISION_SCHEMA,
            prompt + "\nYour entire response must be one complete JSON object matching the supplied schema; never return a field value or array by itself.\n",
        ),
    ]
    if args.variant:
        requested = set(args.variant)
        known = {item[0] for item in variants}
        unknown = requested - known
        if unknown:
            raise SystemExit(f"unknown variants: {', '.join(sorted(unknown))}")
        variants = [item for item in variants if item[0] in requested]
    runtime = OMLXRuntime(config.model.base_url, config.model.timeout_seconds)
    runtime.preflight(config.model.model_id)
    print(f"Loading {config.model.model_id}...", flush=True)
    runtime.load(config.model.model_id)
    results: dict[str, Any] = {}
    try:
        for name, native, variant_context, schema, variant_prompt in variants:
            client = OpenAICompatibleClient(
                config.model.base_url,
                config.model.model_id,
                config.model.timeout_seconds,
                require_native_schema_enforcement=native,
            )
            trials: list[dict[str, Any]] = []
            print(f"Starting {name} ({args.trials} trials)", flush=True)
            for offset in range(args.trials):
                seed = args.seed_start + offset
                generation = GenerationConfig(
                    temperature=config.model.decision.temperature,
                    max_tokens=config.model.decision.max_tokens,
                    max_attempts=1,
                    extra_body={
                        **dict(config.model.decision.extra_body),
                        "seed": seed,
                    },
                )
                trial: dict[str, Any] = {"seed": seed}
                completion = None
                try:
                    completion = client.complete_structured(
                        system_prompt=variant_prompt,
                        data=variant_context,
                        schema=schema,
                        generation=generation,
                    )
                    validate(completion.content, schema, context=variant_context)
                    trial.update({
                        "status": "valid",
                        "finish_reason": completion.finish_reason,
                        "prompt_tokens": completion.prompt_tokens,
                        "completion_tokens": completion.completion_tokens,
                        "duration_seconds": round(completion.duration_seconds, 3),
                        "input": completion.content.get("input"),
                        "hypothesis_operation_count": len(completion.content.get("hypothesis_operations", [])),
                    })
                    if completion.http_diagnostics:
                        trial["http_diagnostics"] = dict(completion.http_diagnostics)
                except (ModelError, SchemaError, OSError, ValueError) as error:
                    trial.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                    if completion is not None:
                        trial.update({
                            "finish_reason": completion.finish_reason,
                            "prompt_tokens": completion.prompt_tokens,
                            "completion_tokens": completion.completion_tokens,
                            "duration_seconds": round(completion.duration_seconds, 3),
                            "raw_response": completion.raw_content,
                        })
                        if completion.http_diagnostics:
                            trial["http_diagnostics"] = dict(completion.http_diagnostics)
                    elif isinstance(error, StructuredModelError):
                        trial.update({
                            "finish_reason": error.finish_reason,
                            "prompt_tokens": error.prompt_tokens,
                            "completion_tokens": error.completion_tokens,
                            "duration_seconds": error.duration_seconds,
                            "raw_response": error.raw_content,
                        })
                        if error.http_diagnostics:
                            trial["http_diagnostics"] = dict(error.http_diagnostics)
                trials.append(trial)
                if trial["status"] != "valid" or (offset + 1) % args.progress_every == 0:
                    print(
                        f"  {name} {offset + 1}/{args.trials} seed={seed}: {trial['status']} "
                        f"finish={trial.get('finish_reason')} completion={trial.get('completion_tokens')}",
                        flush=True,
                    )
            failures = [trial for trial in trials if trial["status"] != "valid"]
            results[name] = {
                "native_schema_enforcement": native,
                "trials": args.trials,
                "valid": args.trials - len(failures),
                "failed": len(failures),
                "failure_types": dict(Counter(trial.get("error_type", "unknown") for trial in failures)),
                "finish_reasons": dict(Counter(str(trial.get("finish_reason")) for trial in trials)),
                "mean_prompt_tokens": _mean([trial.get("prompt_tokens") for trial in trials]),
                "mean_completion_tokens": _mean([trial.get("completion_tokens") for trial in trials]),
                "mean_duration_seconds": _mean([trial.get("duration_seconds") for trial in trials]),
                "commands": dict(Counter(json.dumps(trial.get("input"), sort_keys=True) for trial in trials if trial.get("input"))),
                "responses_with_http_diagnostics": sum(bool(trial.get("http_diagnostics")) for trial in trials),
                "warning_headers": [
                    trial["http_diagnostics"]["warning"]
                    for trial in trials
                    if isinstance(trial.get("http_diagnostics"), Mapping)
                    and "warning" in trial["http_diagnostics"]
                ],
                "trial_details": trials,
            }
    finally:
        print("Unloading model...", flush=True)
        runtime.unload()
    summary = {
        "run_directory": str(run_directory),
        "event_id": args.event_id,
        "model_id": config.model.model_id,
        "temperature": config.model.decision.temperature,
        "max_tokens": config.model.decision.max_tokens,
        "seed_start": args.seed_start,
        "results": results,
    }
    rendered = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        output = args.output.resolve()
        atomic_write_text(output, rendered)
        print(f"Complete JSON written to {output}", flush=True)
        display = deepcopy(summary)
        for result in display["results"].values():
            result.pop("trial_details", None)
        print("ABLATION SUMMARY FOLLOWS", flush=True)
        json.dump(display, sys.stdout, indent=2, sort_keys=True)
    else:
        print("ABLATION JSON FOLLOWS", flush=True)
        sys.stdout.write(rendered)
    print()


if __name__ == "__main__":
    main()
