"""Narrow gameplay-lane status/spatial annotation contract."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .schemas import SchemaError, strict_schema, validate


CUE_KINDS = ["displayed_location_candidate", "displayed_spatial_direction"]

PRESENTATION_STATUS_ANNOTATION_SCHEMA = strict_schema(
    "presentation_status_annotation_v1",
    {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {
                "type": "string", "const": "presentation-status-annotation-v1"
            },
            "windows": {
                "type": "array", "maxItems": 8,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {
                        "window_id": {"type": "integer"},
                        "cues": {
                            "type": "array", "maxItems": 12,
                            "items": {
                                "type": "object", "additionalProperties": False,
                                "properties": {
                                    "kind": {"type": "string", "enum": CUE_KINDS},
                                    "value": {"type": "string", "minLength": 1, "maxLength": 160},
                                    "confidence": {
                                        "type": "string", "enum": ["low", "medium", "high"]
                                    },
                                    "context_relation": {
                                        "type": "string",
                                        "enum": [
                                            "consistent", "conflicting", "not_comparable",
                                            "not_applicable",
                                        ],
                                    },
                                    "source_row_ids": {
                                        "type": "array", "minItems": 1, "maxItems": 4,
                                        "uniqueItems": True,
                                        "items": {
                                            "type": "string",
                                            "pattern": "^W[0-9]+R[1-9][0-9]*$",
                                        },
                                    },
                                },
                                "required": [
                                    "kind", "value", "confidence", "context_relation",
                                    "source_row_ids",
                                ],
                            },
                        },
                    },
                    "required": ["window_id", "cues"],
                },
            },
        },
        "required": ["schema_version", "windows"],
    },
)


def _normalized(value: object) -> str:
    return " ".join(re.findall(r"\w+", str(value).casefold(), flags=re.UNICODE))


def validate_presentation_status_annotation(
    value: Mapping[str, Any], projection: Mapping[str, Any]
) -> list[dict[str, Any]]:
    validate(value, PRESENTATION_STATUS_ANNOTATION_SCHEMA["schema"])
    expected = [
        item for item in projection.get("windows", []) if isinstance(item, Mapping)
    ]
    actual = value.get("windows")
    if not isinstance(actual, list):
        raise SchemaError("$.windows must be an array")
    expected_ids = [item.get("id") for item in expected]
    actual_ids = [item.get("window_id") for item in actual if isinstance(item, Mapping)]
    if actual_ids != expected_ids:
        raise SchemaError(f"$.windows IDs/order {actual_ids} do not match {expected_ids}")
    rows = {
        window.get("id"): {
            row.get("row_id"): str(row.get("text") or "")
            for row in window.get("rows", []) if isinstance(row, Mapping)
        }
        for window in expected
    }
    for window_index, window in enumerate(actual):
        known_rows = rows.get(window.get("window_id"), {})
        seen_location = False
        seen: set[tuple[object, str, tuple[object, ...]]] = set()
        for cue_index, cue in enumerate(window.get("cues", [])):
            row_ids = cue["source_row_ids"]
            if any(row_id not in known_rows for row_id in row_ids):
                raise SchemaError(f"$.windows[{window_index}].cues[{cue_index}] cites unknown rows")
            normalized = _normalized(cue["value"])
            if not normalized or normalized not in _normalized(
                " ".join(known_rows[row_id] for row_id in row_ids)
            ):
                raise SchemaError(f"$.windows[{window_index}].cues[{cue_index}] is not grounded")
            identity = (cue["kind"], normalized, tuple(row_ids))
            if identity in seen:
                raise SchemaError(f"$.windows[{window_index}].cues contains a duplicate")
            seen.add(identity)
            if cue["kind"] == "displayed_location_candidate":
                if seen_location:
                    raise SchemaError("a window may emit at most one location candidate")
                seen_location = True
                if cue["context_relation"] == "not_applicable":
                    raise SchemaError("a location cue must report context_relation")
            elif cue["context_relation"] != "not_applicable":
                raise SchemaError("a spatial direction must use not_applicable")
    return [dict(item) for item in actual]
