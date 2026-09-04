#!/usr/bin/env python3
"""Run fixed Z-machine inputs through dfrotz and Bocfel/RemGlk for comparison."""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping

from hegelplayer.config import InterpreterConfig, load_config
from hegelplayer.interpreter import InterpreterInput, TmuxDfrotzSession
from hegelplayer.remglk import RemGlkSession


def normalized_text(value: str) -> str:
    value = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", " ", value)
    lines = [
        line for line in value.splitlines()
        if not re.match(r"^(Using normal formatting\.|Loading .+)$", line.strip())
    ]
    return " ".join(re.findall(r"\w+", "\n".join(lines).casefold(), flags=re.UNICODE))


def input_from_fixture(value: object) -> InterpreterInput:
    if isinstance(value, str):
        return InterpreterInput(value, "line")
    if isinstance(value, Mapping):
        return InterpreterInput(str(value.get("text", "")), str(value.get("kind", "line")))
    raise ValueError("fixture input must be a string or an object with kind and text")


def output_record(index: int, command: InterpreterInput | None, result: Any) -> dict[str, Any]:
    return {
        "exchange": index,
        "input": {"kind": command.kind, "text": command.text} if command else None,
        "ready_reason": result.ready_reason,
        "text": result.text,
        "presentation": result.presentation,
    }


def run_transport(
    transport: str,
    game: Path,
    inputs: list[InterpreterInput],
    config: InterpreterConfig,
    session_suffix: str,
) -> dict[str, Any]:
    session = (
        TmuxDfrotzSession(config, f"hegel-differential-{session_suffix}")
        if transport == "tmux-dfrotz"
        else RemGlkSession(replace(config, backend="remglk"))
    )
    exchanges = []
    try:
        result = session.start(game)
        exchanges.append(output_record(0, None, result))
        for index, command in enumerate(inputs, 1):
            result = session.submit(command)
            exchanges.append(output_record(index, command, result))
            if result.ready_reason == "terminated":
                break
        return {"status": "completed", "exchanges": exchanges}
    except Exception as error:
        return {
            "status": "failed",
            "error": f"{type(error).__name__}: {error}",
            "exchanges": exchanges,
        }
    finally:
        session.close()


def compare_runs(dfrotz: Mapping[str, Any], remglk: Mapping[str, Any]) -> list[dict[str, Any]]:
    comparisons = []
    for left, right in zip(dfrotz.get("exchanges", []), remglk.get("exchanges", [])):
        left_text = normalized_text(str(left.get("text", "")))
        right_text = normalized_text(str(right.get("text", "")))
        left_tokens = left_text.split()
        right_tokens = right_text.split()
        matcher = SequenceMatcher(None, left_tokens, right_tokens, autojunk=False)
        shared_tokens = sum(block.size for block in matcher.get_matching_blocks())
        comparisons.append({
            "exchange": left.get("exchange"),
            "input": left.get("input"),
            "normalized_equal": left_text == right_text,
            "remglk_text_contained_in_dfrotz": bool(right_text and right_text in left_text),
            "similarity_ratio": round(matcher.ratio(), 4),
            "shared_tokens": shared_tokens,
            "dfrotz_token_coverage": round(shared_tokens / len(left_tokens), 4) if left_tokens else 0.0,
            "remglk_token_coverage": round(shared_tokens / len(right_tokens), 4) if right_tokens else 0.0,
            "dfrotz_ready_reason": left.get("ready_reason"),
            "remglk_ready_reason": right.get("ready_reason"),
        })
    return comparisons


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixtures",
        type=Path,
        default=Path("fixtures/transport-differential/cases.json"),
    )
    parser.add_argument("--config", type=Path, default=Path("hegelplayer.toml"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[1]
    fixture_path = args.fixtures if args.fixtures.is_absolute() else project_root / args.fixtures
    config_path = args.config if args.config.is_absolute() else project_root / args.config
    document = json.loads(fixture_path.read_text(encoding="utf-8"))
    interpreter = load_config(config_path).interpreter
    cases = document.get("cases", [])
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report: dict[str, Any] = {
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "fixture": str(fixture_path),
        "note": "Similarity is diagnostic; terminal and structured renderings are not expected to be byte-equivalent.",
        "cases": [],
    }
    for case_index, case in enumerate(cases):
        name = str(case["name"])
        game = Path(str(case["game"]))
        game = game if game.is_absolute() else project_root / game
        inputs = [input_from_fixture(value) for value in case.get("inputs", [])]
        print(f"[{case_index + 1}/{len(cases)}] {name}: dfrotz", flush=True)
        dfrotz = run_transport("tmux-dfrotz", game, inputs, interpreter, f"{timestamp}-{case_index}")
        print(f"[{case_index + 1}/{len(cases)}] {name}: Bocfel/RemGlk", flush=True)
        remglk = run_transport("remglk", game, inputs, interpreter, f"{timestamp}-{case_index}")
        comparisons = compare_runs(dfrotz, remglk)
        report["cases"].append({
            "name": name,
            "game": str(game),
            "inputs": [{"kind": item.kind, "text": item.text} for item in inputs],
            "tmux_dfrotz": dfrotz,
            "bocfel_remglk": remglk,
            "comparisons": comparisons,
        })
        minimum = min((item["similarity_ratio"] for item in comparisons), default=0.0)
        print(
            f"  statuses: {dfrotz['status']} / {remglk['status']}; "
            f"exchanges: {len(comparisons)}; minimum similarity: {minimum:.4f}",
            flush=True,
        )

    output = args.output or project_root / "runs" / f"transport-differential-{timestamp}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {output}")
    return 1 if any(
        case[transport]["status"] != "completed"
        for case in report["cases"]
        for transport in ("tmux_dfrotz", "bocfel_remglk")
    ) else 0


if __name__ == "__main__":
    sys.exit(main())
