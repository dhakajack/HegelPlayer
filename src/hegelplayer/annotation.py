"""Sparse, source-linked turn annotation."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .config import GenerationConfig
from .model import ModelError, ModelRoleRunner
from .schemas import ANNOTATION_SCHEMA, SchemaError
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
        degraded = False
        try:
            annotation = self.roles.call(
                "annotation",
                data,
                ANNOTATION_SCHEMA,
                self.generation,
                turn_id=turn.turn_id,
            )
        except (ModelError, SchemaError, OSError, ValueError) as error:
            degraded = True
            annotation = {
                "schema_version": "turn-annotation-v1",
                "location_label": None,
                "mentioned_objects": [],
                "npcs": [],
                "interaction_mode": "uncertain",
                "outcome": "unknown",
                "observations": [],
                "apparent_state_changes": [],
                "hypothesis_relevance": [],
            }
            self.store.append_event(
                "annotation_degraded",
                {"error_type": type(error).__name__, "error": str(error), "fallback": annotation},
                turn_id=turn.turn_id,
            )
        known_ids = {str(item.get("id")) for item in active_hypotheses}
        annotation["hypothesis_relevance"] = [
            item for item in annotation["hypothesis_relevance"] if item["hypothesis_id"] in known_ids
        ]
        self.store.append_event(
            "turn_annotation",
            {"annotation": annotation, "source_output_sha256": turn.output_sha256, "degraded": degraded},
            turn_id=turn.turn_id,
        )
        return annotation
