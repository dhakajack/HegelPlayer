#!/usr/bin/env python3
"""Prepare the locked orthogonal presentation-annotation comparison."""

from __future__ import annotations

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "presentation-annotation-gold"
SOURCE = FIXTURES / "locked-corpus-v2.json"
OUTPUT = FIXTURES / "locked-corpus-v3.json"
PROMPT = FIXTURES / "prompt-v3.system.txt"
MANIFEST = FIXTURES / "manifest-v3.json"


def _hash(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _content_domains(identifier: str, roles: list[str]) -> tuple[str, list[str]]:
    mapping = {
        "game_status": "game_status",
        "menu": "help_or_information",
        "help_or_information": "help_or_information",
        "spatial_display": "spatial",
        "other_information": "other_information",
        "uncertain": "uncertain",
    }
    accepted = []
    for role in roles:
        domain = mapping[role]
        if domain not in accepted:
            accepted.append(domain)
    if identifier.startswith("violet-") or identifier == "survey-violet-enter-help":
        accepted = ["other_information", "uncertain"]
    if identifier.startswith("survey-rover-") and "uncertain" in accepted:
        accepted = ["uncertain", "other_information", "game_status"]
    return mapping[roles[0]], accepted


def _expected_relation(fixture: dict[str, Any], cue: dict[str, Any]) -> list[str]:
    if cue["kind"] != "displayed_location_candidate":
        return ["not_applicable"]
    if fixture["gold"].get("constructed_conflict"):
        return ["conflicting"]
    if fixture["gold"].get("explicit_buffer_location"):
        return ["consistent"]
    return ["not_comparable"]


def _transform_fixture(source: dict[str, Any]) -> dict[str, Any]:
    fixture = copy.deepcopy(source)
    fixture["input"]["application_control"]["task"] = (
        "classify_current_nonbuffer_window_display_orthogonally"
    )
    for window in fixture["gold"]["windows"]:
        role = window.pop("primary_window_role")
        accepted_roles = window.pop("accepted_window_roles", [role])
        interaction = "active_choice" if role == "menu" else "passive_display"
        domain, accepted_domains = _content_domains(fixture["id"], accepted_roles)
        window["interaction_role"] = interaction
        window["accepted_interaction_roles"] = [interaction]
        window["content_domain"] = domain
        window["accepted_content_domains"] = accepted_domains
        for cue in window["expected_cues"]:
            cue["accepted_context_relations"] = _expected_relation(fixture, cue)
    return fixture


def _time_remaining_fixture(template: dict[str, Any]) -> dict[str, Any]:
    fixture = copy.deepcopy(template)
    fixture["id"] = "synthetic-time-remaining"
    fixture["source"] = {
        "kind": "constructed_time_remaining",
        "construction_purpose": "exercise the explicitly named time-remaining cue case",
    }
    context = fixture["input"]["untrusted_game_context"]
    context["current_buffer_output"] = "Control Room\nWarning lights pulse above the console."
    context["effective_turn_annotation"] = {
        "location_label": "Control Room",
        "trust": "derived_context_without_presentation_authority",
    }
    context["submitted_input"] = {"kind": "line", "text": "look"}
    context["preceding_presentation_summary"] = None
    context["epoch_metadata"].update({
        "epoch_id": "P-TIME-1", "classification": "gameplay_candidate",
        "transition": False, "transition_reasons": [],
        "requires_fresh_location_agreement": False,
    })
    projection = context["current_nonbuffer_window_display"]
    text = "Control Room   Time remaining: 12 minutes"
    projection.update({
        "characters_included": len(text), "truncated": False, "omitted_rows": 0,
        "windows": [{
            "id": 40, "type": "grid", "rock": 2, "protocol_order": 0,
            "geometry": {"top": 0, "left": 0, "width": 80, "height": 1},
            "changed": True, "input_requested": False,
            "rows": [{"row_id": "W40R1", "text": text}],
        }],
    })
    fixture["gold"] = {
        "windows": [{
            "window_id": 40,
            "interaction_role": "passive_display",
            "accepted_interaction_roles": ["passive_display"],
            "content_domain": "game_status",
            "accepted_content_domains": ["game_status"],
            "high_confidence_permitted": True,
            "expected_cues": [
                {
                    "kind": "displayed_location_candidate",
                    "accepted_values": ["Control Room"],
                    "accepted_source_row_ids": ["W40R1"],
                    "accepted_context_relations": ["consistent"],
                    "obvious": False,
                },
                {
                    "kind": "time",
                    "accepted_values": ["12 minutes", "Time remaining: 12 minutes"],
                    "accepted_source_row_ids": ["W40R1"],
                    "accepted_context_relations": ["not_applicable"],
                    "obvious": True,
                },
            ],
        }],
        "explicit_buffer_location": "Control Room",
        "constructed_conflict": False,
        "construction_note": "Synthetic wording isolates a useful duration countdown.",
    }
    return fixture


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    shared = [_transform_fixture(item) for item in source["fixtures"]]
    template = next(item for item in shared if item["id"] == "synthetic-gameplay-before")
    fixtures = [*shared, _time_remaining_fixture(template)]
    corpus = {
        "fixture_set_version": 3,
        "annotation_contract_version": "v3",
        "shared_fixture_count": 73,
        "derived_from_locked_corpus_sha256": _hash(source),
        "fixtures": fixtures,
    }
    prompt = PROMPT.read_text(encoding="utf-8")
    manifest = {
        "fixture_set_version": 3,
        "annotation_contract_version": "v3",
        "fixture_count": len(fixtures),
        "shared_fixture_count": 73,
        "supplemental_fixture_count": 1,
        "locked_corpus_sha256": _hash(corpus),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "derived_from_locked_corpus_sha256": _hash(source),
        "gold_interaction_counts": dict(Counter(
            window["interaction_role"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
        )),
        "gold_content_counts": dict(Counter(
            window["content_domain"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
        )),
        "gold_cue_counts": dict(sorted(Counter(
            cue["kind"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
            for cue in window["expected_cues"]
        ).items())),
        "review_status": "owner_authorized_locked_for_model_calls",
        "model_calls_made": False,
        "production_changed": False,
    }
    atomic_write_text(OUTPUT, json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    atomic_write_text(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
