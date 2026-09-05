from __future__ import annotations

import hashlib, json
from pathlib import Path
import unittest

from hegelplayer.presentation_status_annotation import validate_presentation_status_annotation
from hegelplayer.schemas import SchemaError

ROOT=Path(__file__).resolve().parents[1]
FIXTURES=ROOT/"fixtures/presentation-status-annotation"

class PresentationStatusAnnotationTests(unittest.TestCase):
    def test_locked_corpus_contains_only_gameplay_specialist_evidence(self)->None:
        corpus=json.loads((FIXTURES/"locked-corpus-v1.json").read_text())
        manifest=json.loads((FIXTURES/"manifest-v1.json").read_text())
        raw=json.dumps(corpus,ensure_ascii=False,sort_keys=True,separators=(",",":"))
        self.assertEqual(60,len(corpus["fixtures"]))
        self.assertEqual(manifest["locked_corpus_sha256"],hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual({"displayed_location_candidate":47,"displayed_spatial_direction":25},manifest["gold_cue_counts"])
        self.assertTrue(all(f["input"]["untrusted_game_context"]["epoch_metadata"]["classification"]=="gameplay_candidate" for f in corpus["fixtures"]))

    def test_validator_accepts_grounded_location_and_rejects_counter_kind(self)->None:
        projection={"windows":[{"id":3,"rows":[{"row_id":"W3R1","text":"Gallery Score: 4"}]}]}
        value={"schema_version":"presentation-status-annotation-v1","windows":[{"window_id":3,"cues":[{
            "kind":"displayed_location_candidate","value":"Gallery","confidence":"high",
            "context_relation":"consistent","source_row_ids":["W3R1"]}]}]}
        self.assertEqual(1,len(validate_presentation_status_annotation(value,projection)))
        value["windows"][0]["cues"][0]["kind"]="score"
        with self.assertRaises(SchemaError): validate_presentation_status_annotation(value,projection)

if __name__=="__main__": unittest.main()
