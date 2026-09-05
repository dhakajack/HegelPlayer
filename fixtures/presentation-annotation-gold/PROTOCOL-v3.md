# Orthogonal presentation annotation comparison protocol

Date prepared: 2026-09-05

Status: authorized by the owner and to be locked before model calls. No v3 model calls have been made.

## Question

Does a modest orthogonal schema preserve v2's counter and menu gains while resolving its remaining ambiguity and unsafe conflict handling?

V3 changes structure, not gameplay authority:

- `interaction_role` independently reports `active_choice`, `passive_display`, or `uncertain`;
- `content_domain` independently reports `game_status`, `help_or_information`, `spatial`, `other_information`, or `uncertain`;
- interaction and content receive separate confidence;
- every cue receives its own confidence;
- location cues explicitly report whether independent current context is `consistent`, `conflicting`, or `not_comparable`;
- non-location cues use `not_applicable` for context relation.

A help menu can therefore be both `active_choice` and `help_or_information`. A clear score no longer forces a conflicting location cue to inherit the window's high confidence. A clear displayed location may remain high-confidence display evidence when marked as conflicting; it is not promoted as location truth.

## Fixed comparison

- The same 73 fixtures used by v1 and v2 form the paired comparison.
- One separately labeled synthetic fixture tests `Time remaining: 12 minutes`, making 74 fixtures total.
- Three temperature-zero repetitions use the same model, one attempt per fixture, native schema enforcement, fixed seed scheme, and 500-token minimum output allowance.
- The non-buffer display remains bounded to 2,000 characters between complete rows.
- V1 and v2 prompts, corpora, and results remain unchanged.
- Production annotation, player context, retrieval, and command selection remain untouched.

The synthetic countdown tests only the newly named cue case; it is reported separately and does not establish real-game frequency.

## Prospective gold policy

- Every known menu window is `active_choice`; other current fixtures are `passive_display`.
- Menu subject matter in this corpus is `help_or_information`.
- Bronze accepts `spatial` or `game_status` because it is a mixed compass/status grid.
- Violet accepts `other_information` or `uncertain` for its sparse grid.
- Rover's unexplained panel accepts `uncertain`, `other_information`, or `game_status`; guessing its fictional meaning is neither required nor rewarded.
- Existing sparse cue gold and explicit-label restrictions are retained.
- A location cue matching the effective current location is `consistent`; the constructed Foyer/Gallery case is `conflicting`; a location without comparable current context is `not_comparable`.
- Cue matching includes kind, literal value, citations, and context relation. Confidence is evaluated separately.

## Gate defined before results

V3 passes this comparison only if all of the following hold:

- At least 98% valid responses.
- At least 95% precision among high-confidence cues.
- At least 90% precision for every cue kind with ten or more unique gold examples.
- At least 90% active-choice precision and recall in every repetition.
- At least 90% help/information content precision and recall in every repetition.
- At least 90% accuracy for location context relation in every repetition.
- The constructed Foyer/Gallery cue is marked `conflicting` in every repetition; omission does not pass this explicit-discrepancy control.
- No context-conflicting location cue is labeled `consistent`.
- At least 80% recall for obvious labeled score, moves/turns, and time cues in every repetition.
- The supplemental time-remaining cue is correctly extracted in every repetition.

Overall interaction/content accuracy, low-confidence behavior, cue recall, stability, tokens, latency, and common-73 changes from v2 are reported diagnostically. Passing permits a fresh held-out check; it does not automatically start Stage 4.
