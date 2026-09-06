# Prompt-aware compact interface player-context experiment v2

## Question

Can concise main-player-prompt guidance make exact compact interface rows reliably useful while preventing inferred menu hotkeys and keeping the total treatment economical?

## Locked comparison

The fixture selection, history, routing, input-kind constraint, model, and generation settings remain the same as v1. The display changes only from repeated-key JSON objects to a newline-delimited string whose lines have the form `row ID | exact displayed text`. Complete source presentations remain canonical elsewhere.

The initial comparison has three arms:

1. Production prompt without interface display.
2. Candidate prompt without interface display.
3. Candidate prompt with compact interface display when deterministic routing selects the interface lane.

This separates prompt-only effects from effects that require displayed rows while directly comparing the proposed package with production. Candidate control and treatment reuse one response when their contexts are identical. Repeat every package-changed fixture twice with new matched seeds. Review every package change, every prompt-only change, and every claimed meaning for a character key.

The candidate is a prospective main player prompt, not a second model call or a presentation annotator. Production remains unchanged during evaluation.

## Gate

- Every response is structurally valid and uses the required input kind.
- Every claimed character-key meaning is supported by exact current buffer or display text; generic “any key” continuation may use `SPACE`.
- The package introduces no material regression relative to the production arm.
- The candidate prompt alone introduces no material regression when display is absent.
- The repeatable grounded Anchor and Savoir-Faire gains remain present across at least two games, while no Hoosegow or Rover treatment invents a topic-initial or undisplayed navigation shortcut.
- The display contains at most 600 exact game-text characters.
- Mean total package overhead is at most 150 prompt tokens over the production arm.

Failure leaves interface context off and the production prompt unchanged. Passing permits a separately reviewed production-prompt update and an opt-in live interface-only trial; it does not authorize gameplay-grid, historical, retrieval, or model-annotated presentation context.
