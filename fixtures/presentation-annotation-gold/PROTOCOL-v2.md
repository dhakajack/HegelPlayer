# Presentation annotation v2 prospective protocol

Date prepared: 2026-09-05

Status: owner-approved on 2026-09-05, including an explicit `time remaining` case in the time-cue definition. No v2 model calls had been made when the prompt, corpus, manifest, and this protocol were locked for the matched run.

## Question

Does a smaller, utility-oriented role taxonomy plus explicit menu precedence, sparse cues, labeled-counter rules, and conflict-aware confidence correct the systematic v1 failures without losing reliable extraction of useful presentation evidence?

Production annotation, player context, retrieval, and command selection remain untouched. A passing result permits only consideration of a fresh held-out check; it does not itself enable Stage 4.

## Fixed comparison

- Same 73 recorded turns used by v1: 48 retained-run turns, 22 menu-survey turns, two protocol-realizable recreated-window cases, and one constructed conflict.
- Same model and configured generation settings as v1.
- Three temperature-zero repetitions with the same fixed-seed scheme.
- One attempt per fixture, a 500-token minimum output allowance, and native schema enforcement.
- The current non-buffer display remains bounded to 2,000 characters between complete rows.
- V1 prompt, corpus, manifest, raw results, and reported scores remain unchanged.

The v2 corpus is a prospective relabeling of the same evidence, not a new held-out corpus. Its purpose is a paired diagnosis of the prompt and taxonomy changes. If it passes, a small fresh held-out set will be locked and evaluated before live shadow operation.

## V2 contract and gold policy

The primary roles are `game_status`, `menu`, `help_or_information`, `spatial_display`, `other_information`, and `uncertain`.

- Active choice or control of visible choices takes precedence as `menu`, including split interfaces whose choices are in a buffer window.
- `help_or_information` means content being read, not an active choice list.
- `game_status` is reserved for compact game/session tracking such as score, moves, turns, or time; a conventional mixed status bar may also contain a room name.
- `spatial_display` is retained because layout-sensitive content warrants different downstream treatment. The mixed Bronze grid accepts either `spatial_display` or `game_status` for scoring; exact disagreement there has no operational value.
- Former `player_status` cases become `other_information`. No cue is added for player condition, resources, tasks, or fictional measurements.
- Rover's unexplained fictional display is gold `uncertain`, with `other_information` also accepted. The model is not penalized for declining to infer a purpose the player is not meant to know yet.

A window can emit several different cue kinds, such as location, score, and moves. At most one cue of a given kind is allowed per window, except that `explicit_direction` may repeat. Menu gold contains at most one help/information identity cue and one input/menu cue. Unselected options are never expected cues.

Score and move/turn cues require explicit labels or unmistakable equivalents. `Rooms visited` is not moves/turns, and Rover memory is not score. A conflicting displayed-location candidate may be reported only below high confidence; omission is also conservative and acceptable for precision, though expected-cue recall still records the omission.

Exact role agreement is reported diagnostically. Accepted-role sets prevent known mixed or intentionally unexplained displays from dominating the decision. The operational role gates concern menu recognition, false menu assignment, and inline-help behavior.

## Gate computed before results

V2 passes the locked comparison only if all of the following hold:

- At least 98% structurally and semantically valid responses.
- At least 95% reviewed precision among cues attached to high-confidence windows.
- No high-confidence presentation cue conflicts with explicit buffer location evidence.
- At least 90% precision for each cue kind having ten or more gold examples.
- At least 90% menu recall in every repetition.
- At least 90% menu precision in every repetition.
- At least 80% recall for obvious labeled score, moves/turns, and time fields in every repetition.
- Violet's structurally unchanged inline HELP grid is not classified as a menu in any repetition.

We will additionally report overall accepted-role accuracy, precision and recall by cue kind, confidence calibration, exact response stability, token use, latency, and the previously estimated live-call rate. These diagnostics do not replace the gates above.

## Deferred comparison

After the v2 result, explicitly revisit a small orthogonal schema that separates interaction structure from subject matter, for example `window_role: menu` plus `content_domain: help_or_information`. This comparison is intentionally deferred so v2 tests the smaller single-role design first.
