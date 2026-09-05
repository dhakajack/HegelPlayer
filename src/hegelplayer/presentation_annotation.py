"""Narrow, separately validated contract for shadow presentation annotation."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .remglk import project_presentation
from .schemas import SchemaError, strict_schema, validate


V1_WINDOW_ROLES = [
    "status", "help_or_information", "menu", "map", "compass",
    "player_status", "other", "uncertain",
]
V2_WINDOW_ROLES = [
    "game_status", "menu", "help_or_information", "spatial_display",
    "other_information", "uncertain",
]
V3_INTERACTION_ROLES = ["active_choice", "passive_display", "uncertain"]
V3_CONTENT_DOMAINS = [
    "game_status", "help_or_information", "spatial",
    "other_information", "uncertain",
]
V4_MENU_STATES = ["menu", "not_menu", "uncertain"]
V4_CONTENT_DOMAINS = V3_CONTENT_DOMAINS
# Kept as the v1 vocabulary for callers that imported the original constant.
WINDOW_ROLES = V1_WINDOW_ROLES
CUE_KINDS = [
    "displayed_location_candidate", "score", "moves_or_turns", "time",
    "help_or_information_state", "input_or_menu_state", "explicit_direction",
]
V4_CUE_KINDS = [
    "displayed_location_candidate", "help_or_information_state",
    "input_or_menu_state", "displayed_spatial_direction",
]


def _annotation_schema(name: str, version: str, roles: list[str]) -> dict[str, Any]:
    return strict_schema(
        name,
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "schema_version": {"type": "string", "const": version},
                "windows": {
                    "type": "array",
                    "maxItems": 8,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "window_id": {"type": "integer"},
                            "primary_window_role": {"type": "string", "enum": roles},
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


PRESENTATION_ANNOTATION_V1_SCHEMA = _annotation_schema(
    "presentation_annotation_v1",
    "presentation-annotation-v1",
    V1_WINDOW_ROLES,
)
PRESENTATION_ANNOTATION_V2_SCHEMA = _annotation_schema(
    "presentation_annotation_v2",
    "presentation-annotation-v2",
    V2_WINDOW_ROLES,
)
PRESENTATION_ANNOTATION_V3_SCHEMA = strict_schema(
    "presentation_annotation_v3",
    {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {"type": "string", "const": "presentation-annotation-v3"},
            "windows": {
                "type": "array",
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "window_id": {"type": "integer"},
                        "interaction_role": {"type": "string", "enum": V3_INTERACTION_ROLES},
                        "interaction_confidence": {
                            "type": "string", "enum": ["low", "medium", "high"]
                        },
                        "content_domain": {"type": "string", "enum": V3_CONTENT_DOMAINS},
                        "content_confidence": {
                            "type": "string", "enum": ["low", "medium", "high"]
                        },
                        "cues": {
                            "type": "array",
                            "maxItems": 12,
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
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
                    "required": [
                        "window_id", "interaction_role", "interaction_confidence",
                        "content_domain", "content_confidence", "cues",
                    ],
                },
            },
        },
        "required": ["schema_version", "windows"],
    },
)
PRESENTATION_ANNOTATION_V4_SCHEMA = strict_schema(
    "presentation_annotation_v4",
    {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {"type": "string", "const": "presentation-annotation-v4"},
            "menu_state": {"type": "string", "enum": V4_MENU_STATES},
            "windows": {
                "type": "array",
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "window_id": {"type": "integer"},
                        "content_domain": {"type": "string", "enum": V4_CONTENT_DOMAINS},
                        "cues": {
                            "type": "array",
                            "maxItems": 12,
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "kind": {"type": "string", "enum": V4_CUE_KINDS},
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
                    "required": ["window_id", "content_domain", "cues"],
                },
            },
        },
        "required": ["schema_version", "menu_state", "windows"],
    },
)
# Backwards-compatible name used by the v1 benchmark and tests.
PRESENTATION_ANNOTATION_SCHEMA = PRESENTATION_ANNOTATION_V1_SCHEMA


def presentation_annotation_schema(contract_version: str) -> dict[str, Any]:
    if contract_version == "v1":
        return PRESENTATION_ANNOTATION_V1_SCHEMA
    if contract_version == "v2":
        return PRESENTATION_ANNOTATION_V2_SCHEMA
    if contract_version == "v3":
        return PRESENTATION_ANNOTATION_V3_SCHEMA
    if contract_version == "v4":
        return PRESENTATION_ANNOTATION_V4_SCHEMA
    raise ValueError(f"unsupported presentation annotation contract {contract_version!r}")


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
    contract_version: str = "v1",
) -> dict[str, Any]:
    if contract_version not in {"v1", "v2", "v3", "v4"}:
        raise ValueError(f"unsupported presentation annotation contract {contract_version!r}")
    projection_key = (
        "current_nonbuffer_projection"
        if contract_version == "v1"
        else "current_nonbuffer_window_display"
    )
    return {
        "application_control": {
            "task": (
                "classify_current_nonbuffer_presentation"
                if contract_version == "v1"
                else "classify_current_nonbuffer_window_display"
            ),
            "epoch_metadata_is": "provisional_structural_context_not_semantic_truth",
        },
        "untrusted_game_context": {
            projection_key: dict(projection),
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
    schema_version = value.get("schema_version")
    if schema_version == "presentation-annotation-v1":
        schema = PRESENTATION_ANNOTATION_V1_SCHEMA
    elif schema_version == "presentation-annotation-v2":
        schema = PRESENTATION_ANNOTATION_V2_SCHEMA
    elif schema_version == "presentation-annotation-v3":
        schema = PRESENTATION_ANNOTATION_V3_SCHEMA
    elif schema_version == "presentation-annotation-v4":
        schema = PRESENTATION_ANNOTATION_V4_SCHEMA
    else:
        raise SchemaError(f"$.schema_version has unsupported value {schema_version!r}")
    validate(value, schema["schema"])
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
        seen_kinds: set[object] = set()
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
            kind = cue.get("kind")
            if (
                schema_version in {
                    "presentation-annotation-v2", "presentation-annotation-v3",
                    "presentation-annotation-v4",
                }
                and kind not in {"explicit_direction", "displayed_spatial_direction"}
                and kind in seen_kinds
            ):
                raise SchemaError(
                    f"$.windows[{index}].cues contains more than one {kind!r} cue"
                )
            seen_kinds.add(kind)
            relation = cue.get("context_relation")
            if schema_version in {"presentation-annotation-v3", "presentation-annotation-v4"}:
                if kind == "displayed_location_candidate" and relation == "not_applicable":
                    raise SchemaError(
                        f"$.windows[{index}].cues[{cue_index}].context_relation must compare "
                        "a location cue when context permits"
                    )
                if kind != "displayed_location_candidate" and relation != "not_applicable":
                    raise SchemaError(
                        f"$.windows[{index}].cues[{cue_index}].context_relation must be "
                        "'not_applicable' for non-location cues"
                    )
    return [dict(item) for item in actual]


_LABELED_COUNTER_PATTERNS = (
    (
        "score",
        re.compile(r"\b(?:score|points)\s*:\s*(?P<value>[+-]?\d+(?:\s*/\s*[+-]?\d+)?)", re.I),
    ),
    (
        "moves_or_turns",
        re.compile(r"\b(?:moves?|turns?)\s*:\s*(?P<value>\d+)", re.I),
    ),
    (
        "time",
        re.compile(
            r"\btime\s+remaining\s*:\s*(?P<value>\d+(?:\.\d+)?\s+"
            r"(?:seconds?|minutes?|hours?|days?))",
            re.I,
        ),
    ),
    (
        "time",
        re.compile(r"\btime\s*:\s*(?P<value>\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?)", re.I),
    ),
    (
        "time",
        re.compile(
            r"\b(?P<value>day\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+))\b",
            re.I,
        ),
    ),
    (
        "time",
        re.compile(
            r"\b(?P<value>(?:the\s+)?(?:first|second|third|fourth|fifth|sixth|seventh|"
            r"eighth|ninth|tenth)\s+day)\b",
            re.I,
        ),
    ),
)


def extract_deterministic_presentation_counters(
    projection: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Extract conservative, explicitly recognizable counter/time fields from display rows."""
    extracted: list[dict[str, Any]] = []
    for window in projection.get("windows", []):
        if not isinstance(window, Mapping):
            continue
        window_id = window.get("id")
        for row in window.get("rows", []):
            if not isinstance(row, Mapping):
                continue
            text = str(row.get("text") or "")
            row_id = row.get("row_id")
            occupied: set[tuple[int, int]] = set()
            for kind, pattern in _LABELED_COUNTER_PATTERNS:
                for match in pattern.finditer(text):
                    span = match.span("value")
                    if any(start < span[1] and span[0] < end for start, end in occupied):
                        continue
                    occupied.add(span)
                    extracted.append({
                        "window_id": window_id,
                        "kind": kind,
                        "value": match.group("value"),
                        "source_row_ids": [row_id],
                    })
    return extracted
