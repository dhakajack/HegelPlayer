#!/usr/bin/env python3
"""Lock paired player-decision contexts for current presentation evaluation."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.context import ContextBuilder, build_current_presentation_context
from hegelplayer.presentation import PresentationEpochTracker
from hegelplayer.store import TurnRecord, atomic_write_text, sha256_text


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "current-presentation-decisions"
RUN_TURNS = (0, 2, 6, 12, 18, 24, 30, 40, 50, 59)
RUN_IDS = (
    "bronze-20260903T161634053582Z",
    "violet-20260903T172451162493Z",
    "hoosegow-20260902T164218760112Z",
    "stew-20260903T111427599592Z",
)
SURVEY_SELECTIONS = {
    "anchor-startup-and-help-menu": (5, 6),
    "savoir-faire-help-menu": (2,),
    "hoosegow-help-menu": (3, 4),
    "stew-help-menu": (2,),
    "rover-help-menu": (4,),
    "violet-inline-help": (3,),
}


def _hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _run_fixtures() -> list[dict[str, Any]]:
    fixtures = []
    for run_id in RUN_IDS:
        events = [
            json.loads(line)
            for line in (ROOT / "runs" / run_id / "events.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        outputs = {
            event["turn_id"]: event["data"]
            for event in events if event.get("type") == "game_output"
        }
        epochs = {
            event["turn_id"]: event.get("data", {}).get("epoch")
            for event in events if event.get("type") == "presentation_epoch_observed"
        }
        calls = {
            event["turn_id"]: event["data"]
            for event in events
            if event.get("type") == "model_call_completed"
            and event.get("data", {}).get("role") == "one-shot"
            and event.get("data", {}).get("attempt") == 1
        }
        for turn_id in RUN_TURNS:
            call = calls[turn_id]
            presentation = outputs[turn_id].get("presentation")
            if not isinstance(presentation, Mapping):
                raise ValueError(f"{run_id} turn {turn_id} has no presentation")
            control = copy.deepcopy(call["input"])
            treatment = copy.deepcopy(control)
            treatment["current_presentation"] = build_current_presentation_context(
                presentation,
                epochs.get(turn_id),
                max_characters=1000,
            )
            fixtures.append({
                "fixture_id": f"run--{run_id}--turn-{turn_id:03d}",
                "source": {"kind": "recorded_run", "run_id": run_id, "turn_id": turn_id},
                "control_context": control,
                "treatment_context": treatment,
                "recorded_decision": call.get("parsed_response"),
            })
    return fixtures


def _survey_fixtures() -> list[dict[str, Any]]:
    survey = json.loads(
        (ROOT / "fixtures" / "presentation-menu-survey" / "locked-survey.json")
        .read_text(encoding="utf-8")
    )
    fixtures = []
    for scenario in survey["scenarios"]:
        name = scenario["name"]
        selected = SURVEY_SELECTIONS.get(name, ())
        if not selected:
            continue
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
            if index not in selected:
                continue
            control = ContextBuilder(2).build(
                turns=turns, retrieved=[], hypotheses=[], previous_decision=None,
            )
            treatment = ContextBuilder(2, presentation_mode="current").build(
                turns=turns, retrieved=[], hypotheses=[], previous_decision=None,
                presentation_epoch=epoch,
            )
            fixtures.append({
                "fixture_id": f"survey--{name}--{exchange['phase']}",
                "source": {
                    "kind": "locked_menu_survey",
                    "scenario": name,
                    "exchange_index": index,
                    "phase": exchange["phase"],
                },
                "control_context": control,
                "treatment_context": treatment,
                "recorded_decision": None,
            })
    return fixtures


def main() -> None:
    fixtures = _run_fixtures() + _survey_fixtures()
    document = {
        "fixture_set_version": 1,
        "purpose": "paired_current_presentation_player_decision_evaluation",
        "player_prompt": "prompts/one-shot-v1.system.txt",
        "current_presentation_max_characters": 1000,
        "fixture_count": len(fixtures),
        "fixtures": fixtures,
    }
    manifest = {
        "fixture_count": len(fixtures),
        "recorded_run_fixtures": sum(item["source"]["kind"] == "recorded_run" for item in fixtures),
        "menu_survey_fixtures": sum(item["source"]["kind"] == "locked_menu_survey" for item in fixtures),
        "locked_corpus_sha256": _hash(document),
        "prompt_sha256": hashlib.sha256(
            (ROOT / "prompts" / "one-shot-v1.system.txt").read_bytes()
        ).hexdigest(),
        "model_calls_made": False,
        "review_status": "locked_for_paired_calls",
    }
    DEST.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        DEST / "locked-corpus-v1.json",
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    atomic_write_text(
        DEST / "manifest-v1.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
