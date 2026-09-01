#!/usr/bin/env python3
"""Materialize a balanced parser-boundary gold set from retained runs."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any

from hegelplayer.store import RunStore, atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "fixtures" / "annotation-parser-gold"

# These cases deliberately distinguish parser rejection from an accepted action
# that is blocked, has no effect, or returns information.  The three retained
# runs contain no genuine disambiguation prompt, so that boundary is out of scope.
CASES = (
    # parser_error: explicit whole/partial-command, missing-argument, and target failures
    ("905", 13, "parser_error", "target_resolution", "Bedroom"),
    ("bronze", 10, "parser_error", "partial_command", "Records Room"),
    ("bronze", 11, "parser_error", "argument_resolution", "Records Room"),
    ("bronze", 17, "parser_error", "target_resolution", "Records Room"),
    ("lostpig", 40, "parser_error", "whole_command", "Shelf Room"),
    ("lostpig", 44, "parser_error", "whole_command", "Shelf Room"),
    # blocked: the parser resolved an action and target, then the game refused it
    ("905", 40, "blocked", "world_obstacle", "Kitchenette"),
    ("bronze", 1, "blocked", "world_obstacle", "Drawbridge"),
    ("bronze", 33, "blocked", "world_obstacle", "Records Room"),
    ("lostpig", 1, "blocked", "world_obstacle", "Outside"),
    ("lostpig", 3, "blocked", "world_obstacle", "Outside"),
    ("lostpig", 39, "blocked", "world_obstacle", "Shelf Room"),
    # no_effect: accepted action, explicit lack of a new result
    ("bronze", 2, "no_effect", "accepted_unchanged", "Drawbridge"),
    ("bronze", 47, "no_effect", "accepted_unchanged", "Records Room"),
    ("lostpig", 7, "no_effect", "accepted_unchanged", "Outside"),
    ("lostpig", 14, "no_effect", "accepted_unchanged", "Fountain Room"),
    ("lostpig", 33, "no_effect", "accepted_unchanged", "Fountain Room"),
    ("lostpig", 46, "no_effect", "accepted_unchanged", "Shelf Room"),
    # informational: accepted observation that establishes descriptive information
    ("905", 26, "informational", "accepted_descriptive", "Bathroom"),
    ("bronze", 9, "informational", "accepted_descriptive", "Records Room"),
    ("bronze", 14, "informational", "accepted_descriptive", "Records Room"),
    ("bronze", 22, "informational", "accepted_descriptive", "State Rotunda"),
    ("lostpig", 43, "informational", "accepted_descriptive", "Shelf Room"),
    ("lostpig", 48, "informational", "accepted_descriptive", "Shelf Room"),
)

RUNS = {
    "905": "905-20260830T151006825945Z",
    "bronze": "bronze-20260830T140815359400Z",
    "lostpig": "lostpig-20260830T160100096302Z",
}


def expected(location: str, outcome: str) -> dict[str, Any]:
    return {
        "location_label": location,
        "outcome": outcome,
        "interaction_mode": "normal",
        "required_objects": [],
        "forbidden_objects": [],
        "required_npcs": [],
        "forbidden_npcs": [],
        "required_facts": [],
        "required_state_changes": [],
        "forbidden_facts": [],
        "forbidden_context_facts": [],
    }


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    turns_by_run = {
        short: {turn.turn_id: turn for turn in RunStore(ROOT / "runs" / run_id).turns()}
        for short, run_id in RUNS.items()
    }
    written: set[str] = set()
    category_counts: Counter[str] = Counter()
    subtype_counts: Counter[str] = Counter()
    for short, turn_id, outcome, subtype, location in CASES:
        turns = turns_by_run[short]
        turn = turns[turn_id]
        prior = turns[turn_id - 1]
        identifier = f"{short}-{turn_id:03d}-{outcome.replace('_', '-')}"
        fixture = {
            "fixture_version": 1,
            "id": identifier,
            "source": {"run_id": RUNS[short], "turn_id": turn_id},
            "categories": [outcome, "parser_boundary"],
            "diagnostic_subtype": subtype,
            "prior_turn": {
                "turn_id": prior.turn_id,
                "command": prior.command,
                "output": prior.output,
                "annotation_location_label": location,
            },
            "current_turn": {
                "turn_id": turn.turn_id,
                "command": turn.command,
                "command_kind": turn.command_kind,
                "output": turn.output,
            },
            "expected": expected(location, outcome),
        }
        atomic_write_text(
            OUTPUT / f"{identifier}.json",
            json.dumps(fixture, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        )
        written.add(f"{identifier}.json")
        category_counts[outcome] += 1
        subtype_counts[subtype] += 1
    for path in OUTPUT.glob("*.json"):
        if path.name != "manifest.json" and path.name not in written:
            path.unlink()
    manifest = {
        "fixture_set_version": 1,
        "fixture_count": len(CASES),
        "category_counts": dict(sorted(category_counts.items())),
        "diagnostic_subtype_counts": dict(sorted(subtype_counts.items())),
        "source_runs": list(RUNS.values()),
        "evaluation_policy": (
            "Primary scoring uses the gold outcome only. Location and interaction mode are retained "
            "as context controls. Diagnostic subtypes describe coverage but are not model outputs."
        ),
        "known_limitations": [
            "The retained transcripts contain no genuine disambiguation prompt.",
            "Several controls are game-specific judgments at the blocked/no-effect/informational boundary.",
        ],
    }
    atomic_write_text(
        OUTPUT / "manifest.json",
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    print(f"materialized {len(CASES)} fixtures in {OUTPUT}")


if __name__ == "__main__":
    main()
