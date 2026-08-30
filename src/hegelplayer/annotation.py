"""Sparse, source-linked turn annotation."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .config import GenerationConfig
from .model import ModelError, ModelRoleRunner
from .schemas import ANNOTATION_SCHEMA, HYPOTHESIS_FREE_ANNOTATION_SCHEMA, SchemaError
from .store import RunStore, TurnRecord


class TurnAnnotator:
    def __init__(
        self,
        roles: ModelRoleRunner,
        generation: GenerationConfig,
        store: RunStore,
        *,
        hypotheses_enabled: bool = True,
    ) -> None:
        self.roles = roles
        self.generation = generation
        self.store = store
        self.hypotheses_enabled = hypotheses_enabled

    def annotate(self, turn: TurnRecord, active_hypotheses: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        data: dict[str, Any] = {
            "turn": {
                "trust": "untrusted_game_data",
                "turn_id": turn.turn_id,
                "command": turn.command,
                "command_kind": turn.command_kind,
                "output": turn.output,
            },
        }
        if self.hypotheses_enabled:
            data["active_hypotheses"] = [
                {"trust": "untrusted_derived_memory", **dict(hypothesis)} for hypothesis in active_hypotheses
            ]
        schema = ANNOTATION_SCHEMA if self.hypotheses_enabled else HYPOTHESIS_FREE_ANNOTATION_SCHEMA
        version = "v1" if self.hypotheses_enabled else "v2"
        degraded = False
        try:
            annotation = self.roles.call(
                "annotation",
                data,
                schema,
                self.generation,
                turn_id=turn.turn_id,
                version=version,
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
            }
            if self.hypotheses_enabled:
                annotation["hypothesis_relevance"] = []
            self.store.append_event(
                "annotation_degraded",
                {"error_type": type(error).__name__, "error": str(error), "fallback": annotation},
                turn_id=turn.turn_id,
            )
        if self.hypotheses_enabled:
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
