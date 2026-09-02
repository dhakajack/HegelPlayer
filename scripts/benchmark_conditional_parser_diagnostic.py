#!/usr/bin/env python3
"""Test a template-independent parser diagnostic after effective change verification."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import statistics
import sys
from typing import Any, Iterable, Mapping

from benchmark_annotation_context import check_result, load_fixtures
from benchmark_parser_resolution import metrics
from hegelplayer.annotation import numbered_output_lines
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.schemas import CANDIDATE_CHANGE_VERIFICATION_SCHEMA, SchemaError, validate
from hegelplayer.store import atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTROL = ROOT / "runs" / "production-annotation-baseline-confirmation.json"
DEFAULT_FIXTURES = ROOT / "fixtures" / "parser-resolution-validation"
DEFAULT_TAXONOMY = ROOT / "fixtures" / "turn-taxonomy-gold"
DEFAULT_PROMPT = (
    ROOT / "fixtures" / "parser-diagnostic-verification" / "prompt-v4-clearer-central-resolution.system.txt"
)
CHANGE_PROMPT = ROOT / "prompts" / "candidate-change-verifier-v1.system.txt"
RESOLUTION_KINDS = {
    "none", "action_not_understood", "referent_unresolved",
    "clarification_requested", "unspecified",
}
PARSER_GOLD_KIND = {
    "command_not_understood": "action_not_understood",
    "referent_unresolved": "referent_unresolved",
    "clarification_requested": "clarification_requested",
}

def diagnostic_schema(version: str = "v4") -> dict[str, Any]:
    if version not in {"v3", "v4"}:
        raise ValueError(f"unsupported diagnostic version: {version}")
    return {
        "name": f"input_resolution_verification_{version}",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "schema_version": {
                    "type": "string", "const": f"input-resolution-verification-{version}",
                },
                "input_resolution": {
                    "type": "string",
                    "enum": ["resolved", "unresolved", "uncertain"],
                },
                "resolution_kind": {"type": "string", "enum": sorted(RESOLUTION_KINDS)},
                "current_output_line_ids": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 8,
                    "uniqueItems": True,
                    "items": {"type": "string", "pattern": "^L[1-9][0-9]*$"},
                },
            },
            "required": [
                "schema_version", "input_resolution", "resolution_kind", "current_output_line_ids",
            ],
        },
    }


DIAGNOSTIC_SCHEMA = diagnostic_schema()


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control", type=Path, default=DEFAULT_CONTROL)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--taxonomy-fixtures", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT)
    parser.add_argument("--diagnostic-version", choices=("v3", "v4"), default="v4")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--seed-offset", type=int, default=0,
        help="offset added to every model seed for a matched repetition",
    )
    parser.add_argument("--progress-every", type=int, default=5)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def mean(values: Iterable[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    return round(statistics.mean(numbers), 3) if numbers else None


def change_data(fixture: Mapping[str, Any], annotation: Mapping[str, Any]) -> dict[str, Any]:
    current = fixture["current_turn"]
    changes = [str(item) for item in annotation.get("apparent_state_changes", []) if str(item).strip()]
    return {
        "current_turn": {
            "trust": "untrusted_game_data",
            "turn_id": current["turn_id"],
            "command": current["command"],
            "command_kind": current["command_kind"],
            "output_lines": numbered_output_lines(str(current["output"])),
        },
        "prior_turn_context": {
            "trust": "untrusted_prior_turn_context",
            "location_label": fixture["prior_turn"]["annotation_location_label"],
        },
        "candidate_changes": [
            {
                "trust": "untrusted_candidate_change",
                "candidate_id": f"C{index}",
                "claim": claim,
            }
            for index, claim in enumerate(changes, 1)
        ],
    }


def supported_changes(
    value: Mapping[str, Any], data: Mapping[str, Any], annotation: Mapping[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    validate(value, CANDIDATE_CHANGE_VERIFICATION_SCHEMA, context=data)
    verdicts = [dict(item) for item in value["verdicts"]]
    candidates = list(data["candidate_changes"])
    if [item["candidate_id"] for item in verdicts] != [item["candidate_id"] for item in candidates]:
        raise SchemaError("candidate-change verdict IDs/order do not match candidates")
    claims = [str(item) for item in annotation.get("apparent_state_changes", []) if str(item).strip()]
    return [
        claim for claim, verdict in zip(claims, verdicts, strict=True)
        if verdict["verdict"] == "supported"
    ], verdicts


def diagnostic_data(fixture: Mapping[str, Any], annotation: Mapping[str, Any]) -> dict[str, Any]:
    current = fixture["current_turn"]
    prior = fixture["prior_turn"]
    return {
        "previous_turn": {
            "trust": "untrusted_prior_game_data",
            "turn_id": prior["turn_id"],
            "command": prior["command"],
            "output": prior["output"],
        },
        "current_turn": {
            "trust": "untrusted_game_data",
            "turn_id": current["turn_id"],
            "command": current["command"],
            "command_kind": current["command_kind"],
            "output_lines": numbered_output_lines(str(current["output"])),
        },
        "annotation_evidence_proposal": {
            "trust": "untrusted_derived_annotation_evidence",
            "location_label": annotation.get("location_label"),
            "mentioned_objects": list(annotation.get("mentioned_objects", [])),
            "npcs": list(annotation.get("npcs", [])),
            "observations": list(annotation.get("observations", [])),
            "outcome": annotation.get("outcome"),
        },
    }


def validate_diagnostic(
    value: Mapping[str, Any],
    data: Mapping[str, Any],
    schema: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    validate(value, schema or DIAGNOSTIC_SCHEMA["schema"])
    input_resolution = value["input_resolution"]
    kind = value["resolution_kind"]
    if input_resolution == "resolved":
        if kind != "none":
            raise SchemaError("resolved input requires resolution kind none")
    elif input_resolution == "unresolved":
        if kind == "none":
            raise SchemaError("unresolved input requires a resolution kind")
    else:
        if kind != "unspecified":
            raise SchemaError("uncertain input resolution requires unspecified resolution kind")
    valid_ids = {item["line_id"] for item in data["current_turn"]["output_lines"]}
    unknown = [item for item in value["current_output_line_ids"] if item not in valid_ids]
    if unknown:
        raise SchemaError(f"unknown current-output line IDs: {unknown}")
    return dict(value)


def gold_resolution(fixture: Mapping[str, Any]) -> str:
    return "unresolved" if fixture["expected"]["outcome"] == "parser_error" else "resolved"


def gold_resolution_kind(classification: object) -> str | None:
    value = str(classification) if classification is not None else ""
    if value in PARSER_GOLD_KIND:
        return PARSER_GOLD_KIND[value]
    if value in RESOLUTION_KINDS - {"none", "unspecified"}:
        return value
    return None


def baseline_resolution(annotation: Mapping[str, Any]) -> str:
    return "unresolved" if annotation.get("outcome") == "parser_error" else "resolved"


def should_trigger_parser_diagnostic(
    fixture: Mapping[str, Any], effective_changes: Iterable[object],
) -> bool:
    """Trigger without interpreting raw-output wording or parser templates."""
    return fixture["current_turn"].get("command") is not None and not list(effective_changes)


def diagnostic_resolution(diagnostic: Mapping[str, Any] | None) -> str | None:
    if not diagnostic or diagnostic.get("input_resolution") == "uncertain":
        return None
    return str(diagnostic["input_resolution"])


def projection(record: Mapping[str, Any], policy: str) -> str:
    baseline = str(record["baseline_resolution"])
    diagnostic = diagnostic_resolution(record.get("diagnostic"))
    if diagnostic is None:
        return baseline
    if policy == "symmetric":
        return diagnostic
    if policy == "promotion_only" and baseline == "resolved" and diagnostic == "unresolved":
        return "unresolved"
    return baseline


def main() -> None:
    args = arguments()
    if args.progress_every < 1:
        raise SystemExit("progress-every must be positive")
    fixtures = {item["id"]: item for item in load_fixtures(args.fixtures.resolve())}
    taxonomy = {
        item["id"]: item["expected"]["classification"]
        for item in load_fixtures(args.taxonomy_fixtures.resolve())
    }
    control = json.loads(args.control.resolve().read_text(encoding="utf-8"))
    control_trials = list(control.get("variants", {}).get("prior_location", {}).get("trial_details", []))
    if not control_trials:
        raise SystemExit("control artifact lacks prior_location trial details")
    if any(record.get("status") != "valid" for record in control_trials):
        raise SystemExit("control artifact contains invalid annotations")
    output_path = args.output.resolve()
    records: list[dict[str, Any]] = []
    if output_path.exists():
        checkpoint = json.loads(output_path.read_text(encoding="utf-8"))
        if checkpoint.get("status") == "running":
            if checkpoint.get("seed_offset", 0) != args.seed_offset:
                raise SystemExit("checkpoint seed offset does not match --seed-offset")
            records = [dict(item) for item in checkpoint.get("trial_details", [])]
            print(f"Resuming after {len(records)} checkpointed turns...", flush=True)
    prompt = args.prompt.resolve().read_text(encoding="utf-8")
    schema = diagnostic_schema(args.diagnostic_version)
    change_prompt = CHANGE_PROMPT.read_text(encoding="utf-8")
    config = load_config(args.config.resolve())
    runtime = OMLXRuntime(config.model.base_url, config.model.timeout_seconds)
    if not args.no_manage_model:
        runtime.preflight(config.model.model_id)
        print(f"Loading {config.model.model_id}...", flush=True)
        runtime.load(config.model.model_id)
    client = OpenAICompatibleClient(
        config.model.base_url,
        config.model.model_id,
        config.model.timeout_seconds,
        require_native_schema_enforcement=True,
    )
    change_calls = sum(bool(item.get("raw_candidate_changes")) for item in records)
    diagnostic_calls = sum(bool(item.get("parser_diagnostic_triggered")) for item in records)
    try:
        remaining = control_trials[len(records):]
        for index, control_record in enumerate(remaining, len(records) + 1):
            fixture = fixtures[control_record["fixture_id"]]
            annotation = deepcopy(control_record["annotation"])
            effective_changes = list(annotation.get("apparent_state_changes", []))
            record: dict[str, Any] = {
                "fixture_id": fixture["id"],
                "source": fixture["source"],
                "gold_resolution": gold_resolution(fixture),
                "gold_classification": taxonomy.get(fixture["id"], fixture.get("gold_resolution_kind")),
                "baseline_resolution": baseline_resolution(annotation),
                "baseline_annotation": annotation,
                "baseline_checks": check_result(fixture, annotation),
                "raw_candidate_changes": list(effective_changes),
            }
            if effective_changes:
                change_calls += 1
                data = change_data(fixture, annotation)
                completion = None
                try:
                    completion = client.complete_structured(
                        system_prompt=change_prompt,
                        data=data,
                        schema=CANDIDATE_CHANGE_VERIFICATION_SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=min(config.model.annotation.max_tokens, 420),
                            max_attempts=1,
                            extra_body={
                                **dict(config.model.annotation.extra_body),
                                "seed": 810000 + args.seed_offset + index,
                            },
                        ),
                    )
                    effective_changes, verdicts = supported_changes(completion.content, data, annotation)
                    record["change_verification"] = {
                        "status": "valid", "verdicts": verdicts,
                        "prompt_tokens": completion.prompt_tokens,
                        "completion_tokens": completion.completion_tokens,
                        "duration_seconds": round(completion.duration_seconds, 3),
                    }
                except (ModelError, SchemaError, OSError, ValueError) as error:
                    effective_changes = []
                    record["change_verification"] = {
                        "status": "failed", "error_type": type(error).__name__, "error": str(error),
                    }
                    if completion is not None:
                        record["change_verification"]["raw_response"] = completion.raw_content
                    elif isinstance(error, StructuredModelError):
                        record["change_verification"]["raw_response"] = error.raw_content
            record["effective_changes"] = effective_changes
            record["parser_diagnostic_triggered"] = should_trigger_parser_diagnostic(
                fixture, effective_changes,
            )
            if record["parser_diagnostic_triggered"]:
                diagnostic_calls += 1
                data = diagnostic_data(fixture, annotation)
                completion = None
                try:
                    completion = client.complete_structured(
                        system_prompt=prompt,
                        data=data,
                        schema=schema,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=min(config.model.annotation.max_tokens, 220),
                            max_attempts=1,
                            extra_body={
                                **dict(config.model.annotation.extra_body),
                                "seed": 910000 + args.seed_offset + index,
                            },
                        ),
                    )
                    diagnostic = validate_diagnostic(completion.content, data, schema["schema"])
                    record.update({
                        "diagnostic_status": "valid", "diagnostic": diagnostic,
                        "diagnostic_prompt_tokens": completion.prompt_tokens,
                        "diagnostic_completion_tokens": completion.completion_tokens,
                        "diagnostic_duration_seconds": round(completion.duration_seconds, 3),
                    })
                except (ModelError, SchemaError, OSError, ValueError) as error:
                    record.update({
                        "diagnostic_status": "failed",
                        "diagnostic_error_type": type(error).__name__, "diagnostic_error": str(error),
                    })
                    if completion is not None:
                        record["diagnostic_raw_response"] = completion.raw_content
                    elif isinstance(error, StructuredModelError):
                        record["diagnostic_raw_response"] = error.raw_content
            else:
                record["diagnostic_status"] = "not_triggered"
            records.append(record)
            atomic_write_text(output_path, json.dumps({
                "benchmark_version": 1,
                "status": "running",
                "seed_offset": args.seed_offset,
                "completed_turns": len(records),
                "trial_details": records,
            }, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
            if index % args.progress_every == 0 or record["diagnostic_status"] == "failed":
                valid = sum(item["diagnostic_status"] == "valid" for item in records)
                print(
                    f"  turns {index}/{len(control_trials)}: change_calls={change_calls} "
                    f"diagnostic_calls={diagnostic_calls} valid_diagnostics={valid}",
                    flush=True,
                )
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    baseline_records = [
        {
            "gold_resolution": item["gold_resolution"],
            "resolution": item["baseline_resolution"],
            "repeat": 1,
            "status": "valid",
        }
        for item in records
    ]
    policies: dict[str, Any] = {}
    for policy in ("symmetric", "promotion_only"):
        projected = [
            {
                "gold_resolution": item["gold_resolution"],
                "resolution": projection(item, policy),
                "repeat": 1,
                "status": "valid",
            }
            for item in records
        ]
        gains = [
            item["fixture_id"] for item in records
            if item["baseline_resolution"] != item["gold_resolution"]
            and projection(item, policy) == item["gold_resolution"]
        ]
        losses = [
            item["fixture_id"] for item in records
            if item["baseline_resolution"] == item["gold_resolution"]
            and projection(item, policy) != item["gold_resolution"]
        ]
        policies[policy] = {
            "metrics": metrics(projected, "resolution"), "gains": gains, "losses": losses,
        }
    valid_diagnostics = [item for item in records if item["diagnostic_status"] == "valid"]
    subtype = [
        {
            "fixture_id": item["fixture_id"],
            "gold": gold_resolution_kind(item["gold_classification"]),
            "predicted": item["diagnostic"]["resolution_kind"],
        }
        for item in valid_diagnostics if gold_resolution_kind(item["gold_classification"]) is not None
    ]
    result = {
        "benchmark_version": 1,
        "production_changed": False,
        "diagnostic_version": args.diagnostic_version,
        "seed_offset": args.seed_offset,
        "model_id": config.model.model_id,
        "control_artifact": str(args.control.resolve()),
        "fixture_count": len(records),
        "trigger": "commanded turn with zero effective supported state changes",
        "change_verifier_prompt_sha256": hashlib.sha256(change_prompt.encode()).hexdigest(),
        "diagnostic_prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "change_verifier_calls": change_calls,
        "diagnostic_calls": diagnostic_calls,
        "diagnostic_call_rate": round(diagnostic_calls / len(records), 3),
        "valid_diagnostics": len(valid_diagnostics),
        "diagnostic_failures": diagnostic_calls - len(valid_diagnostics),
        "baseline_metrics": metrics(baseline_records, "resolution"),
        "integration_policies": policies,
        "trigger_gold_parser_coverage": {
            "triggered": sum(item["parser_diagnostic_triggered"] and item["gold_resolution"] == "unresolved" for item in records),
            "total": sum(item["gold_resolution"] == "unresolved" for item in records),
        },
        "subtype_accuracy_on_gold_parser_cases": (
            round(sum(item["gold"] == item["predicted"] for item in subtype) / len(subtype), 3)
            if subtype else None
        ),
        "subtype_details": subtype,
        "mean_diagnostic_prompt_tokens": mean(item.get("diagnostic_prompt_tokens") for item in valid_diagnostics),
        "mean_diagnostic_completion_tokens": mean(item.get("diagnostic_completion_tokens") for item in valid_diagnostics),
        "mean_diagnostic_duration_seconds": mean(item.get("diagnostic_duration_seconds") for item in valid_diagnostics),
        "diagnostic_failure_types": dict(Counter(
            item.get("diagnostic_error_type", "unknown") for item in records
            if item["diagnostic_status"] == "failed"
        )),
        "trial_details": records,
    }
    atomic_write_text(output_path, json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = deepcopy(result)
    display.pop("trial_details", None)
    display.pop("subtype_details", None)
    print("CONDITIONAL PARSER DIAGNOSTIC SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
