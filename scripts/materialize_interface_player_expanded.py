#!/usr/bin/env python3
"""Lock a broader v1.2 interface-player corpus without model calls."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.context import ContextBuilder
from hegelplayer.interface_player import (
    controls_with_deterministic_operations,
    extract_interface_controls,
)
from hegelplayer.presentation import PresentationEpochTracker, route_presentation_epoch
from hegelplayer.store import TurnRecord, atomic_write_text, sha256_text


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "interface-player"
ORIGINAL = DEST / "locked-corpus-v1.2.json"
SURVEY = DEST / "locked-expanded-survey-v1.json"
PROMPT = DEST / "INTERFACE-PLAYER-v1.2.system.txt"

NEW_OBJECTIVES = {
    "lostpig-help-menu": {
        "next": ("Read how to play interactive fiction.", "N", "ENTER"),
        "current": ("Read about Lost Pig.", "ENTER"),
    },
    "curses-help-menu": {
        "next": ("Read about common commands in Curses.", "N", "ENTER"),
        "current": ("Read the basic instructions for Curses.", "ENTER"),
    },
    "when-in-rome-2-help-menu": {
        "next": ("Read the instructions for play.", "N", "ENTER"),
        "current": ("Read the introduction to When in Rome 2.", "ENTER"),
    },
}


def _hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _previous(objective: str, submitted: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        "input": dict(submitted) if submitted else {"kind": "line", "text": "help"},
        "intent": objective,
        "expected_consequence": "The game will present or advance the current interface.",
        "evidence": [],
    }


def _context(
    base: Mapping[str, Any], extracted: Mapping[str, Any], objective: str, *, continued: bool,
) -> dict[str, Any]:
    current_turn = copy.deepcopy(base.get("current_turn") or {})
    current_turn.pop("output", None)
    controls = controls_with_deterministic_operations(extracted["controls"])
    compact = {
        **extracted,
        "controls": [
            {key: value for key, value in item.items() if key != "source_text"}
            for item in controls
        ],
    }
    return {
        "gameplay_context": {
            "current_turn": current_turn,
            **{
                key: copy.deepcopy(base.get(key))
                for key in (
                    "immediate_history", "retrieved_history",
                    "active_hypotheses", "previous_decision",
                )
            },
        },
        "interface_session": {
            "current_objective": {
                "statement": objective,
                "source": "persisted_objective" if continued else "entry_intent",
                "authority": "application_selected_interface_task",
            },
            "last_operation": "move_selection" if continued else None,
        },
        "current_interface": compact,
    }


def _gold(primary: str, operation: str, role: str) -> dict[str, Any]:
    return {
        "primary_key": primary,
        "acceptable_keys": [primary],
        "deterministic_operation": operation,
        "decision_role": role,
        "interpretation": "clear",
    }


def main() -> None:
    original = json.loads(ORIGINAL.read_text(encoding="utf-8"))
    original_fixtures = []
    for source in original["fixtures"]:
        if source["pathway"] != "interface_player_model":
            continue
        fixture = copy.deepcopy(source)
        primary = fixture["gold"].pop("selected_key")
        operation = fixture["gold"]["deterministic_operation"]
        fixture["gold"].update({
            "primary_key": primary,
            "acceptable_keys": [primary],
            "decision_role": (
                "navigate_to_target" if operation == "move_selection" else
                "select_target" if operation == "select" else
                "exit_interface" if operation == "exit" else "start_or_continue"
            ),
            "interpretation": "clear",
        })
        if fixture["fixture_id"] == "hoosegow-help-menu--navigate":
            fixture["gold"].update({
                "acceptable_keys": ["SPACE", "N"],
                "interpretation": "ambiguous_dialectal_target_match",
            })
        elif fixture["fixture_id"] == "rover-help-menu--enter_help":
            fixture["gold"].update({
                "acceptable_keys": ["N", "ENTER"],
                "interpretation": "ambiguous_adjacent_topic_match",
            })
        original_fixtures.append(fixture)

    survey = json.loads(SURVEY.read_text(encoding="utf-8"))
    new_fixtures: list[dict[str, Any]] = []
    for scenario in survey["scenarios"]:
        name = scenario["name"]
        objectives = NEW_OBJECTIVES[name]
        tracker = PresentationEpochTracker(str(scenario["game_sha256"]))
        turns: list[TurnRecord] = []
        states: dict[str, tuple[Mapping[str, Any], Mapping[str, Any], Mapping[str, Any]]] = {}
        for index, exchange in enumerate(scenario["exchanges"]):
            presentation = exchange["presentation"]
            epoch = tracker.observe(presentation)
            submitted = exchange.get("input")
            output = str(exchange.get("buffer_output") or "")
            turns.append(TurnRecord(
                turn_id=index,
                command=submitted.get("text") if isinstance(submitted, Mapping) else None,
                command_kind=submitted.get("kind") if isinstance(submitted, Mapping) else None,
                output=output,
                output_sha256=sha256_text(output),
                timestamp_utc=f"expanded-survey-{index}",
                presentation=presentation,
            ))
            if exchange["phase"] not in {"enter_help", "navigate"}:
                continue
            objective = objectives["next"][0]
            previous = _previous(objective, submitted)
            base = ContextBuilder(2).build(
                turns=turns, retrieved=[], hypotheses=[], previous_decision=previous,
            )
            extracted = extract_interface_controls(output, presentation)
            routing = route_presentation_epoch(epoch)
            if routing["lane"] != "interface_lane" or extracted["readiness"] != "ready":
                raise ValueError(f"{name}/{exchange['phase']} is not specialist-ready")
            states[exchange["phase"]] = (base, extracted, routing)

        next_objective, navigation_key, selection_key = objectives["next"]
        enter_base, enter_controls, enter_routing = states["enter_help"]
        nav_base, nav_controls, nav_routing = states["navigate"]
        source = {
            "kind": "expanded_locked_survey",
            "scenario": name,
            "game_sha256": scenario["game_sha256"],
        }
        new_fixtures.extend([
            {
                "fixture_id": f"{name}--navigate-to-next-topic",
                "source": {**source, "variant": "next_topic_initial"},
                "routing": enter_routing,
                "pathway": "interface_player_model",
                "interface_context": _context(
                    enter_base, enter_controls, next_objective, continued=False,
                ),
                "gold": _gold(navigation_key, "move_selection", "navigate_to_target"),
            },
            {
                "fixture_id": f"{name}--select-next-topic",
                "source": {**source, "variant": "next_topic_after_navigation"},
                "routing": nav_routing,
                "pathway": "interface_player_model",
                "interface_context": _context(
                    nav_base, nav_controls, next_objective, continued=True,
                ),
                "gold": _gold(selection_key, "select", "select_target"),
            },
            {
                "fixture_id": f"{name}--select-current-topic",
                "source": {**source, "variant": "current_topic"},
                "routing": enter_routing,
                "pathway": "interface_player_model",
                "interface_context": _context(
                    enter_base, enter_controls, objectives["current"][0], continued=False,
                ),
                "gold": _gold(objectives["current"][1], "select", "select_target"),
            },
            {
                "fixture_id": f"{name}--exit-interface",
                "source": {**source, "variant": "exit"},
                "routing": enter_routing,
                "pathway": "interface_player_model",
                "interface_context": _context(
                    enter_base, enter_controls,
                    "Return to ordinary gameplay without opening a help topic.",
                    continued=False,
                ),
                "gold": _gold("Q", "exit", "exit_interface"),
            },
        ])

    fixtures = original_fixtures + new_fixtures
    corpus = {
        "fixture_set_version": "1.2-expanded-1",
        "purpose": "broader_interface_player_generality_evaluation",
        "original_corpus_sha256": _hash(original),
        "expanded_survey_sha256": _hash(survey),
        "interface_prompt_path": str(PROMPT.relative_to(ROOT)),
        "fixture_count": len(fixtures),
        "fixtures": fixtures,
    }
    manifest = {
        "fixture_count": len(fixtures),
        "game_count": len({item["source"]["scenario"] for item in fixtures}),
        "original_fixture_count": len(original_fixtures),
        "new_fixture_count": len(new_fixtures),
        "ambiguous_fixture_count": sum(
            item["gold"]["interpretation"] != "clear" for item in fixtures
        ),
        "locked_corpus_sha256": _hash(corpus),
        "interface_prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
        "planned_repetitions": 3,
        "model_calls_made": False,
        "review_status": "locked_before_calls",
    }
    atomic_write_text(
        DEST / "locked-corpus-v1.2-expanded.json",
        json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    atomic_write_text(
        DEST / "manifest-v1.2-expanded.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
