#!/usr/bin/env python3
"""Retry retained prior-location annotations that violate the inverse invariant."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from typing import Any, Mapping

from benchmark_annotation_context import (
    check_result,
    data_for,
    load_fixtures,
    prompt_for,
    summarize,
)
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_INVERSE_FEEDBACK = (
    "$.apparent_state_changes must be empty unless $.outcome is success; "
    "reconsider both fields from the current output rather than assuming the prior state change is correct"
)
BALANCED_INVERSE_FEEDBACK = (
    "Your response is internally inconsistent: it reports a state change but classifies the turn as "
    "nonsuccess. Re-read the previous location and current output. If the claimed change occurred, classify "
    "the turn as success and retain the change. If it did not occur, remove the change and select the "
    "supported outcome."
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--control",
        type=Path,
        default=ROOT / "runs" / "annotation-context-benchmark-fixed.json",
    )
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "annotation-context-gold")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--feedback-style",
        choices=("original", "balanced"),
        default="original",
        help="inverse-invariant retry wording; original preserves the first experiment",
    )
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def violates_inverse(annotation: Mapping[str, Any]) -> bool:
    return bool(annotation.get("apparent_state_changes")) and annotation.get("outcome") != "success"


def main() -> None:
    args = arguments()
    fixtures = load_fixtures(args.fixtures.resolve())
    fixtures_by_id = {fixture["id"]: fixture for fixture in fixtures}
    control = json.loads(args.control.resolve().read_text(encoding="utf-8"))
    retained = deepcopy(control["variants"]["prior_location"]["trial_details"])
    violations = [trial for trial in retained if violates_inverse(trial.get("annotation", {}))]
    if not violations:
        raise SystemExit("retained prior-location control contains no inverse-invariant violations")

    config = load_config(args.config.resolve())
    feedback_text = (
        BALANCED_INVERSE_FEEDBACK
        if args.feedback_style == "balanced"
        else ORIGINAL_INVERSE_FEEDBACK
    )
    prompt = prompt_for(
        (ROOT / "prompts" / "annotation-v2.system.txt").read_text(encoding="utf-8"),
        "prior_location",
    )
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
    retry_results: list[dict[str, Any]] = []
    replacements: dict[tuple[str, int], dict[str, Any]] = {}
    try:
        for index, original in enumerate(violations, 1):
            fixture = fixtures_by_id[original["fixture_id"]]
            data = data_for(fixture, "prior_location")
            previous_response = json.dumps(original["annotation"], ensure_ascii=False, separators=(",", ":"))
            feedback = {
                "error_type": "SchemaError",
                "error": feedback_text,
                "previous_response": previous_response,
            }
            generation = GenerationConfig(
                temperature=config.model.annotation.temperature,
                max_tokens=config.model.annotation.max_tokens,
                max_attempts=1,
                extra_body={**dict(config.model.annotation.extra_body), "seed": original["seed"]},
            )
            result: dict[str, Any] = {
                "fixture_id": original["fixture_id"],
                "repeat": original["repeat"],
                "seed": original["seed"],
                "original_annotation": original["annotation"],
                "original_checks": original["checks"],
            }
            completion = None
            try:
                completion = client.complete_structured(
                    system_prompt=prompt,
                    data=data,
                    schema=HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
                    generation=generation,
                    validation_feedback=feedback,
                )
                validate(completion.content, HYPOTHESIS_FREE_ANNOTATION_SCHEMA, context=data)
                if violates_inverse(completion.content):
                    raise SchemaError(ORIGINAL_INVERSE_FEEDBACK)
                checks = check_result(fixture, completion.content)
                gains = sorted(name for name, passed in checks.items() if passed and not original["checks"][name])
                losses = sorted(name for name, passed in checks.items() if not passed and original["checks"][name])
                result.update({
                    "status": "valid",
                    "annotation": dict(completion.content),
                    "checks": checks,
                    "gains": gains,
                    "losses": losses,
                    "finish_reason": completion.finish_reason,
                    "prompt_tokens": completion.prompt_tokens,
                    "completion_tokens": completion.completion_tokens,
                    "duration_seconds": round(completion.duration_seconds, 3),
                })
                replacement = deepcopy(original)
                replacement.update({
                    "annotation": dict(completion.content),
                    "checks": checks,
                    "finish_reason": completion.finish_reason,
                    "prompt_tokens": completion.prompt_tokens,
                    "completion_tokens": completion.completion_tokens,
                    "duration_seconds": round(completion.duration_seconds, 3),
                })
                replacements[(original["fixture_id"], original["repeat"])] = replacement
            except (ModelError, SchemaError, OSError, ValueError) as error:
                result.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                if completion is not None:
                    result["raw_response"] = completion.raw_content
                elif isinstance(error, StructuredModelError):
                    result["raw_response"] = error.raw_content
            retry_results.append(result)
            print(
                f"  retry {index}/{len(violations)} {original['fixture_id']} seed={original['seed']}: "
                f"{result['status']} gains={len(result.get('gains', []))} losses={len(result.get('losses', []))}",
                flush=True,
            )
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    final_trials = [
        replacements.get((trial["fixture_id"], trial["repeat"]), trial)
        for trial in retained
    ]
    valid_retries = [result for result in retry_results if result["status"] == "valid"]
    result = {
        "benchmark_version": 1,
        "mode": "retained_prior_location_inverse_retry",
        "control": str(args.control.resolve()),
        "model_id": config.model.model_id,
        "feedback_style": args.feedback_style,
        "feedback_text": feedback_text,
        "inverse_rule": "nonempty apparent_state_changes requires outcome success",
        "retained_trials": len(retained),
        "violating_trials": len(violations),
        "unique_violating_fixtures": len({trial["fixture_id"] for trial in violations}),
        "retry_valid": len(valid_retries),
        "retry_failed": len(retry_results) - len(valid_retries),
        "retry_gains": sum(len(item.get("gains", [])) for item in retry_results),
        "retry_losses": sum(len(item.get("losses", [])) for item in retry_results),
        "control_summary": control["variants"]["prior_location"]["summary"],
        "inverse_final_summary": summarize(final_trials, fixtures),
        "retry_results": retry_results,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = deepcopy(result)
    display.pop("retry_results")
    print("INVERSE INVARIANT SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
