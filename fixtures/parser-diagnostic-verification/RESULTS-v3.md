# Central input-resolution diagnostic v3

## Contract and trigger

V3 keeps the neutral terminology and explicit referent definition from v2, says that numbered current-turn output is authoritative, and explicitly prevents previous-turn material from overriding current-turn output. Its central decision is `input_resolution: resolved | unresolved | uncertain`; `resolution_kind` is a secondary explanation. Redundant action- and referent-resolution factor fields were removed after they caused v2's semantic-validation failures.

The application trigger is template-independent: invoke the diagnostic for a commanded turn only when production candidate-change verification leaves zero effective supported state changes. Application code does not inspect raw-output words or parser-message templates.

The retained production annotations, production candidate-change verifier, 47 fixtures, model, and production temperature-zero settings were unchanged. Production was not modified.

## Three matched repetitions

Each repetition used the same setup with explicit seed offsets 0, 10,000, and 20,000. At temperature zero the runs were exactly reproducible:

- 33/47 turns triggered per repetition (70.2%); all 18 gold unresolved inputs triggered.
- 99/99 diagnostic calls were valid across the three repetitions.
- Baseline binary accuracy was 45/47 (95.7%) in every repetition.
- Promotion-only integration was 47/47 (100%) in every repetition.
- The same two misses were corrected every time: `bronze-015-listen-carefully` and `violet-026-partial-read-message`.
- Promotion-only introduced no losses.
- Symmetric integration was only 42/47 (89.4%) in every repetition and incorrectly resolved five inputs already labeled unresolved by production.

The binary result supports only promotion authority: the diagnostic may promote a production non-`parser_error` result to unresolved, but it must not demote an existing production `parser_error` result.

## Subtypes and cost

Subtype accuracy was 10/18 (55.6%) in every repetition: 8/8 action/construction failures, 1/9 unresolved referents, and 1/1 clarification request. The subtype is useful audit metadata but is not reliable enough for authority or downstream exposure.

Mean cost per diagnostic call across the three repetitions was 929.3 prompt tokens, 49.5 completion tokens, and 5.17 seconds. At the 70.2% call rate, this amortizes to approximately 652.9 prompt tokens, 34.7 completion tokens, and 3.63 seconds per annotated turn. Relative to v1, v3 used fewer prompt and completion tokens but had slightly higher measured latency.

Prompt SHA-256: `379d11c14afe7f094339b652a723cfd14118366d710962f1e65c92242a3115e4`.

Raw retained artifacts:

- `runs/conditional-input-resolution-v3.json`
- `runs/conditional-input-resolution-v3-repeat-2.json`
- `runs/conditional-input-resolution-v3-repeat-3.json`

## Decision

V3 passes this small retained-corpus matched test for conditional binary promotion. It remains experimental: the corpus is only 47 turns, the trigger calls the model on 70.2% of turns, the three production-temperature runs are deterministic rather than stochastic stress tests, and subtype performance is weak. Production's `parser_error` field and terminology remain unchanged pending integration work, broader evaluation, and review of downstream contexts.
