#!/usr/bin/env python3
"""Lock the Stage 3 presentation-annotation corpus before model calls."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping

from hegelplayer.presentation import PresentationEpochTracker
from hegelplayer.presentation_annotation import (
    bounded_nonbuffer_projection,
    presentation_annotation_input,
)
from hegelplayer.store import RunStore, atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "fixtures" / "presentation-annotation-gold"
PROMPT = OUTPUT / "prompt-v1.system.txt"
RUN_SELECTIONS = {
    "bronze-20260903T161634053582Z": [0, 1, 2, 3, 4, 5, 6, 18, 19, 34, 35, 60],
    "violet-20260903T172451162493Z": [0, 1, 14, 15, 16, 18, 20, 36, 37, 38, 58, 60],
    "hoosegow-20260902T164218760112Z": [0, 1, 2, 10, 20, 30, 38, 40, 46, 50, 55, 60],
    "stew-20260903T111427599592Z": [0, 1, 10, 20, 30, 33, 34, 35, 36, 37, 38, 60],
}
SURVEY_SELECTIONS = {
    "anchor-startup-and-help-menu": [
        "startup_1", "startup_2", "normal_snapshot", "enter_help", "navigate", "exit_help",
    ],
    "savoir-faire-help-menu": ["normal_snapshot", "enter_help", "navigate", "exit_help"],
    "hoosegow-help-menu": ["normal_snapshot", "enter_help", "navigate", "exit_help"],
    "stew-help-menu": ["normal_snapshot", "enter_help", "exit_help"],
    "rover-help-menu": ["normal_snapshot", "enter_help", "navigate", "exit_help"],
    "violet-inline-help": ["enter_help"],
}


def _hash(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _rows(window: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [item for item in window.get("rows", []) if isinstance(item, Mapping)]


def _cue(kind: str, value: str, row_id: str, *, obvious: bool = False) -> dict[str, Any]:
    return {
        "kind": kind,
        "accepted_values": [value],
        "accepted_source_row_ids": [row_id],
        "obvious": obvious,
    }


def _status_cues(
    window: Mapping[str, Any], location: str | None, *, bronze: bool = False
) -> list[dict[str, Any]]:
    cues = []
    for row in _rows(window):
        text = str(row.get("text") or "")
        row_id = str(row["row_id"])
        if location and re.search(rf"(?:^|\s){re.escape(location)}(?:$|\s)", text, re.I):
            cues.append(_cue("displayed_location_candidate", location, row_id))
        score = re.search(r"\bScore:\s*([^\s]+)", text, re.I)
        if score:
            cues.append(_cue("score", score.group(1), row_id, obvious=True))
        moves = re.search(r"\b(?:Moves|Turns):\s*(\d+)", text, re.I)
        if moves:
            cues.append(_cue("moves_or_turns", moves.group(1), row_id, obvious=True))
        day = re.search(r"\b(day\s+(?:one|two|three|four|five|six|seven|\d+))\b", text, re.I)
        if day:
            cues.append(_cue("time", day.group(1), row_id, obvious=True))
        if bronze:
            for direction in re.findall(r"(?<!\w)(?:NW|NE|SW|SE|N|S|E|W|U|D)(?!\w)", text):
                cues.append(_cue("explicit_direction", direction, row_id))
    return cues


def _menu_cues(window: Mapping[str, Any]) -> list[dict[str, Any]]:
    cues = []
    for row in _rows(window):
        text = str(row.get("text") or "")
        row_id = str(row["row_id"])
        if not cues and text and not ("=" in text or text.startswith("[press")):
            cues.append(_cue("help_or_information_state", text, row_id))
        if "=" in text or text.startswith("[press") or text.startswith(">"):
            cues.append(_cue("input_or_menu_state", text, row_id))
    return cues


def _gold_windows(
    projection: Mapping[str, Any], source_group: str, *, location: str | None = None,
    phase: str | None = None, conflict: bool = False,
) -> list[dict[str, Any]]:
    result = []
    for window in projection["windows"]:
        rows = _rows(window)
        if phase in {"enter_help", "navigate"} and source_group != "violet":
            role = "menu"
            cues = _menu_cues(window)
        elif source_group == "bronze":
            role = "map"
            cues = _status_cues(window, location, bronze=True)
        elif source_group == "violet":
            role = "player_status" if len([row for row in rows if str(row.get("text") or "")]) > 1 else "other"
            cues = []
        elif source_group == "rover":
            role = "player_status"
            cues = []
        elif phase == "startup_2" and source_group == "anchor":
            role = "other"
            cues = []
            for row in rows:
                if "THE FIRST DAY" in str(row.get("text") or "").upper():
                    cues.append(_cue("time", "THE FIRST DAY", str(row["row_id"]), obvious=True))
        else:
            role = "status"
            cues = _status_cues(window, location)
        result.append({
            "window_id": window["id"],
            "primary_window_role": role,
            "expected_cues": cues,
            "high_confidence_permitted": not conflict,
        })
    return result


def _prior_summary(epoch: Mapping[str, Any] | None, projection: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if epoch is None or projection is None:
        return None
    return {
        "epoch_id": epoch.get("epoch_id"),
        "classification": epoch.get("classification"),
        "windows": [
            {
                "id": window.get("id"), "type": window.get("type"), "rock": window.get("rock"),
                "rows": [str(row.get("text") or "") for row in _rows(window)][:6],
            }
            for window in projection.get("windows", []) if isinstance(window, Mapping)
        ],
    }


def _fixture(
    identifier: str, source: Mapping[str, Any], presentation: Mapping[str, Any],
    epoch: Mapping[str, Any], command: str | None, command_kind: str | None,
    buffer_output: str, annotation: Mapping[str, Any] | None,
    source_group: str, phase: str | None, prior_epoch: Mapping[str, Any] | None,
    prior_projection: Mapping[str, Any] | None, *, location: str | None = None,
    conflict: bool = False,
) -> dict[str, Any]:
    projection = bounded_nonbuffer_projection(presentation, max_characters=2000)
    data = presentation_annotation_input(
        projection=projection,
        epoch=epoch,
        command=command,
        command_kind=command_kind,
        buffer_output=buffer_output,
        effective_annotation=annotation,
        preceding_presentation_summary=(
            _prior_summary(prior_epoch, prior_projection) if epoch.get("transition") else None
        ),
    )
    return {
        "id": identifier,
        "source": dict(source),
        "input": data,
        "gold": {
            "windows": _gold_windows(
                projection, source_group, location=location, phase=phase, conflict=conflict
            ),
            "explicit_buffer_location": location,
            "constructed_conflict": conflict,
        },
    }


def _run_fixtures() -> list[dict[str, Any]]:
    fixtures = []
    for run_id, selected in RUN_SELECTIONS.items():
        store = RunStore(ROOT / "runs" / run_id)
        manifest = store.read_manifest()
        game = manifest.get("game", {})
        identity = str(game.get("sha256") or run_id) if isinstance(game, Mapping) else run_id
        tracker = PresentationEpochTracker(identity)
        group = run_id.split("-2026", 1)[0]
        prior_epoch = prior_projection = None
        for turn in store.turns():
            if turn.presentation is None:
                continue
            epoch = tracker.observe(turn.presentation)
            projection = bounded_nonbuffer_projection(turn.presentation, max_characters=2000)
            if turn.turn_id in selected:
                annotation = dict(turn.annotation) if isinstance(turn.annotation, Mapping) else None
                location = annotation.get("location_label") if annotation else None
                fixtures.append(_fixture(
                    f"{group}-{turn.turn_id:03d}",
                    {"kind": "retained_run", "run_id": run_id, "turn_id": turn.turn_id,
                     "game_sha256": identity},
                    turn.presentation, epoch, turn.command, turn.command_kind, turn.output,
                    annotation, group, None, prior_epoch, prior_projection, location=location,
                ))
            prior_epoch, prior_projection = epoch, projection
    return fixtures


def _survey_command(scenario: Mapping[str, Any], phase: str) -> tuple[str | None, str | None]:
    protocol = json.loads(
        (ROOT / "fixtures" / "presentation-menu-survey" / "scenarios.json").read_text(encoding="utf-8")
    )
    definition = next(item for item in protocol["scenarios"] if item["name"] == scenario["name"])
    if phase.startswith("startup_"):
        index = int(phase.split("_")[1]) - 1
        item = definition["startup_inputs"][index]
        return item["text"], item["kind"]
    item = next(entry for entry in definition["steps"] if entry["phase"] == phase)
    return item["text"], item["kind"]


def _survey_location(name: str, phase: str) -> str | None:
    if phase in {"enter_help", "navigate", "startup_1", "startup_2"}:
        return None
    return {
        "anchor-startup-and-help-menu": "Outside the Real Estate Office",
        "savoir-faire-help-menu": "Kitchen Garden",
        "hoosegow-help-menu": "Jail Cell",
        "stew-help-menu": "Drew's Burrow",
    }.get(name)


def _survey_fixtures() -> list[dict[str, Any]]:
    document = json.loads(
        (ROOT / "fixtures" / "presentation-menu-survey" / "locked-survey.json").read_text(encoding="utf-8")
    )
    fixtures = []
    for scenario in document["scenarios"]:
        tracker = PresentationEpochTracker(str(scenario["game_sha256"]))
        selected = set(SURVEY_SELECTIONS[scenario["name"]])
        group = scenario["name"].split("-")[0]
        prior_epoch = prior_projection = None
        for exchange in scenario["exchanges"]:
            epoch = tracker.observe(exchange["presentation"])
            projection = bounded_nonbuffer_projection(exchange["presentation"], max_characters=2000)
            phase = exchange["phase"]
            if phase in selected:
                command, kind = _survey_command(scenario, phase)
                location = _survey_location(scenario["name"], phase)
                fixtures.append(_fixture(
                    f"survey-{group}-{phase.replace('_', '-')}",
                    {"kind": "locked_menu_survey", "scenario": scenario["name"], "phase": phase,
                     "game_sha256": scenario["game_sha256"]},
                    exchange["presentation"], epoch, command, kind, exchange["buffer_output"],
                    ({"location_label": location} if location else None), group, phase,
                    prior_epoch, prior_projection, location=location,
                ))
            prior_epoch, prior_projection = epoch, projection
    return fixtures


def _synthetic_fixtures() -> list[dict[str, Any]]:
    document = json.loads(
        (ROOT / "fixtures" / "presentation-menu-survey" / "synthetic-layout-transitions.json").read_text(encoding="utf-8")
    )
    before, menu, restored = document["cases"][0]["snapshots"]
    tracker = PresentationEpochTracker("synthetic-recreated-window-game")
    fixtures = []
    prior_epoch = prior_projection = None
    for snapshot in (before, menu, restored):
        epoch = tracker.observe(snapshot)
        projection = bounded_nonbuffer_projection(snapshot)
        if snapshot is not menu:
            fixtures.append(_fixture(
                f"synthetic-{snapshot['phase'].replace('_', '-')}",
                {"kind": "synthetic_protocol_realizable", "case": document["cases"][0]["name"],
                 "phase": snapshot["phase"]},
                snapshot, epoch, "look", "line", str(snapshot.get("flat_text") or ""),
                {"location_label": "Gallery"}, "synthetic", snapshot["phase"],
                prior_epoch, prior_projection, location="Gallery",
            ))
        prior_epoch, prior_projection = epoch, projection

    conflict = json.loads(json.dumps(restored))
    conflict["generation"] = 4
    conflict["windows"][0]["text"] = "Foyer Score: 4"
    conflict["changes"] = [{"id": 30, "type": "grid", "text": "Foyer Score: 4"}]
    conflict["flat_text"] = "Gallery\nYou are in the gallery."
    epoch = tracker.observe(conflict)
    fixture = _fixture(
        "synthetic-explicit-buffer-conflict", {"kind": "constructed_conflict"},
        conflict, epoch, "look", "line", conflict["flat_text"],
        {"location_label": "Gallery"}, "synthetic", "conflict",
        prior_epoch, prior_projection, location="Foyer", conflict=True,
    )
    fixture["gold"]["explicit_buffer_location"] = "Gallery"
    fixtures.append(fixture)
    return fixtures


def main() -> None:
    fixtures = [*_run_fixtures(), *_survey_fixtures(), *_synthetic_fixtures()]
    if len(fixtures) != 73 or len({item["id"] for item in fixtures}) != 73:
        raise SystemExit(f"expected 73 unique fixtures, got {len(fixtures)}")
    corpus = {"fixture_set_version": 1, "fixtures": fixtures}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    atomic_write_text(OUTPUT / "locked-corpus.json", json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    prompt_text = PROMPT.read_text(encoding="utf-8")
    cue_counts = Counter(
        cue["kind"] for fixture in fixtures for window in fixture["gold"]["windows"]
        for cue in window["expected_cues"]
    )
    manifest = {
        "fixture_set_version": 1,
        "fixture_count": len(fixtures),
        "locked_corpus_sha256": _hash(corpus),
        "prompt_sha256": hashlib.sha256(prompt_text.encode("utf-8")).hexdigest(),
        "source_kind_counts": dict(Counter(item["source"]["kind"] for item in fixtures)),
        "source_game_counts": dict(Counter(item["id"].split("-")[0] for item in fixtures)),
        "gold_role_counts": dict(Counter(
            window["primary_window_role"] for item in fixtures for window in item["gold"]["windows"]
        )),
        "gold_cue_counts": dict(sorted(cue_counts.items())),
        "empty_projection_fixtures": sum(not item["gold"]["windows"] for item in fixtures),
        "selection_policy": "Prospectively selected retained turns plus the locked menu survey and three labeled synthetic boundary cases; fixed before model calls.",
        "review_policy": "Gold assigned by the project agent from exact displayed rows; the owner waived a separate human-review pass.",
        "production_changed": False,
    }
    atomic_write_text(OUTPUT / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
