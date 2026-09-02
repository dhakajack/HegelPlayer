#!/usr/bin/env python3
"""Materialize the locked prospective input-resolution corpus from retained runs."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / "fixtures" / "input-resolution-prospective"
CASES = DESTINATION / "cases"

# Locked before either v3 or v4 was invoked on these turns.
# Values are (run_id, turn_id, gold_resolution, gold_kind, boundary_category).
LOCKED_CASES = (
    ("savoir-faire-20260901T194948158910Z", 4, "resolved", "none", "known_referent_limited_perception"),
    ("savoir-faire-20260901T194948158910Z", 5, "resolved", "none", "blocked_action"),
    ("savoir-faire-20260901T194948158910Z", 6, "resolved", "none", "understood_refusal"),
    ("savoir-faire-20260901T194948158910Z", 13, "unresolved", "clarification_requested", "missing_instrument_clarification"),
    ("savoir-faire-20260901T194948158910Z", 14, "unresolved", "referent_unresolved", "missing_referent"),
    ("savoir-faire-20260901T194948158910Z", 18, "unresolved", "referent_unresolved", "missing_referent"),
    ("savoir-faire-20260901T194948158910Z", 21, "resolved", "none", "blocked_implicit_action"),
    ("savoir-faire-20260901T194948158910Z", 22, "unresolved", "referent_unresolved", "missing_instrument"),
    ("savoir-faire-20260901T194948158910Z", 29, "unresolved", "referent_unresolved", "known_but_absent_referent"),
    ("savoir-faire-20260901T194948158910Z", 34, "resolved", "none", "empty_search"),
    ("savoir-faire-20260901T194948158910Z", 36, "resolved", "none", "descriptive_no_effect"),
    ("savoir-faire-20260901T194948158910Z", 41, "resolved", "none", "blocked_access"),
    ("savoir-faire-20260901T194948158910Z", 45, "unresolved", "referent_unresolved", "over_specific_referent"),
    ("savoir-faire-20260901T194948158910Z", 48, "resolved", "none", "missing_container_prerequisite"),
    ("savoir-faire-20260901T194948158910Z", 49, "resolved", "none", "blocked_access"),
    ("weather-20260901T204617415470Z", 3, "resolved", "none", "known_referent_blocked"),
    ("weather-20260901T204617415470Z", 8, "resolved", "none", "understood_incomplete_surface_form"),
    ("weather-20260901T204617415470Z", 14, "resolved", "none", "unmet_prerequisite"),
    ("weather-20260901T204617415470Z", 15, "unresolved", "referent_unresolved", "departed_referent"),
    ("weather-20260901T204617415470Z", 19, "unresolved", "referent_unresolved", "unresolved_construction_referent"),
    ("weather-20260901T204617415470Z", 22, "resolved", "none", "known_referent_blocked"),
    ("weather-20260901T204617415470Z", 31, "resolved", "none", "explicit_no_effect"),
    ("weather-20260901T204617415470Z", 39, "unresolved", "referent_unresolved", "missing_instrument"),
    ("weather-20260901T204617415470Z", 42, "unresolved", "referent_unresolved", "excluded_referent"),
    ("weather-20260901T204617415470Z", 43, "unresolved", "action_not_understood", "partial_command"),
    ("weather-20260901T204617415470Z", 46, "unresolved", "referent_unresolved", "missing_referent"),
    ("weather-20260901T204617415470Z", 52, "resolved", "none", "recognized_instrument_refusal"),
    ("weather-20260901T204617415470Z", 54, "unresolved", "referent_unresolved", "indefinite_missing_instrument"),
    ("weather-20260901T204617415470Z", 60, "resolved", "none", "known_referent_blocked"),
    ("weather-20260901T204617415470Z", 62, "resolved", "none", "recognized_instrument_refusal"),
    ("weather-20260901T204617415470Z", 67, "unresolved", "action_not_understood", "partial_command"),
    ("weather-20260901T204617415470Z", 70, "resolved", "none", "blocked_movement"),
    ("weather-20260901T204617415470Z", 72, "unresolved", "clarification_requested", "missing_argument_clarification"),
    ("weather-20260901T204617415470Z", 73, "resolved", "none", "pending_clarification_answer"),
    ("weather-20260901T204617415470Z", 74, "unresolved", "referent_unresolved", "missing_referent"),
    ("sutwin-20260902T091041312061Z", 1, "resolved", "none", "recognized_meta_command"),
    ("sutwin-20260902T091041312061Z", 3, "resolved", "none", "recognized_focus_command"),
    ("sutwin-20260902T091041312061Z", 4, "resolved", "none", "recognized_focus_referent"),
    ("sutwin-20260902T091041312061Z", 6, "unresolved", "action_not_understood", "unsupported_traditional_syntax"),
    ("sutwin-20260902T091041312061Z", 7, "resolved", "none", "recognized_focus_referent"),
    ("sutwin-20260902T091041312061Z", 18, "unresolved", "action_not_understood", "unsupported_traditional_syntax"),
    ("sutwin-20260902T091041312061Z", 21, "unresolved", "action_not_understood", "unsupported_traditional_syntax"),
    ("sutwin-20260902T091041312061Z", 35, "unresolved", "referent_unresolved", "absent_narrative_referent"),
    ("sutwin-20260902T091041312061Z", 41, "resolved", "none", "recognized_abstract_focus"),
    ("sutwin-20260902T091041312061Z", 48, "unresolved", "action_not_understood", "unsupported_free_text"),
)


def events(run_id: str) -> list[dict[str, Any]]:
    path = ROOT / "runs" / run_id / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def index_run(run_id: str) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]], dict[int, dict[str, Any]]]:
    values = events(run_id)
    outputs = {int(item["turn_id"]): item["data"] for item in values if item["type"] == "game_output"}
    annotations = {
        int(item["turn_id"]): item["data"]["annotation"]
        for item in values if item["type"] == "turn_annotation"
    }
    verifications = {
        int(item["turn_id"]): item["data"]
        for item in values if item["type"] == "candidate_change_verification"
    }
    return outputs, annotations, verifications


def empty_expected(outcome: str, location: object) -> dict[str, Any]:
    return {
        "forbidden_context_facts": [],
        "forbidden_facts": [],
        "forbidden_npcs": [],
        "forbidden_objects": [],
        "interaction_mode": "normal",
        "location_label": location,
        "outcome": outcome,
        "required_facts": [],
        "required_npcs": [],
        "required_objects": [],
        "required_state_changes": [],
    }


def main() -> None:
    caches: dict[str, tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]], dict[int, dict[str, Any]]]] = {}
    fixtures: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    for run_id, turn_id, resolution, kind, category in LOCKED_CASES:
        outputs, annotations, verifications = caches.setdefault(run_id, index_run(run_id))
        current = outputs[turn_id]
        prior = outputs[turn_id - 1]
        annotation = annotations[turn_id]
        effective = verifications.get(turn_id, {}).get("effective_annotation", annotation)
        changes = verifications.get(turn_id, {}).get(
            "supported_state_changes", effective.get("apparent_state_changes", []),
        )
        if current.get("command") is None or effective.get("outcome") == "parser_error" or changes:
            raise RuntimeError(f"locked case is not promotion-eligible: {run_id} turn {turn_id}")
        game = run_id.split("-2026", 1)[0]
        fixture_id = f"prospective-{game}-{turn_id:03d}"
        gold_outcome = "parser_error" if resolution == "unresolved" else str(effective["outcome"])
        fixture = {
            "fixture_version": 1,
            "id": fixture_id,
            "source": {"run_id": run_id, "turn_id": turn_id},
            "categories": ["prospective_promotion", f"resolution_{resolution}", category],
            "diagnostic_subtype": category,
            "gold_resolution_kind": kind,
            "prior_turn": {
                "turn_id": turn_id - 1,
                "command": prior.get("command"),
                "output": prior["output"],
                "annotation_location_label": annotations[turn_id - 1].get("location_label"),
            },
            "current_turn": {
                "turn_id": turn_id,
                "command": current["command"],
                "command_kind": current["command_kind"],
                "output": current["output"],
            },
            "first_annotation_evidence": {
                "trust": "untrusted_derived_annotation_evidence",
                "location_label": effective.get("location_label"),
                "mentioned_objects": list(effective.get("mentioned_objects", [])),
                "npcs": list(effective.get("npcs", [])),
                "observations": list(effective.get("observations", [])),
                "apparent_state_changes": list(changes),
            },
            "expected": empty_expected(gold_outcome, effective.get("location_label")),
            "review": {
                "status": "accepted_without_additional_human_review",
                "basis": "assistant semantic audit before invoking frozen v3 or v4 diagnostics",
            },
            "validation_metadata": {
                "gold_resolution": resolution,
                "gold_resolution_kind": kind,
                "boundary_category": category,
                "first_annotation_outcome": effective.get("outcome"),
                "selection_policy": "locked distinct promotion-eligible boundary case; repeat-loop duplicates excluded",
                "prospective_prompt_hashes": {
                    "v3": "379d11c14afe7f094339b652a723cfd14118366d710962f1e65c92242a3115e4",
                    "v4": "203c83db5224c5955ed56b290a6ecb0ba2228f4d077d21b61e5d35c3a6e6d4d7",
                },
            },
        }
        fixtures.append(fixture)
        controls.append({"fixture_id": fixture_id, "status": "valid", "annotation": effective})

    CASES.mkdir(parents=True, exist_ok=True)
    expected_names = {f"{item['id']}.json" for item in fixtures}
    unexpected = [path.name for path in CASES.glob("*.json") if path.name not in expected_names]
    if unexpected:
        raise RuntimeError(f"refusing to leave stale prospective fixtures: {unexpected}")
    for fixture in fixtures:
        atomic_write_text(
            CASES / f"{fixture['id']}.json",
            json.dumps(fixture, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        )
    control = {
        "artifact_version": 1,
        "corpus_status": "locked_before_diagnostic_execution",
        "fixture_count": len(fixtures),
        "variants": {"prior_location": {"trial_details": controls}},
    }
    atomic_write_text(
        DESTINATION / "production-control.json",
        json.dumps(control, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    counts = Counter(item[2] for item in LOCKED_CASES)
    games = Counter(item[0].split("-2026", 1)[0] for item in LOCKED_CASES)
    print(json.dumps({"fixtures": len(fixtures), "resolution": counts, "games": games}, indent=2))


if __name__ == "__main__":
    main()
