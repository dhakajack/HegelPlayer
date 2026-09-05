#!/usr/bin/env python3
"""Lock the gameplay-lane presentation status annotation corpus."""

from __future__ import annotations

from collections import Counter
import copy, hashlib, json
from pathlib import Path

from hegelplayer.presentation_annotation import extract_deterministic_presentation_counters
from hegelplayer.store import atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "fixtures/presentation-annotation-gold/locked-corpus-v4.json"
DEST = ROOT / "fixtures/presentation-status-annotation"
OUTPUT = DEST / "locked-corpus-v1.json"
PROMPT = DEST / "prompt-v1.system.txt"
MANIFEST = DEST / "manifest-v1.json"

def _hash(value: object) -> str:
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    return hashlib.sha256(raw.encode()).hexdigest()

def main() -> None:
    source=json.loads(SOURCE.read_text())
    fixtures=[]
    for original in source["fixtures"]:
        context=original["input"]["untrusted_game_context"]
        if context["epoch_metadata"]["classification"] != "gameplay_candidate":
            continue
        fixture=copy.deepcopy(original)
        fixture["input"]["application_control"]["task"]="extract_gameplay_status_and_spatial_evidence"
        projection=context["current_nonbuffer_window_display"]
        fixture["input"]["untrusted_game_context"]["deterministic_display_fields"] = (
            extract_deterministic_presentation_counters(projection)
        )
        for window in fixture["gold"]["windows"]:
            window["expected_cues"]=[
                cue for cue in window["expected_cues"]
                if cue["kind"] in {"displayed_location_candidate","displayed_spatial_direction"}
            ]
            for key in ("content_domain","accepted_content_domains"):
                window.pop(key,None)
        fixture["gold"].pop("menu_state",None)
        fixture["gold"].pop("accepted_menu_states",None)
        fixture["gold"].pop("expected_deterministic_cues",None)
        fixtures.append(fixture)
    corpus={
        "fixture_set_version":1,
        "annotation_contract_version":"presentation-status-annotation-v1",
        "derived_from_locked_corpus_sha256":_hash(source),
        "fixtures":fixtures,
    }
    prompt=PROMPT.read_text()
    manifest={
        "fixture_count":len(fixtures),
        "locked_corpus_sha256":_hash(corpus),
        "derived_from_locked_corpus_sha256":_hash(source),
        "prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),
        "gold_cue_counts":dict(sorted(Counter(
            cue["kind"] for f in fixtures for w in f["gold"]["windows"]
            for cue in w["expected_cues"]
        ).items())),
        "model_calls_made":False,
        "review_status":"locked_for_model_calls",
        "production_changed":False,
    }
    DEST.mkdir(parents=True,exist_ok=True)
    atomic_write_text(OUTPUT,json.dumps(corpus,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    atomic_write_text(MANIFEST,json.dumps(manifest,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    print(json.dumps(manifest,indent=2,sort_keys=True))

if __name__=="__main__": main()
