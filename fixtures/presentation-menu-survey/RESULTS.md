# RemGlk help/menu layout reconnaissance

Date: 2026-09-04  
Method: model-free fixed-input survey at 100×40  
Stories: Anchor, Savoir-Faire, Hoosegow, Stew, Rover, and Violet

## Coverage

The locked survey contains exact opening, setup, normal LOOK, help entry, navigation, exit, and restored LOOK exchanges where applicable. It covers four Z-machine stories and two Glulx stories. `locked-survey.json` retains exact presentations, outbound and inbound protocol data, readable Stage 1 projections, story hashes, and interpreter hashes. `scenarios.json` is the reproducible input protocol.

A complete repeat preserved the structural findings but was not byte-identical: RemGlk window IDs differed and Stew selected different randomized descriptive lines. The checked fixture is one immutable observation, not a golden transcript. Later comparisons must use structural signatures and labeled source rows rather than require stable process-local IDs or exact unrelated game prose.

Five games entered modal help using character input. In each, the ordinary top grid expanded and the buffer below it shrank; `n` moved to the next subject and `q` restored line-input gameplay. Anchor and Savoir-Faire placed the visible menu entirely in the enlarged grid. Hoosegow, Stew, and Rover used a grid for menu instructions and a buffer for selectable topics. All five restored the previous gameplay geometry, window IDs, and rocks.

Violet behaved differently: HELP printed inline explanatory prose, retained its two-row grid and buffer geometry, and continued requesting line input. A help command therefore cannot itself define an interface epoch, and the absence of a line-to-character transition does not prove ordinary gameplay prose.

Anchor's startup supplied a separate dramatic-layout case. Across three character-input screens its grid changed between 11 rows, zero height, and 12 rows before settling into the one-row gameplay status. The zero-height interval projected only the full-screen buffer. Temporary status absence must therefore suspend comparison rather than count as disagreement or erase a learned gameplay association.

The modal menus contain strings such as `N = next subject`, `P = previous`, `Q = resume game`, and `RETURN = read subject`. These resemble directions or commands but control the interface. Later presentation cues must distinguish interface navigation from game-world directions and must classify the epoch before treating such text as gameplay evidence.

No surveyed story destroyed and recreated its gameplay windows under new IDs. `synthetic-layout-transitions.json` is explicitly synthetic, not empirical evidence; it supplies a protocol-realizable replacement-menu-restoration sequence for later deterministic epoch tests. Reassociation across new IDs should remain provisional until fresh independent buffer evidence confirms the restored role.

## Gate 1A conclusion

The Stage 1 projection made all observed transitions legible without reconstructing graphical layout. The survey supports treating modal help as a calibration timeout, resuming the prior gameplay signature after exit, and retaining inline help within the same geometric epoch while allowing a later semantic interface classification. These findings are sufficient to design Stage 2 epoch segmentation; no presentation annotation or player context has been enabled.
