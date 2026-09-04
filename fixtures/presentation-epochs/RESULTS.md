# Presentation epoch and calibration Gate 2 review

Date: 2026-09-04

Authority: shadow-only

Inputs: locked six-game help/menu survey, synthetic recreated-window fixture, and retained 61-turn Bronze, Violet, Hoosegow, and Stew runs

## Deterministic behavior

The tracker builds an ID-independent structural signature scoped to the game. It combines expected-stable rocks with window type, approximate screen-relative geometry and position, input target/type, and coarse content shape. RemGlk object IDs remain in the audit record but do not determine signature identity. Every discontinuity receives explicit reasons, and a returning signature begins a new contiguous epoch linked to the earlier epoch it resumes.

Character-input layouts are classified `interface_candidate`. Line-input layouts containing a buffer are classified `gameplay_candidate`; other layouts remain `unclassified` or interface candidates. These names describe presentation structure, not game semantics. In particular, Violet's inline HELP response remains in its gameplay-candidate epoch because neither layout nor input mode changes. Later presentation annotation may identify its semantic role.

All five modal-menu scenarios formed an interface-candidate epoch on help entry and a new gameplay-candidate epoch linked to the pre-menu signature on exit. Menu navigation remained within the interface epoch. Anchor's zero-height grid was excluded from the visible set and therefore supplied no grid evidence. The synthetic menu containing the word `Gallery` produced no location comparison while in an interface epoch.

The synthetic recreated-window case resumed the earlier structural signature despite disjoint RemGlk IDs, because rocks and the remaining structure matched. Its calibration was marked provisional until a fresh independent `Gallery` agreement arrived. A matching rock alone did not restore full weight.

## Longer-run review

| Run | Turns | Epochs | Structural classifications | Location agreement | Strong-secondary turns |
|---|---:|---:|---|---:|---:|
| `bronze-20260903T161634053582Z` | 61 | 1 | 61 gameplay | 61/61 | 52 (first at turn 9) |
| `violet-20260903T172451162493Z` | 61 | 5 | 59 gameplay, 2 interface | no buffer-derived location labels | 0 |
| `hoosegow-20260902T164218760112Z` | 61 | 2 | 60 gameplay, 1 interface | 60/60 | 0 |
| `stew-20260903T111427599592Z` | 61 | 1 | 61 gameplay | 61/61 | 25 (first at turn 36) |

Bronze and Stew crossed all prospective thresholds: ten independent comparisons, three actual location transitions, at least 95% agreement, and no explicit conflict. Hoosegow remained uncalibrated despite perfect agreement because the retained run did not contain three location transitions. This is the desired conservative result. Violet supplied no production location labels and therefore could not calibrate; its two interface turns were the opening/restart character screens. A second Violet gameplay epoch arose when its two-line status began showing a changing parenthetical hint, a substantial content-shape change without any inferred semantic assignment.

## Gate 2 conclusion

The segmentation and calibration rules behave as intended on the surveyed transitions and longer runs. Help/menu epochs suspend comparison without erasing gameplay calibration, missing grids are absent evidence, returning layouts resume prior state, different material layouts remain isolated, and explicit conflicts reset a calibration segment. No epoch or calibration result is exposed to the annotator, retrieval, decision engine, or player.

The main known limitation is intentional: a line-input inline help page with unchanged structure, such as Violet's, cannot be recognized as an interface from deterministic presentation structure alone. It remains suitable input for the separate Stage 3 shadow annotator rather than inviting command-name or keyword heuristics here.

Reproduce the review summary with:

```console
PYTHONPATH=src .venv/bin/python scripts/evaluate_presentation_epochs.py \
  runs/bronze-20260903T161634053582Z \
  runs/violet-20260903T172451162493Z \
  runs/hoosegow-20260902T164218760112Z \
  runs/stew-20260903T111427599592Z
```
