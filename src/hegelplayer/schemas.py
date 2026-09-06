"""Bounded structured-output contracts and lightweight local validation."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .repetition import normalize_input


class SchemaError(ValueError):
    """A model response did not satisfy its local contract."""


INTERACTION_MODES = ["normal", "disambiguation", "yes_no", "menu", "continue", "other", "uncertain"]
OUTCOMES = ["success", "blocked", "parser_error", "no_effect", "informational", "ambiguous", "terminal", "unknown"]
HYPOTHESIS_STATUSES = ["active", "falsified", "resolved", "retired"]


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
                    "pattern": r"^(?:[A-Za-z0-9]|SPACE|ENTER|BACKSPACE|UP|DOWN|LEFT|RIGHT)$",
                },
            },
            ["kind", "text"],
        ),
    ],
    "description": "A printable command line or one explicitly supported single-key input.",
}
HYPOTHESIS_REASON = {"type": "string", "minLength": 1, "maxLength": 300}
HYPOTHESIS_EVIDENCE = {
    "type": "array",
    "items": {"type": "integer", "minimum": 0},
    "minItems": 1,
    "maxItems": 1,
    "uniqueItems": True,
}
HYPOTHESIS_CREATE = _strict_object(
    {
        "operation": {"type": "string", "const": "create"},
        "hypothesis_id": {"type": "null", "description": "Must be null; HegelPlayer allocates the canonical ID."},
        "statement": {
            "type": "string",
            "minLength": 5,
            "maxLength": 300,
            "description": (
                "One atomic uncertain descriptive game proposition with one principal truth condition; "
                "not an established current fact, alternative plan, goal, or player-action prescription."
            ),
        },
        "disproof_condition": {
            "type": "string",
            "minLength": 5,
            "maxLength": 300,
            "description": (
                "A foreseeable explicit game observation that would make the complete statement false; "
                "not task completion, parser failure, unsuccessful testing, or absence of mention."
            ),
        },
        "decision_relevance": {
            "type": "string",
            "minLength": 5,
            "maxLength": 300,
            "description": (
                "A specific near-term choice evaluated differently if the statement is true versus false, "
                "without recommending an action."
            ),
        },
        "reason": HYPOTHESIS_REASON,
        "evidence_turn_ids": HYPOTHESIS_EVIDENCE,
    },
    [
        "operation", "hypothesis_id", "statement", "disproof_condition", "decision_relevance",
        "reason", "evidence_turn_ids",
    ],
)


def _hypothesis_transition(operation: str) -> dict[str, Any]:
    return _strict_object(
        {
            "operation": {"type": "string", "const": operation},
            "hypothesis_id": {"type": "string", "minLength": 1, "maxLength": 40},
            "reason": HYPOTHESIS_REASON,
            "evidence_turn_ids": HYPOTHESIS_EVIDENCE,
        },
        ["operation", "hypothesis_id", "reason", "evidence_turn_ids"],
    )


HYPOTHESIS_FALSIFY = _hypothesis_transition("falsify")
HYPOTHESIS_RESOLVE = _hypothesis_transition("resolve")
HYPOTHESIS_RETIRE = _hypothesis_transition("retire")
HYPOTHESIS_OPERATION = {
    "anyOf": [HYPOTHESIS_CREATE, HYPOTHESIS_FALSIFY, HYPOTHESIS_RESOLVE, HYPOTHESIS_RETIRE],
    "description": "Create one falsifiable proposition or transition an existing active hypothesis.",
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
                "input; it may describe an immediate change to the player or game world, but never a later command, "
                "plan, or choice by the player."
            ),
        },
        "input": INPUT_ITEM,
    },
    ["intent", "evidence", "expected_consequence", "input"],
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
            "outcome": {
                "type": "string",
                "enum": OUTCOMES,
                "description": (
                    "success means the current output explicitly achieves a change and therefore "
                    "requires at least one source-grounded apparent_state_changes entry"
                ),
            },
            "observations": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 5},
            "apparent_state_changes": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 300},
                "maxItems": 3,
                "description": (
                    "Sparse source-grounded new states explicitly enacted or established by this "
                    "output; not inferred from the command or accumulated into a world model."
                ),
            },
            "hypothesis_relevance": {
                "type": "array",
                "maxItems": 5,
                "items": _strict_object(
                    {
                        "hypothesis_id": STRING,
                        "relation": {"type": "string", "enum": ["resolves", "disproves", "neutral"]},
                        "evidence": {
                            "type": "string",
                            "maxLength": 300,
                            "description": (
                                "Concise current-turn game evidence explaining this relationship; "
                                "independent of observations and not promoted into them automatically."
                            ),
                        },
                    },
                    ["hypothesis_id", "relation", "evidence"],
                ),
            },
        },
        ["schema_version", "location_label", "mentioned_objects", "npcs", "interaction_mode", "outcome", "observations", "apparent_state_changes", "hypothesis_relevance"],
    ),
)

HYPOTHESIS_FREE_ANNOTATION_SCHEMA = strict_schema(
    "turn_annotation_no_hypotheses_v1",
    _strict_object(
        {
            name: definition
            for name, definition in ANNOTATION_SCHEMA["schema"]["properties"].items()
            if name != "hypothesis_relevance"
        },
        [
            name
            for name in ANNOTATION_SCHEMA["schema"]["required"]
            if name != "hypothesis_relevance"
        ],
    ),
)

CANDIDATE_CHANGE_VERIFICATION_SCHEMA = strict_schema(
    "candidate_change_verification_v2",
    _strict_object(
        {
            "schema_version": {"type": "string", "const": "candidate-change-verification-v2"},
            "verdicts": {
                "type": "array",
                "minItems": 1,
                "maxItems": 3,
                "items": _strict_object(
                    {
                        "candidate_id": {"type": "string", "pattern": "^C[1-3]$"},
                        "verdict": {
                            "type": "string",
                            "enum": ["supported", "unsupported", "uncertain"],
                        },
                        "reason_code": {
                            "type": "string",
                            "enum": [
                                "explicit_change", "movement_transition", "preexisting_or_unchanged",
                                "blocked_or_uncompleted", "description_or_action_only", "absent_support",
                                "contradictory_evidence", "uncertain_evidence",
                            ],
                        },
                        "current_output_line_ids": {
                            "type": "array",
                            "maxItems": 8,
                            "uniqueItems": True,
                            "items": {"type": "string", "pattern": "^L[1-9][0-9]*$"},
                        },
                        "uses_prior_location_comparison": {"type": "boolean"},
                    },
                    [
                        "candidate_id", "verdict", "reason_code", "current_output_line_ids",
                        "uses_prior_location_comparison",
                    ],
                ),
            },
        },
        ["schema_version", "verdicts"],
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
                "description": (
                    "Approve only an explicit change to the condition, precondition, state, or "
                    "observable property governing the exact prior result; uncertainty is "
                    "insufficient_evidence."
                ),
            },
            "evidence": EVIDENCE_ARRAY,
            "reason": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300,
                "description": (
                    "Identify the prior result's governing condition or property and explain why "
                    "qualifying evidence does or does not change it; same-target involvement and "
                    "possibility alone are insufficient."
                ),
            },
        },
        ["adjudicated_input", "latest_matching_turn_id", "verdict", "evidence", "reason"],
    ),
)

REPLACEMENT_DECISION_SCHEMA = strict_schema(
    "replacement_decision_v1",
    DECISION_OBJECT,
)


_ROLE_SCHEMAS: Mapping[str, tuple[Mapping[str, Any], ...]] = {
    "annotation": (ANNOTATION_SCHEMA,),
    "candidate-change-verifier": (CANDIDATE_CHANGE_VERIFICATION_SCHEMA,),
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


def schemas_for_role(
    role: str,
    *,
    hypotheses_enabled: bool = True,
) -> tuple[Mapping[str, Any], ...]:
    """Return every structured-output contract a versioned role may receive."""
    if role == "annotation" and not hypotheses_enabled:
        return (HYPOTHESIS_FREE_ANNOTATION_SCHEMA,)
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
    if name == "replacement_decision_v1":
        _validate_replacement_decision_semantics(value, context)
    elif name == "repeat_adjudication_v1":
        _validate_repeat_adjudication_semantics(value, context)
    elif name in {"turn_annotation_v1", "turn_annotation_no_hypotheses_v1"}:
        _validate_annotation_semantics(value, context)
    elif name == "candidate_change_verification_v2":
        _validate_candidate_change_verification(value, context)
    elif name == "hypothesis_maintenance_v1":
        _validate_hypothesis_operations(value["operations"], "$", known_ids, context)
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
    context: Mapping[str, Any] | None,
) -> None:
    create_indexes = [index for index, item in enumerate(operations) if item.get("operation") == "create"]
    if len(create_indexes) > 1:
        raise SchemaError(f"{path}.operations permits at most one create operation")
    if create_indexes and create_indexes[0] != len(operations) - 1:
        raise SchemaError(f"{path}.operations create must be the final operation")
    transition_targets = [
        str(item.get("hypothesis_id")) for item in operations if item.get("operation") != "create"
    ]
    if len(transition_targets) != len(set(transition_targets)):
        raise SchemaError(f"{path}.operations cannot transition one hypothesis more than once")

    current_turn_id = _current_turn_id(context)
    relations = _current_hypothesis_relations(context)
    for index, operation in enumerate(operations):
        operation_path = f"{path}.operations[{index}]"
        kind = operation.get("operation")
        if current_turn_id is not None and operation.get("evidence_turn_ids") != [current_turn_id]:
            raise SchemaError(f"{operation_path} must cite only the supplied current turn")
        if kind == "create":
            if operation.get("hypothesis_id") is not None:
                raise SchemaError(f"{operation_path} create must use null hypothesis_id")
            if not str(operation.get("statement") or "").strip():
                raise SchemaError(f"{operation_path} create requires a statement")
            if not str(operation.get("disproof_condition") or "").strip():
                raise SchemaError(f"{operation_path} create requires a disproof_condition")
            if not str(operation.get("decision_relevance") or "").strip():
                raise SchemaError(f"{operation_path} create requires decision_relevance")
        elif kind in {"falsify", "resolve", "retire"}:
            identifier = str(operation.get("hypothesis_id") or "")
            if not identifier:
                raise SchemaError(f"{operation_path} {kind} requires hypothesis_id")
            if known_hypothesis_ids is not None and identifier not in known_hypothesis_ids:
                raise SchemaError(f"{operation_path} references an unsupplied hypothesis_id")
            required_relation = {"falsify": "disproves", "resolve": "resolves"}.get(str(kind))
            if required_relation is not None and relations.get(identifier) != required_relation:
                raise SchemaError(
                    f"{operation_path} {kind} requires current annotation relation {required_relation}"
                )


def _validate_annotation_semantics(
    annotation: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if annotation.get("outcome") == "success" and not annotation.get("apparent_state_changes"):
        raise SchemaError(
            "$.apparent_state_changes requires at least one explicit source-grounded change "
            "when $.outcome is success"
        )
    known_ids = _known_hypothesis_ids(context) if context is not None else None
    for index, item in enumerate(annotation.get("hypothesis_relevance", [])):
        identifier = str(item.get("hypothesis_id") or "")
        if known_ids is not None and identifier not in known_ids:
            raise SchemaError(f"$.hypothesis_relevance[{index}] references an unsupplied hypothesis_id")


def _validate_candidate_change_verification(
    response: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if context is None:
        raise SchemaError("candidate-change verification requires supplied context")
    candidates = context.get("candidate_changes")
    current = context.get("current_turn")
    if not isinstance(candidates, list) or not isinstance(current, Mapping):
        raise SchemaError("candidate-change verification input is incomplete")
    expected_ids = [item.get("candidate_id") for item in candidates if isinstance(item, Mapping)]
    verdicts = response.get("verdicts")
    if not isinstance(verdicts, list):
        raise SchemaError("$.verdicts must be an array")
    actual_ids = [item.get("candidate_id") for item in verdicts if isinstance(item, Mapping)]
    if actual_ids != expected_ids:
        raise SchemaError(f"$.verdicts candidate IDs/order {actual_ids} do not match {expected_ids}")
    output_lines = current.get("output_lines")
    valid_line_ids = {
        item.get("line_id")
        for item in output_lines if isinstance(item, Mapping) and isinstance(item.get("line_id"), str)
    } if isinstance(output_lines, list) else set()
    for index, verdict in enumerate(verdicts):
        label = verdict.get("verdict")
        reason = verdict.get("reason_code")
        line_ids = verdict.get("current_output_line_ids")
        uses_prior = verdict.get("uses_prior_location_comparison")
        path = f"$.verdicts[{index}]"
        if label == "supported" and reason not in {"explicit_change", "movement_transition"}:
            raise SchemaError(f"{path} supported verdict requires a supported reason_code")
        if label == "unsupported" and reason not in {
            "preexisting_or_unchanged", "blocked_or_uncompleted", "description_or_action_only",
            "absent_support", "contradictory_evidence",
        }:
            raise SchemaError(f"{path} unsupported verdict requires an unsupported reason_code")
        if label == "uncertain" and reason != "uncertain_evidence":
            raise SchemaError(f"{path} uncertain verdict requires uncertain_evidence")
        if not isinstance(line_ids, list):
            raise SchemaError(f"{path}.current_output_line_ids must be an array")
        unknown = [line_id for line_id in line_ids if line_id not in valid_line_ids]
        if unknown:
            raise SchemaError(f"{path} references unknown current-output lines: {unknown}")
        if not line_ids and label != "unsupported":
            raise SchemaError(f"{path} supported and uncertain verdicts require current-output lines")
        if reason == "movement_transition" and uses_prior is not True:
            raise SchemaError(f"{path} movement_transition requires prior-location comparison")
        if reason == "explicit_change" and uses_prior is not False:
            raise SchemaError(f"{path} explicit_change must not claim prior-location comparison")


def _validate_repeat_adjudication_semantics(
    response: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if context is None:
        raise SchemaError("repeat adjudication validation requires supplied context")
    packet = context.get("adjudication_packet")
    if not isinstance(packet, Mapping):
        raise SchemaError("repeat adjudication input is missing its focused packet")
    timeline = packet.get("timeline")
    target = packet.get("adjudicated_input")
    matching = timeline.get("matching_command") if isinstance(timeline, Mapping) else None
    if not isinstance(matching, Mapping) or not isinstance(target, Mapping):
        raise SchemaError("repeat adjudication packet is missing its target or matching-command timeline")
    latest_turn_id = matching.get("resulting_state_turn_id")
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


def _current_turn_id(context: Mapping[str, Any] | None) -> int | None:
    if not isinstance(context, Mapping):
        return None
    current = context.get("current_turn")
    if isinstance(current, Mapping) and isinstance(current.get("turn_id"), int):
        return current["turn_id"]
    return None


def _current_hypothesis_relations(context: Mapping[str, Any] | None) -> dict[str, str]:
    if not isinstance(context, Mapping):
        return {}
    current = context.get("current_turn")
    annotation = current.get("annotation") if isinstance(current, Mapping) else None
    relevance = annotation.get("hypothesis_relevance") if isinstance(annotation, Mapping) else None
    if not isinstance(relevance, list):
        return {}
    return {
        str(item["hypothesis_id"]): str(item["relation"])
        for item in relevance
        if isinstance(item, Mapping)
        and isinstance(item.get("hypothesis_id"), str)
        and isinstance(item.get("relation"), str)
    }


def _validate_replacement_decision_semantics(
    response: Mapping[str, Any],
    context: Mapping[str, Any] | None,
) -> None:
    if context is None:
        raise SchemaError("replacement validation requires supplied application control")
    control = context.get("application_control")
    if not isinstance(control, Mapping) or control.get("required_action") != "choose_replacement":
        raise SchemaError("replacement input is missing trusted choose_replacement control")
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
    records = packet.get("canonical_turn_records")
    if isinstance(records, list):
        return {
            turn["turn_id"]
            for turn in records
            if isinstance(turn, Mapping) and isinstance(turn.get("turn_id"), int)
        }
    return set()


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
