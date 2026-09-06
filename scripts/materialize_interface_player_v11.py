#!/usr/bin/env python3
"""Lock the objective-owned interface-player v1.1 corpus without model calls."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "fixtures" / "interface-player"
SOURCE = DEST / "locked-corpus-v1.json"
PRODUCTION_PROMPT = ROOT / "prompts" / "one-shot-v1.system.txt"
INTERFACE_PROMPT = DEST / "INTERFACE-PLAYER-v1.1.system.txt"


def _hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    fixtures = copy.deepcopy(source["fixtures"])
    for fixture in fixtures:
        session = fixture["interface_context"]["interface_session"]
        continued = session.get("continued_objective")
        entry = session.get("entry_intent")
        objective = continued or entry
        if not objective:
            raise ValueError(f"{fixture['fixture_id']} has no current objective")
        fixture["interface_context"]["interface_session"] = {
            "current_objective": {
                "statement": objective,
                "source": "persisted_objective" if continued else "entry_intent",
                "authority": "application_selected_interface_task",
            },
            "last_operation": session.get("last_operation"),
        }
        operation = fixture["gold"].get("operation")
        if operation == "continue":
            operation = "start_or_continue"
        fixture["gold"]["operation"] = operation
        fixture["gold"].pop("interface_objective", None)
        fixture["gold"]["objective_relation"] = (
            "advances_objective" if operation == "move_selection" else "completes_objective"
            if operation is not None else None
        )
    corpus = {
        "fixture_set_version": "1.1",
        "purpose": "application_owned_objective_interface_player_evaluation",
        "source_corpus_sha256": _hash(source),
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
        "constructed_objective_variants": sum(
            item["source"]["kind"] == "constructed_objective_variant" for item in fixtures
        ),
        "source_corpus_sha256": _hash(source),
        "locked_corpus_sha256": _hash(corpus),
        "production_prompt_sha256": hashlib.sha256(PRODUCTION_PROMPT.read_bytes()).hexdigest(),
        "interface_prompt_sha256": hashlib.sha256(INTERFACE_PROMPT.read_bytes()).hexdigest(),
        "model_calls_made": False,
        "review_status": "awaiting_prompt_review",
    }
    atomic_write_text(
        DEST / "locked-corpus-v1.1.json",
        json.dumps(corpus, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    atomic_write_text(
        DEST / "manifest-v1.1.json",
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
