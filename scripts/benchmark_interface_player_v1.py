#!/usr/bin/env python3
"""Run the reviewed dedicated interface-player comparison."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import statistics
from typing import Any, Mapping

from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.interface_player import interface_response_schema, selected_interface_key
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import DECISION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player"


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--fixtures", type=Path, default=FIXTURE_ROOT / "locked-corpus-v1.json")
    parser.add_argument("--production-prompt", type=Path, default=ROOT / "prompts/one-shot-v1.system.txt")
    parser.add_argument("--interface-prompt", type=Path, default=FIXTURE_ROOT / "INTERFACE-PLAYER-v1.system.txt")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=30301)
    parser.add_argument("--repetition", type=int, default=1)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def _control_schema(context: Mapping[str, Any]) -> dict[str, Any]:
    schema = copy.deepcopy(DECISION_SCHEMA)
    branches = schema["schema"]["properties"]["input"]["anyOf"]
    selected = next(branch for branch in branches if branch["properties"]["kind"].get("const") == "key")
    schema["name"] = "interface_control_player_decision_key_v1"
    schema["schema"]["properties"]["input"] = selected
    return schema


def _call(client, prompt, data, schema, generation) -> dict[str, Any]:
    completion = None
    try:
        completion = client.complete_structured(
            system_prompt=prompt, data=data, schema=schema, generation=generation,
        )
        validate(completion.content, schema, context=data)
        return {
            "status": "valid", "response": dict(completion.content),
            "finish_reason": completion.finish_reason,
            "prompt_tokens": completion.prompt_tokens,
            "completion_tokens": completion.completion_tokens,
            "duration_seconds": round(completion.duration_seconds, 3),
        }
    except (ModelError, SchemaError, OSError, ValueError) as error:
        result: dict[str, Any] = {"status": "failed", "error_type": type(error).__name__, "error": str(error)}
        if isinstance(error, StructuredModelError):
            result.update({
                "raw_response": error.raw_content, "finish_reason": error.finish_reason,
                "prompt_tokens": error.prompt_tokens, "completion_tokens": error.completion_tokens,
                "duration_seconds": error.duration_seconds,
            })
        return result


def _mean(values: list[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return round(statistics.mean(numbers), 3) if numbers else None


def main() -> None:
    args = _arguments()
    config = load_config(args.config)
    corpus = json.loads(args.fixtures.read_text(encoding="utf-8"))
    fixtures = [item for item in corpus["fixtures"] if item["pathway"] == "interface_player_model"]
    production_prompt = args.production_prompt.read_text(encoding="utf-8")
    interface_prompt = args.interface_prompt.read_text(encoding="utf-8")
    client = OpenAICompatibleClient(
        config.model.base_url, config.model.model_id, config.model.timeout_seconds,
        require_native_schema_enforcement=config.model.backend == "omlx",
    )
    runtime = None if args.no_manage_model else OMLXRuntime(config.model.base_url, config.model.timeout_seconds)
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
            control = _call(
                client, production_prompt, fixture["control_context"],
                _control_schema(fixture["control_context"]), generation,
            )
            treatment_schema = interface_response_schema(
                fixture["interface_context"]["current_interface"]["controls"]
            )
            treatment = _call(
                client, interface_prompt, fixture["interface_context"], treatment_schema, generation,
            )
            selected_key = None
            if treatment["status"] == "valid":
                selected_key = selected_interface_key(
                    treatment["response"], fixture["interface_context"]["current_interface"]["controls"]
                )
            record = {
                "fixture_id": fixture["fixture_id"], "source": fixture["source"],
                "seed": seed, "gold": fixture["gold"], "control": control,
                "treatment": treatment, "treatment_selected_key": selected_key,
                "treatment_key_correct": selected_key == fixture["gold"]["selected_key"],
                "treatment_operation_correct": (
                    treatment["status"] == "valid"
                    and treatment["response"]["operation"] == fixture["gold"]["operation"]
                ),
            }
            records.append(record)
            atomic_write_text(args.output, json.dumps({
                "repetition": args.repetition, "records": records,
            }, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            print(
                f"{index + 1}/{len(fixtures)} {fixture['fixture_id']}: "
                f"{control['status']}/{treatment['status']} key={selected_key} "
                f"correct={record['treatment_key_correct']}/{record['treatment_operation_correct']}",
                flush=True,
            )
    finally:
        if runtime:
            print("Unloading model...", flush=True)
            runtime.unload()
    calls = [record[arm] for record in records for arm in ("control", "treatment")]
    result = {
        "repetition": args.repetition, "model_id": config.model.model_id,
        "temperature": config.model.decision.temperature,
        "max_tokens": config.model.decision.max_tokens, "seed_start": args.seed_start,
        "fixture_count": len(fixtures), "actual_model_call_count": len(calls),
        "valid_pair_count": sum(
            item["control"]["status"] == "valid" and item["treatment"]["status"] == "valid"
            for item in records
        ),
        "treatment_key_correct_count": sum(item["treatment_key_correct"] for item in records),
        "treatment_operation_correct_count": sum(item["treatment_operation_correct"] for item in records),
        "mean_control_prompt_tokens": _mean([item["control"].get("prompt_tokens") for item in records]),
        "mean_treatment_prompt_tokens": _mean([item["treatment"].get("prompt_tokens") for item in records]),
        "mean_duration_seconds_per_actual_call": _mean([item.get("duration_seconds") for item in calls]),
        "records": records,
    }
    atomic_write_text(args.output, json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
