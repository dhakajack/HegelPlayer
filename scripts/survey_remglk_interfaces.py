#!/usr/bin/env python3
"""Record model-free RemGlk help/menu transitions as a locked fixture.

The input protocol is reproducible. Exact output is not expected to be byte-stable because
window IDs and game-authored randomized prose may differ between fresh interpreter processes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.config import InterpreterConfig
from hegelplayer.interpreter import InterpreterInput
from hegelplayer.remglk import RemGlkSession, project_presentation, render_presentation, story_vm


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _input(value: Mapping[str, Any]) -> InterpreterInput:
    return InterpreterInput(str(value["text"]), str(value["kind"]))


def _exchange(phase: str, command: InterpreterInput | None, result: Any) -> dict[str, Any]:
    presentation = result.presentation if isinstance(result.presentation, Mapping) else {}
    return {
        "phase": phase,
        "input": {"kind": command.kind, "text": command.text} if command else None,
        "ready_reason": result.ready_reason,
        "buffer_output": result.text,
        "projection": project_presentation(presentation, result.text),
        "readable_display": render_presentation(presentation, result.text),
        "presentation": presentation,
    }


def _submit_checked(
    session: RemGlkSession,
    specification: Mapping[str, Any],
    phase: str,
) -> tuple[InterpreterInput, Any]:
    command = _input(specification)
    result = session.submit(command)
    expected = specification.get("expected_ready")
    if expected is not None and result.ready_reason != expected:
        raise RuntimeError(
            f"{phase} expected {expected}, received {result.ready_reason} after "
            f"{command.kind}:{command.text}"
        )
    return command, result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenarios",
        type=Path,
        default=Path("fixtures/presentation-menu-survey/scenarios.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("fixtures/presentation-menu-survey/locked-survey.json"),
    )
    parser.add_argument("--bocfel", default="build/remglk-stack/bin/bocfel")
    parser.add_argument("--glulxe", default="build/remglk-stack/bin/glulxe")
    parser.add_argument("--width", type=int, default=100)
    parser.add_argument("--height", type=int, default=40)
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[1]
    scenario_path = args.scenarios if args.scenarios.is_absolute() else project_root / args.scenarios
    output_path = args.output if args.output.is_absolute() else project_root / args.output
    specification = json.loads(scenario_path.read_text(encoding="utf-8"))
    config = InterpreterConfig(
        backend="remglk",
        bocfel_path=str(project_root / args.bocfel),
        glulxe_path=str(project_root / args.glulxe),
        width=args.width,
        height=args.height,
    )
    result: dict[str, Any] = {
        "schema_version": 1,
        "method": "model-free fixed-input RemGlk interface survey",
        "geometry": {"width": args.width, "height": args.height},
        "interpreters": {
            "bocfel": {"path": args.bocfel, "sha256": _sha256(Path(config.bocfel_path))},
            "glulxe": {"path": args.glulxe, "sha256": _sha256(Path(config.glulxe_path))},
        },
        "scenarios": [],
    }
    scenarios = specification.get("scenarios", [])
    for scenario_index, scenario in enumerate(scenarios, 1):
        name = str(scenario["name"])
        relative_game = Path(str(scenario["game"]))
        game = relative_game if relative_game.is_absolute() else project_root / relative_game
        print(f"[{scenario_index}/{len(scenarios)}] {name}", flush=True)
        session = RemGlkSession(config)
        exchanges = []
        try:
            current = session.start(game)
            exchanges.append(_exchange("opening", None, current))
            for startup_index, startup in enumerate(scenario.get("startup_inputs", []), 1):
                command, current = _submit_checked(session, startup, f"startup_{startup_index}")
                exchanges.append(_exchange(f"startup_{startup_index}", command, current))
            for step in scenario.get("steps", []):
                phase = str(step["phase"])
                command, current = _submit_checked(session, step, phase)
                exchanges.append(_exchange(phase, command, current))
        finally:
            session.close()
        result["scenarios"].append({
            "name": name,
            "game": str(relative_game),
            "game_sha256": _sha256(game),
            "vm": story_vm(game),
            "exchanges": exchanges,
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Locked survey: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
