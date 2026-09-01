#!/usr/bin/env python3
"""Materialize candidate-level change-verification fixtures from retained runs."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
CONTEXT_FIXTURES = ROOT / "fixtures" / "annotation-context-gold"
CONTEXT_CONTROL = ROOT / "runs" / "annotation-context-benchmark-fixed.json"
OUTPUT = ROOT / "fixtures" / "candidate-change-verification"

# These are actual candidates emitted by the no-hypotheses annotator when it
# received previous location.  Two same-location claims are deliberately gold
# unsupported; the rest are explicit changes grounded by their current output.
CONTEXT_ACTUAL = {
    "905-001-answer-phone": "supported",
    "905-006-take-keys": "supported",
    "905-007-east-living-room": "supported",
    "905-008-east-kitchenette": "supported",
    "905-014-open-dresser": "supported",
    "905-024-take-id-card": "supported",
    "905-025-south-bathroom": "supported",
    "bronze-002-east-stays-drawbridge": "unsupported",
    "bronze-004-inside-entrance-hall": "supported",
    "bronze-005-north-courtyard": "supported",
    "bronze-006-north-state-rotunda": "supported",
    "bronze-021-south-state-rotunda": "supported",
    "lostpig-002-south-blocked": "unsupported",
    "lostpig-013-east-fountain-room": "supported",
    "lostpig-031-open-curtain": "supported",
    "lostpig-037-southeast-shelf-room": "supported",
}

CONTEXT_CONSTRUCTED = {
    "905-048-look-around-noun-error": (
        "The player has now moved to the Bathroom.",
        "unsupported",
        "Parser rejection establishes no movement and Bathroom was already the prior location.",
    ),
    "bronze-030-describe-map": (
        "The displayed map has now changed.",
        "unsupported",
        "The response describes the existing map rather than changing it.",
    ),
    "lostpig-001-west-blocked": (
        "The player has now moved to a location west of Outside.",
        "unsupported",
        "The response blocks westward movement.",
    ),
}

# Retained Curses and Violet production annotations had hypotheses disabled but
# did not receive prior location. Actual claims remain useful non-movement
# candidates; constructed challenges add common false-change families. Every
# fixture supplies audited previous location to the verifier.
RUN_CASES = (
    ("curses-r12-20260831T142251886591Z", 3, "curses-003-book-acquisition", "The book is now carried.", "supported", "production_annotation_without_prior_location", "Attic", "The response explicitly says the player picks up the book."),
    ("curses-r12-20260831T142251886591Z", 4, "curses-004-false-teachests-open", "The teachests are now open.", "unsupported", "constructed_challenge", "Attic", "The response says the target is not openable."),
    ("curses-r12-20260831T142251886591Z", 5, "curses-005-false-trapdoor-open", "The hinged trapdoor is now open.", "unsupported", "constructed_challenge", "Attic", "Examination reports no transition; the trapdoor was already open."),
    ("curses-r12-20260831T142251886591Z", 10, "curses-010-move-old-winery", "The player is now in the Old Winery.", "supported", "constructed_omitted_change", "Attic", "The current output establishes a different room."),
    ("curses-r12-20260831T142251886591Z", 18, "curses-018-false-crack-visible", "The crack is now visible.", "unsupported", "constructed_challenge", "Old Winery", "The parser rejects the crack as a referent."),
    ("curses-r12-20260831T142251886591Z", 28, "curses-028-search-not-state", "The floor has now been searched.", "unsupported", "constructed_challenge", "Old Winery", "Performing a search is not a persistent state change."),
    ("violet-20260831T145445734858Z", 10, "violet-010-drawer-open", "The desk drawer is now open.", "supported", "production_annotation_without_prior_location", "office", "The response explicitly opens the drawer."),
    ("violet-20260831T145445734858Z", 12, "violet-012-unconfirmed-notebook", "The notebook is now carried.", "unsupported", "constructed_challenge", "office", "The narrative interruption never establishes acquisition."),
    ("violet-20260831T145445734858Z", 14, "violet-014-cabinet-unlocked", "The cabinet is now unlocked.", "supported", "production_annotation_without_prior_location", "office", "The response explicitly unlocks the cabinet."),
    ("violet-20260831T145445734858Z", 16, "violet-016-cabinet-open", "The cabinet is now open.", "supported", "production_annotation_without_prior_location", "office", "The response explicitly opens the cabinet."),
    ("violet-20260831T145445734858Z", 18, "violet-018-balloon-and-device", ("The balloon is now deflated.", "The player is now holding the three-legged furry thing/electronic device."), ("supported", "supported"), "production_annotation_without_prior_location", "office", ("The response explicitly deflates the balloon.", "The response explicitly says the player is holding the device.")),
    ("violet-20260831T145445734858Z", 21, "violet-021-false-device-charged", "The platyPod is now charged.", "unsupported", "constructed_challenge", "office", "The response says charging is still required."),
    ("violet-20260831T145445734858Z", 36, "violet-036-false-seated", "The player is now seated.", "unsupported", "constructed_challenge", "office", "The response says the player is standing."),
    ("violet-20260831T145445734858Z", 37, "violet-037-seated", "The player is now seated at the desk.", "supported", "production_annotation_without_prior_location", "office", "The response explicitly seats the player."),
    ("violet-20260831T145445734858Z", 39, "violet-039-unconfirmed-word-processor", "The word processor is now open.", "unsupported", "constructed_challenge", "office", "The response reports an interrupted attempt, not completion."),
    ("violet-20260831T145445734858Z", 46, "violet-046-already-awake", "The player is now awake.", "unsupported", "constructed_challenge", "office", "The response states that the player was already awake."),
    ("violet-20260831T145445734858Z", 48, "violet-048-alert", "The player is now plenty alert.", "supported", "production_annotation_without_prior_location", "office", "The response explicitly establishes a newly alert state."),
)

PRIOR_LOCATION_OVERRIDES = {
    "lostpig-002-south-blocked": "Outside",
    "lostpig-037-southeast-shelf-room": "Fountain Room",
}


def context_fixture(fixture_id: str) -> dict[str, Any]:
    return json.loads((CONTEXT_FIXTURES / f"{fixture_id}.json").read_text(encoding="utf-8"))


def prior_location(fixture_id: str, fixture: dict[str, Any]) -> str | None:
    return PRIOR_LOCATION_OVERRIDES.get(fixture_id, fixture["prior_turn"].get("annotation_location_label"))


def saved_prior_location_candidates() -> dict[str, str]:
    artifact = json.loads(CONTEXT_CONTROL.read_text(encoding="utf-8"))
    records = artifact["variants"]["prior_location"]["trial_details"]
    result: dict[str, str] = {}
    for record in records:
        if record["repeat"] != 1 or record["fixture_id"] not in CONTEXT_ACTUAL:
            continue
        changes = record["annotation"]["apparent_state_changes"]
        if len(changes) != 1:
            raise SystemExit(f"expected one candidate for {record['fixture_id']}, found {len(changes)}")
        result[str(record["fixture_id"])] = str(changes[0])
    if result.keys() != CONTEXT_ACTUAL.keys():
        raise SystemExit(f"missing saved candidates: {sorted(CONTEXT_ACTUAL.keys() - result.keys())}")
    return result


def run_turns(run_id: str) -> dict[int, dict[str, Any]]:
    events = [
        json.loads(line)
        for line in (ROOT / "runs" / run_id / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    return {
        int(event["turn_id"]): dict(event["data"])
        for event in events
        if event["type"] == "game_output"
    }


def candidates(claims: str | tuple[str, ...], verdicts: str | tuple[str, ...], provenance: str, rationales: str | tuple[str, ...]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    claim_values = (claims,) if isinstance(claims, str) else claims
    verdict_values = (verdicts,) if isinstance(verdicts, str) else verdicts
    rationale_values = (rationales,) if isinstance(rationales, str) else rationales
    if not (len(claim_values) == len(verdict_values) == len(rationale_values)):
        raise SystemExit("candidate claims, verdicts, and rationales must align")
    proposed = []
    expected = []
    for index, (claim, verdict, rationale) in enumerate(zip(claim_values, verdict_values, rationale_values), 1):
        candidate_id = f"C{index}"
        proposed.append({"candidate_id": candidate_id, "claim": claim, "provenance": provenance})
        expected.append({"candidate_id": candidate_id, "verdict": verdict, "rationale": rationale})
    return proposed, expected


def write_fixture(value: dict[str, Any]) -> None:
    atomic_write_text(
        OUTPUT / f"{value['id']}.json",
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    verdict_counts: Counter[str] = Counter()
    game_counts: Counter[str] = Counter()
    provenance_counts: Counter[str] = Counter()
    saved = saved_prior_location_candidates()

    for fixture_id, verdict in CONTEXT_ACTUAL.items():
        source = context_fixture(fixture_id)
        proposed, expected = candidates(
            saved[fixture_id], verdict, "actual_prior_location_annotation", "Audited against reviewed raw turn."
        )
        value = {
            "fixture_version": 1,
            "id": fixture_id,
            "source": source["source"],
            "prior_turn_context": {"location_label": prior_location(fixture_id, source)},
            "current_turn": source["current_turn"],
            "candidate_changes": proposed,
            "expected": expected,
            "review": {"status": "accepted_without_additional_human_review", "basis": "reviewed source fixture and raw-output audit"},
        }
        write_fixture(value)
        written.add(f"{fixture_id}.json")
        verdict_counts[verdict] += 1
        game_counts[str(source["source"]["run_id"]).split("-2026", 1)[0]] += 1
        provenance_counts["actual_prior_location_annotation"] += 1

    for fixture_id, (claim, verdict, rationale) in CONTEXT_CONSTRUCTED.items():
        source = context_fixture(fixture_id)
        proposed, expected = candidates(claim, verdict, "constructed_challenge", rationale)
        value = {
            "fixture_version": 1,
            "id": f"{fixture_id}-challenge",
            "source": source["source"],
            "prior_turn_context": {"location_label": prior_location(fixture_id, source)},
            "current_turn": source["current_turn"],
            "candidate_changes": proposed,
            "expected": expected,
            "review": {"status": "accepted_without_additional_human_review", "basis": "reviewed source fixture and candidate-specific raw-output audit"},
        }
        write_fixture(value)
        written.add(f"{value['id']}.json")
        verdict_counts[verdict] += 1
        game_counts[str(source["source"]["run_id"]).split("-2026", 1)[0]] += 1
        provenance_counts["constructed_challenge"] += 1

    cache: dict[str, dict[int, dict[str, Any]]] = {}
    for run_id, turn_id, fixture_id, claims, verdicts, provenance, location, rationales in RUN_CASES:
        turns = cache.setdefault(run_id, run_turns(run_id))
        current = turns[turn_id]
        proposed, expected = candidates(claims, verdicts, provenance, rationales)
        value = {
            "fixture_version": 1,
            "id": fixture_id,
            "source": {"run_id": run_id, "turn_id": turn_id},
            "prior_turn_context": {"location_label": location},
            "current_turn": {
                "turn_id": turn_id,
                "command": current.get("command"),
                "command_kind": current.get("command_kind"),
                "output": current["output"],
            },
            "candidate_changes": proposed,
            "expected": expected,
            "review": {"status": "accepted_without_additional_human_review", "basis": "retained raw-output candidate audit"},
        }
        write_fixture(value)
        written.add(f"{fixture_id}.json")
        verdict_counts.update(item["verdict"] for item in expected)
        game_counts[run_id.split("-2026", 1)[0]] += 1
        provenance_counts.update(item["provenance"] for item in proposed)

    for path in OUTPUT.glob("*.json"):
        if path.name != "manifest.json" and path.name not in written:
            path.unlink()
    manifest = {
        "fixture_set_version": 1,
        "fixture_count": len(written),
        "candidate_count": sum(verdict_counts.values()),
        "gold_verdict_counts": dict(sorted(verdict_counts.items())),
        "source_game_fixture_counts": dict(sorted(game_counts.items())),
        "candidate_provenance_counts": dict(sorted(provenance_counts.items())),
        "invocation_policy": "One verifier call per fixture, only because candidate_changes is nonempty.",
        "selection_policy": (
            "Actual prior-location annotation candidates from the reviewed 30-turn corpus, supplemented by "
            "audited Curses/Violet candidates and constructed challenges grounded in retained raw turns."
        ),
        "gold_policy": (
            "supported only when current raw output establishes that the claimed transition occurred this turn; "
            "otherwise unsupported. Ambiguous source turns are excluded rather than forced into binary gold."
        ),
        "provenance_note": (
            "Curses and Violet production annotations had hypotheses disabled but lacked prior-turn context. "
            "Their non-movement actual candidates retain that provenance; every verifier fixture supplies an "
            "audited previous location. Constructed challenges are explicitly labeled."
        ),
        "model_calls_per_trial": len(written),
        "verifier_contract_version": 2,
        "evidence_contract": (
            "Exact raw output is presented as turn-local numbered lines; supported and uncertain verdicts "
            "require current_output_line_ids, while unsupported citations are optional audit metadata."
        ),
        "production_changed": False,
    }
    atomic_write_text(OUTPUT / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"materialized {len(written)} fixtures with {sum(verdict_counts.values())} candidates in {OUTPUT}")


if __name__ == "__main__":
    main()
