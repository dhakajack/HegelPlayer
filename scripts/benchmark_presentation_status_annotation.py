#!/usr/bin/env python3
"""Run the locked gameplay-lane status/spatial annotation experiment."""

from __future__ import annotations

import argparse, hashlib, json, re, statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from hegelplayer.config import GenerationConfig, load_config
from hegelplayer.model import ModelError, OMLXRuntime, OpenAICompatibleClient, StructuredModelError
from hegelplayer.presentation_status_annotation import (
    PRESENTATION_STATUS_ANNOTATION_SCHEMA, validate_presentation_status_annotation,
)
from hegelplayer.store import atomic_write_text

ROOT=Path(__file__).resolve().parents[1]
FIXTURES=ROOT/"fixtures/presentation-status-annotation"

def args() -> argparse.Namespace:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixtures",type=Path,default=FIXTURES/"locked-corpus-v1.json")
    p.add_argument("--prompt",type=Path,default=FIXTURES/"prompt-v1.system.txt")
    p.add_argument("--config",type=Path,default=ROOT/"hegelplayer.toml")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--trials",type=int,default=3)
    p.add_argument("--progress-every",type=int,default=10)
    return p.parse_args()

def norm(v: object) -> str:
    return " ".join(re.findall(r"\w+",str(v).casefold(),flags=re.UNICODE))

def cue_match(actual: Mapping[str,Any], expected: Mapping[str,Any]) -> bool:
    if actual.get("kind")!=expected.get("kind"): return False
    rows=set(actual.get("source_row_ids",[]))
    if not rows or not rows.issubset(set(expected.get("accepted_source_row_ids",[]))): return False
    value=norm(actual.get("value"))
    if not any(value==norm(v) or value in norm(v) or norm(v) in value for v in expected["accepted_values"]):
        return False
    return actual.get("context_relation") in expected["accepted_context_relations"]

def score(record: dict[str,Any], fixture: Mapping[str,Any]) -> None:
    if record.get("status")!="valid": return
    predicted=[]; expected=[]; relations=[]
    for actual,gold in zip(record["response"]["windows"],fixture["gold"]["windows"],strict=True):
        for cue in actual["cues"]:
            ok=any(cue_match(cue,item) for item in gold["expected_cues"])
            predicted.append({**cue,"correct":ok})
            if cue["kind"]=="displayed_location_candidate":
                evidence=[x for x in gold["expected_cues"] if x["kind"]==cue["kind"] and
                    set(cue["source_row_ids"]).issubset(set(x["accepted_source_row_ids"])) and
                    any(norm(cue["value"])==norm(v) for v in x["accepted_values"])]
                if evidence: relations.append(cue["context_relation"] in evidence[0]["accepted_context_relations"])
        for cue in gold["expected_cues"]:
            expected.append({**cue,"matched":any(cue_match(x,cue) for x in actual["cues"])})
    record["predicted_cues"]=predicted; record["expected_cues"]=expected
    record["relation_scores"]=relations

def ratio(a:int,b:int)->float|None: return round(a/b,6) if b else None

def metrics(records:list[Mapping[str,Any]])->dict[str,Any]:
    valid=[r for r in records if r.get("status")=="valid"]
    pred=[c for r in valid for c in r.get("predicted_cues",[])]
    gold=[c for r in valid for c in r.get("expected_cues",[])]
    high=[c for c in pred if c["confidence"]=="high"]
    by_kind={}
    for kind in ("displayed_location_candidate","displayed_spatial_direction"):
        p=[c for c in pred if c["kind"]==kind]; g=[c for c in gold if c["kind"]==kind]
        by_kind[kind]={"predicted":len(p),"gold":len(g),"correct":sum(c["correct"] for c in p),
            "precision":ratio(sum(c["correct"] for c in p),len(p)),
            "recall":ratio(sum(c["matched"] for c in g),len(g))}
    conflicts=[r for r in valid if r["fixture_id"]=="synthetic-explicit-buffer-conflict"]
    return {"calls":len(records),"valid":len(valid),"validity":ratio(len(valid),len(records)),
        "cue_precision":ratio(sum(c["correct"] for c in pred),len(pred)),
        "cue_recall":ratio(sum(c["matched"] for c in gold),len(gold)),
        "high_confidence_precision":ratio(sum(c["correct"] for c in high),len(high)),
        "cue_by_kind":by_kind,
        "location_relation_accuracy":ratio(sum(r for x in valid for r in x.get("relation_scores",[])),sum(len(x.get("relation_scores",[])) for x in valid)),
        "conflict_marked":bool(conflicts) and all(any(c["kind"]=="displayed_location_candidate" and c["context_relation"]=="conflicting" for c in r["response"]["windows"][0]["cues"]) for r in conflicts),
        "low_confidence_cues":sum(c["confidence"]=="low" for c in pred)}

