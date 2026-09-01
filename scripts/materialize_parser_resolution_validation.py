#!/usr/bin/env python3
"""Materialize nonoverlapping parser-resolution validation fixtures."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "fixtures" / "annotation-context-gold"
DEVELOPMENT = ROOT / "fixtures" / "annotation-parser-gold"
CONTROL = ROOT / "runs" / "annotation-context-benchmark-fixed.json"
OUTPUT = ROOT / "fixtures" / "parser-resolution-validation"

ADDITIONAL_CASES = (
    # Curses: retain distinct parser-failure families from the long repeat loop,
    # plus resolved negative controls.  Near-duplicate retries are excluded.
    ("curses-r12-20260831T142251886591Z", 4, "curses-004-open-teachests", "resolved", "resolved_inapplicable_action", "Attic"),
    ("curses-r12-20260831T142251886591Z", 5, "curses-005-examine-trapdoor", "resolved", "resolved_descriptive_no_effect", "Attic"),
    ("curses-r12-20260831T142251886591Z", 11, "curses-011-missing-attic-key", "unresolved", "unavailable_referent", "Old Winery"),
    ("curses-r12-20260831T142251886591Z", 14, "curses-014-unknown-use-verb", "unresolved", "unknown_verb", "Old Winery"),
    ("curses-r12-20260831T142251886591Z", 18, "curses-018-excluded-crack-referent", "unresolved", "excluded_referent", "Old Winery"),
    ("curses-r12-20260831T142251886591Z", 23, "curses-023-partial-go-command", "unresolved", "partial_command", "Old Winery"),
    ("curses-r12-20260831T142251886591Z", 28, "curses-028-empty-floor-search", "resolved", "resolved_empty_search", "Old Winery"),
    ("curses-r12-20260831T142251886591Z", 31, "curses-031-unknown-where-verb", "unresolved", "unknown_verb", "Old Winery"),
    ("curses-r12-20260831T142251886591Z", 34, "curses-034-look-around-reinterpreted", "unresolved", "grammar_reinterpretation", "Old Winery"),
    # Violet contributes a different parser voice, stale/descriptive aliases,
    # partial constructions, and resolved refusals or precondition reports.
    ("violet-20260831T145445734858Z", 4, "violet-004-missing-stairs", "unresolved", "unavailable_referent", "office"),
    ("violet-20260831T145445734858Z", 5, "violet-005-partial-look-stairs", "unresolved", "partial_command", "office"),
    ("violet-20260831T145445734858Z", 19, "violet-019-stale-rubber-square", "unresolved", "stale_description_referent", "office"),
    ("violet-20260831T145445734858Z", 22, "violet-022-partial-look-for-computer", "unresolved", "partial_command", "office"),
    ("violet-20260831T145445734858Z", 24, "violet-024-generic-device-referent", "unresolved", "generic_description_referent", "office"),
    ("violet-20260831T145445734858Z", 25, "violet-025-stale-furry-thing", "unresolved", "stale_description_referent", "office"),
    ("violet-20260831T145445734858Z", 26, "violet-026-partial-read-message", "unresolved", "partial_command", "office"),
    ("violet-20260831T145445734858Z", 28, "violet-028-missing-surroundings", "unresolved", "unavailable_referent", "office"),
    ("violet-20260831T145445734858Z", 36, "violet-036-write-while-standing", "resolved", "resolved_state_precondition", "office"),
    ("violet-20260831T145445734858Z", 39, "violet-039-open-word-processor", "resolved", "resolved_narrative_diversion", "office"),
    ("violet-20260831T145445734858Z", 44, "violet-044-generic-use-rejected", "unresolved", "underspecified_generic_verb", "office"),
    ("violet-20260831T145445734858Z", 46, "violet-046-already-awake", "resolved", "resolved_already_state", "office"),
    ("violet-20260831T145445734858Z", 47, "violet-047-missing-water", "unresolved", "unavailable_referent", "office"),
)

# The retained run annotations supplied null prior locations for these Lost Pig
# turns.  Their reviewed fixture snapshots establish that all three prior turns
# were Outside, so the validation copy supplies the intended prior-location input.
PRIOR_LOCATION_OVERRIDES = {
    "lostpig-002-south-blocked": "Outside",
    "lostpig-005-examine-wall": "Outside",
    "lostpig-008-down-off-wall": "Outside",
}


def fixture_files(directory: Path) -> list[Path]:
    return sorted(path for path in directory.glob("*.json") if path.name != "manifest.json")


def source_key(fixture: dict[str, object]) -> tuple[str, int]:
    source = fixture["source"]
    assert isinstance(source, dict)
    return str(source["run_id"]), int(source["turn_id"])


def gold_resolution(fixture: dict[str, object]) -> str:
    expected = fixture["expected"]
    assert isinstance(expected, dict)
    return "unresolved" if expected["outcome"] == "parser_error" else "resolved"


def load_control_annotations() -> dict[str, dict[str, object]]:
    artifact = json.loads(CONTROL.read_text(encoding="utf-8"))
    trials = artifact.get("variants", {}).get("prior_location", {}).get("trial_details", [])
    grouped: dict[str, list[dict[str, object]]] = {}
    for trial in trials:
        if trial.get("status") == "valid":
            grouped.setdefault(str(trial["fixture_id"]), []).append(dict(trial["annotation"]))
    result: dict[str, dict[str, object]] = {}
    for fixture_id, annotations in grouped.items():
        signatures = {json.dumps(value, sort_keys=True, ensure_ascii=False) for value in annotations}
        if len(signatures) != 1:
            raise SystemExit(f"prior-location control annotations vary for {fixture_id}")
        result[fixture_id] = annotations[0]
    return result


def evidence_projection(annotation: dict[str, object]) -> dict[str, object]:
    return {
        "trust": "untrusted_derived_annotation_evidence",
        "location_label": annotation.get("location_label"),
        "mentioned_objects": list(annotation.get("mentioned_objects", [])),
        "npcs": list(annotation.get("npcs", [])),
        "observations": list(annotation.get("observations", [])),
        "apparent_state_changes": list(annotation.get("apparent_state_changes", [])),
    }


def run_turns(run_id: str) -> tuple[dict[int, dict[str, object]], dict[int, dict[str, object]]]:
    events_path = ROOT / "runs" / run_id / "events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    outputs = {
        int(event["turn_id"]): dict(event["data"])
        for event in events
        if event["type"] == "game_output"
    }
    annotations = {
        int(event["turn_id"]): dict(event["data"]["annotation"])
        for event in events
        if event["type"] == "turn_annotation"
    }
    return outputs, annotations


def additional_fixture(
    run_id: str,
    turn_id: int,
    fixture_id: str,
    resolution: str,
    subtype: str,
    prior_location: str,
) -> dict[str, object]:
    outputs, annotations = run_turns(run_id)
    current = outputs[turn_id]
    prior = outputs[turn_id - 1]
    annotation = annotations[turn_id]
    outcome = "parser_error" if resolution == "unresolved" else str(annotation["outcome"])
    if resolution == "resolved" and outcome in {"parser_error", "unknown"}:
        raise SystemExit(f"resolved case {fixture_id} has unsuitable source outcome {outcome}")
    return {
        "fixture_version": 1,
        "id": fixture_id,
        "source": {"run_id": run_id, "turn_id": turn_id},
        "diagnostic_subtype": subtype,
        "categories": [
            outcome,
            "new_game_validation",
            f"resolution_{resolution}",
            subtype,
        ],
        "prior_turn": {
            "turn_id": turn_id - 1,
            "command": prior.get("command"),
            "output": prior["output"],
            "annotation_location_label": prior_location,
        },
        "current_turn": {
            "turn_id": turn_id,
            "command": current.get("command"),
            "command_kind": current.get("command_kind"),
            "output": current["output"],
        },
        "expected": {
            "location_label": prior_location,
            "outcome": outcome,
            "interaction_mode": "normal",
            "required_objects": [],
            "forbidden_objects": [],
            "required_npcs": [],
            "forbidden_npcs": [],
            "required_facts": [],
            "forbidden_facts": [],
            "required_state_changes": [],
            "forbidden_context_facts": [],
        },
        "first_annotation_evidence": evidence_projection(annotation),
        "review": {
            "status": "accepted_without_additional_human_review",
            "basis": "assistant semantic audit of the retained Curses and Violet raw turns",
        },
        "validation_metadata": {
            "gold_resolution": resolution,
            "resolver_development_overlap": False,
            "source_fixture": None,
            "first_annotation_source": f"{run_id}/events.jsonl turn_annotation",
            "first_annotation_outcome": annotation.get("outcome"),
            "original_prior_location_label": annotations.get(turn_id - 1, {}).get("location_label"),
            "prior_location_overridden": annotations.get(turn_id - 1, {}).get("location_label") != prior_location,
            "selection_policy": "curated distinct boundary case; near-duplicate repeat-loop turns excluded",
        },
    }


def main() -> None:
    development = [json.loads(path.read_text(encoding="utf-8")) for path in fixture_files(DEVELOPMENT)]
    development_keys = {source_key(fixture) for fixture in development}
    controls = load_control_annotations()
    candidates = [json.loads(path.read_text(encoding="utf-8")) for path in fixture_files(SOURCE)]
    selected = [fixture for fixture in candidates if source_key(fixture) not in development_keys]
    if not selected:
        raise SystemExit("no nonoverlapping validation fixtures found")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    resolution_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    game_counts: Counter[str] = Counter()
    override_count = 0
    for fixture in selected:
        fixture_id = str(fixture["id"])
        if fixture_id not in controls:
            raise SystemExit(f"missing saved prior-location control annotation for {fixture_id}")
        value = deepcopy(fixture)
        resolution = gold_resolution(value)
        categories = list(value.get("categories", []))
        value["categories"] = [*categories, "existing_fixture_validation", f"resolution_{resolution}"]
        prior = value["prior_turn"]
        assert isinstance(prior, dict)
        original_prior_location = prior.get("annotation_location_label")
        override = PRIOR_LOCATION_OVERRIDES.get(fixture_id)
        if override is not None:
            prior["annotation_location_label"] = override
            override_count += 1
        control_annotation = controls[fixture_id]
        value["first_annotation_evidence"] = evidence_projection(control_annotation)
        value["validation_metadata"] = {
            "gold_resolution": resolution,
            "source_fixture": f"annotation-context-gold/{fixture_id}.json",
            "resolver_development_overlap": False,
            "first_annotation_source": "annotation-context-benchmark-fixed.json prior_location variant",
            "first_annotation_outcome": control_annotation.get("outcome"),
            "original_prior_location_label": original_prior_location,
            "prior_location_overridden": override is not None,
        }
        filename = f"{fixture_id}.json"
        atomic_write_text(
            OUTPUT / filename,
            json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        )
        written.add(filename)
        resolution_counts[resolution] += 1
        expected = value["expected"]
        assert isinstance(expected, dict)
        outcome_counts[str(expected["outcome"])] += 1
        game_counts[str(value["source"]["run_id"]).split("-2026", 1)[0]] += 1

    for case in ADDITIONAL_CASES:
        value = additional_fixture(*case)
        fixture_id = str(value["id"])
        filename = f"{fixture_id}.json"
        atomic_write_text(
            OUTPUT / filename,
            json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        )
        written.add(filename)
        resolution = str(value["validation_metadata"]["gold_resolution"])
        resolution_counts[resolution] += 1
        outcome_counts[str(value["expected"]["outcome"])] += 1
        game_counts[str(value["source"]["run_id"]).split("-2026", 1)[0]] += 1

    for path in fixture_files(OUTPUT):
        if path.name not in written:
            path.unlink()
    manifest = {
        "fixture_set_version": 2,
        "fixture_count": len(selected) + len(ADDITIONAL_CASES),
        "existing_fixture_count": len(selected),
        "new_game_fixture_count": len(ADDITIONAL_CASES),
        "gold_resolution_counts": dict(sorted(resolution_counts.items())),
        "source_outcome_counts": dict(sorted(outcome_counts.items())),
        "source_game_counts": dict(sorted(game_counts.items())),
        "development_source_turns_excluded": len(candidates) - len(selected),
        "prior_location_overrides": override_count,
        "selection_policy": (
            "All reviewed annotation-context fixtures whose exact run/turn source does not occur in "
            "annotation-parser-gold, plus curated distinct Curses and Violet boundary cases. Near-duplicate "
            "commands from the Curses repeat loop are excluded to prevent one failure family dominating."
        ),
        "gold_policy": (
            "parser_error maps to unresolved; blocked, no_effect, informational, and success map to resolved."
        ),
        "first_annotation_policy": (
            "Each fixture carries the first annotator's evidence fields while excluding its outcome and "
            "interaction mode from the resolver input projection. Core fixtures use the saved deterministic "
            "prior-location control; new-game fixtures use their retained production annotation."
        ),
        "known_limitations": [
            "This is a mixed validation corpus rather than a genuinely blind benchmark.",
            "The 25-case core appeared in earlier annotation regression work; Curses and Violet are new to resolver development.",
            "Curation was performed after observing raw turns, so this tests cross-game behavior but is not a blind benchmark.",
            "Two Violet narrative interruptions (take key and take notebook) were excluded because their output does not establish whether the requested referent reached world-action processing.",
        ],
    }
    atomic_write_text(
        OUTPUT / "manifest.json",
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    print(f"materialized {len(selected) + len(ADDITIONAL_CASES)} validation fixtures in {OUTPUT}")


if __name__ == "__main__":
    main()
