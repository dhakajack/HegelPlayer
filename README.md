# HegelPlayer

HegelPlayer is a greenfield, transcript-first local-model player for parser-based interactive fiction. It keeps raw game turns as the source of truth and treats annotations, hypotheses, and lexical retrieval as lossy, replaceable decision aids.

Concise adopted and deferred annotation rules are kept in [`ANNOTATION_DOCTRINE.md`](ANNOTATION_DOCTRINE.md); architectural history and experimental evidence remain in `PROJECTLOG.md`. [`HANDOVER.md`](HANDOVER.md) is the current pasteable orientation to the production baseline and paused annotator work.

The initial baseline supports one-shot, critique/revise, and Full Hegel decision modes over one loaded OpenAI-compatible local model. A tmux-backed `dfrotz` session is the first interpreter implementation. Model output can only become validated literal interpreter input; it is never executed by a shell.

## Status

The initial baseline is implemented. Annotator development is paused at the documented production baseline after the September 2026 experiments; the rejected and deferred treatments remain available for later reconsideration. RemGlk is now a supported opt-in backend providing one structured transport for Bocfel (Z-machine) and Glulxe (Glulx), while the checked-in default remains tmux/dfrotz. See [`REMGLK_PROTOTYPE.md`](REMGLK_PROTOTYPE.md) for its exact scope, evidence, and known limitations. Per-run reflection is deliberately omitted: planned reflection will primarily compare evidence across runs rather than create a mandatory retrospective for each run.

## Intended usage

Install in editable mode and update `hegelplayer.toml` if the configured Gemma model ID differs from the ID exposed by the local oMLX server:

```sh
python3 -m pip install -e .
omlx start
hegel-play path/to/game.z8
```

Common ablations are direct CLI options:

```sh
hegel-play path/to/game.z8 --decision-mode full_hegel
hegel-play path/to/game.z8 --decision-mode critique_revise --no-retrieval
hegel-play path/to/game.z8 --no-checkpoint --max-turns 20
```

Other feature switches and budgets live in `hegelplayer.toml`. The production defaults keep hypotheses off and conditional candidate-change verification on. `features.hypotheses`, `features.candidate_change_verification`, `run.immediate_context_turns`, and `retrieval.use_annotations` remain explicit switches for focused comparisons.

For a local configuration whose interpreter backend is already `remglk`, interface intake can be observed or enabled from the CLI:

```sh
hegel-play path/to/game.z8 --config local-remglk.toml --interface-intake shadow
hegel-play path/to/game.z8 --config local-remglk.toml --interface-intake enabled
```

The equivalent `[interface_player]` settings are `intake_adapter_mode = "off" | "shadow" | "enabled"` and `max_consecutive_operations = 12`. Non-off modes are rejected with dfrotz. `events.jsonl`, `mechanics.md`, and `hegel-metrics` expose recognition, specialist decisions, deterministic continuations, and fail-open degradation separately.

To use the structured interpreter backend without changing the checked-in default, first build the pinned local stack and smoke-test a story without loading a model:

```sh
scripts/bootstrap_remglk.sh
PYTHONPATH=src python3 scripts/smoke_remglk.py path/to/game.z8 --input line:look
```

Then set `interpreter.backend = "remglk"` in a local configuration. `.z1` through `.z8` and `.zblorb` route to Bocfel; `.ulx` and `.gblorb` route to Glulxe. Generic `.blorb` is rejected because its VM is ambiguous. Structured window updates are retained alongside the ordinary flat turn text. `features.window_context_annotation` is separately opt-in and false by default.

RemGlk's current line/character request is supplied to decision-making as an application-controlled constraint. If a model or checkpoint nevertheless returns a locally invalid or wrong-kind input, HegelPlayer records the original and a deterministic pre-dispatch replacement in `interpreter_input_recovered` and continues. Transport failures after dispatch remain fatal because automatic retry could duplicate an input in uncertain interpreter state.

Structured presentations retain exact compact outbound RemGlk JSON alongside parsed outbound events and incoming updates. Location-agreement metrics count only visible grids containing nonempty text, so an allocated but zero-height title-screen grid does not become a false mismatch.

For human review, RemGlk turns are rendered in screen order using window geometry: a conventional top grid therefore appears before its narrative buffer, followed by the current input request. Grid rows retain their order while incidental spacing is collapsed; this is a textual view, not a reconstructed screen image. Terminal rendering is bounded with an explicit truncation notice, while `mechanics.md` adds the readable view without removing the complete structured JSON or exact raw buffer output.

The bootstrap also writes `build/remglk-stack/build-manifest.json`. Run manifests use it to report Glulxe or Bocfel separately from RemGlk only when its executable hash identifies the selected binary exactly. A reproducible model-free Z-machine comparison is available as `scripts/compare_zmachine_transports.py`; its fixed cases and latest checked interpretation are in `fixtures/transport-differential/`.

Model-free help/menu reconnaissance is reproducible with `scripts/survey_remglk_interfaces.py`. Its six-game protocol, locked exact presentations, clearly labeled synthetic new-window-ID case, and findings are in `fixtures/presentation-menu-survey/`. The deterministic Stage 2 tracker now segments structural presentation epochs and records shadow-only location calibration in `presentation_epoch_observed` events. Its signatures combine game identity, expected-stable rocks, window type, approximate geometry/position, input relationship, and coarse content shape without treating process-local window IDs as durable identity. Modal interface epochs suspend calibration; returning gameplay signatures resume it, with a fresh agreement required after equivalent windows return under new IDs. The Gate 2 review is in `fixtures/presentation-epochs/RESULTS.md`.

