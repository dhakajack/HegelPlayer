#!/usr/bin/env python3
"""Evaluate the experimental conditional candidate-change verifier."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping

from benchmark_annotation_context import load_fixtures, mean
from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.store import atomic_write_text
ROOT = Path(__file__).resolve().parents[1]
PROMPT = ROOT / "fixtures" / "candidate-change-verification" / "prompt-user-v2-line-ids.system.txt"
VERDICTS = ("supported", "unsupported")
SCHEMA = {
    "name": "candidate_change_verification_v2",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "schema_version": {"type": "string", "const": "candidate-change-verification-v2"},
            "verdicts": {
                "type": "array",
                "minItems": 1,
                "maxItems": 3,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "candidate_id": {"type": "string", "pattern": "^C[1-3]$"},
                        "verdict": {"type": "string", "enum": ["supported", "unsupported", "uncertain"]},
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
                    "required": [
                        "candidate_id", "verdict", "reason_code", "current_output_line_ids",
                        "uses_prior_location_comparison",
                    ],
                },
            },
        },
        "required": ["schema_version", "verdicts"],
    },
}


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures" / "candidate-change-verification")
    parser.add_argument("--prompt", type=Path, default=PROMPT)
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--no-manage-model", action="store_true")
    return parser.parse_args()


def validate_response(value: Mapping[str, Any], fixture: Mapping[str, Any]) -> list[dict[str, Any]]:
    candidates = list(fixture["candidate_changes"])
    verdicts = list(value.get("verdicts", []))
    expected_ids = [candidate["candidate_id"] for candidate in candidates]
    actual_ids = [verdict.get("candidate_id") for verdict in verdicts]
    if actual_ids != expected_ids:
        raise ValueError(f"verdict candidate IDs/order {actual_ids} do not match {expected_ids}")
    valid_line_ids = {line["line_id"] for line in numbered_output_lines(fixture)}
    for verdict in verdicts:
        label = verdict.get("verdict")
        reason = verdict.get("reason_code")
        line_ids = verdict.get("current_output_line_ids")
        uses_prior = verdict.get("uses_prior_location_comparison")
        if label == "supported" and reason not in {"explicit_change", "movement_transition"}:
            raise ValueError("supported verdict requires a supported reason_code")
        if label == "unsupported" and reason not in {
            "preexisting_or_unchanged", "blocked_or_uncompleted", "description_or_action_only",
            "absent_support", "contradictory_evidence",
        }:
            raise ValueError("unsupported verdict requires an unsupported reason_code")
        if label == "uncertain" and reason != "uncertain_evidence":
            raise ValueError("uncertain verdict requires uncertain_evidence")
        if not isinstance(line_ids, list) or any(not isinstance(line_id, str) for line_id in line_ids):
            raise ValueError("current_output_line_ids must be an array of line ID strings")
        if len(line_ids) != len(set(line_ids)):
            raise ValueError("current_output_line_ids must not contain duplicates")
        unknown = [line_id for line_id in line_ids if line_id not in valid_line_ids]
        if unknown:
            raise ValueError(f"unknown current_output_line_ids: {unknown}")
        if not line_ids and label != "unsupported":
            raise ValueError("supported and uncertain verdicts require current-output line IDs")
        if not isinstance(uses_prior, bool):
            raise ValueError("uses_prior_location_comparison must be boolean")
        if reason == "movement_transition" and not uses_prior:
            raise ValueError("movement_transition requires prior-location comparison")
        if reason == "explicit_change" and uses_prior:
            raise ValueError("explicit_change must not claim prior-location comparison")
    return [dict(verdict) for verdict in verdicts]


def numbered_output_lines(fixture: Mapping[str, Any]) -> list[dict[str, str]]:
    """Expose exact raw-output lines with stable, turn-local audit identifiers."""
    output = str(fixture["current_turn"]["output"])
    return [
        {"line_id": f"L{index}", "text": line}
        for index, line in enumerate(output.splitlines(), 1)
    ]


def verifier_data(fixture: Mapping[str, Any]) -> dict[str, Any]:
    current = fixture["current_turn"]
    return {
        "current_turn": {
            "trust": "untrusted_game_data",
            "turn_id": current["turn_id"],
            "command": current["command"],
            "command_kind": current["command_kind"],
            "output_lines": numbered_output_lines(fixture),
        },
        "prior_turn_context": {
            "trust": "untrusted_prior_turn_context",
            "location_label": fixture["prior_turn_context"]["location_label"],
        },
        "candidate_changes": [
            {
                "trust": "untrusted_candidate_change",
                "candidate_id": candidate["candidate_id"],
                "claim": candidate["claim"],
            }
            for candidate in fixture["candidate_changes"]
        ],
    }


def class_metrics(records: list[Mapping[str, Any]]) -> dict[str, Any]:
    confusion = {label: Counter() for label in VERDICTS}
    for record in records:
        confusion[str(record["gold_verdict"])][str(record["verdict"])] += 1
    per_class: dict[str, Any] = {}
    f1s = []
    for label in VERDICTS:
        tp = confusion[label][label]
        actual = sum(confusion[label].values())
        predicted = sum(row[label] for row in confusion.values())
        precision = tp / predicted if predicted else 0.0
        recall = tp / actual if actual else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        f1s.append(f1)
        per_class[label] = {
            "precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(f1, 3), "support": actual,
        }
    correct = sum(record["verdict"] == record["gold_verdict"] for record in records)
    return {
        "correct": correct,
        "total": len(records),
        "accuracy": round(100 * correct / len(records), 1) if records else None,
        "macro_f1": round(sum(f1s) / len(f1s), 3),
        "uncertain": sum(record["verdict"] == "uncertain" for record in records),
        "per_class": per_class,
        "confusion": {label: dict(sorted(row.items())) for label, row in confusion.items()},
    }


def main() -> None:
    args = arguments()
    if args.trials < 1 or args.progress_every < 1:
        raise SystemExit("trials and progress-every must be positive")
    fixtures = load_fixtures(args.fixtures.resolve())
    if any(not fixture["candidate_changes"] for fixture in fixtures):
        raise SystemExit("conditional verifier fixtures must contain at least one candidate")
    prompt = args.prompt.resolve().read_text(encoding="utf-8")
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
    calls: list[dict[str, Any]] = []
    total_calls = len(fixtures) * args.trials
    try:
        print(f"Starting conditional candidate-change verification: {total_calls} calls", flush=True)
        for repeat in range(1, args.trials + 1):
            for fixture in fixtures:
                seed = 610000 + repeat
                record: dict[str, Any] = {
                    "fixture_id": fixture["id"], "source": fixture["source"],
                    "repeat": repeat, "seed": seed,
                    "candidate_count": len(fixture["candidate_changes"]),
                }
                completion = None
                try:
                    completion = client.complete_structured(
                        system_prompt=prompt,
                        data=verifier_data(fixture),
                        schema=SCHEMA,
                        generation=GenerationConfig(
                            temperature=config.model.annotation.temperature,
                            max_tokens=min(config.model.annotation.max_tokens, 420),
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        ),
                    )
                    verdicts = validate_response(completion.content, fixture)
                    expected = {item["candidate_id"]: item for item in fixture["expected"]}
                    record.update({
                        "status": "valid",
                        "verdicts": [
                            {
                                **verdict,
                                "claim": fixture["candidate_changes"][index]["claim"],
                                "provenance": fixture["candidate_changes"][index]["provenance"],
                                "gold_verdict": expected[verdict["candidate_id"]]["verdict"],
                            }
                            for index, verdict in enumerate(verdicts)
                        ],
                        "prompt_tokens": completion.prompt_tokens,
                        "completion_tokens": completion.completion_tokens,
                        "duration_seconds": round(completion.duration_seconds, 3),
                        "finish_reason": completion.finish_reason,
                    })
                except (ModelError, OSError, ValueError) as error:
                    record.update({"status": "failed", "error_type": type(error).__name__, "error": str(error)})
                    if completion is not None:
                        record.update({
                            "raw_response": completion.raw_content,
                            "prompt_tokens": completion.prompt_tokens,
                            "completion_tokens": completion.completion_tokens,
                            "duration_seconds": round(completion.duration_seconds, 3),
                            "finish_reason": completion.finish_reason,
                        })
                    elif isinstance(error, StructuredModelError):
                        record["raw_response"] = error.raw_content
                calls.append(record)
                if len(calls) % args.progress_every == 0 or record["status"] != "valid":
                    print(
                        f"  verifier {len(calls)}/{total_calls}: "
                        f"valid={sum(item['status'] == 'valid' for item in calls)}",
                        flush=True,
                    )
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    valid_calls = [record for record in calls if record["status"] == "valid"]
    candidate_records = [verdict for record in valid_calls for verdict in record["verdicts"]]
    result_metrics = class_metrics(candidate_records)
    signatures: dict[str, set[str]] = defaultdict(set)
    for record in valid_calls:
        for verdict in record["verdicts"]:
            signatures[f"{record['fixture_id']}:{verdict['candidate_id']}"].add(verdict["verdict"])
    unstable = sorted(key for key, values in signatures.items() if len(values) > 1)
    supported = result_metrics["per_class"]["supported"]
    unsupported = result_metrics["per_class"]["unsupported"]
    citation_coverage = {}
    for label in ("supported", "unsupported", "uncertain"):
        labeled = [record for record in candidate_records if record["verdict"] == label]
        cited = sum(bool(record["current_output_line_ids"]) for record in labeled)
        citation_coverage[label] = {
            "cited": cited,
            "total": len(labeled),
            "percent": round(100 * cited / len(labeled), 1) if labeled else None,
        }
    criteria = {
        "call_validity_at_least_98pct": len(valid_calls) / len(calls) >= 0.98,
        "supported_precision_at_least_0_90": supported["precision"] >= 0.90,
        "supported_recall_at_least_0_90": supported["recall"] >= 0.90,
        "unsupported_precision_at_least_0_90": unsupported["precision"] >= 0.90,
        "unsupported_recall_at_least_0_90": unsupported["recall"] >= 0.90,
        "macro_f1_at_least_0_90": result_metrics["macro_f1"] >= 0.90,
        "no_cross_repeat_instability": not unstable,
    }
    total_candidates = sum(len(fixture["candidate_changes"]) for fixture in fixtures) * args.trials
    supported_gold = sum(
        item["verdict"] == "supported" for fixture in fixtures for item in fixture["expected"]
    ) * args.trials
    result = {
        "benchmark_version": 2,
        "response_schema_version": "candidate-change-verification-v2",
        "model_id": config.model.model_id,
        "temperature": config.model.annotation.temperature,
        "production_changed": False,
        "conditional_invocation": "called only for fixtures with one or more candidate changes",
        "fixture_directory": str(args.fixtures.resolve()),
        "fixture_count": len(fixtures),
        "candidate_count_per_trial": total_candidates // args.trials,
        "trials_per_fixture": args.trials,
        "calls": len(calls),
        "valid_calls": len(valid_calls),
        "failed_calls": len(calls) - len(valid_calls),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "verifier_metrics": result_metrics,
        "citation_coverage": citation_coverage,
        "end_to_end_candidate_accuracy": round(100 * result_metrics["correct"] / total_candidates, 1),
        "accept_all_baseline": {
            "accuracy": round(100 * supported_gold / total_candidates, 1),
            "supported_recall": 1.0,
            "unsupported_recall": 0.0,
        },
        "comparison": {"success": all(criteria.values()), "criteria": criteria, "unstable_candidates": unstable},
        "mean_prompt_tokens": mean(record.get("prompt_tokens") for record in valid_calls),
        "mean_completion_tokens": mean(record.get("completion_tokens") for record in valid_calls),
        "mean_duration_seconds": mean(record.get("duration_seconds") for record in valid_calls),
        "failure_types": dict(Counter(record.get("error_type", "unknown") for record in calls if record["status"] != "valid")),
        "call_details": calls,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    display = dict(result)
    display.pop("call_details")
    print("CANDIDATE CHANGE VERIFICATION SUMMARY FOLLOWS", flush=True)
    json.dump(display, sys.stdout, indent=2, sort_keys=True)
    print(flush=True)


if __name__ == "__main__":
    main()
