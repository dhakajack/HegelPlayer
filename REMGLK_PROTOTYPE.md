# RemGlk structured transport

Introduced: 2026-09-02
Promoted: 2026-09-04
Status: sole production interpreter transport since 2026-09-07

HegelPlayer uses one structured interpreter boundary for the predominant Z-machine and Glulx formats while preserving display provenance that dfrotz's flat stream lost. After model-free smoke tests, longer runs across both VMs, a fixed-command Z-machine differential check, and interface-focused live trials, RemGlk replaced the tmux/dfrotz runtime entirely.

This filename is retained for existing links. RemGlk is now the sole supported transport, not an optional prototype. The Stage 3 subsection below preserves the initial v1 result; [later presentation and interface studies](docs/RESEARCH.md#presentation-and-interface-experiments) describe subsequent evaluations and the separately integrated default-off interface adapter. No complete presentation-annotation contract was adopted.

## What is implemented

- Bocfel handles `.z1`–`.z8` and `.zblorb`; Glulxe handles `.ulx` and `.gblorb`.
- Generic `.blorb` is rejected rather than guessed.
- Both interpreters use RemGlk's blank-line-delimited JSON protocol through direct subprocess pipes.
- The reducer retains window identity, type, geometry, grid rows and styles, turn-local buffer changes, input requests, raw protocol updates, generation, disable, special-input, and exit state.
- The compatibility `InterpreterOutput.text` contains only new buffer prose for the exchange. Status/grid text is not silently mixed into it.
- Line and character commands are sent only when and where the game requests that input. Named character keys remain `SPACE`, `ENTER`, `BACKSPACE`, `UP`, `DOWN`, `LEFT`, and `RIGHT` at HegelPlayer's boundary.
- The current protocol input requirement is exposed separately to decision-making. A locally invalid or line/key-incompatible proposal is reconciled before dispatch and recorded as `interpreter_input_recovered`; no rejected value is sent to the game. Recognizable forms such as a blank line or `space` at a character prompt become `key: SPACE`, `yes`/`no` become `y`/`n`, and single characters retain their value. Unrecognized character responses use `SPACE`; invalid line responses use `look`, preserving run continuity with an explicit diagnostic event.
- Structured presentations are stored additively in `game_output` events and integrity-hashed. Each exchange retains both parsed inbound updates and the exact compact outbound JSON plus its parsed event; for example, symbolic `key: SPACE` is directly auditable as a wire-level character event whose `value` is `" "`. Old event logs without these additive fields still replay and verify.
- Run manifests record VM routing and executable provenance. Mechanics reports and metrics expose the structured data.

The backend deliberately advertises no optional RemGlk capabilities. Graphics, sound, hyperlinks, mouse input, timers, file prompts, and multiple simultaneous actionable requests are not supported. Unexpected interactive states fail explicitly instead of being auto-advanced.

Input recovery is limited to errors detected before bytes are written. A broken pipe, timeout, malformed protocol update, or failure after dispatch still ends the run because the interpreter's state may be unknown and blind retry could execute a command twice.

## Build and smoke test

The build remains under ignored `build/remglk-stack/`; no third-party source or binary is committed.

```sh
scripts/bootstrap_remglk.sh
PYTHONPATH=src python3 scripts/smoke_remglk.py path/to/game.z8 --input line:look
PYTHONPATH=src python3 scripts/smoke_remglk.py path/to/game.gblorb --input line:look
```

The bootstrap pins RemGlk `remglk-0.3.2`, Bocfel `2.5` with a checked SHA-256 archive, and Glulxe `glulxe-0.6.1`. It also records source revisions, component versions, the Bocfel archive checksum, and executable hashes in `build/remglk-stack/build-manifest.json`. A run reports `Glulxe 0.6.1` or `Bocfel 2.5` separately from its RemGlk I/O-library component only when that manifest's recorded hash matches the exact selected executable. The interpreter's own `-v` protocol output is retained as `version_probe_output`; this matters because Glulxe's RemGlk build reports the RemGlk library version there rather than its Glulxe version. The default paths match `hegelplayer.toml`:

```toml
[interpreter]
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

Raw protocol updates and normalized projections are evidence, not game-world truth. In particular, a grid window is not assumed to be a status bar, and its text is not assumed to be a location. The shadow diagnostic only asks whether the annotator's independently produced location label appears as a complete normalized phrase in a visible, nonempty grid window during a gameplay-candidate epoch. Empty or zero-height grids and interface epochs are excluded from comparison. It records comparable and matching cases for later analysis and has no authority to modify location, annotation, retrieval, decisions, or commands.

Human-facing terminal and mechanics output uses a deterministic textual projection ordered by each window's top and left coordinates, with stable protocol order as fallback. It includes window identity, type, geometry, changed state, ordered rows, and input target without assigning a semantic role or recreating graphical spacing. The terminal view is capped at 2,000 characters and always retains the input request; `mechanics.md` is unbounded and follows the readable projection with exact raw buffer output and complete canonical presentation JSON.

The model-free survey in `fixtures/presentation-menu-survey/` records help entry, navigation, exit, and gameplay restoration across four Z-machine and two Glulx stories. Modal help commonly expands the existing top grid, shrinks the buffer, and changes line input to character input; Violet instead prints inline help without changing layout. Anchor demonstrates that a grid may temporarily have zero height during an interface sequence.

Stage 2 implements ID-independent structural epochs. A signature is scoped to the game and combines expected-stable Glk rocks with window type, approximate screen-relative geometry and position, input target/type, and coarse content shape. Rocks are application-assigned evidence, not guaranteed unique or globally semantic labels. Character-input layouts are interface candidates; ordinary line-input buffer layouts are gameplay candidates; these classifications remain structural and provisional. Modal epochs suspend location calibration without erasing it, missing grids are absent evidence, and a returning signature resumes the earlier calibration. Equivalent windows returning under new process-local IDs require one fresh independent agreement before earlier weight can be restored.

Location-bearing calibration remains shadow-only. Each structural grid source needs at least ten independent buffer-derived comparisons, three actual location transitions, at least 95% agreement, and no conflict in its current calibration segment. A material signature change uses a separate calibration, while an explicit buffer conflict resets the affected segment. Even a qualified source cannot rewrite location or override explicit prose. Gate 2 evidence is retained in `fixtures/presentation-epochs/RESULTS.md`.

`features.window_context_annotation = true` conditionally supplies bounded current window evidence to the existing annotator. It is off by default and has not been evaluated with model calls. Enabling it is an experiment, not a promotion.

Stage 3 adds a completely separate experimental presentation contract without wiring it into live runs. It receives at most 2,000 characters of complete non-buffer source rows, provisional epoch metadata, current command and buffer output, the effective annotation marked as derived context, and a bounded prior presentation summary only at transitions. It must return one primary role per supplied window and sparse row-cited cues. Local validation requires exact window coverage/order, same-window source rows, and literal display grounding.

The locked 73-fixture, three-repetition v1 experiment is in `fixtures/presentation-annotation-gold/`. All 219 calls were valid and all fixtures were byte-stable across repetitions, but Gate 3 failed: high-confidence cue precision was 69.5%, menu-role accuracy was 44.4%, and every repetition assigned high confidence to a displayed location conflicting with explicit buffer context. The prompt also confused Bronze's rooms-visited counter with moves and Rover's memory quantity with score. No result has gameplay authority; Stage 4 remains blocked pending review and any separately locked v2 experiment.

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

## Cutover evidence and remaining limits

The completed longer RemGlk runs were Bronze, Violet, Hoosegow, and Stew. Together they covered Z-code, Z-Blorb, Glulx, ordinary line requests, an opening character request, and varied window layouts without a transport failure. The location/grid comparison remained a useful shadow signal in conventional layouts and correctly remained non-authoritative for Violet's interface grid.

The fixed-command check in `fixtures/transport-differential/` ran two Z-machine games through both dfrotz and Bocfel/RemGlk without a model. Both transports completed all 12 opening/command exchanges. Eleven normalized RemGlk responses were wholly contained in dfrotz's flattened output; the remaining Bronze response retained the shared room description while the independently started processes selected different ambient game events. Exact output is preserved for audit, and semantic overlap is reported without pretending independent processes must be text-identical.

Later work supplied the missing operational evidence: more Z-machine and Glulx runs, model-free menu surveys, structured interface experiments, and live trials in Zozzled, Beyond Zork, Curses, and Savoir-Faire. Exact non-buffer evidence is useful for rendering, diagnostics, deterministic extraction, and narrowly routed interface handling. Unconditional grid evidence in the general player context did not pass its evaluation, so transport adoption does not assign semantic authority to every displayed window.

The important present limitations remain unsupported optional Glk capabilities, a larger installation surface than a system interpreter, and the fact that failures after dispatch cannot be retried safely. `features.window_context_annotation` and general current-presentation context remain experimental and off. These constrain which stories HegelPlayer can play, but no longer justify maintaining a structurally weaker second production transport.