The separate Stage 3 presentation-annotation contracts, prompts, locked corpora, and matched results are retained in `fixtures/presentation-annotation-gold/`. No complete model contract passed Gate 3. Deterministic epoch routing and counters remain useful, but a later 48-pair player-context evaluation rejected unconditional current non-buffer evidence: it produced genuine menu/status-hint gains alongside repeatable wrong directions, menu misinterpretations, and irrelevant perturbations. Exact results are in `fixtures/current-presentation-decisions/RESULTS.md`. `[presentation] player_context_mode = "current"` is retained only for explicit experiments; checked configuration remains `off`, empty non-buffer projections are omitted, and neither historical nor retrieval presentation is supplied.

A narrower follow-up in `fixtures/interface-player-context/` supplied at most 600 characters of exact non-buffer rows only in deterministic interface-lane epochs, with no presentation semantics or history and with RemGlk's requested input kind enforced by schema. Both arms used the exact production player prompt without interface-specific coaching. Exact controls produced stable grounded improvements in Anchor and Savoir-Faire, but the model also invented topic-initial shortcuts in Hoosegow and Rover; mean prompt overhead narrowly missed its gate. The treatment remains off. Its result supports testing a shorter envelope together with concise rules in the main player prompt, subject to prompt review before further calls.

The prompt-aware v2 comparison replaced repeated row-object keys with `row ID | exact text` lines and compared production control, candidate-prompt control, and candidate-prompt treatment, allowing prompt-only effects to be separated from display-dependent effects. The new serialization cut display overhead to 70 prompt tokens when present, but the complete package missed its token gate and still confused moving a menu highlight with selecting it. The candidate paragraph also perturbed decisions when the display was absent. The production prompt therefore remains unchanged. Any further interface experiment should use a separately routed replacement decision contract, not another always-present paragraph or an additional model call.

A dedicated replacement interface-player evaluation is retained in `fixtures/interface-player/`. It uses deterministic routing and literal control extraction, dynamically limits the model to supplied control IDs, and bypasses the model for unambiguous continuation screens. Across three repetitions it improved exact key choice from production's 1/13 to 10/13, made invented keys impossible, handled every resume objective correctly, and used fewer prompt tokens than production. It missed its strict gate because it sometimes replaced a first-turn entry objective with the currently highlighted topic. Production routing remains unchanged; the evidence supports refining objective ownership within the specialist rather than changing the general prompt.

Interface-player v1.1 made the entry or persisted purpose application-owned, but its first repetition fell to 7/13 correct keys and became more expensive than production. It fixed every first Next step, then repeated Next after each target was highlighted; its objective-relation fallback also confused `Quit Menu` with lack of progress. The remaining repetitions were stopped because the per-pass gate was already impossible. Preserve application-owned objectives, but remove model classification work before any further specialist test.

Interface-player v1.2 was stopped after its first repetition. Its minimal response improved key accuracy from v1.1's 7/13 to 11/13, produced grounded immediate effects in all 13 cases, and chose all four resume controls. It nevertheless missed two topic/highlight comparisons in opposite directions, failed the required 12/13 and four-sequence gates, and cost 154.5 more prompt tokens than production. Production remains unchanged. Any successor should isolate displayed-topic resolution and make control dispatch deterministic rather than adding more control-policy wording.

A broader follow-up changes that recommendation. Twelve cases from Lost Pig, Curses, and When in Rome 2 were added to the same prompt and repeated three times; all 36 new decisions were correct. Across the complete 25-case, eight-game corpus, 69/75 keys matched the preferred action and 72/75 matched prospectively accepted actions, with 75/75 valid controls and grounded effects. Remaining errors were confined to Hoosegow's stylized overlapping topics, while Rover consistently took a defensible alternate topic. Keep the prompt unchanged and design an opt-in live trial focused on multi-turn recovery, while preserving ordinary-player fallback for incomplete or structurally unsupported interfaces.

An unusual-interface probe using Zozzled, Brain Guzzlers from Beyond!, and Beyond Zork further supports the specialist. The first two use numbered line-input choices; Beyond Zork combines word-valued line prompts with an arrow-key character menu whose highlight is stored only as RemGlk `alert` style. Current extraction falls back on all 21 decision fixtures, so a locked experimental adapter exposed only explicit numbered/word controls, arrow/Return bindings, and the styled selected row to the unchanged v1.2 prompt. Dispatch was correct in all 63 calls across three repetitions; one diagnostic effect description was wrong. The next step is a conservative opt-in adapter with false-positive replay, not more prompt work.

That conservative intake adapter is now available for RemGlk runs and remains off by default. `shadow` records recognitions and decline reasons without affecting commands; `enabled` replaces the ordinary player only for tightly recognized interface displays. It accepts terminal consecutive numbered-choice blocks, terminal prompts that explicitly enumerate word-valued choices, literal character-key bindings, and arrow/Return menus with exactly one `alert`-styled selection. Arrow bindings may persist only while the same structural menu remains. Explicit continuation prompts use a deterministic key; unadvertised character requests use a separately labeled SPACE fallback whose semantics are not claimed to be understood. A complete terminal key prompt takes precedence over earlier instructional key mentions, while prose bindings require the explicit form `press KEY to …`. All actual choices use the unchanged v1.2 specialist with a response schema restricted to displayed controls. Incomplete evidence, specialist failure, and the consecutive-operation safety bound fail open to the ordinary player. The current 390-presentation replay and review are documented in [`fixtures/interface-player/INTAKE-ADAPTER.md`](fixtures/interface-player/INTAKE-ADAPTER.md).

Consecutive recognized interface forms share one application objective even when a menu opens a differently structured article page. After Select/Read activates a highlighted item, an exact immediate return to the identical menu and selection withholds Select/Read for that decision only. Navigation, exit, ordinary gameplay, or any changed menu/selection clears the inhibition, so this is not a general repeat ban and does not prevent later context-dependent rereading. Each inhibition is retained as `interface_control_suppressed` evidence.

