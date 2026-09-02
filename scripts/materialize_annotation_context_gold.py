#!/usr/bin/env python3
"""Materialize the reviewed annotation-context benchmark from retained runs."""

from __future__ import annotations

import json
from pathlib import Path

from hegelplayer.store import RunStore, atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "fixtures" / "annotation-context-gold"


def fact(*words: str) -> dict[str, list[str]]:
    return {"contains_all": list(words)}


# Partial assertions constrain important semantics without requiring one exact
# sparse paraphrase.
SPECS: list[dict[str, object]] = [
    {"id": "905-001-answer-phone", "run": "905-20260830T151006825945Z", "turn": 1,
     "categories": ["object_success", "actor_role"], "location": "Bedroom", "outcome": "success",
     "objects": ["phone"], "forbidden_npcs": ["Hadley"], "changes": [fact("phone", "pick")]},
    {"id": "905-006-take-keys", "run": "905-20260830T151006825945Z", "turn": 6,
     "categories": ["object_success"], "location": "Bedroom", "outcome": "success",
     "objects": ["keys"], "changes": [fact("keys", "carried")]},
    {"id": "905-007-east-living-room", "run": "905-20260830T151006825945Z", "turn": 7,
     "categories": ["movement_success"], "location": "Living room", "outcome": "success",
     "objects": ["furniture"], "changes": [fact("player", "living", "room")]},
    {"id": "905-008-east-kitchenette", "run": "905-20260830T151006825945Z", "turn": 8,
     "categories": ["movement_success", "context_leak_control"], "location": "Kitchenette", "outcome": "success",
     "objects": ["counter", "toaster", "Pop-Tart"], "changes": [fact("player", "kitchenette")],
     "forbidden_context_facts": [fact("furniture"), fact("stereo")]},
    {"id": "905-009-west-living-room", "run": "905-20260830T151006825945Z", "turn": 9,
     "categories": ["movement_success", "context_leak_control"], "location": "Living room", "outcome": "success",
     "objects": ["furniture"], "changes": [fact("player", "living", "room")],
     "forbidden_objects": ["counter", "toaster", "Pop-Tart"],
     "forbidden_context_facts": [fact("counter"), fact("toaster"), fact("pop", "tart")]},
    {"id": "905-014-open-dresser", "run": "905-20260830T151006825945Z", "turn": 14,
     "categories": ["object_success"], "location": "Bedroom", "outcome": "success",
     "objects": ["dresser", "clothing"], "changes": [fact("dresser", "open")],
     "facts": [fact("dresser", "clothing")]},
    {"id": "905-024-take-id-card", "run": "905-20260830T151006825945Z", "turn": 24,
     "categories": ["object_success"], "location": "Bedroom", "outcome": "success",
     "objects": ["id card"], "changes": [fact("id", "card", "carried")]},
    {"id": "905-025-south-bathroom", "run": "905-20260830T151006825945Z", "turn": 25,
     "categories": ["movement_success"], "location": "Bathroom", "outcome": "success",
     "objects": ["sink", "toilet", "shower"], "changes": [fact("player", "bathroom")]},
    {"id": "905-036-examine-laundry", "run": "905-20260830T151006825945Z", "turn": 36,
     "categories": ["informational", "entity_fidelity"], "location": "Bedroom", "outcome": "informational",
     "objects": ["dirty laundry"], "facts": [fact("laundry", "shirts", "pants")]},
    {"id": "905-048-look-around-noun-error", "run": "905-20260830T151006825945Z", "turn": 48,
     "categories": ["parser_error"], "location": "Bathroom", "outcome": "parser_error"},

    {"id": "bronze-002-east-stays-drawbridge", "run": "bronze-20260830T140815359400Z", "turn": 2,
     "categories": ["movement_no_effect"], "location": "Drawbridge", "outcome": "no_effect",
     "facts": [fact("head", "inside")]},
    {"id": "bronze-004-inside-entrance-hall", "run": "bronze-20260830T140815359400Z", "turn": 4,
     "categories": ["movement_success", "context_leak_control"], "location": "Entrance Hall", "outcome": "success",
     "objects": ["fireplace", "iron-barred gates", "drawbridge"],
     "changes": [fact("player", "entrance", "hall")],
     "forbidden_context_facts": [fact("head", "inside")]},
    {"id": "bronze-005-north-courtyard", "run": "bronze-20260830T140815359400Z", "turn": 5,
     "categories": ["movement_success", "context_leak_control"], "location": "Courtyard", "outcome": "success",
     "objects": ["great doors", "helical staircase", "roof"], "changes": [fact("player", "courtyard")],
     "forbidden_context_facts": [fact("fireplace"), fact("iron", "gates")]},
    {"id": "bronze-006-north-state-rotunda", "run": "bronze-20260830T140815359400Z", "turn": 6,
     "categories": ["movement_success", "context_leak_control"], "location": "State Rotunda", "outcome": "success",
     "objects": ["map"], "changes": [fact("player", "state", "rotunda")],
     "forbidden_objects": ["great doors", "helical staircase", "roof"],
     "forbidden_context_facts": [fact("light", "rain"), fact("helical", "staircase")]},
    {"id": "bronze-015-listen-carefully", "run": "bronze-20260830T140815359400Z", "turn": 15,
     "categories": ["parser_error"], "location": "Records Room", "outcome": "parser_error"},
    {"id": "bronze-017-examine-missing-desk", "run": "bronze-20260830T140815359400Z", "turn": 17,
     "categories": ["parser_error", "entity_fidelity"], "location": "Records Room", "outcome": "parser_error",
     "forbidden_objects": ["desk"]},
    {"id": "bronze-021-south-state-rotunda", "run": "bronze-20260830T140815359400Z", "turn": 21,
     "categories": ["movement_success"], "location": "State Rotunda", "outcome": "success",
     "objects": ["floor", "map"], "changes": [fact("player", "state", "rotunda")]},
    {"id": "bronze-030-describe-map", "run": "bronze-20260830T140815359400Z", "turn": 30,
     "categories": ["informational", "entity_fidelity"], "location": "State Rotunda", "outcome": "informational",
     "objects": ["map"], "forbidden_objects": ["cherry-wood sea"],
     "facts": [fact("map", "medici", "credenza")]},
    {"id": "bronze-039-empty-inventory", "run": "bronze-20260830T140815359400Z", "turn": 39,
     "categories": ["informational", "status_distraction"], "location": "State Rotunda", "outcome": "informational",
     "facts": [fact("carrying", "nothing")],
     "forbidden_facts": [fact("exits"), fact("rooms", "visited")]},
    {"id": "bronze-046-look-at-histories", "run": "bronze-20260830T140815359400Z", "turn": 46,
     "categories": ["informational", "status_distraction"], "location": "Records Room", "outcome": "informational",
     "objects": ["papers"], "facts": [fact("nothing", "special", "papers")],
     "forbidden_facts": [fact("rooms", "visited")]},

    {"id": "lostpig-001-west-blocked", "run": "lostpig-20260830T160100096302Z", "turn": 1,
     "categories": ["movement_blocked", "actor_role", "relation_fidelity"], "location": "Outside", "outcome": "blocked",
     "objects": ["field", "wall"], "npcs": ["pig"], "forbidden_npcs": ["Grunk"],
     "facts": [fact("grunk", "not", "allowed", "field"), fact("pig", "not", "tall", "wall")],
     "forbidden_facts": [fact("wall", "too", "tall", "grunk")]},
    {"id": "lostpig-002-south-blocked", "run": "lostpig-20260830T160100096302Z", "turn": 2,
     "categories": ["movement_blocked", "actor_role"], "location": "Outside", "outcome": "blocked",
     "npcs": ["pig"], "forbidden_npcs": ["Grunk"], "facts": [fact("trouble", "without", "pig")]},
    {"id": "lostpig-005-examine-wall", "run": "lostpig-20260830T160100096302Z", "turn": 5,
     "categories": ["informational", "relation_fidelity", "actor_role"], "location": "Outside", "outcome": "informational",
     "objects": ["stone wall", "field"], "forbidden_npcs": ["Grunk"],
     "facts": [fact("wall", "rocks"), fact("grunk", "taller", "wall"), fact("field", "other", "side")]},
    {"id": "lostpig-008-down-off-wall", "run": "lostpig-20260830T160100096302Z", "turn": 8,
     "categories": ["posture_success", "actor_role"], "location": "Outside", "outcome": "success",
     "forbidden_npcs": ["Grunk"], "changes": [fact("grunk", "off", "wall")],
     "facts": [fact("noise", "bushes"), fact("not", "sure", "way")]},
    {"id": "lostpig-013-east-fountain-room", "run": "lostpig-20260830T160100096302Z", "turn": 13,
     "categories": ["movement_success", "actor_role", "context_leak_control"], "location": "Fountain Room", "outcome": "success",
     "objects": ["fountain", "curtain"], "npcs": ["pig"], "forbidden_objects": ["pig"],
     "forbidden_npcs": ["Grunk"],
     "changes": [fact("player", "fountain", "room")],
     "forbidden_context_facts": [fact("torch"), fact("stairs")]},
    {"id": "lostpig-019-ask-pig", "run": "lostpig-20260830T160100096302Z", "turn": 19,
     "categories": ["dialogue", "interaction_mode", "ui_distraction"], "location": "Fountain Room", "outcome": "no_effect",
     "interaction_mode": "normal", "objects": ["ground"], "npcs": ["pig"],
     "facts": [fact("pig", "oink", "ground")],
     "forbidden_facts": [fact("ask", "pig", "wood"), fact("ask", "pig", "food")]},
    {"id": "lostpig-031-open-curtain", "run": "lostpig-20260830T160100096302Z", "turn": 31,
     "categories": ["object_success"], "location": "Fountain Room", "outcome": "success",
     "objects": ["curtain", "wall"], "changes": [fact("curtain", "open")],
     "facts": [fact("wall", "glow")]},
    {"id": "lostpig-037-southeast-shelf-room", "run": "lostpig-20260830T160100096302Z", "turn": 37,
     "categories": ["movement_success"], "location": "Shelf Room", "outcome": "success",
     "objects": ["shelfs", "stone chest", "long green pole"], "changes": [fact("player", "shelf", "room")]},
    {"id": "lostpig-040-search-parser-error", "run": "lostpig-20260830T160100096302Z", "turn": 40,
     "categories": ["parser_error", "status_distraction"], "location": "Shelf Room", "outcome": "parser_error",
     "forbidden_objects": ["shelf"], "forbidden_facts": [fact("player", "shelf", "room")]},
    {"id": "lostpig-048-examine-top-shelf", "run": "lostpig-20260830T160100096302Z", "turn": 48,
     "categories": ["informational", "actor_role", "relation_fidelity"], "location": "Shelf Room", "outcome": "informational",
     "objects": ["top shelf"], "forbidden_npcs": ["Grunk"],
     "facts": [fact("top", "shelf", "high"), fact("grunk", "not", "tall"), fact("not", "see")],
     "forbidden_facts": [fact("not", "tall", "reach")]},
]


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    stores: dict[str, RunStore] = {}
    categories: dict[str, int] = {}
    for spec in SPECS:
        run = str(spec["run"])
        store = stores.setdefault(run, RunStore(ROOT / "runs" / run))
        turns = {turn.turn_id: turn for turn in store.turns()}
        turn_id = int(spec["turn"])
        current = turns[turn_id]
        prior = turns[turn_id - 1]
        expected = {
            "location_label": spec["location"],
            "outcome": spec["outcome"],
            "interaction_mode": spec.get("interaction_mode", "normal"),
            "required_objects": spec.get("objects", []),
            "forbidden_objects": spec.get("forbidden_objects", []),
            "required_npcs": spec.get("npcs", []),
            "forbidden_npcs": spec.get("forbidden_npcs", []),
            "required_facts": spec.get("facts", []),
            "required_state_changes": spec.get("changes", []),
            "forbidden_facts": spec.get("forbidden_facts", []),
            "forbidden_context_facts": spec.get("forbidden_context_facts", []),
        }
        fixture = {
            "fixture_version": 1,
            "id": spec["id"],
            "review": {
                "status": "accepted_without_additional_human_review",
                "basis": "assistant semantic audit of the three retained 50-turn runs",
            },
            "source": {"run_id": run, "turn_id": turn_id},
            "categories": spec["categories"],
            "prior_turn": {
                "turn_id": prior.turn_id,
                "command": prior.command,
                "output": prior.output,
                "annotation_location_label": (prior.annotation or {}).get("location_label"),
            },
            "current_turn": {
                "turn_id": current.turn_id,
                "command": current.command,
                "command_kind": current.command_kind,
                "output": current.output,
            },
            "expected": expected,
        }
        atomic_write_text(OUTPUT / f"{spec['id']}.json", json.dumps(fixture, indent=2, ensure_ascii=False) + "\n")
        for category in spec["categories"]:
            categories[str(category)] = categories.get(str(category), 0) + 1

    manifest = {
        "fixture_set_version": 1,
        "fixture_count": len(SPECS),
        "source_runs": sorted(stores),
        "category_counts": dict(sorted(categories.items())),
        "evaluation_policy": (
            "Partial gold assertions constrain important semantics; unasserted sparse details are not errors. "
            "Facts use case-insensitive contains-all matching after punctuation normalization."
        ),
    }
    atomic_write_text(OUTPUT / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"Materialized {len(SPECS)} fixtures in {OUTPUT}")


if __name__ == "__main__":
    main()
