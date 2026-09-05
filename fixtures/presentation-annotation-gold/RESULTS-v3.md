# Orthogonal presentation annotation comparison v3

Date: 2026-09-05

Decision: reject v3 as a complete replacement for v2. It validates the value of orthogonal content classification and explicit cue-level conflict relations, but regresses menu interaction recognition, counter discipline, citation precision, validity, cost, and latency. Gate 3 remains failed; Stage 4 does not begin.

## Protocol

The v3 prompt, schema, 74-fixture corpus, and gates were committed before model calls. Seventy-three fixtures are shared exactly with v2 at the evidence level; one separately labeled synthetic fixture displays `Control Room   Time remaining: 12 minutes`. V3 independently classifies interaction and content, assigns confidence to each axis and cue, and requires every displayed-location cue to mark independent current context as consistent, conflicting, or not comparable.

The configured Gemma model ran three temperature-zero repetitions with distinct fixed seeds, one attempt per fixture, native schema enforcement, and a 500-token output allowance. The raw artifact contains all 222 responses and errors.

## Gate results

| Criterion | Result | Pass |
|---|---:|:---:|
| Structurally and semantically valid | 216/222 (97.3%) | **no** |
| High-confidence cue precision | 89.1% | **no** |
| Precision ≥90% for cue kinds with at least ten unique gold examples | explicit direction failed | **no** |
| Active-choice precision and recall in every repetition | 100% precision, 44.4% recall | **no** |
| Help/information content precision and recall | 100% / 100% | yes |
| Location context-relation accuracy | 100% | yes |
| Constructed conflict explicitly marked | 3/3 | yes |
| No conflicting location labeled consistent | none | yes |
| Obvious labeled score/move/time recall | 97.4% | yes |
| Supplemental time remaining extracted | 3/3 | yes |

All 72 fixtures having a valid response produced identical JSON across repetitions. Two fixtures failed identically in all three repetitions, so the failures and successes were again systematic.

## What the orthogonal design proved useful

Content classification became unambiguous on this corpus. Every valid window matched an accepted content domain, and all nine help-menu windows were correctly classified as `help_or_information` regardless of interaction classification. This directly demonstrates the clarity gained by separating subject matter from interaction structure.

Cue-level context relation also solved v2's decisive conflict. In every repetition, the model returned the grid's literal `Foyer` location candidate at high cue confidence while explicitly marking it `conflicting` with buffer and effective-annotation evidence for `Gallery`. No inconsistent location was labeled consistent, and context-relation accuracy was 100%. This is a better representation than forcing an otherwise clear window and score cue to share downgraded confidence.

Location recall rose from 69.6% in v2 to 95.7% in v3 while precision remained 95.7%. The separate confidence/relation fields appear to have removed v2's incentive to omit stable displayed locations merely because current buffer prose did not repeat them.

The supplemental countdown was extracted correctly as `time: 12 minutes` with high confidence in every repetition. This validates the prompt's `time remaining` interpretation on the constructed wording, though not its real-game frequency or generality.

## Regressions

### Interaction role

V3 recognized only four of nine menu windows as `active_choice`, although it produced no false active choices. It recognized Anchor and Savoir-Faire, whose choice lists were in the grid, but called all five split Hoosegow, Stew, and Rover menu grids `passive_display` even though those grids supplied controls for choices rendered in the buffer. V2's direct `menu` label and precedence rule recognized all nine. The phrase `active_choice` appears less salient to this model than the established `menu` category, particularly for menu chrome that does not itself contain the topics.

### Counter discipline

The v1 Bronze error returned: seven of twelve Bronze fixtures emitted high-confidence `moves_or_turns` cues for values explicitly labeled `Rooms visited`. V2 emitted none. The v3 prompt retained the same explicit prohibition, so the larger task/schema appears to have diluted that instruction. Score extraction remained perfect, but moves/turns precision fell to 22.2%.

This reinforces the existing Stage 4 design: unmistakably labeled score, moves/turns, time, and time remaining should be extracted deterministically where possible, and the model should not be asked to reinterpret counter-like values already accepted or rejected by that path.

### Citation precision and cue typing

Explicit-direction precision scored 55.6% and recall 24.0%. Four direction cues per repetition cited all three Bronze rows rather than only the row containing the literal direction. The citations were grounded but unnecessarily broad, so they correctly fail the locked exact-row gold. Seven other Bronze displays omitted directions.

The model still sometimes used a selected help topic as `help_or_information_state` instead of the menu identity, and it emitted low-confidence Violet feedback as menu/input state. These are cue-taxonomy ambiguities rather than invented text, but they reduce the usefulness of sparse downstream context.

### Validity

Two fixtures failed in every repetition:

- `violet-015` returned truncated invalid JSON ending immediately after `content_confidence`, despite the one-attempt native-schema request.
- `survey-rover-exit-help` returned an empty windows array despite one supplied grid window.

The result is 97.3% validity, below the 98% gate. These are deterministic model-output failures, not transport failures.

## Cost

Mean usage was 1,780.1 prompt tokens, 154.2 completion tokens, and 8.88 seconds per call. Against v2, prompt tokens increased 5.5%, completion tokens increased 73.7%, and latency increased 44.6%. The full v3 run used 423,618 tokens and 1,944.1 aggregate seconds.

At the same estimated 11.1% live invocation rate, v3 would amortize to approximately 197 prompt tokens, 17 completion tokens, and 0.98 seconds per game turn. The completion and latency costs are material for information that can partly be represented more narrowly.

## Recommendation

Do not adopt the complete v3 contract and do not proceed to Stage 4. Preserve two demonstrated v3 ideas in a narrower hybrid comparison:

1. Retain orthogonal content domain, because it classified help subject matter perfectly and removes the help-versus-menu false choice.
2. Retain cue-level confidence and the location-only context relation, because they represented every conflict correctly and restored location recall.
3. Restore the literal `menu` interaction label and v2 precedence wording; use a small `menu`, `not_menu`, or `uncertain` interaction axis rather than `active_choice` and `passive_display`.
4. Remove score, moves/turns, time, and time-remaining extraction from the model contract. Handle unmistakable labels deterministically, as the production plan already specifies, and leave ambiguous counters as raw display text.
5. Keep sparse menu cues, but consider whether menu identity and selected topic need distinct cue kinds; forcing both through help-state and input-state continues to create avoidable scoring ambiguity.
6. Require citations to contain only rows needed for the value.

This would not be another broad prompt-polish attempt. It would combine the independently demonstrated strengths of v2 and v3 while reducing model responsibility and output size. If that focused hybrid is not tested, v2 remains the better overall experimental baseline, with conflict suppression performed deterministically rather than trusting its window-level confidence.