Generation settings are sent explicitly on every model request and copied into the run manifest. The checked-in Gemma configuration sends `temperature`, `max_tokens`, the structured-response contract, and `chat_template_kwargs.enable_thinking = false` for both annotation and decision roles, rather than inheriting oMLX's thinking-mode default. oMLX calls additionally use its native `structured_outputs` JSON-schema path: missing grammar support or schema-compilation failure is an HTTP error and cannot silently degrade to prompt-only JSON guidance. Native grammar acceptance does not by itself guarantee a completed valid value: a model can repeatedly choose schema-permitted whitespace until the output limit, so HegelPlayer's local parse/schema validation and bounded retry remain necessary. Any additional reproducibility-sensitive OpenAI-compatible request fields can be placed under the corresponding `[model.annotation.extra_body]` or `[model.decision.extra_body]` table, except fields HegelPlayer owns for schema enforcement. Exact replay is still best-effort because model-server version, model artifacts, and backend numerical behavior can affect generation even with identical request parameters.

Run data is written under `runs/<run-id>/`:

```text
manifest.json       reproducibility metadata and final run status
events.jsonl        canonical append-only typed event log
transcript.txt      human-readable raw command/output transcript
retrieval.sqlite    rebuildable FTS5 index
mechanics.md        derived chronological mechanics chronicle
prompts/            exact immutable system prompts used by this run
```

Story files and local run data are ignored by Git.

Derived indexes and metrics can be reconstructed or inspected independently:

```sh
hegel-rebuild-index runs/<run-id>
hegel-metrics runs/<run-id>
hegel-report runs/<run-id>
hegel-report runs/<run-id> --output /tmp/review.md
```

`mechanics.md` is also generated automatically after every completed, maximum-turn, interrupted, or failed run. It interleaves raw game exchanges with annotation attempts, retrieval selection and complete selected turns, exact model contexts and responses, decision stages, repeat handling, hypothesis changes, checkpoints, command dispatch, lifecycle events, and a post-turn active-hypothesis snapshot. Model-call entries state the schema-enforcement path and show selected HTTP diagnostics only when present. HegelPlayer retains `Warning`, request-ID, server-timing, retry/rate-limit, and oMLX-specific diagnostic headers rather than copying routine or potentially sensitive headers into canonical events. Known events render each relevant field once; only unhandled fields receive an additional-data block. Complete canonical event JSON is retained only for unknown or malformed event types. Missing stages are stated explicitly.

The chronicle is deterministic reporting, not reflection: it makes no model calls, contributes no behavioral memory, and can be deleted and regenerated from canonical artifacts. It also compares the canonical projection of each turn with `retrieval.sqlite` using a read-only connection. An active run can be reported as a point-in-time snapshot; its manifest status and final included event identify that it is incomplete.

New runs snapshot their exact prompts under the run directory and record each snapshot path, hash, and applicable structured-output schemas in the manifest. `mechanics.md` renders those schemas immediately after each prompt, including distinct normal and repeat-repair contracts where a role can receive either. For an older run without snapshots, `hegel-report --prompts PATH` embeds a prompt only when the file's SHA-256 matches the recorded hash. Otherwise the report marks the exact text unavailable. Runs created before schema recording are clearly labeled when the report can show only the current role contracts rather than the exact historical contracts.

Metrics include retry and degraded-annotation counts, making transient structured-output failures visible across runs. Candidate-change verifier calls, degraded verifier calls, candidates considered, and supported/unsupported/uncertain verdicts are counted separately. Hypothesis creation, falsification, resolution, retirement, and degraded maintenance are also counted separately. Initial-attempt `finish_reason: length` failures are counted overall, by role, and as a rate over initial model attempts; retry length failures and length-escalated attempts are reported separately for later token-budget tuning.
They also distinguish adjacent repeats from recurrence anywhere in the run and report repeat proposals detected, justified, rejected, repaired, forbidden for the current decision, or left unresolved after all configured repair rounds. Repeat-adjudicator verdicts are counted separately as `justified`, `insufficient_evidence`, and `unjustified`, with failed calls counted as fail-closed insufficient-evidence results. Additional counts identify approvals based on matching-execution output, repair failures caused by unchanged or already-forbidden replacements, each repair context view used, and deterministic continuity fallbacks after repair exhaustion.

If every repeat-repair round is exhausted, the deterministic continuity fallback normally issues `look`. It issues `inventory` instead when `look` was the immediately preceding executed command, the rejected command, or one of the commands already forbidden during that repair sequence. The selected fallback and prior executed input are retained in the event stream for review.

## Turn lifecycle

For each opening or command response, HegelPlayer appends the exact output and performs one sparse annotation call. After the opening, the hypothesis-free annotator receives only the previous annotation's location label as explicitly untrusted prior context; previous raw output and all other prior annotation fields are withheld. When the annotation proposes one or more state changes, a narrow verifier conditionally checks only those claims against numbered lines of current raw output and the prior location. HegelPlayer then indexes the completed turn, constructs immediate plus retrieved context, and invokes the selected decision mode. The final model proposal passes through the optional user checkpoint before literal interpreter submission.

The raw annotation is retained unchanged in `turn_annotation`. A successful verifier records one verdict per candidate and exposes only supported claims in the derived effective annotation used by retrieval and decisions. It cannot rewrite location, outcome, objects, NPCs, observations, or interaction mode. If verification exhausts its bounded attempts, the failure and candidates remain auditable but the effective change list is empty. Turns with no candidate changes make no verifier call.

Structured model calls are attempted up to `max_attempts` times (two by default for both annotation and decision roles). Every failed attempt retains the raw response, parse/schema error, finish reason, token usage, duration, configured output allowance, effective output allowance, and declared enforcement path when the server supplied them. For the oMLX backend, every call requires native grammar-constrained JSON Schema; an enforcement warning is treated as an error even though the native endpoint should fail earlier. This verifies grammar availability and compilation, not successful completion of the value. A retry receives the validator error in a separate application-controlled field. Shape and parsing failures also include the rejected response as explicitly untrusted diagnostic data, while forbidden-input failures omit that response so the prohibited command is not reinforced. When an attempt ends because of `finish_reason: length`, only its next bounded attempt receives twice the configured output allowance; ordinary calls and non-length retries keep the configured limit.

