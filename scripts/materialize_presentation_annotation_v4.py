#!/usr/bin/env python3
"""Prepare the locked hybrid presentation-annotation comparison."""

from __future__ import annotations

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.presentation_annotation import extract_deterministic_presentation_counters
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "presentation-annotation-gold"
SOURCE = FIXTURES / "locked-corpus-v3.json"
OUTPUT = FIXTURES / "locked-corpus-v4.json"
PROMPT = FIXTURES / "prompt-v4.system.txt"
MANIFEST = FIXTURES / "manifest-v4.json"
MODEL_CUE_KINDS = {
    "displayed_location_candidate", "help_or_information_state",
    "input_or_menu_state", "displayed_spatial_direction",
}
DETERMINISTIC_KINDS = {"score", "moves_or_turns", "time"}


def _hash(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalized(value: object) -> str:
    return " ".join(str(value).casefold().split())


def _transform_fixture(source: dict[str, Any]) -> dict[str, Any]:
    fixture = copy.deepcopy(source)
    fixture["input"]["application_control"]["task"] = (
        "classify_complete_presentation_menu_state_and_nonbuffer_content"
    )
    windows = fixture["gold"]["windows"]
    menu_state = "menu" if any(
        window["interaction_role"] == "active_choice" for window in windows
    ) else "not_menu"
    deterministic = []
    for window in windows:
        window.pop("interaction_role")
        window.pop("accepted_interaction_roles")
        window.pop("high_confidence_permitted", None)
        retained = []
        for cue in window["expected_cues"]:
            if cue["kind"] in DETERMINISTIC_KINDS:
                deterministic.append({"window_id": window["window_id"], **cue})
                continue
            if cue["kind"] == "explicit_direction":
                cue["kind"] = "displayed_spatial_direction"
            if cue["kind"] not in MODEL_CUE_KINDS:
                raise ValueError(f"unexpected model cue kind {cue['kind']!r}")
            retained.append(cue)
        window["expected_cues"] = retained
    fixture["gold"]["menu_state"] = menu_state
    fixture["gold"]["accepted_menu_states"] = [menu_state]
    fixture["gold"]["expected_deterministic_cues"] = deterministic
    return fixture


def _matches(actual: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    if actual.get("window_id") != expected.get("window_id"):
        return False
    if actual.get("kind") != expected.get("kind"):
        return False
    if actual.get("source_row_ids") != expected.get("accepted_source_row_ids"):
        return False
    value = _normalized(actual.get("value"))
    return any(
        value == _normalized(accepted)
        for accepted in expected.get("accepted_values", [])
    )


def _verify_deterministic_gold(fixtures: list[dict[str, Any]]) -> None:
    for fixture in fixtures:
        projection = fixture["input"]["untrusted_game_context"][
            "current_nonbuffer_window_display"
        ]
        actual = extract_deterministic_presentation_counters(projection)
        expected = fixture["gold"]["expected_deterministic_cues"]
        unmatched_actual = [
            item for item in actual if not any(_matches(item, gold) for gold in expected)
        ]
        unmatched_expected = [
            item for item in expected if not any(_matches(value, item) for value in actual)
        ]
        if unmatched_actual or unmatched_expected:
            raise ValueError(
                f"deterministic counter mismatch for {fixture['id']}: "
                f"unexpected={unmatched_actual!r} missing={unmatched_expected!r}"
            )


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    fixtures = [_transform_fixture(item) for item in source["fixtures"]]
    _verify_deterministic_gold(fixtures)
    corpus = {
        "fixture_set_version": 4,
        "annotation_contract_version": "v4",
        "shared_fixture_count": 73,
        "supplemental_fixture_count": 1,
        "derived_from_locked_corpus_sha256": _hash(source),
        "fixtures": fixtures,
    }
    prompt = PROMPT.read_text(encoding="utf-8")
    manifest = {
        "fixture_set_version": 4,
        "annotation_contract_version": "v4",
        "fixture_count": len(fixtures),
        "shared_fixture_count": 73,
        "supplemental_fixture_count": 1,
        "locked_corpus_sha256": _hash(corpus),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "derived_from_locked_corpus_sha256": _hash(source),
        "gold_menu_state_counts": dict(Counter(
            fixture["gold"]["menu_state"] for fixture in fixtures
        )),
        "gold_content_counts": dict(Counter(
            window["content_domain"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
        )),
        "gold_model_cue_counts": dict(sorted(Counter(
            cue["kind"]
            for fixture in fixtures for window in fixture["gold"]["windows"]
            for cue in window["expected_cues"]
        ).items())),
        "gold_deterministic_cue_counts": dict(sorted(Counter(
            cue["kind"]
            for fixture in fixtures
            for cue in fixture["gold"]["expected_deterministic_cues"]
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
