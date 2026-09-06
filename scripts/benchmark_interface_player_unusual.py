#!/usr/bin/env python3
"""Run the unchanged v1.2 prompt over unusual-interface adapter fixtures."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark_interface_player_v1 import _call, _mean
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.interface_player import interface_response_schema_v12, selected_interface_key
from hegelplayer.model import OMLXRuntime, OpenAICompatibleClient
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "interface-player"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--fixtures", type=Path, default=FIXTURE_ROOT / "locked-corpus-v1.2-unusual.json")
    parser.add_argument("--prompt", type=Path, default=FIXTURE_ROOT / "INTERFACE-PLAYER-v1.2.system.txt")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetition", type=int, required=True)
    parser.add_argument("--seed-start", type=int, required=True)
    parser.add_argument("--no-manage-model", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config)
    corpus = json.loads(args.fixtures.read_text(encoding="utf-8"))
    prompt = args.prompt.read_text(encoding="utf-8")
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
        for index, fixture in enumerate(corpus["fixtures"]):
            controls = fixture["interface_context"]["current_interface"]["controls"]
            generation = GenerationConfig(
                temperature=config.model.decision.temperature,
                max_tokens=config.model.decision.max_tokens,
                max_attempts=1,
                extra_body={
                    **dict(config.model.decision.extra_body),
                    "seed": args.seed_start + index,
                },
            )
            treatment = _call(
                client, prompt, fixture["interface_context"],
                interface_response_schema_v12(controls), generation,
            )
            key = (
                selected_interface_key(treatment["response"], controls)
                if treatment["status"] == "valid" else None
            )
            record = {
                "fixture_id": fixture["fixture_id"],
                "source": fixture["source"],
                "gold": fixture["gold"],
                "seed": args.seed_start + index,
                "treatment": treatment,
                "selected_key": key,
                "correct": key == fixture["gold"]["selected_key"],
            }
            records.append(record)
            atomic_write_text(args.output, json.dumps({
                "repetition": args.repetition, "records": records,
            }, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            print(
                f"{index + 1}/{len(corpus['fixtures'])} {fixture['fixture_id']}: "
                f"{treatment['status']} key={key} correct={record['correct']}",
                flush=True,
            )
    finally:
        if runtime:
            print("Unloading model...", flush=True)
            runtime.unload()
    result = {
        "repetition": args.repetition,
        "model_id": config.model.model_id,
        "temperature": config.model.decision.temperature,
        "seed_start": args.seed_start,
        "fixture_count": len(records),
        "actual_model_call_count": len(records),
        "valid_count": sum(item["treatment"]["status"] == "valid" for item in records),
        "correct_count": sum(item["correct"] for item in records),
        "line_choice_correct_count": sum(
            item["correct"] and item["gold"]["input_kind"] == "line" for item in records
        ),
        "styled_arrow_correct_count": sum(
            item["correct"] and item["source"]["interface_family"] == "styled_arrow_character_menu"
            for item in records
        ),
        "mean_prompt_tokens": _mean([item["treatment"].get("prompt_tokens") for item in records]),
        "mean_completion_tokens": _mean([item["treatment"].get("completion_tokens") for item in records]),
        "mean_duration_seconds": _mean([item["treatment"].get("duration_seconds") for item in records]),
        "records": records,
    }
    atomic_write_text(args.output, json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
