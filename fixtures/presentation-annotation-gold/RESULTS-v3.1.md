# Orthogonal presentation annotation wording comparison v3.1

Date: 2026-09-05

Decision: reject v3.1 as a complete contract and stop wording-only revision of the per-window interaction axis. The clearer prompt fixed v3's validity failures and materially improved spatial-direction extraction, but it did not improve split-menu recognition and still failed high-confidence cue precision. Gate 3 remains failed; Stage 4 does not begin.

## Protocol

V3.1 reused the exact 74-fixture v3 corpus, `presentation-annotation-v3` schema, model, generation settings, gold expectations, and gates. Only the separately hashed system prompt changed. It used one axis-combination example, directly classified controls-only menu windows as active choices even when topics were in the buffer, removed temporal language from uncertainty, defined cues before their taxonomy, and narrowed `explicit_direction` to displayed game-world spatial evidence.

The model ran three temperature-zero repetitions with distinct fixed seeds, one attempt per fixture, native schema enforcement, and the same 500-token output allowance. All earlier prompts, corpora, and results remained unchanged, and production had no presentation-annotation call path.

## Gate results

| Criterion | Result | Pass |
|---|---:|:---:|
| Structurally and semantically valid | 222/222 (100%) | yes |
| High-confidence cue precision | 93.9% | **no** |
| Precision ≥90% for cue kinds with at least ten unique gold examples | all passed | yes |
| Active-choice precision and recall in every repetition | 100% precision, 44.4% recall | **no** |
| Help/information content precision and recall | 100% / 100% | yes |
| Location context-relation accuracy | 100% | yes |
| Constructed conflict explicitly marked | 3/3 | yes |
| No conflicting location labeled consistent | none | yes |
| Obvious labeled score/move/time recall | 97.4% | yes |
| Supplemental time remaining extracted | 3/3 | yes |

All 74 fixture families produced valid, byte-equivalent parsed JSON across the three seeds. The two v3 failures—truncated JSON for `violet-015` and an empty window array for `survey-rover-exit-help`—were both valid and complete in every v3.1 repetition.

## Improvements attributable to the treatment

Direction extraction improved substantially. `explicit_direction` precision rose from 55.6% to 100% and recall from 24.0% to 52.0%. V3.1 cited the exact Bronze rows and split compact displays such as `W . E` into separately grounded directions. This supports carrying the clearer game-world/spatial definition into the hybrid, possibly under the more explicit name `displayed_spatial_direction`.

Overall cue precision rose from 85.5% to 90.2%, cue recall from 78.9% to 85.9%, and high-confidence cue precision from 89.1% to 93.9%. Displayed-location recall reached 100% while relation accuracy remained 100%, and the constructed `Foyer`/`Gallery` conflict remained explicitly marked in every repetition.

The explicit counter prohibition improved only partially. False `moves_or_turns` extraction from Bronze's `Rooms visited` field fell from seven to five fixture families, raising moves/turn precision from 22.2% to 28.6%. This remains unusably poor and reinforces removal of labeled-counter interpretation from the model contract.

## Persistent and newly clearer weaknesses

The strengthened controls-only instruction did not change menu interaction behavior. V3.1 again recognized the four Anchor and Savoir-Faire grids containing their own choices, but called all five Hoosegow, Stew, and Rover controls-only grids `passive_display`. It made each wrong decision with high interaction confidence. The current buffer context visibly contained the topics and cursor, while the grid contained `Next`, `Previous`, and `Select` controls, so another wording synonym is unlikely to solve the mismatch.

This is better understood as a unit-of-classification problem. The complete presentation is in menu interaction mode, while the grid panel itself supplies menu controls and the buffer supplies choices. A future hybrid should put literal menu state at presentation level and reserve per-window fields for content or function; it should not require every cooperating panel to be individually described as an active choice.

Seven high-confidence false cues remained per repetition: five `Rooms visited` counters, `violet` treated as a displayed location in `violet-001`, and the selected Anchor topic `About This Game` typed as help state rather than input/menu state. The latter is grounded evidence but exposes the continuing overlap between help-state and current-selection cues. Three additional Violet feedback strings were emitted at low or medium confidence as input/menu state. Input/menu-state precision therefore declined from 71.4% to 62.5%, while help-state precision remained 80%.

Axis confidence added little stable utility. Several unchanged classifications moved from low to high confidence, including Rover's unexplained normal display, and the false `violet` location cue became high confidence. This supports the planned removal of axis confidence rather than further calibration wording.

## Cost

V3.1 averaged 1,867.8 prompt tokens, 173.9 completion tokens, and 10.66 seconds per call. Relative to v3, prompt use rose 4.9%, completion use 12.8%, and latency 20.0%. The clearer prompt was 472 bytes and 77 whitespace-delimited words longer, so the increase is directionally unsurprising. The full run used 453,252 tokens and 2,366.3 aggregate seconds.

At the unchanged estimated 11.1% live invocation rate, this amortizes to approximately 207 prompt tokens, 19 completion tokens, and 1.18 seconds per game turn. The extra cost did not resolve the central interaction error.

## Recommendation

Do not make a v3.2 wording-only run. Proceed, when authorized, to the narrower hybrid already identified:

1. Put literal menu/non-menu interaction state at whole-presentation level so split windows are represented coherently.
2. Retain the orthogonal per-window content domain and location-only context relation.
3. Retain cue-level confidence but remove interaction/content axis confidence.
4. Remove score, moves/turns, and time interpretation from the model; use deterministic labeled-field extraction.
5. Carry forward the clearer displayed-spatial-direction wording and require minimal source rows.
6. Resolve or simplify the overlap between help/information state and current menu selection before locking the hybrid corpus.

V3.1 was informative despite failing: it isolated one wording-sensitive behavior—direction extraction—and made the structural nature of the split-menu failure substantially clearer.
