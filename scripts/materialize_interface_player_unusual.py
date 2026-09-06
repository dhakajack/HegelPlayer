#!/usr/bin/env python3
"""Lock unusual-interface probes using an experimental deterministic adapter."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.interface_player import extract_interface_controls
from hegelplayer.presentation import PresentationEpochTracker, route_presentation_epoch
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "interface-player"
SURVEY = DEST / "locked-unusual-survey-v1.json"
PROMPT = DEST / "INTERFACE-PLAYER-v1.2.system.txt"
NUMBERED_CHOICE = re.compile(r"^\s*(?P<key>\d+)\)\s*(?P<label>.+?)\s*$")


def _hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _current_interface(exchange: Mapping[str, Any]) -> dict[str, Any]:
    extracted = extract_interface_controls(
        str(exchange.get("buffer_output") or ""), exchange["presentation"],
    )
    return {
        "rows": extracted["rows"],
        "controls": [],
        "selected_items": [],
        "readiness": "experimental_adapter",
        "deterministic_control_id": None,
    }


def _numbered_controls(current: Mapping[str, Any]) -> list[dict[str, Any]]:
    controls = []
    for row in current["rows"]:
        match = NUMBERED_CHOICE.match(str(row["text"]))
        if match:
            controls.append({
                "control_id": f"C{len(controls) + 1}",
                "key": match.group("key"),
                "input_kind": "line",
                "action_text": f"select {match.group('label')}",
                "operation": "select",
                "authority": "experimental_numbered_choice_binding",
                "source_row_id": row["source_row_id"],
            })
    return controls


def _selected_from_style(presentation: Mapping[str, Any]) -> list[dict[str, Any]]:
    selected = []
    for window in presentation.get("windows", []):
        if not isinstance(window, Mapping):
            continue
        for line in window.get("lines", []):
            if not isinstance(line, Mapping):
                continue
            parts = [
                str(part.get("text") or "").strip()
                for part in line.get("content", [])
                if isinstance(part, Mapping)
                and part.get("style") == "alert"
                and str(part.get("text") or "").strip()
            ]
            if parts:
                selected.append({
                    "source_row_id": f"W{window.get('id')}R{int(line.get('line', 0)) + 1}",
                    "text": " ".join(parts),
                    "selection_evidence": "remglk_alert_style",
                })
    return selected


def _context(objective: str, current: Mapping[str, Any], *, input_kind: str) -> dict[str, Any]:
    return {
        "gameplay_context": {
            "current_turn": {"command_kind": input_kind, "trust": "untrusted_game_data"},
            "immediate_history": [],
            "retrieved_history": [],
            "active_hypotheses": [],
            "previous_decision": None,
        },
        "interface_session": {
            "current_objective": {
                "statement": objective,
                "source": "application_default",
                "authority": "application_selected_interface_task",
            },
            "last_operation": None,
        },
        "current_interface": current,
    }


def _fixture(
    fixture_id: str,
    scenario: Mapping[str, Any],
    phase: str,
    current: Mapping[str, Any],
    objective: str,
    expected: str,
    *,
    input_kind: str,
    family: str,
) -> dict[str, Any]:
    return {
        "fixture_id": fixture_id,
        "source": {
            "kind": "locked_unusual_survey",
            "scenario": scenario["name"],
            "phase": phase,
            "game_sha256": scenario["game_sha256"],
            "interface_family": family,
        },
        "interface_context": _context(objective, current, input_kind=input_kind),
        "gold": {"selected_key": expected, "input_kind": input_kind},
    }


def main() -> None:
    survey = json.loads(SURVEY.read_text(encoding="utf-8"))
    by_name = {item["name"]: item for item in survey["scenarios"]}
    fixtures: list[dict[str, Any]] = []
    baseline: list[dict[str, Any]] = []

    direct_specs = {
        "zozzled-numbered-opening": [
            ("opening", "read-rules", "Read the explanation of the rules.", "1"),
            ("opening", "skip-rules", "Skip the rules and continue.", "2"),
            ("continue_instructions_3", "escape-raid", "Discard the drink and escape the raid.", "1"),
            ("continue_instructions_3", "finish-drink", "Hide and finish the drink before leaving.", "2"),
        ],
        "brain-guzzlers-numbered-opening": [
            ("opening", "read-rules", "Read the explanation of the controls and commands.", "1"),
            ("opening", "skip-rules", "Skip the instructions and continue.", "2"),
            ("continue_instructions", "red-hair", "Answer that your hair is red.", "3"),
            ("continue_instructions", "brown-hair", "Answer that your hair is brown.", "4"),
        ],
    }
    for name, specs in direct_specs.items():
        scenario = by_name[name]
        exchanges = {item["phase"]: item for item in scenario["exchanges"]}
        for phase, suffix, objective, expected in specs:
            exchange = exchanges[phase]
            current = _current_interface(exchange)
            current["controls"] = _numbered_controls(current)
            if expected not in {item["key"] for item in current["controls"]}:
                raise ValueError(f"{name}/{phase} lacks numbered choice {expected}")
            fixtures.append(_fixture(
                f"{name}--{suffix}", scenario, phase, current, objective, expected,
                input_kind="line", family="direct_numbered_line_choices",
            ))
            baseline.append({
                "fixture_id": f"{name}--{suffix}",
                "current_route": "ordinary_player_fallback",
                "reason": "line_input_not_supported_by_v1.2_specialist",
            })

    beyond = by_name["beyond-zork-character-setup"]
    exchanges = {item["phase"]: item for item in beyond["exchanges"]}
    begin_exchange = exchanges["startup_1"]
    begin_current = _current_interface(begin_exchange)
    begin_current["controls"] = [
        {
            "control_id": f"C{index}", "key": key, "input_kind": "line",
            "action_text": action, "operation": "select",
            "authority": "experimental_explicit_word_choice_binding", "source_row_id": "B3",
        }
        for index, (key, action) in enumerate((
            ("BEGIN", "begin a new game"),
            ("RESTORE", "restore a saved game"),
            ("QUIT", "quit"),
        ), start=1)
    ]
    for suffix, objective, expected in (
        ("begin", "Begin a new game.", "BEGIN"),
        ("restore", "Restore a saved game.", "RESTORE"),
    ):
        fixtures.append(_fixture(
            f"beyond-zork-character-setup--{suffix}", beyond, "startup_1",
            begin_current, objective, expected, input_kind="line",
            family="explicit_word_line_choices",
        ))
        baseline.append({
            "fixture_id": f"beyond-zork-character-setup--{suffix}",
            "current_route": "ordinary_player_fallback",
            "reason": "line_input_not_supported_by_v1.2_specialist",
        })

    menu_phases = ["startup_4", "down_1", "down_2", "down_3", "down_4"]
    menu_labels = [
        "Begin using a preset character",
        "Select a preset character",
        "Randomly generate a new character",
        "Create your own character",
        "Quit",
    ]
    controls = [
        {
            "control_id": "C1", "key": "UP", "input_kind": "key",
            "action_text": "move the highlight up", "operation": "move_selection",
            "authority": "experimental_arrow_binding", "source_row_id": "B1",
        },
        {
            "control_id": "C2", "key": "DOWN", "input_kind": "key",
            "action_text": "move the highlight down", "operation": "move_selection",
            "authority": "experimental_arrow_binding", "source_row_id": "B1",
        },
        {
            "control_id": "C3", "key": "ENTER", "input_kind": "key",
            "action_text": "select the highlighted item", "operation": "select",
            "authority": "experimental_return_binding", "source_row_id": "B2",
        },
    ]
    for index, phase in enumerate(menu_phases):
        exchange = exchanges[phase]
        current = _current_interface(exchange)
        current["controls"] = controls
        current["selected_items"] = _selected_from_style(exchange["presentation"])
        if [item["text"] for item in current["selected_items"]] != [menu_labels[index]]:
            raise ValueError(f"{phase} alert-style selection was not preserved")
        fixtures.append(_fixture(
            f"beyond-zork-character-setup--select-{index + 1}", beyond, phase,
            current, f"Choose `{menu_labels[index]}`.", "ENTER",
            input_kind="key", family="styled_arrow_character_menu",
        ))
        baseline.append({
            "fixture_id": f"beyond-zork-character-setup--select-{index + 1}",
            "current_route": "ordinary_player_fallback",
            "reason": "arrow_bindings_and_style_selection_not_extracted",
        })
        if index < len(menu_labels) - 1:
            fixtures.append(_fixture(
                f"beyond-zork-character-setup--move-{index + 1}-to-{index + 2}",
                beyond, phase, current, f"Choose `{menu_labels[index + 1]}`.", "DOWN",
                input_kind="key", family="styled_arrow_character_menu",
            ))
            baseline.append({
                "fixture_id": f"beyond-zork-character-setup--move-{index + 1}-to-{index + 2}",
                "current_route": "ordinary_player_fallback",
                "reason": "arrow_bindings_and_style_selection_not_extracted",
            })
    initial = exchanges["startup_4"]
    far_current = _current_interface(initial)
    far_current["controls"] = controls
    far_current["selected_items"] = _selected_from_style(initial["presentation"])
    for suffix, objective in (
        ("move-toward-create", "Choose `Create your own character`."),
        ("move-toward-quit", "Choose `Quit`."),
    ):
        fixtures.append(_fixture(
            f"beyond-zork-character-setup--{suffix}", beyond, "startup_4",
            far_current, objective, "DOWN", input_kind="key",
            family="styled_arrow_character_menu",
        ))
        baseline.append({
            "fixture_id": f"beyond-zork-character-setup--{suffix}",
            "current_route": "ordinary_player_fallback",
            "reason": "arrow_bindings_and_style_selection_not_extracted",
        })

    deterministic = []
    tracker = PresentationEpochTracker(str(beyond["game_sha256"]))
    for exchange in beyond["exchanges"]:
        epoch = tracker.observe(exchange["presentation"])
        if exchange["phase"] not in {"startup_2", "startup_3"}:
            continue
        extracted = extract_interface_controls(
            str(exchange.get("buffer_output") or ""), exchange["presentation"],
        )
        deterministic.append({
            "phase": exchange["phase"],
            "routing": route_presentation_epoch(epoch),
            "control_id": extracted["deterministic_control_id"],
            "key": extracted["controls"][0]["key"] if extracted["controls"] else None,
        })

    corpus = {
        "fixture_set_version": "unusual-1",
        "purpose": "unchanged_v1.2_prompt_with_experimental_unusual_interface_adapter",
        "survey_sha256": _hash(survey),
        "prompt_path": str(PROMPT.relative_to(ROOT)),
        "fixture_count": len(fixtures),
        "fixtures": fixtures,
        "current_system_baseline": baseline,
        "deterministic_continuations": deterministic,
    }
    manifest = {
        "fixture_count": len(fixtures),
        "game_count": 3,
        "line_choice_fixture_count": sum(
            item["gold"]["input_kind"] == "line" for item in fixtures
        ),
        "styled_arrow_fixture_count": sum(
            item["source"]["interface_family"] == "styled_arrow_character_menu"
            for item in fixtures
        ),
        "deterministic_continuation_count": len(deterministic),
        "locked_corpus_sha256": _hash(corpus),
        "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
        "planned_repetitions": 3,
        "model_calls_made": False,
        "review_status": "locked_before_calls",
    }
    atomic_write_text(
        DEST / "locked-corpus-v1.2-unusual.json",
        json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    atomic_write_text(
        DEST / "manifest-v1.2-unusual.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
