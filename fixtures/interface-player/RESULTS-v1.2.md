# Dedicated interface-player evaluation v1.2

Date: 2026-09-06  
Decision: **stopped after repetition one; gate failed**

## Protocol and early stop

V1.2 retained v1.1's 13 model fixtures, application-owned objectives, extracted controls, and matched production calls. The application added deterministic operation labels to each control. The specialist returned only a supplied control ID and its immediate expected effect. Three repetitions were planned.

The first repetition produced 11/13 correct keys against a required 12/13. It also failed two of the four complete Next-then-Select sequences and cost more prompt tokens than production. Because each requirement had to pass in every repetition, later repetitions could not repair the gate and were not run, saving 52 model calls.

All 13 pairs were valid, and every specialist response selected an application-supplied control. The run used 41,039 prompt tokens, 951 completion tokens, and 122.77 measured call-seconds.

## Findings

Removing model-written operation and objective-relation fields substantially improved action selection over v1.1: exact key accuracy rose from 7/13 to 11/13. Anchor chose its startup continuation, Savoir-Faire and Stew completed both navigation and selection, and all four constructed resume objectives chose Q. All thirteen immediate-effect descriptions accurately described the selected binding; no navigation action was described as also selecting or opening its destination.

The two failures were localized to matching the natural-language objective with the displayed topic:

- Hoosegow's persisted objective was `Read how Hoosegow works.` The highlighted topic was dialectal `How do it work?`. Despite the explicit selected-target rule, the model chose Next rather than the supplied SPACE/Select control.
- Rover's entry objective was `Read how Rover's Day Out works.` The highlight was on `What is this?`, while the next topic was `How does this work?`. The model selected the current topic rather than moving to the more directly matching topic.

These are opposite errors at the same boundary: Hoosegow failed to recognize a semantic target match, while Rover accepted a weaker current-item match too readily. The control-choice and immediate-effect machinery behaved correctly after that comparison. This suggests that adding more control-policy wording is unlikely to address the remaining issue reliably.

Mean specialist prompt use was 1,655.7 tokens versus 1,501.2 for production, an increase of 154.5 tokens. Deterministic operation labels removed output classification but added input, and the explicit decision procedure remained longer than the production prompt.

## Gate decision

| Requirement | Result |
| --- | --- |
| Valid response and supplied-control translation | Pass: 13/13 |
| At least 12/13 correct keys | **Fail: 11/13** |
| Four complete Next-then-Select sequences | **Fail: 2/4** |
| Four Q resume variants | Pass: 4/4 |
| Grounded immediate effects; navigation is not selection | Pass: 13/13 |
| Specialist no more costly than production | **Fail: +154.5 prompt tokens** |

V1.2 is not promoted and production remains unchanged. The experiment supports the narrow architecture—application-owned purpose, exact control extraction, dynamic control IDs, and deterministic operation labels—but not a general model call that jointly resolves a topic and chooses a control.

If this branch continues, the next useful experiment should separate target resolution from dispatch. On menu-shaped displays, a narrowly constrained resolver would choose one displayed topic row (or no match) for the fixed objective. The application could then choose Select when that row is highlighted or a displayed Next/Previous control when it is not. This would test the actual unresolved semantic task, make dispatch deterministic, and avoid asking the model to reason over control policy. It should be evaluated against an ordinary model-free lexical matcher and should not be integrated live unless the conditional call rate and cost are justified.
