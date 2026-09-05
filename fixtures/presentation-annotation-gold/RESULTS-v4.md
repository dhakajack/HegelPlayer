# Hybrid presentation annotation comparison v4

Date: 2026-09-05

Decision: reject v4 as a complete contract. It validates deterministic counters and a precision-oriented reduced cue schema, but presentation-level menu classification remains inconsistent, useful location recall regresses sharply, and the required location-conflict control is omitted. Gate 3 remains failed; Stage 4 does not begin.

## Protocol

V4 mechanically derived all 74 fixtures from the locked v3 corpus. It moved menu classification to one presentation-level `menu_state`, retained only per-window content domains, removed axis confidence, renamed the spatial-direction cue, and removed score/moves/time from the model schema. The same model ran three temperature-zero repetitions with fixed seeds, one attempt per fixture, native schema enforcement, and a 500-token output allowance.

A separate deterministic extractor was frozen before calls against the 38 retained score, moves/turns, and time expectations. Production annotation, player context, retrieval, and command selection remained unchanged.

## Gate results

| Criterion | Result | Pass |
|---|---:|:---:|
| Structurally and semantically valid | 219/222 (98.6%) | yes |
| High-confidence cue precision | 98.0% | yes |
| Precision ≥90% for model cue kinds with at least ten unique gold examples | location failed | **no** |
| Presentation-menu precision and recall in every repetition | 100% precision, 62.5% recall among valid cases | **no** |
| Help/information content precision and recall | 88.9% / 100% | **no** |
| Location context-relation accuracy | 100% | yes |
| Constructed conflict explicitly marked | 0/3 | **no** |
| No conflicting location labeled consistent | none | yes |
| Deterministic counter precision and recall | 100% / 100% | yes |

All 73 fixture families with a valid response produced identical parsed JSON across repetitions. `survey-hoosegow-navigate` failed identically in all three: the response correctly said `menu` but emitted two `input_or_menu_state` cues, violating the locked one-per-kind rule. The two literal control rows were both grounded, so this was a boundedness failure rather than invented evidence.

## What worked

The deterministic split completely solved the counter problem on this corpus. All 38 expected values were extracted with exact source rows: 32 score, two moves/turns, and four time/day values, including `Time remaining: 12 minutes`. Bronze's `Rooms visited` produced no move/turn cue. This component is useful independently of the model experiment.

Removing counter cues and axis confidence raised high-confidence model-cue precision to 98.0%, above gate. `displayed_spatial_direction` retained 100% precision, although recall fell from v3.1's 52% to 40%. Every valid location relation remained correct, and no conflicting location was mislabeled consistent.

All 21 high-confidence `input_or_menu_state` cues were correct. Importantly, these included selected options or selection controls on Anchor and Stew screens whose separate top-level `menu_state` was wrong. The grounded cue often captured the useful interface evidence even when the additional global judgment contradicted it.

## What failed

Moving menu classification to presentation level improved some split cases but did not produce a stable concept. V4 recognized Savoir-Faire's two grid-contained menus, Hoosegow's entry screen, and Rover's two split screens. It labeled both Anchor grid-contained menus and Stew's split menu `not_menu`. Hoosegow navigation was semantically recognized as a menu but invalid because it returned both control rows as separate input cues. Counting that raw classification diagnostically would produce six of nine menus, still far below gate.

The contradictions are more revealing than another wording failure. Anchor and Stew each received high-confidence, correctly grounded `input_or_menu_state` cues while being labeled `not_menu`. A separate model-derived `menu_state` therefore adds inconsistency without information unavailable from cues and structural evidence. Conservative menu/interface evidence should instead be derived from high-confidence grounded input cues plus deterministic character-input, cursor, control-label, and epoch-transition signals.

Location extraction regressed badly. Precision fell to 86.2% and recall to 53.2%; all twelve false locations were low-confidence interpretations of Violet's title, but the kind-level gate evaluates all emitted cues. More importantly, the model omitted many conventional location labels when a row also contained a deterministically excluded score. It also omitted `Foyer` from the constructed `Foyer Score: 4` conflict in every repetition, so the explicit conflict gate failed. Telling the model not to extract counters appears to have encouraged it to ignore some mixed status rows rather than extracting the remaining location evidence.

Help/information content had 100% recall but 88.9% precision because Anchor's startup chapter heading `THE FIRST DAY` was classified as help/information rather than other information. The same text became a high-confidence false help-state cue. This accounted for all three high-confidence cue errors. Low-confidence Violet guesses accounted for the remaining cue imprecision. Help-state precision was 72.7%, input/menu-state precision 80%, and overall model-cue precision 85.0%.

## Cost

V4 averaged 1,850.8 prompt tokens, 133.7 completion tokens, and 8.14 seconds per call. Compared with v3.1 this is 0.9% fewer prompt tokens, 23.1% fewer completion tokens, and 23.6% lower latency. Compared with v2 it remains 9.7% higher in prompt tokens, 50.5% higher in completion tokens, and 32.6% slower. The complete run used 440,556 tokens and 1,807.9 aggregate seconds.

At the estimated 11.1% invocation rate, v4 would amortize to approximately 205 prompt tokens, 15 completion tokens, and 0.90 seconds per game turn.

## Recommendation

Do not polish or rerun this combined model contract. Preserve the deterministic counter extractor and the clearer spatial-direction semantics, but stop treating model-derived presentation-level menu state as an independent truth.

The evidence now favors a simpler implementation path:

1. Keep canonical and bounded readable non-buffer presentation as the primary evidence.
2. Retain deterministic score/move/time extraction.
3. Derive a conservative interface/menu indicator from deterministic structure and, only if model annotation is retained, high-confidence grounded input/menu cues; do not ask the same call for a separate global menu judgment.
4. Suppress low-confidence cues from player authority and retrieval.
5. If location annotation remains worth testing, isolate mixed status rows from counter instructions or use the stronger v3.1 location/relation behavior; do not adopt v4's location behavior.
6. Decide whether this narrower evidence pipeline is sufficient before spending another full-corpus model run. The accumulated v1-v4 evidence is now adequate to design it without another broad taxonomy experiment.

V4 therefore contributes useful components but not a promotable presentation annotator.
