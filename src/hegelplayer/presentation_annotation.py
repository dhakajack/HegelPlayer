"""Narrow, separately validated contract for shadow presentation annotation."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .remglk import project_presentation
from .schemas import SchemaError, strict_schema, validate


WINDOW_ROLES = [
    "status", "help_or_information", "menu", "map", "compass",
    "player_status", "other", "uncertain",
]
CUE_KINDS = [
    "displayed_location_candidate", "score", "moves_or_turns", "time",
    "help_or_information_state", "input_or_menu_state", "explicit_direction",
]


PRESENTATION_ANNOTATION_SCHEMA = strict_schema(
    "presentation_annotation_v1",
    {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {"type": "string", "const": "presentation-annotation-v1"},
            "windows": {
                "type": "array",
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "window_id": {"type": "integer"},
                        "primary_window_role": {"type": "string", "enum": WINDOW_ROLES},
                        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                        "cues": {
                            "type": "array",
                            "maxItems": 12,
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "kind": {"type": "string", "enum": CUE_KINDS},
                                    "value": {"type": "string", "minLength": 1, "maxLength": 160},
                                    "source_row_ids": {
                                        "type": "array", "minItems": 1, "maxItems": 4,
                                        "uniqueItems": True,
                                        "items": {"type": "string", "pattern": "^W[0-9]+R[1-9][0-9]*$"},
                                    },
                                },
                                "required": ["kind", "value", "source_row_ids"],
                            },
                        },
                    },
                    "required": ["window_id", "primary_window_role", "confidence", "cues"],
                },
            },
        },
        "required": ["schema_version", "windows"],
    },
)


def bounded_nonbuffer_projection(
    presentation: Mapping[str, Any], *, max_characters: int = 2000
) -> dict[str, Any]:
    """Return complete source rows up to a deterministic text budget."""
    if max_characters < 0:
        raise ValueError("max_characters must not be negative")
    projected = project_presentation(presentation)
    windows = []
    used = 0
    omitted = 0
    exhausted = False
    for window in projected["windows"]:
        if window["type"] == "buffer":
            continue
        copied = {key: value for key, value in window.items() if key != "rows"}
        rows = []
        for row in window["rows"]:
            cost = len(row["text"])
            if exhausted or used + cost > max_characters:
                omitted += 1
                exhausted = True
                continue
            rows.append(dict(row))
            used += cost
        copied["rows"] = rows
        windows.append(copied)
    return {
        "evidence_kind": "bounded_current_nonbuffer_projection",
        "source_evidence": "exact_game_display_rows",
        "semantic_roles": "unassigned",
        "max_characters": max_characters,
        "characters_included": used,
        "truncated": omitted > 0,
        "omitted_rows": omitted,
        "windows": windows,
    }


def presentation_annotation_input(
    *,
    projection: Mapping[str, Any],
    epoch: Mapping[str, Any],
    command: str | None,
    command_kind: str | None,
    buffer_output: str,
    effective_annotation: Mapping[str, Any] | None,
    preceding_presentation_summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "application_control": {
            "task": "classify_current_nonbuffer_presentation",
            "epoch_metadata_is": "provisional_structural_context_not_semantic_truth",
        },
        "untrusted_game_context": {
            "current_nonbuffer_projection": dict(projection),
            "epoch_metadata": {
                key: epoch.get(key)
                for key in (
                    "epoch_id", "classification", "signature_sha256", "transition",
                    "transition_reasons", "resumed_from_epoch_id",
                    "requires_fresh_location_agreement",
                )
            },
            "submitted_input": {"kind": command_kind, "text": command},
            "current_buffer_output": buffer_output,
            "effective_turn_annotation": (
                {"trust": "derived_context_without_presentation_authority", **dict(effective_annotation)}
                if isinstance(effective_annotation, Mapping) else None
            ),
            "preceding_presentation_summary": (
                dict(preceding_presentation_summary)
                if isinstance(preceding_presentation_summary, Mapping) else None
            ),
        },
    }


def _normalized(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold(), flags=re.UNICODE))


def validate_presentation_annotation(
    value: Mapping[str, Any], projection: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Enforce window coverage, citations, and display-text grounding."""
    validate(value, PRESENTATION_ANNOTATION_SCHEMA["schema"])
    expected_windows = [
        item for item in projection.get("windows", []) if isinstance(item, Mapping)
    ]
    expected_ids = [item.get("id") for item in expected_windows]
    actual = value.get("windows")
    if not isinstance(actual, list):
        raise SchemaError("$.windows must be an array")
    actual_ids = [item.get("window_id") for item in actual if isinstance(item, Mapping)]
    if actual_ids != expected_ids:
        raise SchemaError(f"$.windows IDs/order {actual_ids} do not match {expected_ids}")
    rows_by_window = {
        window.get("id"): {
            row.get("row_id"): str(row.get("text") or "")
            for row in window.get("rows", []) if isinstance(row, Mapping)
        }
        for window in expected_windows
    }
    for index, annotation in enumerate(actual):
        if not isinstance(annotation, Mapping):
            raise SchemaError(f"$.windows[{index}] must be an object")
        window_id = annotation.get("window_id")
        valid_rows = rows_by_window.get(window_id, {})
        seen: set[tuple[object, object, tuple[object, ...]]] = set()
        for cue_index, cue in enumerate(annotation.get("cues", [])):
            row_ids = cue.get("source_row_ids", []) if isinstance(cue, Mapping) else []
            unknown = [row_id for row_id in row_ids if row_id not in valid_rows]
            if unknown:
                raise SchemaError(
                    f"$.windows[{index}].cues[{cue_index}] cites unknown or other-window rows {unknown}"
                )
            cited = " ".join(valid_rows[row_id] for row_id in row_ids)
            normalized_value = _normalized(str(cue.get("value") or ""))
            if not normalized_value or normalized_value not in _normalized(cited):
                raise SchemaError(
                    f"$.windows[{index}].cues[{cue_index}].value is not a displayed phrase in its cited rows"
                )
            identity = (cue.get("kind"), normalized_value, tuple(row_ids))
            if identity in seen:
                raise SchemaError(f"$.windows[{index}].cues contains a duplicate")
            seen.add(identity)
    return [dict(item) for item in actual]
