"""Sparse, source-linked turn annotation."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from .config import GenerationConfig
from .model import ModelError, ModelRoleRunner
from .schemas import (
    ANNOTATION_SCHEMA,
    CANDIDATE_CHANGE_VERIFICATION_SCHEMA,
    HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
    SchemaError,
)
from .store import RunStore, TurnRecord
from .remglk import window_context_for_annotation


class TurnAnnotator:
    def __init__(
        self,
        roles: ModelRoleRunner,
        generation: GenerationConfig,
        store: RunStore,
        *,
        hypotheses_enabled: bool = True,
        window_context_enabled: bool = False,
    ) -> None:
        self.roles = roles
        self.generation = generation
        self.store = store
        self.hypotheses_enabled = hypotheses_enabled
        self.window_context_enabled = window_context_enabled

    def annotate(
        self,
        turn: TurnRecord,
        active_hypotheses: Sequence[Mapping[str, Any]],
        *,
        prior_turn_available: bool = False,
        prior_location_label: str | None = None,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "turn": {
                "trust": "untrusted_game_data",
                "turn_id": turn.turn_id,
                "command": turn.command,
                "command_kind": turn.command_kind,
                "output": turn.output,
            },
        }
        if self.window_context_enabled and turn.presentation is not None:
            data["window_context"] = window_context_for_annotation(turn.presentation)
        if self.hypotheses_enabled:
            data["active_hypotheses"] = [
                {"trust": "untrusted_derived_memory", **dict(hypothesis)} for hypothesis in active_hypotheses
            ]
        elif prior_turn_available:
            data["prior_turn_context"] = {
                "trust": "untrusted_prior_turn_context",
                "location_label": prior_location_label,
            }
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


class CandidateChangeVerifier:
    """Conditionally verify annotator-proposed changes without rewriting raw annotation evidence."""

    def __init__(
        self,
        roles: ModelRoleRunner,
        generation: GenerationConfig,
        store: RunStore,
        *,
        enabled: bool = True,
    ) -> None:
        self.roles = roles
        self.generation = replace(generation, max_tokens=min(generation.max_tokens, 420))
        self.store = store
        self.enabled = enabled

    def verify(
        self,
        turn: TurnRecord,
        annotation: Mapping[str, Any],
        *,
        prior_location_label: str | None,
    ) -> dict[str, Any]:
        effective = dict(annotation)
        changes = [str(item) for item in annotation.get("apparent_state_changes", []) if str(item).strip()]
        if not self.enabled or not changes:
            return effective
        candidates = [
            {
                "trust": "untrusted_candidate_change",
                "candidate_id": f"C{index}",
                "claim": claim,
            }
            for index, claim in enumerate(changes, 1)
        ]
        data = {
            "current_turn": {
                "trust": "untrusted_game_data",
                "turn_id": turn.turn_id,
                "command": turn.command,
                "command_kind": turn.command_kind,
                "output_lines": numbered_output_lines(turn.output),
            },
            "prior_turn_context": {
                "trust": "untrusted_prior_turn_context",
                "location_label": prior_location_label,
            },
            "candidate_changes": candidates,
        }
        try:
            result = self.roles.call(
                "candidate-change-verifier",
                data,
                CANDIDATE_CHANGE_VERIFICATION_SCHEMA,
                self.generation,
                turn_id=turn.turn_id,
            )
            verdicts = [dict(item) for item in result["verdicts"]]
            supported = [
                candidate["claim"]
                for candidate, verdict in zip(candidates, verdicts, strict=True)
                if verdict["verdict"] == "supported"
            ]
            effective["apparent_state_changes"] = supported
            self.store.append_event(
                "candidate_change_verification",
                {
                    "status": "verified",
                    "source_output_sha256": turn.output_sha256,
                    "candidates": candidates,
                    "verdicts": verdicts,
                    "supported_state_changes": supported,
                    "effective_annotation": effective,
                },
                turn_id=turn.turn_id,
            )
        except (ModelError, SchemaError, OSError, ValueError) as error:
            effective["apparent_state_changes"] = []
            self.store.append_event(
                "candidate_change_verification_degraded",
                {
                    "status": "unavailable",
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "source_output_sha256": turn.output_sha256,
                    "candidates": candidates,
                    "supported_state_changes": [],
                    "effective_annotation": effective,
                },
                turn_id=turn.turn_id,
            )
        return effective


def numbered_output_lines(output: str) -> list[dict[str, str]]:
    """Expose exact current-output lines with stable turn-local identifiers."""
    return [
        {"line_id": f"L{index}", "text": line}
        for index, line in enumerate(output.splitlines(), 1)
    ]
