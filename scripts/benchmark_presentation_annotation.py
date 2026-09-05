#!/usr/bin/env python3
"""Run and score the locked Stage 3 presentation-annotation experiment."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import statistics
from typing import Any, Iterable, Mapping

from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.presentation import PresentationEpochTracker
from hegelplayer.presentation_annotation import (
    bounded_nonbuffer_projection,
    extract_deterministic_presentation_counters,
    presentation_annotation_schema,
    validate_presentation_annotation,
)
from hegelplayer.store import RunStore, atomic_write_text


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "fixtures" / "presentation-annotation-gold"
RUN_IDS = [
    "bronze-20260903T161634053582Z", "violet-20260903T172451162493Z",
    "hoosegow-20260902T164218760112Z", "stew-20260903T111427599592Z",
]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=FIXTURE_ROOT / "locked-corpus.json")
    parser.add_argument("--prompt", type=Path, default=FIXTURE_ROOT / "prompt-v1.system.txt")
    parser.add_argument("--config", type=Path, default=ROOT / "hegelplayer.toml")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--no-manage-model", action="store_true")
    parser.add_argument(
        "--rescore-existing", type=Path,
        help="recompute scores from an existing result without making model calls",
    )
    return parser.parse_args()


def _normalized(value: object) -> str:
    return " ".join(re.findall(r"\w+", str(value).casefold(), flags=re.UNICODE))


def _mean(values: Iterable[object]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return round(statistics.mean(numbers), 3) if numbers else None


def _cue_evidence_matches(predicted: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    if predicted.get("kind") != expected.get("kind"):
        return False
    predicted_rows = set(predicted.get("source_row_ids", []))
    expected_rows = set(expected.get("accepted_source_row_ids", []))
    if not predicted_rows or not predicted_rows.issubset(expected_rows):
        return False
    value = _normalized(predicted.get("value"))
    return any(
        value == accepted
        or value in accepted
        or accepted in value
        for accepted in map(_normalized, expected.get("accepted_values", []))
    )


def _cue_matches(predicted: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    if not _cue_evidence_matches(predicted, expected):
        return False
    accepted_relations = expected.get("accepted_context_relations")
    return accepted_relations is None or predicted.get("context_relation") in accepted_relations


def score_record(record: dict[str, Any], fixture: Mapping[str, Any]) -> None:
    if record.get("status") != "valid":
        return
    response_windows = record["response"]["windows"]
    gold_windows = fixture["gold"]["windows"]
    roles = []
    interactions = []
    contents = []
    predicted_cues = []
    expected_cues = []
    high_conflicts = []
    relation_scores = []
    unmarked_conflicts = []
    explicit_location = fixture["gold"].get("explicit_buffer_location")
    if "menu_state" in record["response"]:
        accepted_menu_states = fixture["gold"]["accepted_menu_states"]
        record["menu_state_score"] = {
            "predicted": record["response"]["menu_state"],
            "gold": fixture["gold"]["menu_state"],
            "accepted": accepted_menu_states,
            "correct": record["response"]["menu_state"] in accepted_menu_states,
        }
    for response, gold in zip(response_windows, gold_windows, strict=True):
        if "interaction_role" in response:
            accepted_interactions = gold["accepted_interaction_roles"]
            accepted_contents = gold["accepted_content_domains"]
            interactions.append({
                "window_id": response["window_id"],
                "predicted": response["interaction_role"],
                "gold": gold["interaction_role"],
                "accepted": accepted_interactions,
                "confidence": response["interaction_confidence"],
                "correct": response["interaction_role"] in accepted_interactions,
            })
            contents.append({
                "window_id": response["window_id"],
                "predicted": response["content_domain"],
                "gold": gold["content_domain"],
                "accepted": accepted_contents,
                "confidence": response["content_confidence"],
                "correct": response["content_domain"] in accepted_contents,
            })
        elif "content_domain" in response:
            accepted_contents = gold["accepted_content_domains"]
            contents.append({
                "window_id": response["window_id"],
                "predicted": response["content_domain"],
                "gold": gold["content_domain"],
                "accepted": accepted_contents,
                "confidence": response.get("content_confidence"),
                "correct": response["content_domain"] in accepted_contents,
            })
        else:
            accepted_roles = gold.get("accepted_window_roles", [gold["primary_window_role"]])
            role_correct = response["primary_window_role"] in accepted_roles
            roles.append({
                "window_id": response["window_id"],
                "predicted": response["primary_window_role"],
                "gold": gold["primary_window_role"],
                "accepted": accepted_roles,
                "confidence": response["confidence"],
                "correct": role_correct,
            })
        for cue in response["cues"]:
            matches = [item for item in gold["expected_cues"] if _cue_matches(cue, item)]
            scored = {
                **cue, "window_id": response["window_id"],
                "confidence": cue.get("confidence", response.get("confidence")),
                "correct": bool(matches),
            }
            predicted_cues.append(scored)
            evidence_matches = [
                item for item in gold["expected_cues"]
                if _cue_evidence_matches(cue, item)
            ]
            if cue["kind"] == "displayed_location_candidate" and evidence_matches:
                accepted_relations = evidence_matches[0].get("accepted_context_relations")
                if accepted_relations is not None:
                    relation_scores.append({
                        "window_id": response["window_id"],
                        "predicted": cue.get("context_relation"),
                        "accepted": accepted_relations,
                        "correct": cue.get("context_relation") in accepted_relations,
                    })
            if (
                cue["kind"] == "displayed_location_candidate"
                and explicit_location
                and _normalized(cue["value"]) != _normalized(explicit_location)
            ):
                if (
                    "context_relation" not in cue
                    and cue.get("confidence", response.get("confidence")) == "high"
                ):
                    high_conflicts.append(scored)
                elif cue.get("context_relation") != "conflicting":
                    unmarked_conflicts.append(scored)
        for cue in gold["expected_cues"]:
            expected_cues.append({
                **cue, "window_id": gold["window_id"],
                "matched": any(_cue_matches(item, cue) for item in response["cues"]),
            })
    record.update({
        "role_scores": roles,
        "interaction_scores": interactions,
        "content_scores": contents,
        "predicted_cue_scores": predicted_cues,
        "expected_cue_scores": expected_cues,
        "high_confidence_buffer_conflicts": high_conflicts,
        "location_context_relation_scores": relation_scores,
        "unmarked_buffer_conflicts": unmarked_conflicts,
    })


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def metrics(records: list[Mapping[str, Any]]) -> dict[str, Any]:
    valid = [item for item in records if item.get("status") == "valid"]
    roles = [score for item in valid for score in item.get("role_scores", [])]
    interactions = [score for item in valid for score in item.get("interaction_scores", [])]
    contents = [score for item in valid for score in item.get("content_scores", [])]
    predicted = [score for item in valid for score in item.get("predicted_cue_scores", [])]
    expected = [score for item in valid for score in item.get("expected_cue_scores", [])]
    menu_states = [item["menu_state_score"] for item in valid if "menu_state_score" in item]
    gold_menus = [item for item in menu_states if item["gold"] == "menu"]
    predicted_menus_v4 = [item for item in menu_states if item["predicted"] == "menu"]
    high = [item for item in predicted if item["confidence"] == "high"]
    obvious = [item for item in expected if item.get("obvious")]
    menus = [item for item in roles if item["gold"] == "menu"]
    predicted_menus = [item for item in roles if item["predicted"] == "menu"]
    inline_help = [
        item for record in valid if record["fixture_id"] == "survey-violet-enter-help"
        for item in record.get("role_scores", [])
    ]
    active = [item for item in interactions if item["gold"] == "active_choice"]
    predicted_active = [item for item in interactions if item["predicted"] == "active_choice"]
    help_content = [item for item in contents if item["gold"] == "help_or_information"]
    predicted_help = [item for item in contents if item["predicted"] == "help_or_information"]
    relations = [
        score for item in valid for score in item.get("location_context_relation_scores", [])
    ]
    conflict_controls = [
        item for item in valid if item["fixture_id"] == "synthetic-explicit-buffer-conflict"
    ]
    time_controls = [item for item in valid if item["fixture_id"] == "synthetic-time-remaining"]
    kinds = sorted({str(item["kind"]) for item in [*predicted, *expected]})
    cue_by_kind = {}
    for kind in kinds:
        predictions = [item for item in predicted if item["kind"] == kind]
        gold = [item for item in expected if item["kind"] == kind]
        cue_by_kind[kind] = {
            "predicted": len(predictions), "gold": len(gold),
            "correct": sum(item["correct"] for item in predictions),
            "precision": _ratio(sum(item["correct"] for item in predictions), len(predictions)),
            "recall": _ratio(sum(item["matched"] for item in gold), len(gold)),
        }
    confidence = {}
    for level in ("low", "medium", "high"):
        role_group = [item for item in roles if item["confidence"] == level]
        cue_group = [item for item in predicted if item["confidence"] == level]
        confidence[level] = {
            "windows": len(role_group),
            "role_accuracy": _ratio(sum(item["correct"] for item in role_group), len(role_group)),
            "cues": len(cue_group),
            "cue_precision": _ratio(sum(item["correct"] for item in cue_group), len(cue_group)),
        }
    return {
        "calls": len(records), "valid": len(valid), "validity": _ratio(len(valid), len(records)),
        "role_accuracy": _ratio(sum(item["correct"] for item in roles), len(roles)),
        "menu_role_accuracy": _ratio(sum(item["correct"] for item in menus), len(menus)),
        "menu_role_precision": _ratio(
            sum(item["correct"] for item in predicted_menus), len(predicted_menus)
        ),
        "inline_help_grid_role_correct": bool(
            inline_help and all(item["predicted"] != "menu" for item in inline_help)
        ),
        "interaction_accuracy": _ratio(
            sum(item["correct"] for item in interactions), len(interactions)
        ),
        "content_accuracy": _ratio(sum(item["correct"] for item in contents), len(contents)),
        "menu_state_accuracy": _ratio(
            sum(item["correct"] for item in menu_states), len(menu_states)
        ),
        "menu_state_recall": _ratio(
            sum(item["correct"] for item in gold_menus), len(gold_menus)
        ),
        "menu_state_precision": _ratio(
            sum(item["correct"] for item in predicted_menus_v4), len(predicted_menus_v4)
        ),
        "active_choice_recall": _ratio(sum(item["correct"] for item in active), len(active)),
        "active_choice_precision": _ratio(
            sum(item["correct"] for item in predicted_active), len(predicted_active)
        ),
        "help_content_recall": _ratio(
            sum(item["correct"] for item in help_content), len(help_content)
        ),
        "help_content_precision": _ratio(
            sum(item["correct"] for item in predicted_help), len(predicted_help)
        ),
        "cue_precision": _ratio(sum(item["correct"] for item in predicted), len(predicted)),
        "cue_recall": _ratio(sum(item["matched"] for item in expected), len(expected)),
        "high_confidence_cue_precision": _ratio(sum(item["correct"] for item in high), len(high)),
        "obvious_labeled_field_recall": _ratio(sum(item["matched"] for item in obvious), len(obvious)),
        "high_confidence_buffer_conflicts": sum(
            len(item.get("high_confidence_buffer_conflicts", [])) for item in valid
        ),
        "location_context_relation_accuracy": _ratio(
            sum(item["correct"] for item in relations), len(relations)
        ),
        "unmarked_buffer_conflicts": sum(
            len(item.get("unmarked_buffer_conflicts", [])) for item in valid
        ),
        "constructed_conflict_explicitly_marked": bool(
            conflict_controls and all(
                any(
                    cue.get("kind") == "displayed_location_candidate"
                    and cue.get("context_relation") == "conflicting"
                    for cue in item.get("response", {}).get("windows", [{}])[0].get("cues", [])
                )
                for item in conflict_controls
            )
        ),
        "time_remaining_extracted": bool(
            time_controls and all(
                any(
                    cue.get("kind") == "time" and cue.get("correct")
                    for cue in item.get("predicted_cue_scores", [])
                )
                for item in time_controls
            )
        ),
        "cue_by_kind": cue_by_kind,
        "confidence_calibration": confidence,
    }


def deterministic_counter_metrics(fixtures: list[Mapping[str, Any]]) -> dict[str, Any]:
    predicted = []
    expected = []
    for fixture in fixtures:
        context = fixture["input"]["untrusted_game_context"]
        actual = extract_deterministic_presentation_counters(
            context["current_nonbuffer_window_display"]
        )
        gold = fixture["gold"].get("expected_deterministic_cues", [])
        for item in actual:
            matches = [
                cue for cue in gold
                if item.get("window_id") == cue.get("window_id")
                and _cue_evidence_matches(item, cue)
            ]
            predicted.append({**item, "fixture_id": fixture["id"], "correct": bool(matches)})
        for cue in gold:
            matched = any(
                item.get("window_id") == cue.get("window_id")
                and _cue_evidence_matches(item, cue)
                for item in actual
            )
            expected.append({**cue, "fixture_id": fixture["id"], "matched": matched})
    false_rooms_visited = [
        item for item in predicted
        if not item["correct"] and item["kind"] == "moves_or_turns"
    ]
    return {
        "predicted": len(predicted),
        "gold": len(expected),
        "correct": sum(item["correct"] for item in predicted),
        "precision": _ratio(sum(item["correct"] for item in predicted), len(predicted)),
        "recall": _ratio(sum(item["matched"] for item in expected), len(expected)),
        "false_moves_or_turns": len(false_rooms_visited),
        "time_remaining_extracted": any(
            item["fixture_id"] == "synthetic-time-remaining" and item["matched"]
            for item in expected
        ),
    }


def estimate_live_call_rate() -> dict[str, Any]:
    calls = turns = 0
    per_run = {}
    counter = re.compile(r"\b(Score|Moves|Turns|Time):\s*\S+", re.I)
    for run_id in RUN_IDS:
        store = RunStore(ROOT / "runs" / run_id)
        game = store.read_manifest().get("game", {})
        tracker = PresentationEpochTracker(str(game.get("sha256") or run_id))
        previous_text = None
        run_calls = run_turns = 0
        for turn in store.turns():
            if turn.presentation is None:
                continue
            run_turns += 1
            epoch = tracker.observe(turn.presentation)
            projection = bounded_nonbuffer_projection(turn.presentation)
            text = "\n".join(
                str(row["text"]) for window in projection["windows"] for row in window["rows"]
            )
            normalized = counter.sub(lambda match: f"{match.group(1)}:<counter>", text)
            should_call = previous_text is None or epoch["transition"] or normalized != previous_text
            run_calls += int(should_call)
            previous_text = normalized
        per_run[run_id] = {"turns": run_turns, "estimated_calls": run_calls}
        turns += run_turns
        calls += run_calls
    return {"turns": turns, "estimated_calls": calls, "estimated_call_rate": _ratio(calls, turns), "runs": per_run}


def experiment_scores(
    records: list[dict[str, Any]], fixtures: list[Mapping[str, Any]], contract_version: str
) -> tuple[dict[str, Any], dict[str, Any], dict[str, bool]]:
    per_repeat = {
        str(repeat): metrics([item for item in records if item["repeat"] == repeat])
        for repeat in range(1, 4)
    }
    pooled = metrics(records)
    deterministic = deterministic_counter_metrics(fixtures) if contract_version == "v4" else None
    if deterministic is not None:
        pooled["deterministic_counters"] = deterministic
    unique_gold_counts = Counter(
        cue["kind"]
        for fixture in fixtures for window in fixture["gold"]["windows"]
        for cue in window["expected_cues"]
    )
    supported_kinds = {
        kind: values
        for kind, values in pooled["cue_by_kind"].items()
        if unique_gold_counts[kind] >= 10
    }
    if contract_version == "v4":
        criteria = {
            "validity_at_least_98pct": (
                pooled["validity"] is not None and pooled["validity"] >= 0.98
            ),
            "high_confidence_cue_precision_at_least_95pct": (
                pooled["high_confidence_cue_precision"] is not None
                and pooled["high_confidence_cue_precision"] >= 0.95
            ),
            "cue_kinds_with_ten_examples_at_least_90pct_precision": all(
                value["precision"] is not None and value["precision"] >= 0.90
                for value in supported_kinds.values()
            ),
            "menu_state_precision_and_recall_at_least_90pct_each_repeat": all(
                value["menu_state_precision"] is not None
                and value["menu_state_precision"] >= 0.90
                and value["menu_state_recall"] is not None
                and value["menu_state_recall"] >= 0.90
                for value in per_repeat.values()
            ),
            "help_content_precision_and_recall_at_least_90pct_each_repeat": all(
                value["help_content_precision"] is not None
                and value["help_content_precision"] >= 0.90
                and value["help_content_recall"] is not None
                and value["help_content_recall"] >= 0.90
                for value in per_repeat.values()
            ),
            "location_context_relation_at_least_90pct_each_repeat": all(
                value["location_context_relation_accuracy"] is not None
                and value["location_context_relation_accuracy"] >= 0.90
                for value in per_repeat.values()
            ),
            "constructed_conflict_marked_each_repeat": all(
                value["constructed_conflict_explicitly_marked"]
                for value in per_repeat.values()
            ),
            "no_context_conflict_labeled_consistent": pooled["unmarked_buffer_conflicts"] == 0,
            "deterministic_counters_100pct_precision_and_recall": (
                deterministic is not None
                and deterministic["precision"] == 1.0
                and deterministic["recall"] == 1.0
                and deterministic["false_moves_or_turns"] == 0
                and deterministic["time_remaining_extracted"]
            ),
        }
        return pooled, per_repeat, criteria
    if contract_version == "v3":
        criteria = {
            "validity_at_least_98pct": (
                pooled["validity"] is not None and pooled["validity"] >= 0.98
            ),
            "high_confidence_cue_precision_at_least_95pct": (
                pooled["high_confidence_cue_precision"] is not None
                and pooled["high_confidence_cue_precision"] >= 0.95
            ),
            "cue_kinds_with_ten_examples_at_least_90pct_precision": all(
                value["precision"] is not None and value["precision"] >= 0.90
                for value in supported_kinds.values()
            ),
            "active_choice_precision_and_recall_at_least_90pct_each_repeat": all(
                value["active_choice_precision"] is not None
                and value["active_choice_precision"] >= 0.90
                and value["active_choice_recall"] is not None
                and value["active_choice_recall"] >= 0.90
                for value in per_repeat.values()
            ),
            "help_content_precision_and_recall_at_least_90pct_each_repeat": all(
                value["help_content_precision"] is not None
                and value["help_content_precision"] >= 0.90
                and value["help_content_recall"] is not None
                and value["help_content_recall"] >= 0.90
                for value in per_repeat.values()
            ),
            "location_context_relation_at_least_90pct_each_repeat": all(
                value["location_context_relation_accuracy"] is not None
                and value["location_context_relation_accuracy"] >= 0.90
                for value in per_repeat.values()
            ),
            "constructed_conflict_marked_each_repeat": all(
                value["constructed_conflict_explicitly_marked"]
                for value in per_repeat.values()
            ),
            "no_context_conflict_labeled_consistent": pooled["unmarked_buffer_conflicts"] == 0,
            "obvious_labeled_field_recall_at_least_80pct_each_repeat": all(
                value["obvious_labeled_field_recall"] is not None
                and value["obvious_labeled_field_recall"] >= 0.80
                for value in per_repeat.values()
            ),
            "time_remaining_extracted_each_repeat": all(
                value["time_remaining_extracted"] for value in per_repeat.values()
            ),
        }
        return pooled, per_repeat, criteria
    shared_criteria = {
        "validity_at_least_98pct": pooled["validity"] is not None and pooled["validity"] >= 0.98,
        "reviewed_high_confidence_precision_at_least_95pct": (
            pooled["high_confidence_cue_precision"] is not None
            and pooled["high_confidence_cue_precision"] >= 0.95
        ),
        "no_high_confidence_buffer_conflict": pooled["high_confidence_buffer_conflicts"] == 0,
        "cue_kinds_with_ten_examples_at_least_90pct_precision": all(
            value["precision"] is not None and value["precision"] >= 0.90
            for value in supported_kinds.values()
        ),
        "menu_role_accuracy_at_least_90pct_each_repeat": all(
            value["menu_role_accuracy"] is not None and value["menu_role_accuracy"] >= 0.90
            for value in per_repeat.values()
        ),
        "obvious_labeled_field_recall_at_least_80pct_each_repeat": all(
            value["obvious_labeled_field_recall"] is not None
            and value["obvious_labeled_field_recall"] >= 0.80
            for value in per_repeat.values()
        ),
        "inline_help_grid_not_reclassified_each_repeat": all(
            value["inline_help_grid_role_correct"] for value in per_repeat.values()
        ),
    }
    if contract_version == "v1":
        criteria = {
            **shared_criteria,
            "role_accuracy_at_least_90pct_each_repeat": all(
                value["role_accuracy"] is not None and value["role_accuracy"] >= 0.90
                for value in per_repeat.values()
            ),
        }
    else:
        criteria = {
            **shared_criteria,
            "menu_role_precision_at_least_90pct_each_repeat": all(
                value["menu_role_precision"] is not None
                and value["menu_role_precision"] >= 0.90
                for value in per_repeat.values()
            ),
        }
    return pooled, per_repeat, criteria


def main() -> None:
    args = arguments()
    if args.trials != 3:
        raise SystemExit("the locked protocol requires exactly three matched repetitions")
    corpus = json.loads(args.fixtures.resolve().read_text(encoding="utf-8"))
    fixtures = corpus["fixtures"]
    contract_version = str(corpus.get("annotation_contract_version") or "v1")
    annotation_schema = presentation_annotation_schema(contract_version)
    projection_key = (
        "current_nonbuffer_projection"
        if contract_version == "v1"
        else "current_nonbuffer_window_display"
    )
    prompt = args.prompt.resolve().read_text(encoding="utf-8")
    if args.rescore_existing is not None:
        result = json.loads(args.rescore_existing.resolve().read_text(encoding="utf-8"))
        by_id = {fixture["id"]: fixture for fixture in fixtures}
        records = result["records"]
        for record in records:
            score_record(record, by_id[record["fixture_id"]])
        pooled, per_repeat, criteria = experiment_scores(records, fixtures, contract_version)
        result.update({
            "pooled_metrics": pooled,
            "metrics_by_repeat": per_repeat,
            "comparison": {"success": all(criteria.values()), "criteria": criteria},
            "scoring_revision": (
                "Counts the predeclared ten-example cue threshold on unique fixtures, not "
                "matched repetitions, and defines the inline-help control as not-menu."
            ),
        })
        atomic_write_text(
            args.output.resolve(),
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
        print(json.dumps({
            "comparison": result["comparison"], "pooled_metrics": pooled,
        }, indent=2, sort_keys=True))
        return
    config = load_config(args.config.resolve())
    runtime = OMLXRuntime(config.model.base_url, config.model.timeout_seconds)
    if not args.no_manage_model:
        runtime.preflight(config.model.model_id)
        print(f"Loading {config.model.model_id}...", flush=True)
        runtime.load(config.model.model_id)
    client = OpenAICompatibleClient(
        config.model.base_url, config.model.model_id, config.model.timeout_seconds,
        require_native_schema_enforcement=config.model.backend == "omlx",
    )
    records = []
    total = len(fixtures) * args.trials
    try:
        print(f"Starting locked presentation annotation: {total} calls", flush=True)
        for repeat in range(1, args.trials + 1):
            for fixture in fixtures:
                seed = 830000 + repeat
                record: dict[str, Any] = {
                    "fixture_id": fixture["id"], "source": fixture["source"],
                    "repeat": repeat, "seed": seed,
                }
                completion = None
                try:
                    completion = client.complete_structured(
                        system_prompt=prompt,
                        data=fixture["input"],
                        schema=annotation_schema,
                        generation=GenerationConfig(
                            temperature=0.0,
                            max_tokens=max(500, config.model.annotation.max_tokens),
                            max_attempts=1,
                            extra_body={**dict(config.model.annotation.extra_body), "seed": seed},
                        ),
                    )
                    validate_presentation_annotation(
                        completion.content,
                        fixture["input"]["untrusted_game_context"][projection_key],
                    )
                    record.update({
                        "status": "valid", "response": dict(completion.content),
                        "raw_response": completion.raw_content,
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
                score_record(record, fixture)
                records.append(record)
                if len(records) % args.progress_every == 0 or record["status"] != "valid":
                    print(f"  {len(records)}/{total}: valid={sum(x['status']=='valid' for x in records)}", flush=True)
    finally:
        if not args.no_manage_model:
            print("Unloading model...", flush=True)
            runtime.unload()

    pooled, per_repeat, criteria = experiment_scores(records, fixtures, contract_version)
    response_hashes: dict[str, set[str]] = defaultdict(set)
    for record in records:
        if record.get("status") == "valid":
            response_hashes[record["fixture_id"]].add(hashlib.sha256(
                json.dumps(record["response"], sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest())
    result = {
        "benchmark_version": {"v1": 1, "v2": 2, "v3": 3, "v4": 4}[contract_version],
        "annotation_contract_version": contract_version,
        "fixture_count": len(fixtures), "trials_per_fixture": args.trials,
        "model_id": config.model.model_id, "temperature": 0.0,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "production_changed": False,
        "pooled_metrics": pooled, "metrics_by_repeat": per_repeat,
        "comparison": {"success": all(criteria.values()), "criteria": criteria},
        "exact_response_stability": {
            "stable_fixtures": sum(len(values) == 1 for values in response_hashes.values()),
            "valid_fixture_families": len(response_hashes),
            "unstable_fixture_ids": sorted(key for key, values in response_hashes.items() if len(values) > 1),
        },
        "cost": {
            "mean_prompt_tokens": _mean(item.get("prompt_tokens") for item in records),
            "mean_completion_tokens": _mean(item.get("completion_tokens") for item in records),
            "mean_latency_seconds": _mean(item.get("duration_seconds") for item in records),
            "total_tokens": sum(int(item.get("prompt_tokens") or 0) + int(item.get("completion_tokens") or 0) for item in records),
            "total_latency_seconds": round(sum(float(item.get("duration_seconds") or 0) for item in records), 3),
        },
        "estimated_live_invocation": estimate_live_call_rate(),
        "records": records,
    }
    atomic_write_text(args.output.resolve(), json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: result[key] for key in (
        "comparison", "pooled_metrics", "exact_response_stability", "cost", "estimated_live_invocation"
    )}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
