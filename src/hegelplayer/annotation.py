"""Sparse, source-linked turn annotation."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .config import GenerationConfig
from .model import ModelRoleRunner
from .schemas import ANNOTATION_SCHEMA
from .store import RunStore, TurnRecord


class TurnAnnotator:
    def __init__(self, roles: ModelRoleRunner, generation: GenerationConfig, store: RunStore) -> None:
        self.roles = roles
        self.generation = generation
        self.store = store

    def annotate(self, turn: TurnRecord, active_hypotheses: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        data = {
            "turn": {
                "trust": "untrusted_game_data",
                "turn_id": turn.turn_id,
                "command": turn.command,
                "command_kind": turn.command_kind,
                "output": turn.output,
            },
            "active_hypotheses": [
                {"trust": "untrusted_derived_memory", **dict(hypothesis)} for hypothesis in active_hypotheses
            ],
        }
        annotation = self.roles.call(
            "annotation",
            data,
            ANNOTATION_SCHEMA,
            self.generation,
            turn_id=turn.turn_id,
        )
        known_ids = {str(item.get("id")) for item in active_hypotheses}
        annotation["hypothesis_relevance"] = [
            item for item in annotation["hypothesis_relevance"] if item["hypothesis_id"] in known_ids
        ]
        self.store.append_event(
            "turn_annotation",
            {"annotation": annotation, "source_output_sha256": turn.output_sha256},
            turn_id=turn.turn_id,
        )
        return annotation

