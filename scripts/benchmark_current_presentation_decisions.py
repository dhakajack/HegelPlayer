#!/usr/bin/env python3
"""Run matched control/treatment player decisions on the locked presentation corpus."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import statistics
from typing import Any, Mapping

from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import DECISION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "current-presentation-decisions" / "locked-corpus-v1.json"


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--fixtures", type=Path, default=FIXTURES)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=7301)
    parser.add_argument("--prior", type=Path, help="repeat only initially changed pairs")
    parser.add_argument("--repeat-number", type=int, default=1)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def _mean(values: list[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return round(statistics.mean(numbers), 3) if numbers else None


def _command(record: Mapping[str, Any]) -> tuple[object, object] | None:
    response = record.get("response")
    value = response.get("input") if isinstance(response, Mapping) else None
    return (value.get("kind"), value.get("text")) if isinstance(value, Mapping) else None


def _call(
    client: OpenAICompatibleClient,
    prompt: str,
    context: Mapping[str, Any],
    generation: GenerationConfig,
) -> dict[str, Any]:
    completion = None
    try:
        completion = client.complete_structured(
            system_prompt=prompt, data=context, schema=DECISION_SCHEMA, generation=generation,
        )
        validate(completion.content, DECISION_SCHEMA, context=context)
        return {
            "status": "valid", "response": dict(completion.content),
            "finish_reason": completion.finish_reason,
            "prompt_tokens": completion.prompt_tokens,
            "completion_tokens": completion.completion_tokens,
            "duration_seconds": round(completion.duration_seconds, 3),
        }
    except (ModelError, SchemaError, OSError, ValueError) as error:
        result: dict[str, Any] = {
            "status": "failed", "error_type": type(error).__name__, "error": str(error),
        }
        if isinstance(error, StructuredModelError):
            result.update({
                "raw_response": error.raw_content, "finish_reason": error.finish_reason,
                "prompt_tokens": error.prompt_tokens, "completion_tokens": error.completion_tokens,
                "duration_seconds": error.duration_seconds,
            })
        elif completion is not None:
            result.update({
                "raw_response": completion.raw_content, "finish_reason": completion.finish_reason,
                "prompt_tokens": completion.prompt_tokens,
                "completion_tokens": completion.completion_tokens,
                "duration_seconds": round(completion.duration_seconds, 3),
            })
        return result


def main() -> None:
    args = _args()
    config = load_config(args.config)
    corpus = json.loads(args.fixtures.read_text(encoding="utf-8"))
    fixtures = list(corpus["fixtures"])
    phase = "initial"
    if args.prior:
        prior = json.loads(args.prior.read_text(encoding="utf-8"))
        changed = {
            item["fixture_id"] for item in prior["records"]
            if item.get("commands_changed") is True
        }
        fixtures = [item for item in fixtures if item["fixture_id"] in changed]
        phase = f"changed_pair_repeat_{args.repeat_number}"
    prompt = (ROOT / "prompts" / "one-shot-v1.system.txt").read_text(encoding="utf-8")
    client = OpenAICompatibleClient(
        config.model.base_url, config.model.model_id, config.model.timeout_seconds,
        require_native_schema_enforcement=config.model.backend == "omlx",
    )
    runtime = None if args.no_manage_model else OMLXRuntime(
        config.model.base_url, config.model.timeout_seconds,
    )
    if runtime:
        runtime.preflight(config.model.model_id)
        print(f"Loading {config.model.model_id}...", flush=True)
        runtime.load(config.model.model_id)
    records = []
    try:
        for index, fixture in enumerate(fixtures):
            seed = args.seed_start + index
            generation = GenerationConfig(
                temperature=config.model.decision.temperature,
                max_tokens=config.model.decision.max_tokens,
                max_attempts=1,
                extra_body={**dict(config.model.decision.extra_body), "seed": seed},
            )
            record = {
                "fixture_id": fixture["fixture_id"], "source": fixture["source"], "seed": seed,
                "control": _call(client, prompt, fixture["control_context"], generation),
                "treatment": _call(client, prompt, fixture["treatment_context"], generation),
            }
            record["commands_changed"] = (
                record["control"]["status"] == "valid"
                and record["treatment"]["status"] == "valid"
                and _command(record["control"]) != _command(record["treatment"])
            )
            records.append(record)
            partial = {
                "phase": phase, "model_id": config.model.model_id,
                "temperature": config.model.decision.temperature,
                "max_tokens": config.model.decision.max_tokens,
                "seed_start": args.seed_start, "records": records,
            }
            atomic_write_text(args.output, json.dumps(partial, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            print(
                f"{index + 1}/{len(fixtures)} {fixture['fixture_id']}: "
                f"{record['control']['status']}/{record['treatment']['status']} "
                f"changed={record['commands_changed']}", flush=True,
            )
    finally:
        if runtime:
            print("Unloading model...", flush=True)
            runtime.unload()
    valid_pairs = [
        item for item in records
        if item["control"]["status"] == "valid" and item["treatment"]["status"] == "valid"
    ]
    result = {
        "phase": phase, "model_id": config.model.model_id,
        "temperature": config.model.decision.temperature,
        "max_tokens": config.model.decision.max_tokens,
        "seed_start": args.seed_start,
        "fixture_count": len(fixtures), "valid_pair_count": len(valid_pairs),
        "changed_pair_count": sum(item["commands_changed"] is True for item in records),
        "mean_control_prompt_tokens": _mean([item["control"].get("prompt_tokens") for item in records]),
        "mean_treatment_prompt_tokens": _mean([item["treatment"].get("prompt_tokens") for item in records]),
        "mean_control_duration_seconds": _mean([item["control"].get("duration_seconds") for item in records]),
        "mean_treatment_duration_seconds": _mean([item["treatment"].get("duration_seconds") for item in records]),
        "records": records,
    }
    atomic_write_text(args.output, json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
