# Turn-taxonomy refinement prompt v1 result

Prompt v1 was run for three fixed-seed repetitions across all 66 fixtures. Each paired trial freshly ran the unchanged hypothesis-free annotator with prior location, then the narrow taxonomy refinement call. Production remained unchanged.

## Headline result

- 198/198 paired trials were structurally valid; all 396 model calls completed.
- No fixture varied across the three seeds.
- Classification accuracy was 65.2%; macro F1 across supported classes was 0.557.
- Interaction-mode accuracy was 89.4%.
- Requested-input presence was correct on 95.5% of turns.
- Retained-run classification accuracy was 61.7%; the six constructed turns scored 100% across all repetitions.

The treatment fails semantically despite excellent structural reliability.

## Dominant confusions

`referent_unresolved` had zero recall: all nine fixtures in every repetition were labeled `command_not_understood`. Several rationales explicitly identified an unrecognized or unresolved noun, showing that the model often extracted the right diagnostic but mapped it to the broader wrong label.

`clarification_requested` had perfect recall but only 0.571 precision. Three partial-understanding responses were incorrectly treated as live disambiguation prompts even though the output did not ask the player to answer a question. All three missing-argument `clarification` modes were also labeled `disambiguation`; the sole genuine multiple-choice disambiguation was correct.

Negative information remained difficult. Empty search and ASK feedback were reduced to `no_effect`, despite the reviewed rule that completed information-seeking commands can return useful negative information. Terminal transitions and accepted terminal/interface responses were also often reduced to `no_effect`, notwithstanding the prompt's success rule.

The single real `input_requested` confirmation was labeled `no_effect` with `text_entry`; the constructed name-entry case was correct. This and the perfect constructed classification score caution against treating the synthetic examples as generalization evidence.

## Trigger projections

The resolver's classification accuracy on the cases selected by each hypothetical trigger was:

- all turns: 65.2% on 198 calls;
- nonsuccess (equivalent here to nonsuccess-or-nonnormal): 56.9% on 153 calls;
- parser error only: 36.8% on 57 calls;
- parser error or non-normal mode: 36.4% on 66 calls.

No conditional policy rescues prompt v1. In particular, the intended parser-focused triggers select the region where its referent/command distinction is weakest.

## Experimental limitation discovered

The blank-output SPACE fixture is gold-labeled success using the following turn as evidence that continuation completed. The online refinement input supplied only previous location and current output, so that evidence was unavailable. Excluding this fixture raises classification accuracy only from 65.2% to 66.2%, which does not alter the conclusion, but the mismatch must be corrected before another run.

More generally, some interaction-sequence outcomes—such as whether `yes` answered a pending confirmation—benefit from the preceding raw output, not merely its location. Any follow-up should explicitly decide between an online current-turn contract, which cannot use future evidence, and retrospective sequence annotation. A narrow interaction resolver should receive the preceding raw prompt with strict provenance if it is expected to classify responses to that prompt.

## Conclusion

Prompt v1 is rejected for production. A follow-up, if attempted, should first correct the input/gold alignment, then test a small targeted set with explicit label-precedence examples: noun-only failure maps to `referent_unresolved`; partial understanding without a question is `command_not_understood`; clarification requires an actual request for an answer; and `clarification` differs from multiple-choice `disambiguation`. It should not immediately repeat the full 396-call benchmark.