Exhausted prompt calls degrade explicitly instead of ending an otherwise healthy game session. Annotation falls back to empty sparse fields, hypothesis maintenance skips that turn, and repeat adjudication fails closed as insufficient evidence. A failed revision retains its validated proposal; a failed antithesis uses a neutral keep verdict so synthesis can proceed; and a failed synthesis retains its validated thesis. Only failure of the first command-producing role requires an application-generated command. That deterministic fallback answers a yes/no confirmation with `no`, selects menu entry `1`, sends `SPACE` for a continuation prompt, and otherwise sends `look`. It contains no invented evidence and still passes through repeat handling, checkpoint policy, and normal dispatch. Every use is warned in the terminal, retained as `model_role_fallback_used`, rendered in `mechanics.md`, and counted by role and fallback source. The policy prioritizes run continuity and auditability; fallback turns may be tactically weak and should be treated accordingly when mining doctrine.

Each validated decision stage is also printed as soon as it completes. One-shot and proposal/thesis stages show intent, evidence, expected consequence, and proposed interpreter input. Critic/antithesis stages show verdict, identified risk, evidence, and recommendation. Synthesis shows its choice and rationale followed by the complete final decision. This live trace appears before the comment/override checkpoint so the user can respond to the model's current understanding.

Intent is a base-verb sentence of at most 120 characters naming the immediate useful progress sought from the exact input: changing game state, resolving an obstacle or pending interaction, or obtaining information needed for a later decision. Prompts contrast `Learn why the telephone is ringing.` with player-desire narration and prohibit history, rationale, command paraphrase, and later plans in this field. Expected consequence states the best prediction of the immediate observable response in the simple future indicative. It may describe an immediate change to the player or game world, including movement, inventory, posture, or location, but not a later player command, plan, or choice; a fictional parlour example demonstrates the distinction. The prompt intentionally relies on those positive constraints without a separate modal-hedging prohibition, and the schema imposes no rigid string pattern. A decision contains only intent, turn-linked evidence, expected consequence, and input. Exact command matching is deliberately conservative: input kind and text are compared after case-folding, trimming, and whitespace collapse, without treating parser aliases as equivalent.

Decision and critique evidence is a sparse list of observed game facts linked to supplied turn IDs. Each fact states what the cited turn's actual game input or output establishes and supports the exact command and expected consequence, or the critic's verdict and risk. Hypotheses, previous decisions, recommendations, plans, and unsupported inferences are not evidence. Command-producing prompts group the supplied-facts restriction with this definition before presenting the intent and expected-consequence contracts; the structured schemas carry the same semantics and a compact positive/negative example.

When a final model proposal exactly repeats an input already submitted to the interpreter, a separate narrow adjudicator receives a focused packet rather than the player-planning context. The packet contains the exact target; a labeled state-before → matching-command → state-after → current-state timeline; one de-duplicated list of complete canonical turn records; and an optional location-transition hint derived by comparing annotations. It omits player evidence as well as hypotheses, prior decisions, intent, expected consequence, and repeat-risk summaries. The response must echo the exact target and matching turn ID or enter structured retry. The adjudicator independently selects evidence from the canonical records.

Command-selection and replacement prompts apply a broader advisory screen before that exact runtime boundary. They treat minor rephrasings as a known-result repetition when they seek substantially the same action on the same target and the same observable result. They preserve useful location-relative movement from a different room and alternative parser formulations after a syntax or formulation failure. This semantic screening is model-judged; HegelPlayer's structural detection and adjudication remain deliberately limited to exact normalized command recurrence.

The adjudicator returns `justified`, `insufficient_evidence`, or `unjustified`. Before applying general rejection bias, it must approve an exact repeated directional input when canonical evidence establishes that the current location differs from the location where the latest matching command was issued and the current-location output explicitly advertises the same direction as an onward route. The matching execution's own post-output can establish this immediate room-to-room chain without a later turn. This is changed location-relative meaning, not success alone: a location change without an advertised onward route, or an advertised route from the unchanged prior operating location, receives ordinary rejection-biased review. Raw turns remain authoritative, while the transient location comparison is only a sparse aid.

Outside that mandatory directional case, approval requires an explicit change to the condition, precondition, state, or observable property that governed the exact prior result. Merely involving the same target is insufficient: contents are orthogonal to a container's open state, carrying an object need not change its examination result, examining an associated object changes nothing, and leaving then returning does not alter a stationary target. When the packet does not establish the required causal relationship the verdict is `insufficient_evidence`; when it establishes irrelevance or unchanged known-result conditions the verdict is `unjustified`. No deterministic semantic heuristic or extra model call is used. A failed adjudicator call becomes `insufficient_evidence`, and only an affirmative valid verdict permits the command.

For an approved repeat, HegelPlayer may merge the adjudicator's cited evidence into the final decision, while the adjudication event remains the sole authority for its verdict and causal reason. Player decision evidence remains part of the selection trace but is neither supplied to nor privileged by adjudication; player decisions contain no repeat-justification field. The other two verdicts start a bounded replacement-only loop using a dedicated prompt for that mode: one-shot-repair, revision-repair, or synthesis-repair. The repair schema is the same direct decision shape—there is no `replace|justify` menu or wrapper. Critics receive recurrence and evidence-timing information rather than a player-authored repeat claim. Each distinct repeated replacement is adjudicated in the same way. A denied command enters an ephemeral forbidden set before the first replacement call, and any attempt to return to it is rejected at the structured-response boundary. The set is discarded when that decision completes and never becomes behavioral memory.