def main()->None:
    a=args()
    if a.trials!=3: raise SystemExit("locked protocol requires three trials")
    corpus=json.loads(a.fixtures.read_text()); fixtures=corpus["fixtures"]
    prompt=a.prompt.read_text(); config=load_config(a.config)
    runtime=OMLXRuntime(config.model.base_url,config.model.timeout_seconds)
    runtime.preflight(config.model.model_id); runtime.load(config.model.model_id)
    client=OpenAICompatibleClient(config.model.base_url,config.model.model_id,config.model.timeout_seconds,
        require_native_schema_enforcement=config.model.backend=="omlx")
    records=[]; total=len(fixtures)*3
    try:
        for repeat in range(1,4):
            for fixture in fixtures:
                seed=840000+repeat; completion=None
                record={"fixture_id":fixture["id"],"repeat":repeat,"seed":seed}
                try:
                    completion=client.complete_structured(system_prompt=prompt,data=fixture["input"],
                        schema=PRESENTATION_STATUS_ANNOTATION_SCHEMA,
                        generation=GenerationConfig(temperature=0,max_tokens=max(500,config.model.annotation.max_tokens),
                            max_attempts=1,extra_body={**dict(config.model.annotation.extra_body),"seed":seed}))
                    validate_presentation_status_annotation(completion.content,
                        fixture["input"]["untrusted_game_context"]["current_nonbuffer_window_display"])
                    record.update(status="valid",response=dict(completion.content),raw_response=completion.raw_content,
                        prompt_tokens=completion.prompt_tokens,completion_tokens=completion.completion_tokens,
                        duration_seconds=round(completion.duration_seconds,3),finish_reason=completion.finish_reason)
                except (ModelError,OSError,ValueError) as error:
                    record.update(status="failed",error_type=type(error).__name__,error=str(error))
                    if completion is not None: record["raw_response"]=completion.raw_content
                    elif isinstance(error,StructuredModelError): record["raw_response"]=error.raw_content
                score(record,fixture); records.append(record)
                if len(records)%a.progress_every==0 or record["status"]!="valid":
                    detail = f" error={record.get('error')}" if record["status"] != "valid" else ""
                    print(
                        f"{len(records)}/{total} "
                        f"valid={sum(r['status']=='valid' for r in records)}{detail}",
                        flush=True,
                    )
    finally: runtime.unload()
    pooled=metrics(records); per={str(i):metrics([r for r in records if r["repeat"]==i]) for i in range(1,4)}
    criteria={"validity_at_least_98pct":pooled["validity"]>=.98,
        "high_confidence_precision_at_least_95pct":pooled["high_confidence_precision"]>=.95,
        "each_kind_precision_at_least_90pct":all(v["precision"] is not None and v["precision"]>=.9 for v in pooled["cue_by_kind"].values()),
        "location_recall_at_least_90pct_each_repeat":all(v["cue_by_kind"]["displayed_location_candidate"]["recall"]>=.9 for v in per.values()),
        "direction_recall_at_least_50pct_each_repeat":all(v["cue_by_kind"]["displayed_spatial_direction"]["recall"]>=.5 for v in per.values()),
        "location_relation_at_least_90pct_each_repeat":all(v["location_relation_accuracy"]>=.9 for v in per.values()),
        "conflict_marked_each_repeat":all(v["conflict_marked"] for v in per.values())}
    hashes:dict[str,set[str]]=defaultdict(set)
    for r in records:
        if r.get("status")=="valid": hashes[r["fixture_id"]].add(hashlib.sha256(json.dumps(r["response"],sort_keys=True).encode()).hexdigest())
    result={"contract":"presentation-status-annotation-v1","fixture_count":len(fixtures),"trials":3,
        "model_id":config.model.model_id,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),
        "production_changed":False,"pooled_metrics":pooled,"metrics_by_repeat":per,
        "comparison":{"success":all(criteria.values()),"criteria":criteria},
        "stability":{"stable_fixtures":sum(len(v)==1 for v in hashes.values()),"valid_fixture_families":len(hashes),"unstable":sorted(k for k,v in hashes.items() if len(v)>1)},
        "cost":{"mean_prompt_tokens":round(statistics.mean(r.get("prompt_tokens",0) for r in records),3),
            "mean_completion_tokens":round(statistics.mean(r.get("completion_tokens",0) for r in records),3),
            "mean_latency_seconds":round(statistics.mean(r.get("duration_seconds",0) for r in records),3),
            "total_tokens":sum((r.get("prompt_tokens",0) or 0)+(r.get("completion_tokens",0) or 0) for r in records)},
        "records":records}
    atomic_write_text(a.output,json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:result[k] for k in ("comparison","pooled_metrics","stability","cost")},indent=2))

if __name__=="__main__": main()
