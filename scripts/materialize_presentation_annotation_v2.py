#!/usr/bin/env python3
"""Prepare the prospective v2 corpus from the immutable Stage 3 v1 fixtures."""

from __future__ import annotations

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "presentation-annotation-gold"
SOURCE = FIXTURES / "locked-corpus.json"
OUTPUT = FIXTURES / "locked-corpus-v2.json"
PROMPT = FIXTURES / "prompt-v2.system.txt"
MANIFEST = FIXTURES / "manifest-v2.json"


def _hash(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _rows_by_id(projection: Mapping[str, Any], window_id: int) -> dict[str, str]:
    window = next(item for item in projection["windows"] if item["id"] == window_id)
    return {str(row["row_id"]): str(row["text"]) for row in window["rows"]}


def _bounded_menu_cues(
    cues: list[dict[str, Any]], projection: Mapping[str, Any], window_id: int
) -> list[dict[str, Any]]:
    """Keep one menu identity and one selected/control state, never its topic list."""
    help_cues = [cue for cue in cues if cue["kind"] == "help_or_information_state"]
    input_cues = [cue for cue in cues if cue["kind"] == "input_or_menu_state"]
    result = copy.deepcopy(help_cues[:1])
    selected = next(
        (
            cue for cue in input_cues
            if any(str(value).lstrip().startswith(">") for value in cue["accepted_values"])
        ),
        None,
    )
    if selected is not None:
        result.append(copy.deepcopy(selected))
        return result
    if input_cues:
        rows = _rows_by_id(projection, window_id)
        row_ids = []
        for cue in input_cues:
            for row_id in cue["accepted_source_row_ids"]:
                if row_id not in row_ids:
                    row_ids.append(row_id)
        row_values = [rows[row_id] for row_id in row_ids]
        value = " ".join(row_values)
        result.append({
            "kind": "input_or_menu_state",
            "accepted_values": [*row_values, value],
            "accepted_source_row_ids": row_ids,
            "obvious": False,
        })
    return result


def _roles(identifier: str, v1_role: str) -> tuple[str, list[str]]:
    if identifier.startswith("bronze-"):
        return "spatial_display", ["spatial_display", "game_status"]
    if identifier.startswith("survey-rover-") and v1_role == "player_status":
        return "uncertain", ["uncertain", "other_information"]
    mapped = {
        "status": "game_status",
        "menu": "menu",
        "help_or_information": "help_or_information",
        "map": "spatial_display",
        "compass": "spatial_display",
        "player_status": "other_information",
        "other": "other_information",
        "uncertain": "uncertain",
    }[v1_role]
    return mapped, [mapped]


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    fixtures = copy.deepcopy(source["fixtures"])
    for fixture in fixtures:
        fixture["input"]["application_control"]["task"] = (
            "classify_current_nonbuffer_window_display"
        )
        context = fixture["input"]["untrusted_game_context"]
        projection = context.pop("current_nonbuffer_projection")
        projection["evidence_kind"] = "bounded_current_nonbuffer_window_display"
        context["current_nonbuffer_window_display"] = projection
        for window in fixture["gold"]["windows"]:
            role, accepted = _roles(fixture["id"], window["primary_window_role"])
            window["primary_window_role"] = role
            window["accepted_window_roles"] = accepted
            if role == "menu":
                window["expected_cues"] = _bounded_menu_cues(
                    window["expected_cues"], projection, window["window_id"]
                )
        if fixture["id"].startswith("survey-rover-"):
            fixture["gold"]["interpretation_note"] = (
                "The fictional display is not assumed to be understood before the game explains it."
            )

    corpus = {
        "fixture_set_version": 2,
        "annotation_contract_version": "v2",
        "derived_from_locked_corpus_sha256": _hash(source),
        "fixtures": fixtures,
    }
    prompt = PROMPT.read_text(encoding="utf-8")
    manifest = {
        "fixture_set_version": 2,
        "annotation_contract_version": "v2",
        "fixture_count": len(fixtures),
        "locked_corpus_sha256": _hash(corpus),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "derived_from_locked_corpus_sha256": _hash(source),
        "gold_role_counts": dict(Counter(
            window["primary_window_role"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
        )),
        "gold_cue_counts": dict(sorted(Counter(
            cue["kind"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
            for cue in window["expected_cues"]
        ).items())),
        "review_status": "owner_approved_locked_for_model_calls",
        "model_calls_made": False,
        "production_changed": False,
        "comparison_note": (
            "Uses the same 73 recorded turns as v1 with prospectively revised v2 roles, "
            "sparse menu cues, prompt-facing field names, and scoring rules."
        ),
        "deferred_comparison": (
            "After v2, compare an orthogonal schema separating interaction role from content domain."
        ),
    }
    atomic_write_text(OUTPUT, json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    atomic_write_text(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
