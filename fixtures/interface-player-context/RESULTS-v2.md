# Prompt-aware compact interface player-context evaluation v2

Date: 2026-09-06  
Decision: **failed strict gate; do not modify the production player prompt**

## Protocol

V2 retained v1's exact 18-fixture selection, deterministic routing, context history, model, generation settings, and application-constrained input kind. It compared three arms with matched seeds:

1. Exact production prompt without interface display.
2. Candidate prompt without interface display.
3. Candidate prompt with compact `row ID | exact text` display lines.

The candidate added the reviewed interface paragraph and `BACKSPACE` to the named-key list. The initial pass covered every fixture. All 12 fixtures whose package result differed from production were repeated twice with new matched seeds. Candidate control and treatment reused one response for the six initial fixtures whose contexts were identical.

## Quantitative results

- All 42 triplets were structurally valid and used the required input kind: 18/18 initially and 12/12 in each repeat.
- The package changed 12/18 initial production commands and all 12 commands in both repetitions.
- The candidate prompt alone changed 10/18 initial commands and 10/12 commands in each repeat. The compact display changed 7/18 candidate-prompt decisions initially and 8/12 in each repeat.
- The text-block serialization succeeded economically. When a display was present, it added a mean 70 prompt tokens (range 41–131), versus 156.8 for v1's repeated-key JSON objects.
- The candidate prompt itself added exactly 120 prompt tokens. Averaged over all 18 fixtures, the complete candidate-plus-display package added 166.7 tokens over production (range 120–251), missing the 150-token gate.
- All 116 actual calls used 167,498 prompt tokens, 5,095 completion tokens, and 554.88 measured call-seconds.

## Semantic review

The paragraph fixed one conspicuous failure family: no candidate treatment inferred `G` from Hoosegow topic text or `E` from Rover's Entomology topic. It also retained some strong behavior:

- Anchor navigation chose the explicitly displayed `BACKSPACE` and correctly described returning to gameplay in all three passes.
- Anchor's first help state also chose `BACKSPACE` in all three passes, and its expected consequence correctly described returning to gameplay. Its intent nevertheless said “Learn how to play,” contradicting the chosen exit operation in all three responses.
- Savoir-Faire consistently used displayed `N` rather than interpreting it as world movement north.

The prompt did not reliably enforce one-step interface semantics:

- On Savoir-Faire menu entry, `N` only moves the highlight from About to Basic Instructions. All three responses described reading instructions as the intent, and one predicted that the instructions themselves would be displayed. On the next surveyed state, two repetitions again described `N` as reading rather than moving the highlight.
- On Hoosegow's highlighted “How do it work?” state, the initial treatment correctly used `SPACE` to select it. Both repetitions instead used `P`, which means Previous, while claiming that it would select or display the highlighted topic.
- On Stew, all three treatments used `ENTER` but claimed it selected Instructions even though the buffer showed Introduction highlighted. `ENTER` would select Introduction.
- On Rover's highlighted “How does this work?” state, every treatment used undisplayed `DOWN`, despite the current display explicitly assigning only `N`, `P`, `Q`, and `ENTER`.

The prompt-only arm exposed a second cost. In states without display rows it repeatedly preferred `SPACE`, `DOWN`, or `ENTER` based on the general wording rather than current controls. For example, Savoir-Faire's hidden menu changed from `ENTER` to unsupported `SPACE`, while Rover help changed from unsupported `H` to unsupported `DOWN`. Thus the new paragraph materially perturbs turns where its evidence field is absent; conditional language did not make its effect conditional.

## Gate decision

| Requirement | Result |
| --- | --- |
| Valid response and required input kind | Pass |
| Every claimed key meaning supported by current text | **Fail** |
| No material package regression | **Fail** |
| No material prompt-only regression without display | **Fail** |
| Stable grounded Anchor/Savoir gains and no Hoosegow/Rover undisplayed shortcuts | **Fail** |
| At most 600 exact display characters | Pass |
| At most 150 mean total prompt-token overhead | **Fail: 166.7** |

The production prompt and live player context remain unchanged. The compact text-block representation itself is retained as the successful component: it more than halved display serialization cost while preserving exact rows and provenance.

Another general main-prompt wording iteration is not recommended. The model repeatedly knows the available controls but collapses “move highlight” and “select topic,” while the paragraph perturbs decisions even when no interface display is supplied. If this branch continues, the evidence favors an application-routed interface decision contract used only during interface epochs. It should narrow the response's allowed keys to exact deterministically recognized current bindings and focus the model on one immediate interface operation. This would replace—not add to—the ordinary player call for those turns. It would still require evaluation because restricting valid keys cannot by itself prevent choosing `P` instead of `SPACE` or overclaiming a navigation result.

