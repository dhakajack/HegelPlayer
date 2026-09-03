# RemGlk transport prototype

Date: 2026-09-02  
Branch: `experiment/remglk-prototype`  
Base: `a8305b2`

This is an opt-in transport experiment, not a production migration. HegelPlayer still defaults to `tmux-dfrotz`. The prototype asks whether one structured interpreter boundary can support the predominant Z-machine and Glulx formats while preserving display provenance that dfrotz's flat stream loses.

## What is implemented

- Bocfel handles `.z1`–`.z8` and `.zblorb`; Glulxe handles `.ulx` and `.gblorb`.
- Generic `.blorb` is rejected rather than guessed.
- Both interpreters use RemGlk's blank-line-delimited JSON protocol through direct subprocess pipes.
- The reducer retains window identity, type, geometry, grid rows and styles, turn-local buffer changes, input requests, raw protocol updates, generation, disable, special-input, and exit state.
- The compatibility `InterpreterOutput.text` contains only new buffer prose for the exchange. Status/grid text is not silently mixed into it.
- Line and character commands are sent only when and where the game requests that input. Named character keys remain `SPACE`, `ENTER`, `UP`, `DOWN`, `LEFT`, and `RIGHT` at HegelPlayer's boundary.
- The current protocol input requirement is exposed separately to decision-making. A locally invalid or line/key-incompatible proposal is reconciled before dispatch and recorded as `interpreter_input_recovered`; no rejected value is sent to the game. Recognizable forms such as a blank line or `space` at a character prompt become `key: SPACE`, `yes`/`no` become `y`/`n`, and single characters retain their value. Unrecognized character responses use `SPACE`; invalid line responses use `look`, preserving run continuity with an explicit diagnostic event.
- Structured presentations are stored additively in `game_output` events and integrity-hashed. Each exchange retains both parsed inbound updates and the exact compact outbound JSON plus its parsed event; for example, symbolic `key: SPACE` is directly auditable as a wire-level character event whose `value` is `" "`. Old event logs without these additive fields still replay and verify.
- Run manifests record VM routing and executable provenance. Mechanics reports and metrics expose the structured data.

The backend deliberately advertises no optional RemGlk capabilities. Graphics, sound, hyperlinks, mouse input, timers, file prompts, and multiple simultaneous actionable requests are not supported in this prototype. Unexpected interactive states fail explicitly instead of being auto-advanced.

Input recovery is limited to errors detected before bytes are written. A broken pipe, timeout, malformed protocol update, or failure after dispatch still ends the run because the interpreter's state may be unknown and blind retry could execute a command twice.

## Build and smoke test

The build remains under ignored `build/remglk-stack/`; no third-party source or binary is committed.

```sh
scripts/bootstrap_remglk.sh
PYTHONPATH=src python3 scripts/smoke_remglk.py path/to/game.z8 --input line:look
PYTHONPATH=src python3 scripts/smoke_remglk.py path/to/game.gblorb --input line:look
```

The bootstrap pins RemGlk `remglk-0.3.2`, Bocfel `2.5` with a checked SHA-256 archive, and Glulxe `glulxe-0.6.1`. Its default outputs match `hegelplayer.toml`:

```toml
[interpreter]
backend = "remglk"
bocfel_path = "build/remglk-stack/bin/bocfel"
glulxe_path = "build/remglk-stack/bin/glulxe"

[features]
window_context_annotation = false
```

`scripts/smoke_remglk.py` starts no model and creates no HegelPlayer run. Repeated `--input line:...` and `--input key:...` options allow a small scripted exchange; a kind mismatch is intentionally an error because it tests the protocol boundary rather than guessing how to continue.

## Data and authority boundaries

Each structured `game_output` presentation contains:

- `protocol_updates`: the ordered raw RemGlk update received for that exchange;
- `outbound_protocol_events`: the parsed event and exact compact JSON written before that update;
- `windows`: a normalized current projection of visible windows;
- `changes`: turn-local changes, including new buffer prose and changed grid rows;
- `input_requests`, `special_input`, `disabled`, `exit`, and generation metadata;
- `flat_text`: the ordinary turn text handed to existing gameplay machinery.

Raw protocol updates and normalized projections are evidence, not game-world truth. In particular, a grid window is not assumed to be a status bar, and its text is not assumed to be a location. The default shadow diagnostic only asks whether the annotator's location label appears as a complete normalized phrase in a visible, nonempty grid window. Empty or zero-height grids are excluded from the comparable-turn denominator. It records comparable and matching cases for later analysis and has no authority to modify location, annotation, retrieval, decisions, or commands.

`features.window_context_annotation = true` conditionally supplies bounded current window evidence to the existing annotator. It is off by default and has not been evaluated with model calls. Enabling it is an experiment, not a promotion.

## Native smoke evidence

The local pinned binaries successfully reached and handled input in:

| Story | Format | Coverage |
| --- | --- | --- |
| Lost Pig | `.z8` | opening and post-LOOK line requests; grid status plus buffer delta |
| Curses r12 | `.z5` | opening character request, `SPACE`, then line input; grid resize regression |
| Savoir-Faire | `.zblorb` | Z-Blorb routing and LOOK |
| Hoosegow | `.zblorb` | opening character request, `SPACE`, transition to line input |
| Weather | `.z5` | character startup followed by LOOK |
| Something Under the Window | `.z5` | atypical accepted bare `window` focus command |
| Stew | `.gblorb` | Glulx routing and LOOK |
| Rover | `.gblorb` | Glulx opening character request |

These are transport smokes, not gameplay-quality or location-signal evaluations. They show that both VM paths and the important input modes work with real stories. The automated suite covers framing, reducer semantics, unsupported states, event integrity, reports, metrics, configuration, runner integration, and manifest provenance.

## Promotion questions

Before considering a default switch:

1. Run longer opt-in games and compare transcript continuity and failure rate against dfrotz.
2. Measure grid/location agreement by game and window identity. Do not set a threshold until enough observations exist, and preserve mismatches for review.
3. Evaluate whether opt-in window context improves annotation utility without prompt interference or unacceptable token cost.
4. Decide how much optional Glk behavior future target games actually require; do not advertise capabilities merely to make a title start.
5. Compare installation and runtime reliability on the machines that will actually run HegelPlayer.

Until those questions are answered, the branch is a usable prototype and data-collection path, not the new production architecture.
