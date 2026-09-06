#!/usr/bin/env python3
"""Run the reviewed objective-owned interface-player v1.1 comparison."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from benchmark_interface_player_v1 import _call, _control_schema, _mean
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.interface_player import interface_response_schema_v11, selected_interface_key
from hegelplayer.model import OMLXRuntime, OpenAICompatibleClient
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player"


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--fixtures", type=Path, default=FIXTURE_ROOT / "locked-corpus-v1.1.json")
    parser.add_argument("--production-prompt", type=Path, default=ROOT / "prompts" / "one-shot-v1.system.txt")
    parser.add_argument("--interface-prompt", type=Path, default=FIXTURE_ROOT / "INTERFACE-PLAYER-v1.1.system.txt")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=40301)
    parser.add_argument("--repetition", type=int, default=1)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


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
            controls = fixture["interface_context"]["current_interface"]["controls"]
            treatment = _call(
                client, interface_prompt, fixture["interface_context"],
                interface_response_schema_v11(controls), generation,
            )
            selected_key = (
                selected_interface_key(treatment["response"], controls)
                if treatment["status"] == "valid" else None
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
                "treatment_objective_relation_correct": (
                    treatment["status"] == "valid"
                    and treatment["response"]["objective_relation"]
                    == fixture["gold"]["objective_relation"]
                ),
            }
            records.append(record)
            atomic_write_text(args.output, json.dumps({
                "repetition": args.repetition, "records": records,
            }, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            print(
                f"{index + 1}/{len(fixtures)} {fixture['fixture_id']}: "
                f"{control['status']}/{treatment['status']} key={selected_key} "
                f"correct={record['treatment_key_correct']}/"
                f"{record['treatment_operation_correct']}/"
                f"{record['treatment_objective_relation_correct']}",
                flush=True,
            )
    finally:
        if runtime:
            print("Unloading model...", flush=True)
            runtime.unload()
    calls: list[dict[str, Any]] = [
        record[arm] for record in records for arm in ("control", "treatment")
    ]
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
        "treatment_objective_relation_correct_count": sum(
            item["treatment_objective_relation_correct"] for item in records
        ),
        "mean_control_prompt_tokens": _mean([item["control"].get("prompt_tokens") for item in records]),
        "mean_treatment_prompt_tokens": _mean([item["treatment"].get("prompt_tokens") for item in records]),
        "mean_duration_seconds_per_actual_call": _mean([item.get("duration_seconds") for item in calls]),
        "records": records,
    }
    atomic_write_text(args.output, json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
