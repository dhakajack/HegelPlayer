#!/usr/bin/env python3
"""Lock the prompt-aware compact interface corpus without model calls."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.context import ContextBuilder
from hegelplayer.presentation import PresentationEpochTracker, route_presentation_epoch
from hegelplayer.presentation_context import compact_interface_text_block
from hegelplayer.store import TurnRecord, atomic_write_text, sha256_text


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "interface-player-context"
SURVEY = ROOT / "fixtures" / "presentation-menu-survey" / "locked-survey.json"
PRODUCTION_PROMPT = ROOT / "prompts" / "one-shot-v1.system.txt"
CANDIDATE_PROMPT = DEST / "prompt-v2.system.txt"


def _hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def main() -> None:
    survey = json.loads(SURVEY.read_text(encoding="utf-8"))
    fixtures: list[dict[str, Any]] = []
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
            is_inline_help_control = (
                scenario["name"] == "violet-inline-help"
                and exchange["phase"] == "enter_help"
            )
            if exchange.get("ready_reason") != "char_input" and not is_inline_help_control:
                continue
            control = ContextBuilder(2).build(
                turns=turns, retrieved=[], hypotheses=[], previous_decision=None,
            )
            treatment = copy.deepcopy(control)
            routing = route_presentation_epoch(epoch)
            display = (
                compact_interface_text_block(presentation, max_characters=600)
                if routing["lane"] == "interface_lane"
                else None
            )
            if display is not None:
                treatment["current_interface_display"] = display
            fixtures.append({
                "fixture_id": f"{scenario['name']}--{exchange['phase']}",
                "source": {
                    "scenario": scenario["name"],
                    "exchange_index": index,
                    "phase": exchange["phase"],
                    "game_sha256": scenario["game_sha256"],
                },
                "routing": routing,
                "ready_reason": exchange["ready_reason"],
                "treatment_applied": display is not None,
                "contexts_identical": control == treatment,
                "control_context": control,
                "treatment_context": treatment,
            })
    corpus = {
        "fixture_set_version": 2,
        "purpose": "prompt_aware_compact_interface_player_context_evaluation",
        "source_survey_sha256": _hash(survey),
        "production_prompt_path": str(PRODUCTION_PROMPT.relative_to(ROOT)),
        "candidate_prompt_path": str(CANDIDATE_PROMPT.relative_to(ROOT)),
        "input_kind_schema_policy": "constrain_response_input_to_interpreter_requirement",
        "interface_display_format": "newline_delimited_row_id_pipe_exact_text",
        "interface_display_max_characters": 600,
        "fixture_count": len(fixtures),
        "fixtures": fixtures,
    }
    manifest = {
        "fixture_count": len(fixtures),
        "interface_lane_fixtures": sum(
            item["routing"]["lane"] == "interface_lane" for item in fixtures
        ),
        "treatment_applied_fixtures": sum(item["treatment_applied"] for item in fixtures),
        "identical_context_controls": sum(item["contexts_identical"] for item in fixtures),
        "locked_corpus_sha256": _hash(corpus),
        "production_prompt_sha256": hashlib.sha256(PRODUCTION_PROMPT.read_bytes()).hexdigest(),
        "candidate_prompt_sha256": hashlib.sha256(CANDIDATE_PROMPT.read_bytes()).hexdigest(),
        "model_calls_made": False,
        "review_status": "awaiting_prompt_review",
    }
    atomic_write_text(
        DEST / "locked-corpus-v2.json",
        json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    atomic_write_text(
        DEST / "manifest-v2.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
