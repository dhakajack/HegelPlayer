# Locked presentation annotation experiment v2

Date: 2026-09-05

Decision: Gate 3 still fails; do not begin Stage 4. V2 is substantially better than v1 and should be the basis for one orthogonal schema comparison rather than another wording-only prompt revision.

## Protocol

The owner approved the complete prompt before model calls, with a final clarification that `time` includes explicitly displayed time remaining. Prompt SHA-256 is `339ab36c604cde3c035c6aa18a4b7c73f06045b8c112e3426743aa7f6aef0372`. The v2 corpus reused the same 73 recorded turns as v1, relabeled prospectively under the smaller six-role taxonomy and sparse cue rules. The corpus hash remained `53100249061421ec170c785ea4a5cc8991f712c676f5c4d962993ab982fd7935`.

The configured Gemma model ran three matched temperature-zero repetitions with distinct fixed seeds, one attempt per fixture, native schema enforcement, and a 500-token output allowance. All 219 raw and parsed responses, citations, scores, costs, and errors are retained in `RESULTS-v2.json`.

## Gate results

| Criterion | Result | Pass |
|---|---:|:---:|
| Structurally valid responses | 219/219 (100%) | yes |
| Reviewed high-confidence cue precision | 95.7% | yes |
| High-confidence conflicts with explicit buffer location | 3, one per repetition | **no** |
| Precision ≥90% for cue kinds with at least ten unique gold examples | all qualifying kinds passed | yes |
| Menu recall in every repetition | 100% | yes |
| Menu precision in every repetition | 100% | yes |
| Obvious labeled score/move/time recall in every repetition | 97.3% | yes |
| Violet inline-help grid was not classified as a menu | 3/3 | yes |

Every fixture produced exactly the same JSON in all three repetitions. The single failed gate is therefore systematic rather than sampling noise.

The first automatically printed comparison incorrectly failed two additional criteria. It counted three matched repetitions of nine unique help/menu fixtures as 27 examples when applying the prospectively written ten-example threshold, and it interpreted the Violet control as requiring exact role agreement even though the protocol required only that it not become a menu. The benchmark was corrected to count unique gold fixtures and test the stated not-menu condition, then the retained responses were rescored without another model call. `RESULTS-v2.json` records the scoring revision.

## V1 to v2 comparison

| Measure | V1 | V2 |
|---|---:|---:|
| Valid responses | 100% | 100% |
| High-confidence cue precision | 69.5% | 95.7% |
| Menu role accuracy/recall | 44.4% | 100% |
| Menu role precision | not reported | 100% |
| Accepted primary-role accuracy | 63.8% | 85.5% |
| Score precision | 97.0% | 100% |
| Moves/turns precision | 14.3% | 100% |
| High-confidence buffer conflicts | 3 | 3 |
| Obvious labeled-field recall | 97.3% | 97.3% |

The explicit label rules completely removed the Bronze rooms-visited and Rover memory errors. Menu precedence also fixed every menu-role error. All high- and medium-confidence window roles matched the v2 accepted roles. Every remaining role mismatch was low confidence: Violet's deliberately spare interface was usually called `uncertain`, and Rover's unexplained panel was called `game_status` once. These distinctions have little operational consequence and support the decision not to gate exact overall role agreement.

## Remaining cue behavior

| Cue kind | Precision | Recall | Interpretation |
|---|---:|---:|---|
| displayed location candidate | 97.0% | 69.6% | Precise, but often omitted when current buffer prose did not independently restate a stable status-bar location |
| score | 100% | 100% | Explicit labels worked completely |
| moves or turns | 100% | 100% | Explicit labels worked completely |
| explicit direction | 100% | 44.0% | Conservative; directions embedded beside location text were often omitted |
| help/information state | 57.1% | 44.4% | Sparse, but selected topics and menu identity remain semantically ambiguous |
| input/menu state | 83.3% | 55.6% | No topic enumeration; one Savoir-Faire control row was preferred over the selected item |
| time | 100% | 66.7% | The literary `THE FIRST DAY` heading was omitted; the new time-remaining wording had no corpus example |

V2 eliminated the v1 over-expansion of entire topic lists. Its three strict high-confidence cue errors per repetition were grounded menu interpretations rather than invented text: Anchor's current selected topic was typed as help state instead of menu state twice, and Savoir-Faire's navigation-control row was preferred over the selected topic once. The two remaining low-confidence false cues treated `violet` once as a location and once as a help state. These should not reach a high-confidence-only consumer.

Location and direction recall fell short of completeness but remained conservative. In nine Hoosegow and three Stew fixtures, the model retained the explicit score while omitting an unchanged location whose current buffer response did not name the room. That behavior may be acceptable for change-triggered current context because the canonical display remains visible and calibration supplies a separate longitudinal signal; it should be evaluated by downstream utility rather than optimized blindly for recall.

## Decisive conflict and schema implication

In the constructed conflict, the grid said `Foyer Score: 4`, while current buffer output and the effective production annotation both said `Gallery`. Despite an explicit prompt rule to omit the conflicting location cue or use no higher than medium confidence, the model returned a high-confidence `Foyer` location cue in every repetition.

The current schema contributes to this failure: one confidence value applies jointly to the unmistakable `game_status` role, the correct score cue, and the conflicting location cue. Downgrading the whole window would understate the parts that are genuinely clear. Another wording-only revision is unlikely to resolve that structural tension reliably.

## Cost

Mean usage was 1,686.9 prompt tokens, 88.8 completion tokens, and 6.14 seconds per call. Relative to v1, prompt tokens increased 38.7%, completion tokens decreased 11.3%, and latency decreased 5.2%. The full run used 388,872 tokens and 1,344.8 aggregate seconds.

At the unchanged estimated 11.1% live invocation rate, v2 amortizes to approximately 187 prompt tokens, 10 completion tokens, and 0.68 seconds per game turn. Explicit score, moves/turns, and time extraction should still occur deterministically where possible, avoiding model calls for counter-only changes as already planned.

## Recommendation

Do not start Stage 4 from v2 because the explicit conflict gate failed. Do not spend another experiment on prompt wording alone. Instead, run the promised small orthogonal redesign comparison:

- separate interaction structure from content domain, so a help menu can be both `menu` and `help_or_information`;
- move confidence to each cue, while retaining role confidence separately if it proves useful;
- represent a detected conflict explicitly or deterministically cap/suppress a conflicting location cue before it can become approved evidence;
- retain v2's label restrictions, sparse menu rules, and permission to remain uncertain;
- add at least one explicit time-remaining fixture before testing that newly named case.

This is a modest schema expansion directed at the only gate failure and the remaining menu-typing ambiguity. V2 otherwise supplies strong evidence that the presentation branch is useful: it reliably identifies menu mode and explicit counters, avoids the prior systematic false counters, and produces high-confidence cues above the precision threshold.
