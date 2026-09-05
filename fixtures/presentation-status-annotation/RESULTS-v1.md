# Gameplay-lane status/spatial specialist result

Date: 2026-09-05

Decision: reject the specialist prompt/schema at the validity gate and stop early. Do not spend the remaining calls or increase the live token budget; retain deterministic routing and counters, but do not add this model call.

## Execution record

Two preliminary launches were stopped after 24 and 14 completed calls while diagnosing a benchmark-only discrepancy: the new runner used a 400-token output floor rather than the 500-token floor established by v3/v4. Only progress counts and exception messages were inspected. The runner was corrected and committed without changing the locked prompt, corpus, schema, gold, or gates.

The scored 500-token run was then restarted from fixture one. It was stopped after 31 completed calls because only 15 were valid and 16 failed. Even if all remaining 149 calls had been valid, final validity could not have exceeded 91.1%, far below the prospective 98% gate. Continuing could not change the decision.

Twelve completed failures were truncated malformed JSON and four returned an empty `windows` array for a supplied sparse window. Truncations occurred not only on direction-dense Bronze displays but also on simple Violet and Hoosegow displays. Empty coverage occurred on sparse Violet fixtures.

One additional diagnostic reproduction of `bronze-000` used the unchanged prompt, schema, seed, and 500-token allowance. Its raw response ended after the location cue's `context_relation`, before required `source_row_ids` and closing JSON. This confirms output exhaustion/incompletion rather than a local semantic-validation mismatch. No complete scored JSON artifact exists because the benchmark wrote results only after a completed run; the early stop and its limits are therefore reported explicitly rather than reconstructing missing records.

## Interpretation

Separating interface and gameplay presentation remains architecturally sound: deterministic routing passed all 74 locked fixtures. Separating the model prompt did not make the status call reliable or economical. This model appears prone to incomplete structured output under the new specialist framing despite the smaller schema, while sparse no-cue cases repeat the established empty-window failure mode.

Raising the allowance or adding retries could improve completion but would conflict with the purpose of finding a small conditional annotator, and it would not address semantic accuracy that could only be measured after validity. No prompt polishing is recommended.

## Recommendation

Proceed without a presentation model call for now:

- interface lane: exact bounded screen plus protocol input evidence;
- gameplay lane: exact bounded non-buffer display plus deterministic score/moves/time fields;
- calibration: retain the existing deterministic, shadow-only agreement mechanism;
- player context: evaluate exact current presentation offline before adding inferred location or direction cues;
- observability: log unclassified epochs and exact evidence so future runs can justify a new specialist only if a concrete downstream need appears.

This keeps the useful RemGlk architecture while ending the unsuccessful annotation branch at an evidence-based boundary.
