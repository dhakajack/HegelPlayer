# Locked presentation annotation experiment v1

The subsequent comparisons are reported separately in `RESULTS-v2.md` and `RESULTS-v3.md`. V2 corrected the counter and menu failures but retained the high-confidence constructed location conflict. Orthogonal v3 represented the conflict and help content correctly but regressed validity, menu interaction recall, counter discipline, precision, and cost. Gate 3 still did not pass.

Date: 2026-09-04

Decision: Gate 3 failed; do not begin live shadow operation.

## Protocol

The corpus and prompt were locked before the first model call. The corpus contains 73 fixtures: 48 retained turns from Bronze, Violet, Hoosegow, and Stew; 22 transitions from the six-game menu survey; two protocol-realizable recreated-window cases; and one constructed explicit grid/buffer conflict. Four fixtures contain no visible non-buffer rows. Exact selection, gold counts, prompt hash, and corpus hash are in `manifest.json`.

The configured Gemma model ran three matched temperature-zero repetitions with distinct fixed seeds, one attempt per fixture, native schema enforcement, and a 500-token output allowance. All 219 raw and parsed results, citations, scores, costs, and errors are retained in `RESULTS-v1.json`.

## Gate results

| Criterion | Result | Pass |
|---|---:|:---:|
| Structurally valid responses | 219/219 (100%) | yes |
| Reviewed high-confidence cue precision | 69.5% | no |
| High-confidence conflicts with explicit buffer location | 3, one per repetition | no |
| Precision ≥90% for cue kinds with at least ten gold examples | failed | no |
| Primary-role accuracy in every repetition | 63.8% | no |
| Modal-menu role accuracy in every repetition | 44.4% | no |
| Obvious labeled score/move/time recall in every repetition | 97.3% | yes |
| Violet inline-help grid retained its non-help role | 3/3 | yes |

Every fixture produced exactly the same JSON in all three repetitions. This is strong repeatability, but it also shows that the errors are systematic rather than sampling noise.

Cue precision/recall across the 219 calls:

| Cue kind | Precision | Recall | Interpretation |
|---|---:|---:|---|
| displayed location candidate | 94.6% | 76.1% | Near the precision threshold; two low-confidence Violet false cues per repetition |
| score | 97.0% | 100% | One Rover memory quantity mislabeled as score per repetition |
| moves or turns | 14.3% | 100% | Bronze `Rooms visited: x/31` was consistently mislabeled as turns |
| explicit direction | 100% | 28.0% | Conservative but sparse |
| help/information state | 31.6% | 66.7% | Menu topics were expanded into many state cues |
| input/menu state | 7.7% | 5.0% | Savoir-Faire menu topics were emitted instead of the selected/control state |
| time | 100% | 66.7% | Precise but one of three expected cases was omitted |

## Failure review

The most important failures are unambiguous:

- All twelve Bronze fixtures treated `Rooms visited: x/31` as a move/turn count. The prompt needs to exclude progress totals merely because they increment.
- Rover's `Memory: 495.7PB` was treated as a score. Score should require an explicit score/points label rather than a salient number.
- Five of nine modal grid windows were called `help_or_information` instead of `menu`. These were the split layouts where the grid supplied the `N/P/Q/ENTER` controls while selectable topics appeared in the buffer. A window participating in an active selection interface must count as menu chrome even when its own rows are mostly instructions.
- The model repeatedly emitted every help topic as a cue instead of extracting one bounded current state. This is grounded but too expansive for the intended sparse downstream context.
- In the constructed conflict, the model gave high confidence to displayed location candidate `Foyer` while the independent buffer annotation said `Gallery`. The displayed phrase was extracted correctly, but the confidence policy did not account for semantic conflict.

Some strict role errors expose taxonomy/gold ambiguity rather than clear model failure. Bronze's three-row location/compass/progress window was labeled `map` in v1 gold, while `status` is arguably the better primary role. Rover's fictional system-status line can reasonably be `status` rather than `player_status`; Violet's parenthetical last-attempt feedback may reasonably be `other` rather than `player_status`. These should be prospectively clarified in any v2 gold rather than silently rescored here.

The cue failure remains decisive under a generous review. If every disputed menu-topic cue is counted as correct, high-confidence precision rises only to 92.4%, still below 95%, because the Bronze progress-counter error remains. Menu-role accuracy and the explicit conflict criterion also still fail.

## Cost and likely live frequency

Mean cost per call was 1,215.9 prompt tokens, 100.1 completion tokens, and 6.48 seconds. The full three-repetition experiment used 288,201 tokens and 1,419.6 aggregate seconds.

Applying the prospective Stage 4 trigger approximation to the four longer runs would call on 27 of 244 turns (11.1%): Bronze 11, Violet 8, Hoosegow 2, and Stew 6. At that rate, one live shadow repetition would amortize to roughly 135 prompt tokens, 11 completion tokens, and 0.72 seconds per game turn, although menu-heavy games could call more often.

## Recommendation

Do not move to Stage 4. A single focused v2 polish is justified because the failures are perfectly repeatable and cluster around a few correctable distinctions: general status versus map/player status, menu chrome versus static help, sparse state rather than topic enumeration, explicitly labeled counters only, and confidence downgrade on buffer conflict. Lock the revised prompt, clarified gold, and scoring rules before making another model call, retain v1 unchanged, and rerun the same matched protocol as a new experiment.
