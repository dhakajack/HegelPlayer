#!/usr/bin/env python3
"""Summarize deterministic presentation epochs on locked survey and retained runs."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any

from hegelplayer.presentation import PresentationEpochTracker
from hegelplayer.store import RunStore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SURVEY = PROJECT_ROOT / "fixtures" / "presentation-menu-survey" / "locked-survey.json"


def evaluate_survey() -> list[dict[str, Any]]:
    document = json.loads(SURVEY.read_text(encoding="utf-8"))
    result = []
    for scenario in document["scenarios"]:
        tracker = PresentationEpochTracker(str(scenario["game_sha256"]))
        phases = []
        for exchange in scenario["exchanges"]:
            epoch = tracker.observe(exchange["presentation"])
            phases.append({
                "phase": exchange["phase"],
                "epoch_id": epoch["epoch_id"],
                "classification": epoch["classification"],
                "transition": epoch["transition"],
                "transition_reasons": epoch["transition_reasons"],
                "resumed_from_epoch_id": epoch["resumed_from_epoch_id"],
            })
        result.append({"scenario": scenario["name"], "phases": phases})
    return result


def evaluate_run(path: Path) -> dict[str, Any]:
    store = RunStore(path)
    manifest = store.read_manifest()
    game = manifest.get("game", {})
    identity = game.get("sha256") if isinstance(game, dict) else None
    tracker = PresentationEpochTracker(str(identity or store.run_id))
    classes: Counter[str] = Counter()
    transitions = []
    comparisons = 0
    agreements = 0
    strong_turns: set[int] = set()
    suspended_turns = 0
    missing_location_turns = 0
    for turn in store.turns():
        if turn.presentation is None:
            continue
        epoch = tracker.observe(turn.presentation)
        classes[epoch["classification"]] += 1
        if epoch["transition"]:
            transitions.append({
                "turn_id": turn.turn_id,
                "epoch_id": epoch["epoch_id"],
                "classification": epoch["classification"],
                "reasons": epoch["transition_reasons"],
                "resumed_from_epoch_id": epoch["resumed_from_epoch_id"],
            })
        annotation = turn.annotation if isinstance(turn.annotation, dict) else {}
        calibration = tracker.record_location(
            turn.presentation,
            annotation.get("location_label"),
            comparison_id=turn.turn_id,
        )
        if calibration["status"] == "suspended_interface_or_unclassified":
            suspended_turns += 1
        elif calibration["status"] == "missing_buffer_location_evidence":
            missing_location_turns += 1
        for comparison in calibration["comparisons"]:
            comparisons += 1
            agreements += int(bool(comparison.get("match")))
            if comparison.get("strong_secondary_evidence"):
                strong_turns.add(turn.turn_id)
    return {
        "run": str(path),
        "turns": len(store.turns()),
        "classifications": dict(sorted(classes.items())),
        "epochs": transitions,
        "location_comparisons": comparisons,
        "location_agreements": agreements,
        "strong_secondary_evidence_turns": len(strong_turns),
        "first_strong_secondary_evidence_turn": min(strong_turns) if strong_turns else None,
        "suspended_turns": suspended_turns,
        "missing_buffer_location_turns": missing_location_turns,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="*", type=Path)
    args = parser.parse_args()
    print(json.dumps({
        "survey": evaluate_survey(),
        "runs": [evaluate_run(path) for path in args.runs],
    }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
