# Orthogonal presentation annotation wording comparison v3.1

Date prepared: 2026-09-05

Status: authorized by the owner and to be locked before model calls. No v3.1 model calls have been made.

## Question

Can clearer wording improve v3's recognition of split menu controls and its cue discipline without changing the orthogonal schema, corpus, model settings, or prospective gates?

V3.1 is a controlled prompt comparison, not a new annotation contract. It retains `presentation-annotation-v3`, including both axis-confidence fields, cue-level confidence, and location context relations.

## Fixed comparison

- Reuse the exact 74 fixtures in `locked-corpus-v3.json`: the 73 shared fixtures and the separately labeled time-remaining control.
- Reuse v3's gold expectations and every prospectively defined v3 gate unchanged.
- Run three temperature-zero repetitions with the same model, one attempt per fixture, native schema enforcement, fixed seed scheme, and 500-token minimum output allowance.
- Keep production annotation, player context, retrieval, and command selection untouched.
- Preserve all v1-v3 prompts, corpora, and results unchanged.

## Prompt-only treatment

- Replace the three axis-combination examples with one conventional status-bar example.
- State directly that a controls-only window is `active_choice` when choices or the cursor appear in a text-buffer window.
- Remove temporal wording from both `uncertain` definitions.
- Direct the model to use `uncertain` separately on an axis when evidence does not clearly support a category.
- Retain both axis-confidence fields so output structure remains controlled.
- Define a cue before listing cue kinds.
- Keep the schema key `explicit_direction`, but define it as a displayed game-world spatial direction or exit and explicitly exclude instructions, commands, navigation controls, and words such as “next.”

## Interpretation

The paired comparison reports validity, interaction/content behavior, cue metrics, exact-response stability, tokens, and latency against v3. Passing uses the original v3 gates and would permit a fresh held-out check; it would not automatically start Stage 4.

Regardless of the result, the later hybrid remains a separate structural experiment. Its candidates include screen-level menu state, removal of axis confidence, deterministic counter extraction, minimal citations, and possibly renaming `explicit_direction` to `displayed_spatial_direction`.
