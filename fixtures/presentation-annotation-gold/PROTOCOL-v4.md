# Hybrid presentation annotation comparison protocol v4

Date prepared: 2026-09-05

Status: approved by the owner and to be locked before model calls. No v4 model calls have been made.

## Question

Does a smaller hybrid contract preserve v3's content and conflict gains, recover v2's menu recognition through presentation-level classification, and restore cue precision by removing deterministic counters and unused axis confidence?

## Contract

- `menu_state` classifies the complete current presentation as `menu`, `not_menu`, or `uncertain`.
- Each supplied non-buffer window receives only a `content_domain`: `game_status`, `help_or_information`, `spatial`, `other_information`, or `uncertain`.
- There is no interaction-axis or content-axis confidence.
- Model cues are limited to displayed location, help/information state, input/menu state, and displayed spatial direction.
- Each cue retains its own confidence and context relation. Location cues compare with independent current context; non-location cues use `not_applicable`.
- Score, moves/turns, and time are extracted by a separate conservative deterministic path and are unavailable in the model schema.

## Fixed comparison

- Derive all 74 fixtures from the exact locked v3 corpus: 73 shared fixtures plus the time-remaining control.
- Preserve v3 content-domain gold and location-context relations.
- Derive presentation-level `menu` gold from the nine established menu fixtures; all other fixtures are `not_menu`.
- Move all score, moves/turns, and time expectations to deterministic gold without otherwise changing their accepted displayed values or source rows.
- Rename `explicit_direction` gold to `displayed_spatial_direction` without changing its values or rows.
- Run three temperature-zero repetitions using the same model, one attempt per fixture, native schema enforcement, fixed seed scheme, and 500-token minimum output allowance.
- Production annotation, player context, retrieval, and command selection remain untouched. Passing does not itself begin Stage 4.

## Prospective gates

V4 passes this locked comparison only if all of the following hold:

- At least 98% valid model responses.
- At least 95% precision among high-confidence model cues.
- At least 90% precision for every model cue kind with ten or more unique gold examples.
- At least 90% presentation-menu precision and recall in every repetition.
- At least 90% help/information content precision and recall in every repetition.
- At least 90% accuracy for location context relation in every repetition.
- The constructed `Foyer`/`Gallery` conflict is emitted and marked `conflicting` in every repetition.
- No context-conflicting location is labeled `consistent`.
- Deterministic counter extraction has 100% precision and recall on the locked corpus, including no `Rooms visited` false positives and successful extraction of the time-remaining control.

Content accuracy, cue recall, help/menu cue typing, direction recall, exact stability, tokens, latency, and deltas from v2-v3.1 are reported diagnostically. A passing result permits a fresh held-out check; it does not grant gameplay authority.
