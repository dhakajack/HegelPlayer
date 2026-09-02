# Neutral factorized input-resolution diagnostic v2

## Purpose

This treatment replaced error-oriented wording with neutral `resolved` / `unresolved` terminology, defined a referent explicitly, made the numbered current-turn output authoritative, and asked the model to decide action resolution, referent resolution, overall input resolution, and a failure subtype.

The retained production annotations, production candidate-change verifier, 47 fixtures, zero-effective-change trigger, model, and temperature-zero generation settings were unchanged. Production was not modified.

## Result

The treatment failed its output-reliability gate:

- 33 diagnostic calls were triggered, covering all 18 gold unresolved inputs.
- Only 20/33 calls passed semantic validation; 13/33 failed.
- All 13 failures were structurally valid JSON with a definite `input_resolution: unresolved`, but paired that decision with a hedged `action_resolution: uncertain`.
- Promotion-only integration therefore remained at the 45/47 baseline under prospective scoring, because the two useful corrections were among the rejected responses.
- Symmetric integration fell to 41/47.
- Subtype accuracy among accepted gold unresolved cases was 20%, an incomplete and selection-biased measure.

An offline diagnostic showed that the central decisions in the rejected objects were useful: accepting the central `input_resolution` field would have corrected both baseline misses without a false promotion. This was not counted as a v2 result. Instead, it motivated a fresh v3 prompt and schema that removed the redundant factor fields and made the central decision authoritative.

Prompt SHA-256: `3b80e7f89b88e17359c404f581f91b76d847576a0ffec473a56a387a5b06093a`.

Raw retained artifact: `runs/conditional-input-resolution-v2.json`.
