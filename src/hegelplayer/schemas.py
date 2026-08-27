"""Bounded structured-output contracts and lightweight local validation."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .repetition import normalize_input


class SchemaError(ValueError):
    """A model response did not satisfy its local contract."""


INTERACTION_MODES = ["normal", "disambiguation", "yes_no", "menu", "continue", "other", "uncertain"]
OUTCOMES = ["success", "blocked", "parser_error", "no_effect", "informational", "ambiguous", "terminal", "unknown"]
HYPOTHESIS_STATUSES = ["active", "confirmed", "rejected", "stale", "inactive"]


def _strict_object(properties: Mapping[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": dict(properties),
        "required": required,
    }


def strict_schema(name: str, schema: Mapping[str, Any]) -> dict[str, Any]:
    return {"name": name, "strict": True, "schema": dict(schema)}


STRING = {"type": "string"}
NULLABLE_STRING = {"type": ["string", "null"]}

EVIDENCE_ITEM = _strict_object(
    {
        "turn_id": {
            "type": "integer",
            "minimum": 0,
            "description": "ID of the supplied game turn whose actual input or output supports this fact.",
        },
        "fact": {
            "type": "string",
            "maxLength": 300,
            "description": "A concise observed game fact established by the cited turn, not a plan, recommendation, hypothesis, or unsupported inference.",
        },
    },
    ["turn_id", "fact"],
)
EVIDENCE_ARRAY = {
    "type": "array",
    "items": EVIDENCE_ITEM,
    "maxItems": 4,
    "description": "Turn-linked observed game facts relevant to and supporting the decision or critique; empty only when no supplied turn provides relevant factual support.",
}
INPUT_ITEM = {
    "anyOf": [
        _strict_object(
            {"kind": {"type": "string", "const": "line"}, "text": {"type": "string", "minLength": 1, "maxLength": 200}},
            ["kind", "text"],
        ),
        _strict_object(
            {
                "kind": {"type": "string", "const": "key"},
                "text": {
                    "type": "string",
                    "pattern": r"^(?:[A-Za-z0-9]|SPACE|ENTER|UP|DOWN|LEFT|RIGHT)$",
                },
            },
            ["kind", "text"],
        ),
    ],
    "description": "A printable command line or one explicitly supported single-key input.",
}
HYPOTHESIS_REASON = {"type": "string", "minLength": 1, "maxLength": 300}
HYPOTHESIS_EVIDENCE = {
    "type": "array", "items": {"type": "integer", "minimum": 0}, "minItems": 1, "maxItems": 5,
}
HYPOTHESIS_OPERATION_FIELDS = [
    "operation", "hypothesis_id", "statement", "status", "reason", "evidence_turn_ids",
]
HYPOTHESIS_CREATE = _strict_object(
    {
        "operation": {"type": "string", "const": "create"},
        "hypothesis_id": {"type": "null", "description": "Must be null; HegelPlayer allocates the canonical ID."},
        "statement": {"type": "string", "minLength": 5, "maxLength": 300},
        "status": {"type": "null", "description": "Must be null; HegelPlayer assigns the initial status."},
        "reason": HYPOTHESIS_REASON,
        "evidence_turn_ids": HYPOTHESIS_EVIDENCE,
    },
    HYPOTHESIS_OPERATION_FIELDS,
)
HYPOTHESIS_SET_STATUS = _strict_object(
    {
        "operation": {"type": "string", "const": "set_status"},
        "hypothesis_id": {"type": "string", "minLength": 1, "maxLength": 40},
        "statement": {"type": "null", "description": "Must be null when changing canonical hypothesis status."},
        "status": {"type": "string", "enum": HYPOTHESIS_STATUSES},
        "reason": HYPOTHESIS_REASON,
        "evidence_turn_ids": HYPOTHESIS_EVIDENCE,
    },
    HYPOTHESIS_OPERATION_FIELDS,
)
HYPOTHESIS_OPERATION = {
    "anyOf": [HYPOTHESIS_CREATE, HYPOTHESIS_SET_STATUS],
    "description": "Either a canonical-ID-allocating creation or a status change to an existing hypothesis.",
}

DECISION_OBJECT = _strict_object(
    {
        "intent": {
            "type": "string",
            "minLength": 1,
            "maxLength": 120,
            "description": (
                "One concise base-verb sentence stating the immediate useful progress sought from the exact input: "
                "a state change, obstacle resolution, prompt response, or decision-relevant information; not "
                "player-desire narration, history, rationale, a command paraphrase, or a later plan."
            ),
        },
        "evidence": EVIDENCE_ARRAY,
        "expected_consequence": {
            "type": "string",
            "minLength": 1,
            "maxLength": 240,
            "description": (
                "The best simple-future prediction of the immediate observable game response caused by the exact "
                "input; uncertainty belongs in what the response will reveal, not modal hedging, and this never "
                "describes what the player will or should do next."
            ),
        },
        "repeat_justification": {
            "type": ["string", "null"],
            "maxLength": 300,
            "description": "Null for a new input; for an exact repeat, why post-execution or later evidence makes a different result plausible.",
        },
        "input": INPUT_ITEM,
    },
    ["intent", "evidence", "expected_consequence", "repeat_justification", "input"],
)

HYPOTHESIS_MAINTENANCE_SCHEMA = strict_schema(
    "hypothesis_maintenance_v1",
    _strict_object(
        {"operations": {"type": "array", "items": HYPOTHESIS_OPERATION, "maxItems": 2}},
        ["operations"],
    ),
)

CRITIQUE_OBJECT = _strict_object(
    {
        "verdict": {"type": "string", "enum": ["keep", "revise"]},
        "identified_risk": {"type": "string", "maxLength": 300},
        "evidence": EVIDENCE_ARRAY,
        "recommended_change": NULLABLE_STRING,
    },
    ["verdict", "identified_risk", "evidence", "recommended_change"],
)

ANNOTATION_SCHEMA = strict_schema(
    "turn_annotation_v1",
    _strict_object(
        {
            "schema_version": {"type": "string", "const": "turn-annotation-v1"},
            "location_label": NULLABLE_STRING,
            "mentioned_objects": {
                "type": "array",
                "items": STRING,
                "maxItems": 16,
                "description": (
                    "Concrete parser-referable game-world objects mentioned or established by this turn; "
                    "excludes NPCs, locations, directions, actions, events, times, and abstractions."
                ),
            },
            "npcs": {"type": "array", "items": STRING, "maxItems": 5},
            "interaction_mode": {"type": "string", "enum": INTERACTION_MODES},
            "outcome": {"type": "string", "enum": OUTCOMES},
            "observations": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 3},
            "apparent_state_changes": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 3},
            "hypothesis_relevance": {
                "type": "array",
                "maxItems": 5,
                "items": _strict_object(
                    {
                        "hypothesis_id": STRING,
                        "relation": {"type": "string", "enum": ["supports", "contradicts", "relevant"]},
                        "evidence": {"type": "string", "maxLength": 300},
                    },
                    ["hypothesis_id", "relation", "evidence"],
                ),
            },
        },
        ["schema_version", "location_label", "mentioned_objects", "npcs", "interaction_mode", "outcome", "observations", "apparent_state_changes", "hypothesis_relevance"],
    ),
)

DECISION_SCHEMA = strict_schema("decision_v1", DECISION_OBJECT)
CRITIQUE_SCHEMA = strict_schema("critique_v1", CRITIQUE_OBJECT)
REVISION_SCHEMA = strict_schema(
    "revision_v1",
    _strict_object({"critique": CRITIQUE_OBJECT, "final_decision": DECISION_OBJECT}, ["critique", "final_decision"]),
)
SYNTHESIS_SCHEMA = strict_schema(
    "synthesis_v1",
    _strict_object(
        {
            "choice": {"type": "string", "enum": ["retain", "adopt_critique", "new"]},
            "rationale": {"type": "string", "maxLength": 300},
            "final_decision": DECISION_OBJECT,
        },
        ["choice", "rationale", "final_decision"],
    ),
)

REPEAT_ADJUDICATION_SCHEMA = strict_schema(
    "repeat_adjudication_v1",
    _strict_object(
        {
            "adjudicated_input": INPUT_ITEM,
            "latest_matching_turn_id": {"type": "integer", "minimum": 0},
            "verdict": {
                "type": "string",
                "enum": ["justified", "insufficient_evidence", "unjustified"],
                "description": "Approve only explicit causally relevant changed circumstances; uncertainty is insufficient_evidence.",
            },
            "evidence": EVIDENCE_ARRAY,
            "reason": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300,
                "description": "Why qualifying post-execution or later evidence does or does not change the prior command result; possibility alone is insufficient.",
            },
        },
        ["adjudicated_input", "latest_matching_turn_id", "verdict", "evidence", "reason"],
    ),
)

# Legacy contracts remain importable so existing run snapshots and older tests/tools
# can still identify them. New repair calls use the replacement-only contract below.
REPEAT_RESOLUTION = {
    "type": "string",
    "enum": ["replace", "justify"],
    "description": "Legacy repeat-repair resolution.",
}
REPEAT_DECISION_SCHEMA = strict_schema(
    "decision_repeat_repair_v1",
    _strict_object(
        {"resolution": REPEAT_RESOLUTION, "final_decision": DECISION_OBJECT},
        ["resolution", "final_decision"],
    ),
)
REPEAT_REVISION_SCHEMA = strict_schema(
    "revision_repeat_repair_v1",
    _strict_object(
        {
            "resolution": REPEAT_RESOLUTION,
            "critique": CRITIQUE_OBJECT,
            "final_decision": DECISION_OBJECT,
        },
        ["resolution", "critique", "final_decision"],
    ),
)
REPEAT_SYNTHESIS_SCHEMA = strict_schema(
    "synthesis_repeat_repair_v1",
    _strict_object(
        {
            "resolution": REPEAT_RESOLUTION,
            "choice": {"type": "string", "enum": ["retain", "adopt_critique", "new"]},
            "rationale": {"type": "string", "maxLength": 300},
            "final_decision": DECISION_OBJECT,
        },
        ["resolution", "choice", "rationale", "final_decision"],
    ),
)

REPLACEMENT_DECISION_SCHEMA = strict_schema(
    "replacement_decision_v1",
    DECISION_OBJECT,
)


_ROLE_SCHEMAS: Mapping[str, tuple[Mapping[str, Any], ...]] = {
    "annotation": (ANNOTATION_SCHEMA,),
    "hypothesis-maintenance": (HYPOTHESIS_MAINTENANCE_SCHEMA,),
    "repeat-adjudicator": (REPEAT_ADJUDICATION_SCHEMA,),
    "one-shot": (DECISION_SCHEMA,),
    "one-shot-repair": (REPLACEMENT_DECISION_SCHEMA,),
    "proposal": (DECISION_SCHEMA,),
    "critique": (CRITIQUE_SCHEMA,),
    "revision": (REVISION_SCHEMA,),
    "revision-repair": (REPLACEMENT_DECISION_SCHEMA,),
    "thesis": (DECISION_SCHEMA,),
    "antithesis": (CRITIQUE_SCHEMA,),
    "synthesis": (SYNTHESIS_SCHEMA,),
    "synthesis-repair": (REPLACEMENT_DECISION_SCHEMA,),
}


def schemas_for_role(role: str) -> tuple[Mapping[str, Any], ...]:
    """Return every structured-output contract a versioned role may receive."""
    return _ROLE_SCHEMAS.get(role, ())


def validate(
    value: Any,
    schema_wrapper: Mapping[str, Any],
    *,
    context: Mapping[str, Any] | None = None,
) -> None:
    schema = schema_wrapper.get("schema", schema_wrapper)
    _validate(value, schema, "$")
    known_ids = _known_hypothesis_ids(context) if context is not None else None
    name = schema_wrapper.get("name")
    if name in {
        "decision_repeat_repair_v1",
        "revision_repeat_repair_v1",
        "synthesis_repeat_repair_v1",
    }:
        _validate_repeat_repair_semantics(value, context)
    elif name == "replacement_decision_v1":
        _validate_replacement_decision_semantics(value, context)
    elif name == "repeat_adjudication_v1":
        _validate_repeat_adjudication_semantics(value, context)
    elif name == "hypothesis_maintenance_v1":
        _validate_hypothesis_operations(value["operations"], "$", known_ids)
        supplied_ids = _supplied_turn_ids(context)
        cited_ids = {
            turn_id
            for operation in value["operations"]
            for turn_id in operation.get("evidence_turn_ids", [])
        }
        if cited_ids - supplied_ids:
            raise SchemaError(
                f"$.operations references unsupplied turns: {sorted(cited_ids - supplied_ids)}"
            )


def _validate_hypothesis_operations(
    operations: list[Mapping[str, Any]],
    path: str,
    known_hypothesis_ids: set[str] | None,
) -> None:
    for index, operation in enumerate(operations):
        operation_path = f"{path}.operations[{index}]"
        kind = operation.get("operation")
        if kind == "create":
            if operation.get("hypothesis_id") is not None or operation.get("status") is not None:
                raise SchemaError(f"{operation_path} create must use null hypothesis_id and status")
            if not str(operation.get("statement") or "").strip():
                raise SchemaError(f"{operation_path} create requires a statement")
        elif kind == "set_status":
            if operation.get("statement") is not None:
                raise SchemaError(f"{operation_path} set_status must use a null statement")
            if not str(operation.get("hypothesis_id") or "").strip() or operation.get("status") is None:
                raise SchemaError(f"{operation_path} set_status requires hypothesis_id and status")
            if known_hypothesis_ids is not None and str(operation["hypothesis_id"]) not in known_hypothesis_ids:
                raise SchemaError(f"{operation_path} references an unsupplied hypothesis_id")


def _validate_repeat_adjudication_semantics(
    response: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if context is None:
        raise SchemaError("repeat adjudication validation requires supplied context")
    packet = context.get("adjudication_packet")
    if not isinstance(packet, Mapping):
        raise SchemaError("repeat adjudication input is missing its focused packet")
    latest = packet.get("latest_matching_execution")
    target = packet.get("adjudicated_input")
    if not isinstance(latest, Mapping) or not isinstance(target, Mapping):
        raise SchemaError("repeat adjudication packet is missing its target or latest execution")
    latest_turn_id = latest.get("turn_id")
    if not isinstance(latest_turn_id, int):
        raise SchemaError("repeat adjudication packet has no latest matching turn ID")
    echoed = response.get("adjudicated_input")
    if not isinstance(echoed, Mapping) or dict(echoed) != dict(target):
        raise SchemaError("$.adjudicated_input does not match the requested repeat target")
    if response.get("latest_matching_turn_id") != latest_turn_id:
        raise SchemaError("$.latest_matching_turn_id does not match the supplied latest execution")
    supplied_ids = _adjudication_packet_turn_ids(packet)
    evidence_ids = {
        item.get("turn_id")
        for item in response.get("evidence", [])
        if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
    }
    unknown = evidence_ids - supplied_ids
    if unknown:
        raise SchemaError(f"$.evidence references unsupplied turns: {sorted(unknown)}")
    if response.get("verdict") != "justified":
        return
    if not any(turn_id >= latest_turn_id for turn_id in evidence_ids):
        raise SchemaError(
            "$.evidence must cite the matching execution's post-command output or a supplied later turn for a justified verdict"
        )


def _known_hypothesis_ids(value: Any) -> set[str]:
    result: set[str] = set()
    if isinstance(value, Mapping):
        hypotheses = value.get("active_hypotheses")
        if isinstance(hypotheses, list):
            result.update(
                str(item["id"])
                for item in hypotheses
                if isinstance(item, Mapping) and isinstance(item.get("id"), str)
            )
        for item in value.values():
            result.update(_known_hypothesis_ids(item))
    elif isinstance(value, list):
        for item in value:
            result.update(_known_hypothesis_ids(item))
    return result


def _validate_repeat_repair_semantics(
    response: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if context is None:
        raise SchemaError("repeat repair validation requires the supplied repair context")
    repair = context.get("repeat_repair")
    if not isinstance(repair, Mapping):
        raise SchemaError("repeat repair response requires repeat_repair input")
    rejected = repair.get("rejected_decision")
    assessment = repair.get("assessment")
    if not isinstance(rejected, Mapping) or not isinstance(assessment, Mapping):
        raise SchemaError("repeat_repair input is missing its rejected decision or assessment")

    final = response["final_decision"]
    original_input = _normalized_input(rejected)
    final_input = _normalized_input(final)
    resolution = response["resolution"]
    justification = final.get("repeat_justification")

    forbidden_inputs = {
        normalize_input(str(value.get("kind") or ""), str(value.get("text") or ""))
        for item in repair.get("forbidden_commands", [])
        if isinstance(item, Mapping)
        for value in [item.get("input")]
        if isinstance(value, Mapping)
    }
    if final_input in forbidden_inputs:
        raise SchemaError("$.final_decision.input matches a command forbidden for this turn")

    if resolution == "replace":
        if final_input == original_input:
            raise SchemaError("$.final_decision must change the rejected input when resolution is replace")
        if justification is not None:
            raise SchemaError("$.final_decision.repeat_justification must be null when resolution is replace")
        return

    if final_input != original_input:
        raise SchemaError("$.final_decision must retain the rejected input when resolution is justify")
    if not isinstance(justification, str) or not justification.strip():
        raise SchemaError("$.final_decision.repeat_justification must explain a justify resolution")
    latest_turn_id = assessment.get("latest_attempt_turn_id")
    if not isinstance(latest_turn_id, int):
        raise SchemaError("repeat_repair assessment is missing latest_attempt_turn_id")

    evidence_ids = {
        item.get("turn_id")
        for item in final.get("evidence", [])
        if isinstance(item, Mapping) and isinstance(item.get("turn_id"), int)
    }
    supplied_ids = _repeat_repair_supplied_turn_ids(context)
    if not any(turn_id >= latest_turn_id and turn_id in supplied_ids for turn_id in evidence_ids):
        raise SchemaError(
            "$.final_decision.evidence must cite the matching execution's post-command output or a supplied later turn"
        )


def _validate_replacement_decision_semantics(
    response: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if context is None:
        raise SchemaError("replacement validation requires supplied application control")
    control = context.get("application_control")
    if not isinstance(control, Mapping) or control.get("required_action") != "choose_replacement":
        raise SchemaError("replacement input is missing trusted choose_replacement control")
    if response.get("repeat_justification") is not None:
        raise SchemaError("$.repeat_justification must be null for a replacement command")
    candidate = _normalized_input(response)
    for item in control.get("forbidden_inputs", []):
        if not isinstance(item, Mapping):
            continue
        forbidden = normalize_input(
            str(item.get("kind") or ""),
            str(item.get("normalized_text") or ""),
        )
        if candidate == forbidden:
            identifier = str(item.get("id") or "<unknown>")
            raise SchemaError(f"$.input matches forbidden input {identifier}; choose a different input")


def _normalized_input(decision: Mapping[str, Any]) -> tuple[str, str]:
    value = decision.get("input")
    if not isinstance(value, Mapping):
        return "", ""
    return normalize_input(str(value.get("kind") or ""), str(value.get("text") or ""))


def _supplied_turn_ids(value: Any) -> set[int]:
    if not isinstance(value, Mapping):
        return set()
    result: set[int] = set()
    current = value.get("current_turn")
    if isinstance(current, Mapping) and isinstance(current.get("turn_id"), int):
        result.add(current["turn_id"])
    for field in ("immediate_history", "retrieved_history"):
        turns = value.get(field)
        if isinstance(turns, list):
            result.update(
                turn["turn_id"]
                for turn in turns
                if isinstance(turn, Mapping) and isinstance(turn.get("turn_id"), int)
            )
    return result


def _adjudication_packet_turn_ids(packet: Mapping[str, Any]) -> set[int]:
    result: set[int] = set()
    for field in ("latest_matching_execution", "execution_predecessor"):
        turn = packet.get(field)
        if isinstance(turn, Mapping) and isinstance(turn.get("turn_id"), int):
            result.add(turn["turn_id"])
    candidates = packet.get("candidate_evidence_turns")
    if isinstance(candidates, list):
        result.update(
            turn["turn_id"]
            for turn in candidates
            if isinstance(turn, Mapping) and isinstance(turn.get("turn_id"), int)
        )
    return result


def _repeat_repair_supplied_turn_ids(context: Mapping[str, Any]) -> set[int]:
    result = _supplied_turn_ids(context.get("context"))
    repair = context.get("repeat_repair")
    if not isinstance(repair, Mapping):
        return result
    assessment = repair.get("assessment")
    if isinstance(assessment, Mapping):
        latest = assessment.get("latest_attempt")
        if isinstance(latest, Mapping) and isinstance(latest.get("turn_id"), int):
            result.add(latest["turn_id"])
        latest_id = assessment.get("latest_attempt_turn_id")
        if isinstance(latest_id, int):
            result.add(latest_id)
    return result


def _validate(value: Any, schema: Mapping[str, Any], path: str) -> None:
    alternatives = schema.get("anyOf")
    if isinstance(alternatives, list):
        discriminated = [
            option for option in alternatives
            if isinstance(value, Mapping)
            and isinstance(option, Mapping)
            and option.get("properties", {}).get("operation", {}).get("const") == value.get("operation")
        ]
        if len(discriminated) == 1:
            _validate(value, discriminated[0], path)
            return
        matches = 0
        errors: list[str] = []
        for option in alternatives:
            try:
                _validate(value, option, path)
            except SchemaError as error:
                errors.append(str(error))
            else:
                matches += 1
        if matches == 0:
            detail = errors[0] if errors else "no alternatives were supplied"
            raise SchemaError(f"{path} does not match any allowed shape: {detail}")
        return
    expected = schema.get("type")
    allowed_types = expected if isinstance(expected, list) else [expected] if expected else []
    if allowed_types and not any(_matches_type(value, item) for item in allowed_types):
        raise SchemaError(f"{path} must have type {expected}")
    if "const" in schema and value != schema["const"]:
        raise SchemaError(f"{path} must equal {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(f"{path} must be one of {schema['enum']!r}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise SchemaError(f"{path} is too short")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise SchemaError(f"{path} is too long")
        if "pattern" in schema and re.fullmatch(schema["pattern"], value) is None:
            raise SchemaError(f"{path} does not match the required pattern")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise SchemaError(f"{path} has too few items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise SchemaError(f"{path} has too many items")
        if "items" in schema:
            for index, item in enumerate(value):
                _validate(item, schema["items"], f"{path}[{index}]")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        missing = [name for name in schema.get("required", []) if name not in value]
        if missing:
            raise SchemaError(f"{path} is missing required fields: {', '.join(missing)}")
        if schema.get("additionalProperties") is False:
            extra = sorted(set(value) - set(properties))
            if extra:
                raise SchemaError(f"{path} contains unexpected fields: {', '.join(extra)}")
        for name, item in value.items():
            if name in properties:
                _validate(item, properties[name], f"{path}.{name}")
    if isinstance(value, int) and not isinstance(value, bool) and "minimum" in schema and value < schema["minimum"]:
        raise SchemaError(f"{path} is below its minimum")


def _matches_type(value: Any, expected: str) -> bool:
    return {
        "null": value is None,
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
    }.get(expected, True)
