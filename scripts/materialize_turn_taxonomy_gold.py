#!/usr/bin/env python3
"""Materialize the human-reviewed turn-taxonomy corpus."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from typing import Any

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
PARSER_SOURCE = ROOT / "fixtures" / "parser-resolution-validation"
BOUNDARY_SOURCE = ROOT / "fixtures" / "interaction-taxonomy-boundaries" / "cases.json"
OUTPUT = ROOT / "fixtures" / "turn-taxonomy-gold"

# These values transcribe the completed human review in TAXONOMY_REVIEW.md.
# Keeping the adjudicated labels explicit prevents changes in Markdown wording
# from silently changing benchmark gold.
PARSER_GOLD = {
    "905-001-answer-phone": "success",
    "905-006-take-keys": "success",
    "905-007-east-living-room": "success",
    "905-008-east-kitchenette": "success",
    "905-009-west-living-room": "success",
    "905-014-open-dresser": "success",
    "905-024-take-id-card": "success",
    "905-025-south-bathroom": "success",
    "905-036-examine-laundry": "informational",
    "905-048-look-around-noun-error": "referent_unresolved",
    "bronze-004-inside-entrance-hall": "success",
    "bronze-005-north-courtyard": "success",
    "bronze-006-north-state-rotunda": "success",
    "bronze-015-listen-carefully": "command_not_understood",
    "bronze-021-south-state-rotunda": "success",
    "bronze-030-describe-map": "informational",
    "bronze-039-empty-inventory": "informational",
    "bronze-046-look-at-histories": "informational",
    "curses-004-open-teachests": "no_effect",
    "curses-005-examine-trapdoor": "informational",
    "curses-011-missing-attic-key": "referent_unresolved",
    "curses-014-unknown-use-verb": "command_not_understood",
    "curses-018-excluded-crack-referent": "referent_unresolved",
    "curses-023-partial-go-command": "command_not_understood",
    "curses-028-empty-floor-search": "informational",
    "curses-031-unknown-where-verb": "command_not_understood",
    "curses-034-look-around-reinterpreted": "clarification_requested",
    "lostpig-002-south-blocked": "blocked",
    "lostpig-005-examine-wall": "informational",
    "lostpig-008-down-off-wall": "success",
    "lostpig-013-east-fountain-room": "success",
    "lostpig-019-ask-pig": "informational",
    "lostpig-031-open-curtain": "success",
    "lostpig-037-southeast-shelf-room": "success",
    "violet-004-missing-stairs": "referent_unresolved",
    "violet-005-partial-look-stairs": "command_not_understood",
    "violet-019-stale-rubber-square": "referent_unresolved",
    "violet-022-partial-look-for-computer": "command_not_understood",
    "violet-024-generic-device-referent": "referent_unresolved",
    "violet-025-stale-furry-thing": "referent_unresolved",
    "violet-026-partial-read-message": "command_not_understood",
    "violet-028-missing-surroundings": "referent_unresolved",
    "violet-036-write-while-standing": "blocked",
    "violet-039-open-word-processor": "no_effect",
    "violet-044-generic-use-rejected": "command_not_understood",
    "violet-046-already-awake": "no_effect",
    "violet-047-missing-water": "referent_unresolved",
}

PARSER_INTERACTIONS = {
    "curses-034-look-around-reinterpreted": {
        "interaction_mode_after": "clarification",
        "requested_input": "container in which to look up 'around'",
    }
}

MODE_NORMALIZATION = {
    "terminal_menu": "menu",
    "continue_prompt": "continue",
}


def parser_files() -> list[Path]:
    return sorted(
        path for path in PARSER_SOURCE.glob("*.json")
        if path.name != "manifest.json"
    )


def load_run(run_id: str) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]]]:
    events_path = ROOT / "runs" / run_id / "events.jsonl"
    outputs: dict[int, dict[str, Any]] = {}
    annotations: dict[int, dict[str, Any]] = {}
    for line in events_path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        turn_id = event.get("turn_id")
        if not isinstance(turn_id, int):
            continue
        if event.get("type") == "game_output":
            outputs[turn_id] = dict(event["data"])
        elif event.get("type") == "turn_annotation":
            annotations[turn_id] = dict(event["data"]["annotation"])
    return outputs, annotations


def parser_cases() -> list[dict[str, Any]]:
    files = parser_files()
    ids = {path.stem for path in files}
    if ids != set(PARSER_GOLD):
        missing = sorted(ids - set(PARSER_GOLD))
        stale = sorted(set(PARSER_GOLD) - ids)
        raise SystemExit(f"parser gold/source mismatch: missing_labels={missing}, stale_labels={stale}")
    cases: list[dict[str, Any]] = []
    for path in files:
        source = json.loads(path.read_text(encoding="utf-8"))
        fixture_id = str(source["id"])
        interaction = PARSER_INTERACTIONS.get(
            fixture_id,
            {"interaction_mode_after": "normal", "requested_input": None},
        )
        cases.append({
            "fixture_version": 1,
            "id": fixture_id,
            "provenance": {
                "kind": "retained_run",
                "source_fixture": f"parser-resolution-validation/{path.name}",
                **deepcopy(source["source"]),
            },
            "prior_turn": deepcopy(source["prior_turn"]),
            "current_turn": deepcopy(source["current_turn"]),
            "baseline_annotation_evidence": deepcopy(source.get("first_annotation_evidence")),
            "expected": {
                "classification": PARSER_GOLD[fixture_id],
                **interaction,
            },
            "annotation_expectations": deepcopy(source["expected"]),
            "review": {
                "status": "accepted_after_human_review",
                "source": "parser-resolution-validation/TAXONOMY_REVIEW.md",
            },
        })
    return cases


def boundary_cases() -> list[dict[str, Any]]:
    source = json.loads(BOUNDARY_SOURCE.read_text(encoding="utf-8"))
    runs: dict[str, tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]]]] = {}
    cases: list[dict[str, Any]] = []
    for sequence in source["cases"]:
        provenance = sequence["source"]
        retained = provenance["kind"] == "retained_run"
        run_id = str(provenance.get("run_id", ""))
        if retained and run_id not in runs:
            runs[run_id] = load_run(run_id)
        for index, turn in enumerate(sequence["turns"]):
            expected = deepcopy(turn["expected"])
            expected["interaction_mode_after"] = MODE_NORMALIZATION.get(
                expected["interaction_mode_after"], expected["interaction_mode_after"]
            )
            if retained:
                turn_id = int(turn["turn_id"])
                outputs, annotations = runs[run_id]
                prior = outputs.get(turn_id - 1, {})
                prior_annotation = annotations.get(turn_id - 1, {})
                case_provenance = {
                    "kind": "retained_run",
                    "run_id": run_id,
                    "turn_id": turn_id,
                    "source_fixture": "interaction-taxonomy-boundaries/cases.json",
                }
                prior_turn = {
                    "turn_id": turn_id - 1,
                    "command": prior.get("command"),
                    "output": prior.get("output", ""),
                    "annotation_location_label": prior_annotation.get("location_label"),
                }
            else:
                previous = sequence["turns"][index - 1] if index else None
                case_provenance = {
                    "kind": "constructed",
                    "construction_purpose": provenance["construction_purpose"],
                    "source_fixture": "interaction-taxonomy-boundaries/cases.json",
                }
                prior_turn = {
                    "turn_id": previous["turn_id"] if previous else None,
                    "command": previous["command"] if previous else None,
                    "output": previous["output"] if previous else "",
                    "annotation_location_label": None,
                }
            case_id = f"{sequence['id']}--{index + 1:02d}"
            cases.append({
                "fixture_version": 1,
                "id": case_id,
                "provenance": case_provenance,
                "sequence": {
                    "id": sequence["id"],
                    "turn_index": index,
                    "turn_count": len(sequence["turns"]),
                    "coverage": deepcopy(sequence["coverage"]),
                },
                "prior_turn": prior_turn,
                "current_turn": {
                    "turn_id": turn["turn_id"],
                    "command": turn["command"],
                    "command_kind": turn["command_kind"],
                    "output": turn["output"],
                },
                "baseline_annotation_evidence": None,
                "expected": expected,
                "annotation_expectations": None,
                "review": {
                    "status": "accepted_after_human_review",
                    "source": "interaction-taxonomy-boundaries/REVIEW.md",
                },
            })
    return cases


def main() -> None:
    cases = [*parser_cases(), *boundary_cases()]
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate taxonomy fixture IDs")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    for case in cases:
        filename = f"{case['id']}.json"
        atomic_write_text(
            OUTPUT / filename,
            json.dumps(case, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        )
        written.add(filename)
    for path in OUTPUT.glob("*.json"):
        if path.name != "manifest.json" and path.name not in written:
            path.unlink()

    counts = Counter(case["expected"]["classification"] for case in cases)
    modes = Counter(case["expected"]["interaction_mode_after"] for case in cases)
    provenance = Counter(case["provenance"]["kind"] for case in cases)
    manifest = {
        "fixture_set_version": 1,
        "fixture_count": len(cases),
        "review_status": "accepted_after_human_review",
        "production_status": "experimental_only",
        "classification_counts": dict(sorted(counts.items())),
        "interaction_mode_counts": dict(sorted(modes.items())),
        "provenance_counts": dict(sorted(provenance.items())),
        "source_counts": {
            "parser_resolution_review": len(PARSER_GOLD),
            "boundary_turns": len(cases) - len(PARSER_GOLD),
        },
        "known_limitations": [
            "The 47-turn core was used in earlier parser-resolution experiments and is not blind.",
            "Six boundary turns are constructed doctrine tests rather than retained game evidence.",
            "Rare interaction modes have very small support and require per-case inspection in addition to aggregate metrics.",
        ],
        "gold_policy": (
            "Outcome classification, subsequent interaction mode, and requested input are separate. "
            "A completed action may enter a non-normal mode."
        ),
    }
    atomic_write_text(
        OUTPUT / "manifest.json",
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    print(
        f"Materialized {len(cases)} fixtures: "
        f"classifications={dict(sorted(counts.items()))}, "
        f"modes={dict(sorted(modes.items()))}"
    )


if __name__ == "__main__":
    main()
