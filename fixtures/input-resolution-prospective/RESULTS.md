# Prospective promotion-shaped input-resolution results

## Locked corpus

The corpus and binary gold labels were locked before either frozen diagnostic was invoked. It contains 45 retained production false-negative candidates: every turn had a submitted command, a retained production outcome other than `parser_error`, and zero effective supported state changes.

- Savoir-Faire: 15 turns (9 resolved, 6 unresolved)
- Weather: 20 turns (10 resolved, 10 unresolved)
- Something Under the Window: 10 turns (5 resolved, 5 unresolved)
- Combined: 45 turns (24 resolved, 21 unresolved)

Exact and near-exact repeat-loop duplicates were excluded before evaluation. V3 and v4 retained their previously published prompt hashes. Production was not changed.

Something Under the Window was included prospectively and reported separately. Its focus-word grammar is unusual, but its responses explicitly distinguish accepted narrative concepts from rejected traditional commands. Excluding it after observing results would conceal a genuine generality boundary.

## Acceptance criteria

Both treatments passed first-attempt validity and positive-net-improvement requirements. Both failed the predeclared combined-corpus requirement of zero false promotions:

| Measure | V3 | V4 |
|---|---:|---:|
| Valid calls | 45/45 | 45/45 |
| Correct promotions | 8/21 | 11/21 |
| False promotions | 2/24 | 1/24 |
| Promotion precision | 80.0% | 91.7% |
| Resulting accuracy | 30/45 (66.7%) | 34/45 (75.6%) |
| Subtype accuracy | 8/21 (38.1%) | 10/21 (47.6%) |
| Combined safety gate | Fail | Fail |

The retained production baseline labels all 45 candidates resolved, so its accuracy on this intentionally promotion-shaped corpus is 24/45 (53.3%).

## Per-game results

| Treatment | Game | Correct promotions | False promotions | Correct total |
|---|---|---:|---:|---:|
| V3 | Savoir-Faire | 1/6 | 0/9 | 10/15 |
| V3 | Weather | 3/10 | 1/10 | 12/20 |
| V3 | Something Under the Window | 4/5 | 1/5 | 8/10 |
| V4 | Savoir-Faire | 2/6 | 0/9 | 11/15 |
| V4 | Weather | 5/10 | 0/10 | 15/20 |
| V4 | Something Under the Window | 4/5 | 1/5 | 8/10 |

On the 35 conventional Savoir-Faire and Weather cases alone, v4 made 7/16 correct promotions and zero false promotions among 19 resolved controls. That stratum meets the predeclared conditions, but the overall locked corpus does not. It is supporting evidence for a scope distinction, not permission to discard the `sutwin` result.

## Failure analysis

V3's unresolved recall was entirely concentrated in action and clarification cases:

- action not understood: 6/6;
- clarification requested: 2/2;
- referent unresolved: 0/13.

V4 broadened referent detection but remained incomplete:

- action not understood: 5/6;
- clarification requested: 2/2;
- referent unresolved central decision: 4/13;
- correct referent subtype: 3/13.

V3 falsely promoted Weather's `ask fox`. The game supplied `(about that)` and responded that the fox looked inquisitive; gold treats this as an accepted complete interaction, while v3 treated it as a clarification. V4 correctly left it resolved.

Both prompts falsely promoted `sutwin`'s bare focus command `window`. The preceding output said the window was closed; the current response said it was open and permitted entry. This is a resolved command with a real narrative state change. Production omitted the change candidate, so the zero-effective-change trigger would expose the diagnostic to this turn in a real pipeline. The false promotion therefore reveals both a diagnostic weakness with non-verb focus grammars and the trigger's dependency on complete candidate generation.

V4 missed `sutwin`'s rejected `inventory` command, which v3 correctly marked unresolved. V4's other remaining false negatives are primarily conventional missing-referent messages such as `You can't see any such thing`, consistent with the retained-corpus weakness.

## Operational notes

Mean per-call cost:

- V3: 933.6 prompt tokens, 48.7 completion tokens, 4.95 seconds.
- V4: 951.6 prompt tokens, 50.6 completion tokens, 5.53 seconds.

The corpus contains only promotion-eligible turns, so its 100% diagnostic call rate is not a whole-run overhead estimate.

The first v3 launch exposed a benchmark-only version-routing defect: v3-conformant objects were checked against the v4 version constant. The run was interrupted after seven unscored calls, the validator routing was fixed and unit-tested, and v3 was restarted from the first fixture. No prompt, fixture, selection, or gold label changed, and no rejected response was inspected before the restart. The incomplete artifact is retained as `runs/input-resolution-prospective-v3-harness-error.json`.

Final raw artifacts:

- `runs/input-resolution-prospective-v3.json`
- `runs/input-resolution-prospective-v4.json`

## Decision

V4 is the stronger treatment on this prospective corpus, but neither prompt passes the predeclared overall safety gate. Do not integrate either as a general promotion authority yet. The conventional-game v4 result justifies a narrowly scoped follow-up, while Something Under the Window should remain in the suite as a separate stress-test stratum. Subtypes remain non-authoritative, and production's `parser_error` field remains unchanged.
