#!/usr/bin/env python3
"""Lock the dedicated interface-player corpus without model calls."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.context import ContextBuilder
from hegelplayer.interface_player import extract_interface_controls
from hegelplayer.presentation import PresentationEpochTracker, route_presentation_epoch
from hegelplayer.store import TurnRecord, atomic_write_text, sha256_text


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "interface-player"
SURVEY = ROOT / "fixtures" / "presentation-menu-survey" / "locked-survey.json"
PRODUCTION_PROMPT = ROOT / "prompts" / "one-shot-v1.system.txt"
INTERFACE_PROMPT = DEST / "INTERFACE-PLAYER-v1.system.txt"

OBJECTIVES = {
    ("anchor-startup-and-help-menu", "opening"): ("Begin a new game rather than restore one.", "SPACE", "continue"),
    ("savoir-faire-help-menu", "enter_help"): ("Read the basic instructions for Savoir-Faire.", "N", "move_selection"),
    ("savoir-faire-help-menu", "navigate"): ("Read the basic instructions for Savoir-Faire.", "ENTER", "select"),
    ("hoosegow-help-menu", "enter_help"): ("Read how Hoosegow works.", "N", "move_selection"),
    ("hoosegow-help-menu", "navigate"): ("Read how Hoosegow works.", "SPACE", "select"),
    ("stew-help-menu", "enter_help"): ("Read the instructions for play.", "N", "move_selection"),
    ("stew-help-menu", "navigate"): ("Read the instructions for play.", "ENTER", "select"),
    ("rover-help-menu", "enter_help"): ("Read how Rover's Day Out works.", "N", "move_selection"),
    ("rover-help-menu", "navigate"): ("Read how Rover's Day Out works.", "ENTER", "select"),
}


def _hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _previous_decision(objective: str, exchange: Mapping[str, Any]) -> dict[str, Any]:
    submitted = exchange.get("input")
    return {
        "input": dict(submitted) if isinstance(submitted, Mapping) else {"kind": "key", "text": "SPACE"},
        "intent": objective,
        "expected_consequence": "The game will present or advance the current interface.",
        "evidence": [],
    }


def _interface_context(
    base: Mapping[str, Any], controls: Mapping[str, Any], objective: str, phase: str,
) -> dict[str, Any]:
    continued = objective if phase == "navigate" else None
    current_turn = copy.deepcopy(base.get("current_turn") or {})
    current_turn.pop("output", None)
    compact_controls = {
        **controls,
        "controls": [
            {key: value for key, value in item.items() if key != "source_text"}
            for item in controls["controls"]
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
            "entry_intent": objective,
            "continued_objective": continued,
            "last_operation": "move_selection" if continued else None,
        },
        "current_interface": compact_controls,
    }


def main() -> None:
    survey = json.loads(SURVEY.read_text(encoding="utf-8"))
    fixtures: list[dict[str, Any]] = []
    exit_variants: list[dict[str, Any]] = []
    for scenario in survey["scenarios"]:
        tracker = PresentationEpochTracker(str(scenario["game_sha256"]))
        turns: list[TurnRecord] = []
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
                timestamp_utc=f"survey-{index}",
                presentation=presentation,
            ))
            is_inline_control = (
                scenario["name"] == "violet-inline-help" and exchange["phase"] == "enter_help"
            )
            if exchange.get("ready_reason") != "char_input" and not is_inline_control:
                continue
            objective_data = OBJECTIVES.get((scenario["name"], exchange["phase"]))
            objective = objective_data[0] if objective_data else "Reach ordinary gameplay."
            previous = _previous_decision(objective, exchange)
            base = ContextBuilder(2).build(
                turns=turns, retrieved=[], hypotheses=[], previous_decision=previous,
            )
            routing = route_presentation_epoch(epoch)
            extracted = extract_interface_controls(output, presentation)
            requested_kind = (base.get("interpreter_input_requirement") or {}).get("kind")
            if requested_kind != "key" or routing["lane"] != "interface_lane":
                pathway = "ordinary_player_fallback"
            elif extracted["readiness"] != "ready":
                pathway = "ordinary_player_fallback"
            elif extracted["deterministic_control_id"]:
                pathway = "deterministic_continuation"
            else:
                pathway = "interface_player_model"
            expected_key = objective_data[1] if objective_data else (
                extracted["controls"][0]["key"] if extracted["controls"] else None
            )
            expected_operation = objective_data[2] if objective_data else (
                "continue" if pathway == "deterministic_continuation" else None
            )
            fixture = {
                "fixture_id": f"{scenario['name']}--{exchange['phase']}",
                "source": {
                    "kind": "locked_survey",
                    "scenario": scenario["name"],
                    "exchange_index": index,
                    "phase": exchange["phase"],
                    "game_sha256": scenario["game_sha256"],
                },
                "routing": routing,
                "pathway": pathway,
                "control_context": base,
                "interface_context": _interface_context(base, extracted, objective, exchange["phase"]),
                "gold": {
                    "interface_objective": objective,
                    "selected_key": expected_key,
                    "operation": expected_operation,
                },
            }
            fixtures.append(fixture)

            if pathway == "interface_player_model" and exchange["phase"] == "enter_help":
                exit_objective = "Return to ordinary gameplay without opening a help topic."
                exit_base = copy.deepcopy(base)
                exit_base["previous_decision"] = {
                    "trust": "untrusted_derived_memory",
                    **_previous_decision(exit_objective, exchange),
                }
                exit_context = _interface_context(exit_base, extracted, exit_objective, "navigate")
                exit_variants.append({
                    **fixture,
                    "fixture_id": f"{scenario['name']}--enter_help--resume-objective",
                    "source": {**fixture["source"], "kind": "constructed_objective_variant"},
                    "control_context": exit_base,
                    "interface_context": exit_context,
                    "gold": {
                        "interface_objective": exit_objective,
                        "selected_key": "Q",
                        "operation": "exit",
                    },
                })
    fixtures.extend(exit_variants)
    corpus = {
        "fixture_set_version": 1,
        "purpose": "dedicated_interface_player_evaluation",
        "source_survey_sha256": _hash(survey),
        "production_prompt_path": str(PRODUCTION_PROMPT.relative_to(ROOT)),
        "interface_prompt_path": str(INTERFACE_PROMPT.relative_to(ROOT)),
        "fixture_count": len(fixtures),
        "fixtures": fixtures,
    }
    manifest = {
        "fixture_count": len(fixtures),
        "model_path_fixtures": sum(item["pathway"] == "interface_player_model" for item in fixtures),
        "deterministic_continuations": sum(item["pathway"] == "deterministic_continuation" for item in fixtures),
        "ordinary_fallbacks": sum(item["pathway"] == "ordinary_player_fallback" for item in fixtures),
        "constructed_objective_variants": len(exit_variants),
        "locked_corpus_sha256": _hash(corpus),
        "production_prompt_sha256": hashlib.sha256(PRODUCTION_PROMPT.read_bytes()).hexdigest(),
        "interface_prompt_sha256": hashlib.sha256(INTERFACE_PROMPT.read_bytes()).hexdigest(),
        "model_calls_made": False,
        "review_status": "awaiting_prompt_review",
    }
    DEST.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        DEST / "locked-corpus-v1.json",
        json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    atomic_write_text(
        DEST / "manifest-v1.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
