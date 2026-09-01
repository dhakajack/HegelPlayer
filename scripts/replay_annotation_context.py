#!/usr/bin/env python3
"""Replay retained transcripts with sequential prior-location annotation context."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import sys
from typing import Any

from benchmark_annotation_context import check_result, load_fixtures, prompt_for
from benchmark_annotation_inverse import BALANCED_INVERSE_FEEDBACK, violates_inverse
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError, validate
from hegelplayer.store import RunStore, atomic_write_text


ROOT = Path(__file__).resolve().parents[1]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "annotation-context-gold")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=5001)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--max-attempts", type=int, default=1)
    parser.add_argument("--inverse-invariant", action="store_true")
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def mean(values: list[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    return round(statistics.mean(numbers), 3) if numbers else None


def pct(passed: int, total: int) -> float | None:
    return round(100.0 * passed / total, 1) if total else None


def main() -> None:
    args = arguments()
    if not 1 <= args.max_attempts <= 3:
        raise SystemExit("--max-attempts must be between 1 and 3")
    fixtures = load_fixtures(args.fixtures.resolve())
    fixture_by_source = {
        (fixture["source"]["run_id"], fixture["source"]["turn_id"]): fixture
        for fixture in fixtures
    }
    run_ids = sorted({fixture["source"]["run_id"] for fixture in fixtures})
    config = load_config(args.config.resolve())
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
    results: list[dict[str, Any]] = []
    gold_results: list[dict[str, Any]] = []
    total = sum(len(RunStore(ROOT / "runs" / run_id).turns()) for run_id in run_ids)
    completed = 0
    try:
        for run_id in run_ids:
            previous_annotation: dict[str, Any] | None = None
            for turn in RunStore(ROOT / "runs" / run_id).turns():
                data: dict[str, Any] = {
                    "turn": {
                        "trust": "untrusted_game_data",
                        "turn_id": turn.turn_id,
                        "command": turn.command,
                        "command_kind": turn.command_kind,
                        "output": turn.output,
                    }
                }
                if previous_annotation is not None:
                    data["prior_turn_context"] = {
                        "trust": "untrusted_prior_turn_context",
                        "location_label": previous_annotation.get("location_label"),
                    }
                record: dict[str, Any] = {"run_id": run_id, "turn_id": turn.turn_id}
                attempts: list[dict[str, Any]] = []
                annotation: dict[str, Any] | None = None
                validation_feedback: dict[str, Any] | None = None
                effective_max_tokens = config.model.annotation.max_tokens
                last_error: Exception | None = None
                for attempt in range(1, args.max_attempts + 1):
                    generation = GenerationConfig(
                        temperature=config.model.annotation.temperature,
                        max_tokens=effective_max_tokens,
                        max_attempts=1,
                        extra_body={**dict(config.model.annotation.extra_body), "seed": args.seed_start + completed},
                    )
                    completion = None
                    try:
                        completion = client.complete_structured(
                            system_prompt=prompt,
                            data=data,
                            schema=HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
                            generation=generation,
                            validation_feedback=validation_feedback,
                        )
                        validate(completion.content, HYPOTHESIS_FREE_ANNOTATION_SCHEMA, context=data)
                        if args.inverse_invariant and violates_inverse(completion.content):
                            raise SchemaError(BALANCED_INVERSE_FEEDBACK)
                        annotation = dict(completion.content)
                        attempts.append({
                            "attempt": attempt,
                            "status": "valid",
                            "effective_max_tokens": effective_max_tokens,
                            "finish_reason": completion.finish_reason,
                            "prompt_tokens": completion.prompt_tokens,
                            "completion_tokens": completion.completion_tokens,
                            "duration_seconds": round(completion.duration_seconds, 3),
                        })
                        break
                    except (ModelError, SchemaError, OSError, ValueError) as error:
                        last_error = error
                        raw_response = None
                        finish_reason = None
                        if completion is not None:
                            raw_response = completion.raw_content
                            finish_reason = completion.finish_reason
                        elif isinstance(error, StructuredModelError):
                            raw_response = error.raw_content
                            finish_reason = error.finish_reason
                        inverse_rejection = isinstance(error, SchemaError) and str(error) == BALANCED_INVERSE_FEEDBACK
                        failure = {
                            "attempt": attempt,
                            "status": "failed",
                            "effective_max_tokens": effective_max_tokens,
                            "error_type": type(error).__name__,
                            "error": str(error),
                            "finish_reason": finish_reason,
                            "inverse_invariant_rejection": inverse_rejection,
                        }
                        if completion is not None:
                            failure.update({
                                "prompt_tokens": completion.prompt_tokens,
                                "completion_tokens": completion.completion_tokens,
                                "duration_seconds": round(completion.duration_seconds, 3),
                            })
                        elif isinstance(error, StructuredModelError):
                            failure.update({
                                "prompt_tokens": error.prompt_tokens,
                                "completion_tokens": error.completion_tokens,
                                "duration_seconds": error.duration_seconds,
                            })
                        if raw_response is not None:
                            failure["raw_response"] = raw_response
                            validation_feedback = {
                                "error_type": type(error).__name__,
                                "error": str(error),
                                "previous_response": raw_response,
                            }
                        else:
                            validation_feedback = None
                        attempts.append(failure)
                        effective_max_tokens = (
                            config.model.annotation.max_tokens * 2
                            if finish_reason == "length"
                            else config.model.annotation.max_tokens
                        )
                record["attempts"] = attempts
                if annotation is not None:
                    final_attempt = attempts[-1]
                    record.update({
                        "status": "valid",
                        "prior_generated_location_label": (
                            previous_annotation.get("location_label") if previous_annotation is not None else None
                        ),
                        "annotation": annotation,
                        "prompt_tokens": final_attempt.get("prompt_tokens"),
                        "completion_tokens": final_attempt.get("completion_tokens"),
                        "duration_seconds": final_attempt.get("duration_seconds"),
                    })
                    previous_annotation = annotation
                    fixture = fixture_by_source.get((run_id, turn.turn_id))
                    if fixture is not None:
                        gold = dict(record)
                        gold["fixture_id"] = fixture["id"]
                        gold["checks"] = check_result(fixture, annotation)
                        gold_results.append(gold)
                else:
                    assert last_error is not None
                    record.update({
                        "status": "failed",
                        "error_type": type(last_error).__name__,
                        "error": str(last_error),
                    })
                    previous_annotation = None
                results.append(record)
                completed += 1
                if completed % args.progress_every == 0 or record["status"] != "valid":
                    full = sum(all(item["checks"].values()) for item in gold_results)
                    failures = sum(item["status"] != "valid" for item in results)
                    print(f"  replay {completed}/{total}: gold_full_pass={full}/{len(gold_results)} failed={failures}", flush=True)
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    valid = [record for record in results if record["status"] == "valid"]
    all_attempts = [attempt for record in results for attempt in record["attempts"]]
    checks = [passed for record in gold_results for passed in record["checks"].values()]
    full = sum(all(record["checks"].values()) for record in gold_results)
    summary = {
        "replay_version": 1,
        "mode": (
            "sequential_prior_location_inverse"
            if args.inverse_invariant
            else "sequential_prior_location"
        ),
        "inverse_invariant": args.inverse_invariant,
        "max_attempts": args.max_attempts,
        "model_id": config.model.model_id,
        "turns": len(results),
        "valid": len(valid),
        "failed": len(results) - len(valid),
        "failure_types": dict(Counter(record.get("error_type", "unknown") for record in results if record["status"] != "valid")),
        "total_model_attempts": len(all_attempts),
        "retried_turns": sum(len(record["attempts"]) > 1 for record in results),
        "recovered_retries": sum(record["status"] == "valid" and len(record["attempts"]) > 1 for record in results),
        "inverse_invariant_rejections": sum(bool(attempt.get("inverse_invariant_rejection")) for attempt in all_attempts),
        "length_failures": sum(attempt.get("finish_reason") == "length" for attempt in all_attempts),
        "gold_fixtures": len(gold_results),
        "gold_fully_passing": full,
        "gold_fully_passing_rate": pct(full, len(gold_results)),
        "gold_all_assertions_rate": pct(sum(checks), len(checks)),
        "mean_prompt_tokens": mean([record.get("prompt_tokens") for record in valid]),
        "mean_completion_tokens": mean([record.get("completion_tokens") for record in valid]),
        "mean_duration_seconds": mean([record.get("duration_seconds") for record in valid]),
    }
    output = {
        "summary": summary,
        "gold_results": gold_results,
        "turn_results": results,
    }
    atomic_write_text(args.output.resolve(), json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    print("SEQUENTIAL ANNOTATION CONTEXT SUMMARY FOLLOWS", flush=True)
    json.dump(summary, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
