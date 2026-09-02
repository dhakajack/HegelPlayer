# Clearer central input-resolution diagnostic v4

## Treatment

V4 preserves v3's central `input_resolution` contract and makes the agreed readability revisions:

- the central decision immediately follows the opening task sentence;
- unresolved input is described as a command not understood in full;
- a referent is defined in plain language as something the command asks the game to identify, usually through a noun phrase;
- `referent_unresolved` says that the action was understood but at least one required referent was not identified; and
- the example notation is defined explicitly as command -> game response: central decision, resolution kind.

The retained production annotations, candidate-change verifier, 47 fixtures, zero-effective-change trigger, model, temperature-zero settings, schema shape, integration policies, and three seed offsets were otherwise unchanged. Production was not modified.

## Three matched repetitions

All three repetitions were exactly reproducible:

- 33/47 turns triggered per repetition; all 18 gold unresolved inputs triggered.
- 99/99 diagnostic calls were valid.
- Promotion-only integration corrected `bronze-015-listen-carefully` and `violet-026-partial-read-message` without a false promotion.
- Promotion-only accuracy was 47/47 (100%) in every repetition, matching v3.
- Symmetric accuracy was 42/47 (89.4%) in every repetition, also matching v3.
- Standalone accuracy on the 33 triggered turns was 28/33 (84.8%), matching v3.

The five standalone binary false negatives remained entirely within unresolved-referent cases. Compared with v3, v4 correctly changed `violet-047-missing-water` from resolved to unresolved, but incorrectly changed `violet-019-stale-rubber-square` from unresolved to resolved. It therefore exchanged one referent error for another rather than improving binary accuracy.

## Subtypes and cost

Subtype accuracy declined from v3's 10/18 (55.6%) to 8/18 (44.4%):

- action/construction failures: 7/8;
- unresolved referents: 0/9; and
- clarification requests: 1/1.

In addition to the referent-label regression, v4 labeled Violet's partial READ response `clarification_requested` rather than `action_not_understood`. Subtypes remain unsuitable for authority or downstream exposure.

Mean cost per diagnostic was 947.3 prompt tokens, 50.7 completion tokens, and 5.17 seconds. At the 70.2% trigger rate, this amortizes to approximately 665.2 prompt tokens, 35.6 completion tokens, and 3.63 seconds per turn. The small increase over v3 follows the slightly longer prompt and is not operationally material.

Prompt SHA-256: `203c83db5224c5955ed56b290a6ecb0ba2228f4d077d21b61e5d35c3a6e6d4d7`.

Raw retained artifacts:

- `runs/conditional-input-resolution-v4.json`
- `runs/conditional-input-resolution-v4-repeat-2.json`
- `runs/conditional-input-resolution-v4-repeat-3.json`

## Decision

V4 is a readability improvement and an empirical tie with v3 on the central binary and promotion-only tasks; it is not an accuracy improvement on this corpus and is worse on the secondary subtype measure. Preserve both treatments for a prospectively defined held-out comparison. Neither result changes the existing conclusions: promotion-only authority is required, subtypes are non-authoritative, and production's `parser_error` field remains unchanged.
