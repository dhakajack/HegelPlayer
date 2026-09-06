#!/usr/bin/env python3
"""Run the reviewed three-arm prompt-aware interface-context evaluation."""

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
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player-context"


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--fixtures", type=Path, default=FIXTURE_ROOT / "locked-corpus-v2.json")
    parser.add_argument("--production-prompt", type=Path, default=ROOT / "prompts/one-shot-v1.system.txt")
    parser.add_argument("--candidate-prompt", type=Path, default=FIXTURE_ROOT / "prompt-v2.system.txt")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=20301)
    parser.add_argument("--prior", type=Path, help="repeat only package-changed initial pairs")
    parser.add_argument("--repeat-number", type=int, default=1)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def _schema_for(context: Mapping[str, Any]) -> dict[str, Any]:
    requirement = context.get("interpreter_input_requirement")
    kind = requirement.get("kind") if isinstance(requirement, Mapping) else None
    if kind not in {"line", "key"}:
        raise ValueError("fixture lacks one supported interpreter input requirement")
    schema = copy.deepcopy(DECISION_SCHEMA)
    branches = schema["schema"]["properties"]["input"]["anyOf"]
    selected = next(
        branch for branch in branches
        if branch["properties"]["kind"].get("const") == kind
    )
    schema["name"] = f"interface_player_decision_{kind}_v2"
    schema["schema"]["properties"]["input"] = selected
    return schema


def _call(
    client: OpenAICompatibleClient,
    prompt: str,
    context: Mapping[str, Any],
    generation: GenerationConfig,
) -> dict[str, Any]:
    schema = _schema_for(context)
    completion = None
    try:
        completion = client.complete_structured(
            system_prompt=prompt, data=context, schema=schema, generation=generation,
        )
        validate(completion.content, schema, context=context)
        return {
            "status": "valid",
            "response": dict(completion.content),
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
                "raw_response": error.raw_content,
                "finish_reason": error.finish_reason,
                "prompt_tokens": error.prompt_tokens,
                "completion_tokens": error.completion_tokens,
                "duration_seconds": error.duration_seconds,
            })
        elif completion is not None:
            result.update({
                "raw_response": completion.raw_content,
                "finish_reason": completion.finish_reason,
                "prompt_tokens": completion.prompt_tokens,
                "completion_tokens": completion.completion_tokens,
                "duration_seconds": round(completion.duration_seconds, 3),
            })
        return result


def _command(record: Mapping[str, Any]) -> tuple[object, object] | None:
    response = record.get("response")
    value = response.get("input") if isinstance(response, Mapping) else None
    return (value.get("kind"), value.get("text")) if isinstance(value, Mapping) else None


def _changed(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return (
        left.get("status") == "valid"
        and right.get("status") == "valid"
        and _command(left) != _command(right)
    )


def _mean(values: list[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return round(statistics.mean(numbers), 3) if numbers else None


def main() -> None:
    args = _arguments()
    config = load_config(args.config)
    corpus = json.loads(args.fixtures.read_text(encoding="utf-8"))
    fixtures = list(corpus["fixtures"])
    phase = "initial"
    if args.prior:
        prior = json.loads(args.prior.read_text(encoding="utf-8"))
        changed = {
            item["fixture_id"] for item in prior["records"]
            if item.get("package_changed") is True
        }
        fixtures = [item for item in fixtures if item["fixture_id"] in changed]
        phase = f"package_changed_repeat_{args.repeat_number}"
    production_prompt = args.production_prompt.read_text(encoding="utf-8")
    candidate_prompt = args.candidate_prompt.read_text(encoding="utf-8")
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
            production_control = _call(
                client, production_prompt, fixture["control_context"], generation,
            )
            candidate_control = _call(
                client, candidate_prompt, fixture["control_context"], generation,
            )
            candidate_treatment = (
                copy.deepcopy(candidate_control)
                if fixture["contexts_identical"]
                else _call(client, candidate_prompt, fixture["treatment_context"], generation)
            )
            record = {
                "fixture_id": fixture["fixture_id"],
                "source": fixture["source"],
                "seed": seed,
                "candidate_context_reused": fixture["contexts_identical"],
                "production_control": production_control,
                "candidate_control": candidate_control,
                "candidate_treatment": candidate_treatment,
            }
            record["prompt_only_changed"] = _changed(production_control, candidate_control)
            record["display_changed"] = _changed(candidate_control, candidate_treatment)
            record["package_changed"] = _changed(production_control, candidate_treatment)
            records.append(record)
            atomic_write_text(args.output, json.dumps({
                "phase": phase,
                "model_id": config.model.model_id,
                "temperature": config.model.decision.temperature,
                "max_tokens": config.model.decision.max_tokens,
                "seed_start": args.seed_start,
                "records": records,
            }, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            print(
                f"{index + 1}/{len(fixtures)} {fixture['fixture_id']}: "
                f"{production_control['status']}/{candidate_control['status']}/"
                f"{candidate_treatment['status']} package_changed={record['package_changed']} "
                f"reused={record['candidate_context_reused']}",
                flush=True,
            )
    finally:
        if runtime:
            print("Unloading model...", flush=True)
            runtime.unload()
    calls = [
        record[arm]
        for record in records
        for arm in ("production_control", "candidate_control", "candidate_treatment")
        if not (arm == "candidate_treatment" and record["candidate_context_reused"])
    ]
    valid = lambda item: item["status"] == "valid"
    result = {
        "phase": phase,
        "model_id": config.model.model_id,
        "temperature": config.model.decision.temperature,
        "max_tokens": config.model.decision.max_tokens,
        "seed_start": args.seed_start,
        "fixture_count": len(fixtures),
        "actual_model_call_count": len(calls),
        "valid_triplet_count": sum(
            valid(item["production_control"])
            and valid(item["candidate_control"])
            and valid(item["candidate_treatment"])
            for item in records
        ),
        "prompt_only_changed_count": sum(item["prompt_only_changed"] for item in records),
        "display_changed_count": sum(item["display_changed"] for item in records),
        "package_changed_count": sum(item["package_changed"] for item in records),
        "mean_prompt_tokens_per_actual_call": _mean(
            [item.get("prompt_tokens") for item in calls]
        ),
        "mean_duration_seconds_per_actual_call": _mean(
            [item.get("duration_seconds") for item in calls]
        ),
        "records": records,
    }
    atomic_write_text(args.output, json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
