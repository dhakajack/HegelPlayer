# Deterministic presentation routing check

Date: 2026-09-05

Decision: retain the existing epoch classifier as the router for a two-lane presentation architecture. It separates interface-shaped epochs from gameplay-shaped epochs without claiming that every interface is a menu.

## Locked-corpus replay

The exact 74 v4 fixtures contain nine established choice-menu presentations, five non-menu interface presentations (two Anchor startup prompts and three retained-run introductory/key-input turns), and 60 gameplay-lane presentations, including Violet's inline help that preserves the ordinary line-input layout.

The existing deterministic epoch metadata routes:

- all 9/9 choice-menu presentations to `interface_lane`;
- all 5/5 non-menu introductory/key-input presentations to `interface_lane`;
- all 60/60 gameplay/status presentations to `gameplay_lane`;
- Violet's inline help to `gameplay_lane`, because it does not replace the gameplay presentation or input relationship.

Thus the router has 100% recall for the 14 interface-shaped cases represented in the corpus and does not confuse the inline buffer-only help response with a structural interface transition. Its output deliberately says `interface_lane`, not `menu`: introductory and startup prompts demonstrate why those concepts must remain distinct.

## Architectural consequence

No additional model classifier is needed for initial routing. Interface-lane turns should expose exact bounded screen evidence and protocol input type. Gameplay-lane turns may receive deterministic counters and, if retained, a narrowly evaluated status/spatial annotator. Calibration remains suspended for the interface lane and resumes through the existing epoch machinery.

This result does not establish coverage of every unusual interface. Unknown or missing-input layouts remain `unclassified`, and longer opt-in runs should log such cases rather than force them into either lane.