The initial adjudicator deliberately uses only the matching execution, its predecessor, and evidence already available in the decision context. A possible future escalation, intentionally not implemented yet, would react to repeated `insufficient_evidence` verdicts or signs that play is stuck by searching a broader canonical interval after the matching execution. Long intervals could be reviewed in bounded chunks and reduced to candidate raw turns for a second adjudication pass. Other possible escalation triggers include repeated failure to produce an admissible replacement or recurring command cycles. Such analysis should remain application-controlled, preserve raw turns as authority, be separately evented and measured, and avoid becoming an always-growing player prompt or permanent extracted world model.

Before committing to a final command, each decision-producing final role is prompted to screen plausible choices against visible recent history, repeat rejections, and any repeat assessment. This is a selection check, not an additional model call or reported reasoning stage. The prompts include two compact positive and two negative examples to distinguish causally relevant changed circumstances from evidence that is merely newer. The adjudicator is the sole post-selection authority that can approve a repeated command; once it declines, the player receives only a replacement task.

The number of final-role calls is bounded by `run.max_repeat_repair_rounds` (five by default), with each call retaining its ordinary structured-response attempts. The default five rounds deliberately change the historical view while preserving the current turn, two immediate turns, active hypotheses, and a focused rejection record containing the matching execution, its raw result, and the adjudicator verdict and reason. Round one presents the original retrieved turns chronologically; round two removes general retrieved history; round three retains change-bearing retrieved candidates; rounds four and five restore full chronological history while systematically omitting a different older retrieved turn. Leave-one-out prioritizes turns cited by the rejected proposal and then descending retrieval score, and lower-ranked candidates recorded by the original retrieval pass backfill any available turn and character budget.

If every configured round fails, HegelPlayer no longer dispatches the rejected proposal. It warns visibly and creates a deterministic continuity decision: `look`, or `inventory` when `look` is the current or an already-forbidden repair command. That decision still passes through the configured human checkpoint and normal command dispatch, and its recurrence assessment, replaced decision, and source are retained in events and `mechanics.md`. Human overrides remain authoritative and bypass the model-proposal guard. Repair requests separate trusted application control from untrusted game evidence. The forbidden normalized text appears once in the control list; matching structured command fields in current, immediate, retrieved, and focused matching-execution records become stable `command_ref` values, while raw game outputs and canonical run events remain unchanged. Prior decisions and repeat-risk summaries are omitted from this repair-only context.

There is no general action ledger. The decision context contains at most the ten most recent distinct commands rejected as unjustified repeats. This small risk view is replayed from canonical events and resolves the latest actual outcome from canonical turns each time. An accepted justified repeat supersedes its prior rejection. The ordinary immediate context remains the current turn plus two previous exchanges.

The opening and every subsequent game response are echoed to the controlling terminal immediately, before annotation or decision calls. At interpreter startup HegelPlayer also prints the tmux session name and an attach command, so the live play surface can be viewed from another terminal:

