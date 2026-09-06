# Dedicated interface-player evaluation v1

Date: 2026-09-06  
Decision: **failed strict gate; architecture remains promising**

## Protocol

The deterministic replay locked 22 cases before calls: 13 specialist-model decisions, six unambiguous continuations, and three ordinary fallbacks. Model fixtures compared the production player with the dedicated interface player under the same model, generation settings, context source, and matched seed. All 13 pairs were run three times with independent matched seeds. The specialist selected only a dynamic application-supplied control ID; the application translated it to the associated key.

## Quantitative results

- All 39 matched pairs were valid. Every specialist control ID translated to exactly one currently supplied key.
- Specialist key accuracy was identically 10/13 (76.9%) in each repetition. Operation accuracy was identically 9/13 (69.2%). The prospective gate required at least 12/13 for each measure in every repetition.
- The ordinary production player selected only 1/13 gold keys in each repetition. Thus the specialist improved exact key selection by nine fixtures per pass while eliminating structurally unsupported keys.
- Mean specialist prompt use was 1,465.7 tokens versus 1,501.2 for production, a reduction of 35.5 tokens (2.4%). The replacement path therefore added neither a logical call nor prompt-token cost.
- The 78 calls used 115,707 prompt tokens, 3,929 completion tokens, and 334.26 measured call-seconds.

## Stable strengths

- Savoir-Faire completed both steps correctly in all three repetitions: `N` moved from About to Basic Instructions, then `ENTER` read the highlighted topic.
- All four constructed resume-objective variants selected displayed `Q` with operation `exit` in all three repetitions: 12/12 correct decisions on identical menu evidence paired with a different retained purpose.
- Every correct Next response described only highlight movement. No response claimed that a navigation operation itself selected or opened its destination.
- Rover and Stew selected their highlighted target correctly in the second step in all repetitions.
- The six deterministic continuation cases select `SPACE` without a model call. Both partial Anchor help states and Violet's line-input help state remain outside specialist routing as specified.

## Failures

The dominant weakness was objective retention, not control grounding:

- On Hoosegow's first help state, all three responses replaced the entry objective “Read how Hoosegow works” with the broader objective “Read the help menu content” and selected the currently highlighted “What the Sam Hill is this?” topic with `SPACE`. The correct immediate step was `N` toward “How do it work?”.
- On Rover's first help state, all three responses similarly replaced “Read how Rover's Day Out works” with reading the currently highlighted “What is this?” topic and selected it with `ENTER`. The correct step was `N`.
- Stew followed its entry objective with `N` in two repetitions but once selected the highlighted Introduction while claiming that this would open Instructions.
- Hoosegow's second state retained the correct continued objective, but only one repetition selected the now-highlighted target with `SPACE`; two moved onward with `N`.

The asymmetry is informative. `interface_session.continued_objective` was obeyed for all 12 resume variants and almost every navigated help state. The first help states instead carried their purpose only in `entry_intent`, and the response contract invited the model to emit a replacement `interface_objective`. It frequently narrowed that output to the current highlight. The interface player therefore had the right controls and understood their immediate mechanics, but sometimes changed why it was operating the interface.

Anchor's new-game fixture chose the correct `SPACE` in all repetitions and correctly predicted that the game would begin, but labeled the operation `select`, `select`, and `other` rather than the specified `continue`. This suggests that `continue` is an unnecessarily awkward name for a control whose displayed action is Begin.

## Gate decision

| Requirement | Result |
| --- | --- |
| Locked routing/extraction counts | Pass |
| Valid responses and supplied-control translation | Pass |
| At least 12/13 keys and operations in every repetition | **Fail: 10/13 and 9/13** |
| Four complete two-step help sequences in every repetition | **Fail** |
| Four resume variants choose `Q`/exit in every repetition | Pass |
| Navigation never described as selection/opening | Pass |
| Deterministic continuations and fallbacks stay out of specialist calls | Pass |
| Specialist no more costly than production | Pass |

Production routing remains unchanged. Unlike the general-prompt experiments, this result supports a narrow refinement rather than abandonment: the specialist is cheaper, dramatically more accurate than production, and structurally prevents invented keys.

The recommended v1.1 change is to make one application-supplied `current_objective` field authoritative for both the first and later interface turns. Seed it from the preceding player intent on entry and from the persisted objective thereafter. Remove `interface_objective` from model output so the specialist cannot silently replace its purpose; instead ask whether the selected operation `advances`, `completes`, or `cannot_advance` that objective. Rename `continue` to `start_or_continue`. Retain the exact prompt, control extraction, dynamic control-ID schema, corpus, and strict repeat design otherwise. Show the revised specialist prompt before further calls.

