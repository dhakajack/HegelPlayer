#!/usr/bin/env python3
"""Replay the conservative interface intake adapter over retained presentations."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from hegelplayer.interface_player import InterfaceIntakeTracker
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]


def _event_presentations(path: Path) -> Iterable[tuple[str, str, Mapping[str, Any]]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            event = json.loads(line)
            if event.get("type") != "game_output":
                continue
            data = event.get("data")
            if not isinstance(data, Mapping) or not isinstance(data.get("presentation"), Mapping):
                continue
            yield str(event.get("turn_id")), str(data.get("output") or ""), data["presentation"]


def _survey_presentations(path: Path) -> Iterable[tuple[str, str, Mapping[str, Any]]]:
    survey = json.loads(path.read_text(encoding="utf-8"))
    for scenario in survey.get("scenarios", []):
        for exchange in scenario.get("exchanges", []):
            presentation = exchange.get("presentation")
            if isinstance(presentation, Mapping):
                yield (
                    f"{scenario.get('name')}/{exchange.get('phase')}",
                    str(exchange.get("buffer_output") or ""),
                    presentation,
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "fixtures" / "interface-player" / "intake-replay-audit.json",
    )
    args = parser.parse_args()
    sources: list[tuple[str, Iterable[tuple[str, str, Mapping[str, Any]]]]] = []
    for path in sorted((ROOT / "runs").glob("*/events.jsonl")):
        sources.append((str(path.relative_to(ROOT)), _event_presentations(path)))
    for name in (
        "locked-survey.json",
        "locked-expanded-survey-v1.json",
        "locked-unusual-survey-v1.json",
    ):
        path = (
            ROOT / "fixtures" / "presentation-menu-survey" / name
            if name == "locked-survey.json"
            else ROOT / "fixtures" / "interface-player" / name
        )
        sources.append((str(path.relative_to(ROOT)), _survey_presentations(path)))

    counts: Counter[str] = Counter()
    decline_reasons: Counter[str] = Counter()
    recognized = []
    presentation_count = 0
    for source, items in sources:
        tracker = InterfaceIntakeTracker()
        for label, output, presentation in items:
            if presentation.get("protocol") != "remglk":
                continue
            presentation_count += 1
            result = tracker.observe(output, presentation)
            counts[str(result["status"])] += 1
            for reason in result["decline_reasons"]:
                decline_reasons[str(reason)] += 1
            if result["status"] in {"ready", "deterministic"}:
                recognized.append({
                    "source": source,
                    "label": label,
                    "status": result["status"],
                    "family": result["family"],
                    "required_input_kind": result["required_input_kind"],
                    "controls": result["controls"],
                    "selected_items": result["selected_items"],
                    "output_excerpt": " ".join(output.split())[:300],
                })
    artifact = {
        "presentation_count": presentation_count,
        "source_count": len(sources),
        "status_counts": dict(sorted(counts.items())),
        "decline_reason_counts": dict(sorted(decline_reasons.items())),
        "recognized_count": len(recognized),
        "recognized": recognized,
    }
    output = args.output if args.output.is_absolute() else ROOT / args.output
    atomic_write_text(output, json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in artifact.items() if key != "recognized"}, indent=2))


if __name__ == "__main__":
    main()