If startup does not reach the normal `>` prompt within ten seconds, HegelPlayer sends one `SPACE` continuation (followed by `ENTER`, as required by dfrotz's line-buffered dumb terminal) to dismiss a possible title, quotation, or splash screen. It then continues waiting within the configured interpreter timeout. If no prompt appears, the run fails with an error stating that the startup-space fallback was attempted. This fallback is startup-only and does not guess at later menus or prompts.

```sh
tmux attach -f ignore-size -t <printed-session-name>
```

Do not attach with `-r`. In current tmux, a read-only client attached to the game session causes external `send-keys` commands to fail too. The printed viewer command uses `ignore-size` without read-only mode, so it does not resize the game pane but can technically send input; use it only for viewing and detach with `Ctrl-B`, then `D`.

If a read-only client is nevertheless attached when HegelPlayer dispatches a command, the run records the blocked dispatch, pauses without discarding the model proposal or human override, and asks you to detach the viewer before retrying the same literal input.

Controller subprocesses also discard inherited `TMUX` and `TMUX_PANE` client identities while preserving `TMUX_TMPDIR`. This handles the separate case where HegelPlayer itself was launched from tmux.

With hypotheses enabled, each nonterminal decision turn first makes one separate hypothesis-maintenance call. One-shot then normally makes one command-selection call. Critique/revise normally makes a proposal and one combined critique/revision call. Full Hegel normally makes thesis, antithesis, and synthesis calls. Unjustified final exact repeats may add multiple calls to that mode's dedicated repair role, up to `max_repeat_repair_rounds`; thesis, proposal, antithesis, and the broader reasoning cycle are never restarted. Recursive recycling remains rejected by configuration.

Annotations contain only a possible location label, explicitly mentioned objects and NPCs, interaction mode, outcome category, concise observations, apparent changes, and—when hypotheses are enabled—links to relevant hypotheses. `mentioned_objects` captures concrete parser-referable objects established anywhere in the turn output, independent of the submitted command, while excluding NPCs, locations, directions, actions, events, times, and abstractions. It is a per-turn mention list, not a global novelty check or durable object ledger. Annotations do not create authoritative rooms, exits, inventory, objects, or actor state. Observations are selected independently from hypothesis relationships; resolving or disproving a tactical hypothesis does not promote or duplicate its evidence as an observation. Relationship evidence remains source-linked in hypothesis lifecycle events, while neutral or irrelevant output never accumulates support.

With the default `features.hypotheses = false`, annotation uses the snapshotted `annotation-v2` contract. The request omits `active_hypotheses`, the prompt contains no hypothesis instructions, the response schema omits `hypothesis_relevance`, and only prior location is supplied after the opening. Hypotheses can still be enabled as an experimental variation, which selects the original `annotation-v1` relationship path instead. The configured feature flags, selected prompt versions, hashes, snapshots, and exact schemas remain recorded in the run manifest.

The annotation contract treats descriptive examinations as informational, explicitly achieved changes as success, unchanged responses as no-effect, game-world obstruction as blocked, parser rejections as parser errors, and confirmation questions as yes/no interactions. Movement, item transfer or consumption, open/closed state, posture, and obstruction changes are called out with fictional examples. Every `success` must name at least one sparse, source-grounded `apparent_state_changes` entry; an internally inconsistent response enters the existing bounded structured retry rather than being repaired by application inference. Commands alone never establish changes, and raw output remains authoritative. A hypothesis is an uncertain, decision-relevant proposition with a reasonably foreseeable observation that would disprove it. Each canonical record contains its statement, disproof condition, decision relevance, active/falsified/resolved/retired status, and source-linked history. Parser failure, absence of mention, compatible evidence, and unsuccessful tests are neutral unless the output explicitly states a decisive fact.

Hypothesis maintenance has its own short prompt and response schema rather than sharing command selection. It emits at most two atomic operations: existing active hypotheses may be falsified, resolved, or retired before at most one final creation. Before creation it must identify an explicit observation that would make the complete claim false, formulate one uncertain descriptive truth condition, exclude facts already established by the annotation, and identify a near-term choice evaluated differently under truth and falsity. Independent claims, alternative plans, player-action prescriptions, task completion, parser failure, and absence of mention are rejected by the prompt-level screen; a fictional paired example makes those boundaries concrete. Falsification and resolution must match the current annotation, every operation cites only the current turn, neutral evidence emits no operation, and invalid responses enter bounded structured retry.

Only active hypotheses reach annotation, retrieval, and the player. Their bounded projection contains ID, statement, disproof condition, decision relevance, status, and recent evidence IDs; only statement terms contribute to retrieval queries. Lifecycle evidence remains in canonical hypothesis events and the chronicle, but it is not converted into ordinary observations or a separate fact store. `mechanics.md` also derives non-authoritative offline quality signals for human review, including conjunction/disjunction, player-action prescription, creation-turn location reuse, disproof language based on player task completion or parser/absence evidence, and rapid or non-decisive retirement. These deterministic diagnostics never reject, alter, or rank a hypothesis. Formal goals, experimental-command generation, confidence scores, and accumulated support remain out of scope.

FTS5 retrieval returns complete old command/output turns. Query construction selects at most 32 distinct terms in source priority order: mentioned objects/NPCs, location, command, observations/apparent changes, hypotheses, then cleaned game output. Each source has its own cap, and known dfrotz startup lines such as formatting mode and loaded story paths are suppressed only from query construction; canonical output and FTS indexing remain exact. Ranking combines BM25 rank with bounded location, object/NPC, information-bearing outcome, apparent-change, and recency bonuses. Every query source, suppressed line, candidate, score component, exclusion, selected turn, and consumed budget is logged. With `retrieval.use_annotations = false`, query construction and lexical matching use only raw command/output text.

## Safety boundary

Game and historical text is serialized as JSON data in a user message, separate from static versioned system prompts that identify it as untrusted. Retrieved turns retain the same label. Strict schemas bound model responses, and rejected raw responses are preserved for diagnosis.

Ordinary interpreter inputs must be one printable line of at most 200 characters. Single-key input accepts one ASCII letter or digit, or the named keys `SPACE`, `ENTER`, `BACKSPACE`, `UP`, `DOWN`, `LEFT`, and `RIGHT`. `BACKSPACE` maps to Glk's Delete keycode and tmux's backspace key. Letter case is preserved. Model text is sent with literal tmux arguments and is never used as a shell command, path, SQL fragment, or executable configuration.

At a checkpoint, bracket syntax selects a human key override—for example `[q]`, `[A]`, `[SPACE]`, or `[LEFT]`. Comments are preserved exactly. Model proposal, optional comment, optional override, and actual input remain separate event fields.

Entering `quit` as the human command override ends the HegelPlayer run immediately without sending `quit` to the interpreter. Matching ignores surrounding whitespace and letter case. The run then follows normal cleanup: the interpreter and managed model are stopped, lifecycle events and final manifest status are recorded, and `mechanics.md` is generated. Accepting a model-proposed `quit` by pressing Enter is different—it remains ordinary game input.

## Main modules

- `store.py` — append-only events, hashed raw outputs, transcript, atomic manifest
- `interpreter.py` — narrow session API and tmux/dfrotz backend
- `remglk.py` — framed protocol reducer and Bocfel/Glulxe subprocess backend
- `model.py` — OpenAI-compatible structured calls and optional oMLX lifecycle
- `annotation.py` / `hypotheses.py` — sparse evidence and event-sourced hypotheses
- `retrieval.py` / `context.py` — rebuildable FTS5 memory and bounded context
- `decision.py` — the three ablatable decision engines
- `repetition.py` — exact repeat assessment and event-replayed loop-risk context
- `runner.py` — lifecycle, checkpoint, command execution, and failure retention
- `metrics.py` — event-derived run measurements
- `report.py` — deterministic mechanics chronicle and read-only index verification

## Principles

- Raw game text is authoritative and always treated as untrusted data.
- Immediate context includes the current output and two preceding exchanges by default.
- Older context is selected through bounded SQLite FTS5 retrieval.
- Hypotheses are lightweight, evidence-linked memory aids rather than world state.
- One model remains loaded and performs logical roles through versioned prompts.
- Failed and interrupted runs are retained.
- Prompt and feature changes are recorded so architectural effects can be compared.
- Per-run reflection is not generated.
- The mechanics chronicle is derived observability and never feeds decisions.

## Development

The implementation uses the Python standard library and `unittest`. The default transport requires `tmux` and `dfrotz`; the opt-in structured transport uses locally built Bocfel, Glulxe, and RemGlk binaries. oMLX is optional for managed model loading.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests scripts
git diff --check
```

The fake-model/fake-interpreter suite exercises complete runs without requiring a server. A real Lost Pig dfrotz transport smoke requires permission to access the host tmux socket. The RemGlk smoke utility needs only a story and the locally built interpreters. A complete local-model gameplay smoke additionally requires the configured oMLX server and model to be available.

To replay a retained failed one-shot context across the structured-output ablations used during development:

```sh
.venv/bin/python -u scripts/benchmark_decision_ablation.py RUN_DIRECTORY --event-id EVENT_ID --trials 10
```

The utility loads the configured model once, uses matched explicit seeds across variants, prints per-trial progress and a final JSON summary, and unloads the model. `--variant native_full` restricts a longer reliability sample to one contract.

The retained 9:05, Bronze, and Lost Pig runs also supply a 30-turn partial-gold annotation benchmark. It tests important expected and forbidden semantics without requiring one exact sparse paraphrase:

```sh
PYTHONPATH=src python3 scripts/materialize_annotation_context_gold.py
PYTHONPATH=src python3 scripts/benchmark_annotation_context.py \
  --trials 3 --output runs/annotation-context-benchmark-fixed.json
PYTHONPATH=src:scripts python3 scripts/replay_annotation_context.py \
  --output runs/annotation-context-benchmark-sequential.json
PYTHONPATH=src:scripts python3 scripts/benchmark_annotation_inverse.py \
  --output runs/annotation-inverse-benchmark-targeted.json
PYTHONPATH=src:scripts python3 scripts/benchmark_annotation_inverse.py \
  --feedback-style balanced --output runs/annotation-inverse-benchmark-balanced.json
PYTHONPATH=src:scripts python3 scripts/replay_annotation_context.py \
  --inverse-invariant --max-attempts 2 \
  --output runs/annotation-inverse-benchmark-sequential-balanced.json
PYTHONPATH=src python3 scripts/materialize_annotation_parser_gold.py
PYTHONPATH=src:scripts python3 scripts/benchmark_annotation_parser.py \
  --trials 5 --output runs/annotation-parser-benchmark.json
PYTHONPATH=src:scripts python3 scripts/benchmark_annotation_stages.py \
  --output runs/annotation-stages-benchmark.json
PYTHONPATH=src:scripts python3 scripts/benchmark_parser_resolution.py \
  --output runs/parser-resolution-benchmark.json
PYTHONPATH=src:scripts python3 scripts/benchmark_parser_resolution_scaffolded.py \
  --output runs/parser-resolution-scaffolded-benchmark.json
PYTHONPATH=src python3 scripts/materialize_parser_resolution_validation.py
PYTHONPATH=src:scripts python3 scripts/benchmark_parser_resolution_validation.py \
  --trials 3 --output runs/parser-resolution-validation-benchmark.json
PYTHONPATH=src:scripts python3 scripts/rescore_parser_resolution_validation.py \
  --input runs/parser-resolution-validation-benchmark.json \
  --output runs/parser-resolution-validation-final.json
PYTHONPATH=src:scripts python3 scripts/benchmark_parser_error_binary.py \
  --trials 3 --output runs/parser-error-binary-benchmark.json
PYTHONPATH=src:scripts python3 scripts/rescore_parser_error_binary.py \
  --input runs/parser-error-binary-benchmark.json \
  --output runs/parser-error-binary-final.json
PYTHONPATH=src:scripts python3 scripts/benchmark_conditional_parser_diagnostic.py \
  --output runs/conditional-input-resolution-v4.json
PYTHONPATH=src python3 scripts/materialize_candidate_change_verification.py
PYTHONPATH=src:scripts python3 scripts/benchmark_candidate_change_verification.py \
  --trials 3 --output runs/candidate-change-verification-strict-request-relaxed-validator-benchmark.json
PYTHONPATH=src:scripts python3 scripts/rescore_candidate_change_verification.py \
  --input runs/candidate-change-verification-strict-request-relaxed-validator-benchmark.json \
  --output runs/candidate-change-verification-strict-request-relaxed-validator-final.json
```

The paired benchmark compares the unchanged annotation contract, prior annotated location alone, and prior location plus prior raw output. The sequential replay feeds each newly generated location into the next annotation to expose cascading errors. The inverse benchmark reuses those retained responses and retries only annotations whose nonempty state-change list conflicts with a nonsuccess outcome; its named feedback styles preserve both wording experiments. The parser benchmark uses a separate balanced 24-turn boundary set and compares current versus expanded parser guidance while holding prior-location context fixed; it also reruns the 30-turn general gold set as a regression control. The staged benchmark reuses that saved one-call control and compares an always-staged evidence-extraction/adjudication pair with conditional adjudication of nonsuccess or inconsistent annotations. The narrow resolver benchmarks test only whether a complete action and its required referents reached the game world; the scaffolded variant adds balanced examples and the first annotation's evidence fields while withholding its proposed outcome. The expanded 47-turn validation set combines the nonoverlapping existing-fixture core with de-duplicated Curses and Violet cases, yielding 29 resolved and 18 unresolved examples across five games. The rescorer supports a transparent fixture audit without repeating model calls: it retains every matched call for each still-materialized fixture and records its derivation from the raw superset artifact.

The first minimal actor-identity treatment is also rejected. It appended only a concise player-character/NPC distinction to the exact production prompt and ran the seven `actor_role` fixtures over three matched repetitions. All 42 calls were valid and deterministic, but required-NPC accuracy remained 33.3% and forbidden-NPC accuracy remained 28.6%; the same Hadley-as-addressee and Grunk-as-player errors persisted while prompt tokens, completion tokens, and latency increased. The failed target gate prevented a broader regression run. Exact results are in `fixtures/annotation-actor-identity/RESULTS-v1.md`; the ignored raw artifact is `runs/annotation-actor-identity-targeted-v1.json`.

The candidate-change validation corpus contains 36 fixtures and 37 independently gold-labeled candidates across five games. The approved treatment uses the exact strict-request prompt (SHA-256 `3f51f8e55eed92c6c957d26f8d49234feff10f773a2c3529dfcd357aaac8ea1c`) and response schema v2 now used by production: raw output is presented as turn-local numbered lines, verdicts cite `current_output_line_ids`, and each verdict records whether it used prior-location comparison. Supported and uncertain verdicts require citations; citations on unsupported verdicts remain optional audit metadata. Earlier prompt variants and retained results are historical experiment records, not runtime compatibility paths.

The first v2 benchmark retained perfect raw semantic classification (111/111) and no cross-repeat instability, but only 99/108 calls passed the evidence contract. Three unsupported fixture families deterministically omitted line citations, so the treatment fails the 98% first-attempt-validity gate and remains experimental.

Offline revalidation with optional unsupported citations accepts all 108 retained calls. A fresh run accepts 105/108 calls (97.2%): every valid judgment is correct and every supported judgment cites evidence, but one Violet fixture returns deterministically truncated JSON in all three repetitions. The relaxed evidence policy works as intended, while first-attempt model-output validity remains just below the gate.

The final treatment keeps the stricter citation request in the prompt while retaining the relaxed acceptance rule. Its fresh run passes all gates: 108/108 valid calls, 111/111 correct candidate judgments, no instability, and citations on all 69 supported judgments. Unsupported citation coverage is 27/42 and remains diagnostic rather than operational.

The latest parser experiment freshly reruns the hypothesis-free annotator with prior location, then calls a two-label parser-error classifier only for nonsuccess annotations. The resolver receives previous/current raw turns but no annotation conclusions, and candidate-change verification is excluded. It is structurally reliable and produces no false parser errors, but detects only 4/18 actual parser failures and misses both errors missed by the baseline annotator. The asymmetric integration therefore changes nothing while adding 99 calls; it is retained as a negative experiment, not a production component.

A later template-independent input-resolution diagnostic uses the exact retained production annotations and production candidate-change verifier, then calls a line-ID resolver on every commanded turn with no effective supported change. The trigger examines no raw-output wording. Neutral v3 makes `resolved` / `unresolved` the central decision, defines a referent, and treats current-turn output as authoritative. Across three matched 47-turn repetitions, all 99 conditional calls were valid. Promotion-only integration corrected both baseline misses without a false promotion, raising binary accuracy from 45/47 to 47/47 each time. The clearer v4 wording reproduced the same binary and integration results over three further repetitions, but subtype accuracy declined from 55.6% to 44.4%. Symmetric authority remained 42/47 and is rejected. Both prompts were carried forward unchanged into the prospective comparison described below; production retains `parser_error`. Exact retained-corpus results are in `fixtures/parser-diagnostic-verification/RESULTS-v3.md` and `RESULTS-v4.md`.

The subsequent locked prospective comparison uses 45 new promotion-eligible turns mined from Savoir-Faire, Weather, and Something Under the Window before either frozen prompt was invoked. V3 made 8 correct and 2 false promotions; v4 made 11 correct and 1 false promotion. Both were 45/45 valid and improved over the intentionally difficult retained production baseline, but both failed the predeclared zero-false-promotion safety gate. On the 35 conventional Savoir-Faire/Weather cases, v4 made seven correct promotions with no false promotion; its only overall false promotion was `sutwin`'s accepted bare `window` focus command. `sutwin` remains a separately reported stress-test stratum rather than being removed after results. Exact protocol and results are in `fixtures/input-resolution-prospective/`.

`fixtures/parser-resolution-validation/TAXONOMY_REVIEW.md` is the human review sheet for a proposed replacement of the overloaded `parser_error` doctrine. It defines `command_not_understood`, `referent_unresolved`, and `clarification_requested` alongside ordinary world outcomes, gives a provisional classification for every one of the 47 fixtures, and leaves space for the author's classification and notes. It is review material only and changes no schema or runtime behavior.

`fixtures/interaction-taxonomy-boundaries/` supplements that review with retained multi-turn examples of missing-argument clarification, terminal menus, splash continuation, story-styled confirmation, and sensory/perception boundaries. Three explicitly constructed sequences cover multiple-object disambiguation, name entry, and cancellation of a pending clarification where no retained run supplied a suitable example. Outcome classification and expected next-input mode are recorded separately; these fixtures remain review-only and do not alter production.

The accepted reviews are materialized as 66 turn-level fixtures in `fixtures/turn-taxonomy-gold/`: 60 retained-run turns and six explicitly constructed doctrine tests. Its experimental contract separates outcome classification, subsequent interaction mode, and a nullable description of the requested input. The narrow refinement benchmark freshly runs the established hypothesis-free annotator with prior location and then tests the proposed taxonomy call on every fixture; it also projects several possible conditional triggers offline:

```sh
PYTHONPATH=src python3 scripts/materialize_turn_taxonomy_gold.py
PYTHONPATH=src:scripts python3 scripts/benchmark_turn_taxonomy_refinement.py \
  --trials 3 --output runs/turn-taxonomy-refinement-benchmark.json
```

Prompt v1 was run for three repetitions: all 396 model calls completed and all 198 paired results were structurally valid, with no cross-seed instability. Semantic performance failed: classification accuracy was 65.2% and supported-class macro F1 was 0.557. Every `referent_unresolved` case was mislabeled `command_not_understood`; retained-run turns scored 61.7% while the constructed cases scored 100%, and no projected conditional trigger rescued the treatment. Interaction-mode accuracy was 89.4% and requested-input presence accuracy was 95.5%, but those partial results do not justify production use. `fixtures/turn-taxonomy-gold/RESULTS-v1.md` records the detailed audit and an input/gold mismatch discovered for sequence-dependent cases. Production prompts, schemas, and runtime behavior remain unchanged.
