# Conservative interface intake adapter

Date: 2026-09-06

## Scope

The adapter is a default-off RemGlk boundary in front of the dedicated interface player. It does not classify arbitrary grids or infer that a screen is a menu. It delegates only when current display evidence matches one of four narrow forms:

- a terminal block of two to nine consecutively numbered line choices;
- a terminal line that explicitly says to type one of two to six word-valued choices;
- literal character-key bindings, including an unambiguous continuation;
- explicit arrow navigation plus Return/Enter selection, exactly one `alert`-styled selected row, and a multi-row grid.

Each recognized control records its literal value, required input kind, deterministic operation label, authority, and source row. A changing arrow menu may reuse bindings from the immediately established structural menu; a changed input kind or structural window signature clears them. Incomplete or ambiguous evidence declines specialist intake.

`off` omits the path. `shadow` records what would have been recognized. `enabled` dispatches deterministic continuations locally and sends actual choices to the unchanged v1.2 specialist under a schema that permits only supplied control IDs. Specialist and validation failures return control to the ordinary player.

## False-positive replay

Reproduce with:

```sh
PYTHONPATH=src .venv/bin/python scripts/audit_interface_intake.py
```

The checked artifact, `intake-replay-audit.json`, covers 326 structured presentations from 42 retained run logs and the three locked interface survey files. The first draft exposed one false positive: ordinary Anchorhead prose containing “Type HELP or ABOUT...” was read as a choice prompt. Requiring an explicit word-choice instruction to be the terminal nonempty buffer row removed it.

The final replay returned:

- 26 recognized choice displays;
- 19 deterministic continuation displays;
- 281 declined displays.

All 45 recognitions were manually inspected and were genuine interface or continuation states. This is evidence for a conservative live trial, not a proof that unseen games cannot trigger a false positive.

## Runtime safeguards and observability

- The ordinary production annotation and general player prompt are unchanged.
- The interface specialist replaces the ordinary decision call; it is not an extra call.
- The application owns and carries the immediate objective across a consecutive interface session.
- A family change, ordinary gameplay turn, or human override resets that objective.
- Repeated navigation is permitted while displays change; the default cap is 12 consecutive interface operations.
- Intake, decisions, deterministic bypasses, and fail-open events are retained in `events.jsonl`, rendered in `mechanics.md`, and summarized by `hegel-metrics`.
- The default configuration is `intake_adapter_mode = "off"`; non-off modes require RemGlk.

## Remaining gate

Run short opt-in startup/menu sequences in a conventional Inform menu, a numbered-choice game, and Beyond Zork's styled arrow setup. Review exact transitions and fallbacks before considering longer enabled runs.

## Curses-driven revision

Live runs of Zozzled, Beyond Zork, and Curses confirmed correct recognized dispatch but exposed one conservative false negative. A Curses help article ended with `[Please press SPACE.]` while its separate grid title used `alert` styling. The first adapter required action text after `press SPACE` and suppressed its generic fallback in the presence of any alert style. The screen therefore reached the ordinary player, whose correct SPACE proposal entered unrelated repeat adjudication and was eventually changed to ENTER.

The adapter now accepts a bare `press KEY` only when it occupies a complete prompt-like row. This explicit binding takes precedence over unrelated style and bypasses the ordinary repeat path. Prose that merely contains “press A” does not match. Unadvertised character requests are separately named `unlabeled_character_input_fallback`; their evidence says that RemGlk supplies only the input kind, and their predicted effect is an attempt rather than a guaranteed advance. The checkpoint prints `[line]` or `[key]`, and a human override replaces the rejected model intent before any resulting interface objective is established.

The expanded replay now covers 357 presentations from 48 retained-run and survey sources: 33 recognized choices, 31 deterministic inputs, and 293 declines. The one new bare-key recognition is the intended Curses article prompt. The next live comparison should use Curses as an early Inform example and Savoir-Faire as a later one. Customized Version 6 Infocom gameplay layouts remain outside this adapter's intended scope.

The repeat Curses run verified bare-Space dispatch, but then alternated indefinitely between selecting Instructions and leaving its article. The application had reset its objective on each `explicit_character_bindings`/`character_continuation` family transition, and the specialist path intentionally bypasses the ordinary repeat guard because repeated navigation can be valid.

The narrow correction treats consecutive recognized forms as one interface session. When Select/Read activates a highlighted item, the application records the normalized selected text and complete displayed-row fingerprint. If intervening deterministic pages lead immediately back to that exact menu and exact selection, Select/Read is omitted from the next dynamic control schema and an `interface_control_suppressed` event records why. The suppression lasts one decision: navigation, exit, ordinary gameplay, a different selection, or any changed display clears it. A topic can therefore be selected again after context or interface state changes; there is no persistent visited-topic list and no general prohibition on repeated keys.

Including the repeat Curses run, the current audit covers 368 presentations from 49 sources: 38 recognized choices, 36 deterministic inputs, and 294 declines.

## Savoir-Faire instructional-prose correction

The Savoir-Faire live run demonstrated that the identical-return guard works across changed selections and a nested menu. Its Getting Started article then mentioned that games may “press ENTER or some other key” as instructional prose before ending with the actual current `[Please press SPACE.]` prompt. The earlier extractor treated both ENTER and SPACE as current controls. That made the article a model choice, cleared the pending activation, and allowed Getting Started to be reopened when its submenu returned.

Embedded bindings now require `press KEY to ACTION`. A bare `press KEY` remains valid only as a complete terminal buffer row; when present, that prompt is the authoritative current control and excludes earlier key mentions. The Savoir-Faire article consequently yields only deterministic SPACE and preserves immediate-return state. `previous menu` is classified as `other`, not highlight movement, because it changes hierarchical level rather than selection position.

The current audit includes both completed retests and covers 390 presentations from 51 sources: 45 recognized choices, 41 deterministic inputs, and 304 declines. Both Savoir-Faire Getting Started article occurrences now yield only explicit deterministic SPACE.
