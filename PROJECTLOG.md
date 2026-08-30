# HegelPlayer Project Log

## 2026-08-23 — Greenfield architecture and repository foundation

HegelPlayer was started as a new project after read-only inspection of IFPA and IFagent. The project adopts IFPA's proven literal tmux input and OpenAI-compatible oMLX patterns, plus IFagent's atomic artifact and process-lifecycle ideas, without inheriting either project's authoritative world model, scientist loop, doctrine registry, or game-specific knowledge structure.

The architectural source of truth is the append-only raw command/output record. Sparse annotations, hypotheses, prompt contexts, and FTS5 retrieval are explicitly derived and replaceable. One configured model is kept resident across annotation and decision roles. Decision mode is an ablation variable rather than a fixed identity: one-shot, critique/revise, and thesis/antithesis/synthesis share one interface and do not recycle.

Per-run reflection was intentionally left out of the initial implementation plan at the author's request. Future reflection is expected to operate mainly across retained runs. The event model and observability data are designed to support that later work without automatically changing prompts or doctrine.

## 2026-08-23 — Initial runnable baseline

Implemented the baseline as a standard-library Python package. Canonical run evidence consists of `manifest.json`, append-only `events.jsonl`, and a human-readable transcript containing exact hashed game outputs. SQLite FTS5 is explicitly derived and rebuildable from canonical events. Runs are retained on normal termination, model/interpreter failure, timeout, and user interruption; there is no per-run reflection artifact.

Added a narrow `InterpreterSession` boundary with a tmux/dfrotz implementation. Trusted startup values are shell-quoted once for tmux session creation, while player text uses literal `send-keys` arguments and never enters a shell command. The transport uses overlap-based incremental capture, waits for actual pane changes, retains a dead pane long enough to capture final output, recognizes process termination, and permits only validated line input or a constrained single-key allowlist.

Adapted the useful oMLX/OpenAI-compatible infrastructure into separate chat and lifecycle interfaces. Managed runs preflight and load one configured model once, use it for annotation and every decision role, and unload at run end. Game and historical values are JSON-serialized under an untrusted-data marker in a user message separate from versioned system prompts. Strict local response validation, reserved request-field protection, prompt hashes, raw rejected responses, token usage, finish reasons, and durations are retained.

Implemented sparse turn annotations, event-sourced evidence-linked hypotheses, two-previous-turn immediate context, bounded complete-turn FTS5 retrieval, and deterministic score/exclusion logging. Retrieval can be disabled or switched to raw lexical-only matching to measure annotation contribution. No room, exit, inventory, object, actor, or other authoritative world model exists.

Implemented one-shot, two-call critique/revise, and three-call thesis/antithesis/synthesis engines behind one interface. Recycling remains disabled and configuration rejects enabling it. Final decisions retain compact intent, turn-linked evidence, expected consequence, interpreter input, and optional hypothesis operations. Human comments and overrides are stored separately from both the proposal and actual command.

Added event-derived metrics and CLI commands for play, index rebuilding, and metrics. Git ignores local run artifacts, common macOS metadata, Python build/cache files, virtual environments, and common Z-machine/Glulx/TADS story formats.

Verification completed with 25 standard-library unit/integration tests, compilation checks, whitespace checks, an editable install with all three console entry points, and a real tmux/dfrotz Lost Pig opening-plus-LOOK smoke. The live transport produced incremental output and reached the prompt on both reads. The oMLX executable is installed, but its server was not running during development, so a real model-backed gameplay run remains the next environment-dependent verification.

## 2026-08-23 — Visible live play surface

The first user-run turn exposed an observability gap: interpreter output was persisted but not shown before model work, and the tmux session name was not exposed. The runner now echoes every opening/response immediately with its turn and producing input, then continues annotation and decision processing. On interpreter startup it also prints the tmux session name and a ready-to-copy attach command. The session name is retained in the `interpreter_started` event for later diagnosis.

## 2026-08-23 — Read-only tmux client isolation

A run reached the human checkpoint but `send-keys` failed with `client is read-only`. Tmux command processes can inherit `TMUX`/`TMUX_PANE` from the client in which HegelPlayer was launched. The default command runner now removes those client-identity variables for every tmux subprocess while preserving `TMUX_TMPDIR`, solving that launch-context case. At this point the separate read-only viewer was incorrectly believed to be safe; the next entry records the reproduced correction.

## 2026-08-23 — Attached read-only client correction

The environment-isolation fix was insufficient when a second terminal was actively attached with `tmux attach -r`. Reproducing the exact two-client setup on tmux 3.7b established that an external `send-keys` command is still rejected while that read-only client is present. The viewer guidance now uses a normal client with the `ignore-size` flag and explicitly prohibits `-r`.

Before dispatch, the interpreter now lists clients for its session and raises a typed error containing every read-only client name. Interactive runs retain the selected command, record a `command_dispatch_blocked` event, explain how to detach, pause for confirmation, and retry the identical validated input once. Noninteractive runs fail with the actionable error rather than waiting for input.

Verification now has 29 passing tests, including proactive detection, dispatch-race translation, and interactive recovery. A real two-client tmux reproduction confirmed that `attach -r` blocks external input and that `attach -f ignore-size` permits it. The temporary reproduction session and clients were removed afterward.

## 2026-08-23 — Resilient structured annotations

Run `905-20260823T122705803569Z` failed on turn 15 after the annotation role returned only `{"schema_version":"turn-annotation-v1","location_label":"Bedroom","entities":[`. Earlier annotations in the same run completed in 68–131 reported tokens against a 400-token budget, so simply increasing the configured budget was not supported by the retained evidence.

Structured calls now make a bounded two attempts by default. Failed attempts retain the incomplete response plus available finish reason, token usage, latency, attempt number, and retry disposition. This also fixes the earlier diagnostic gap where JSON parsing happened before completion metadata was extracted.

Annotation is advisory rather than authoritative, so exhausting its attempts now appends an `annotation_degraded` event and an explicit minimal annotation, then continues using raw game text. Decision calls remain fail-closed after their attempts because submitting an unvalidated model command would cross the interpreter safety boundary. Event-derived metrics count retries and degraded annotations for later across-run analysis.

## 2026-08-23 — Live decision-stage trace

The terminal previously showed raw game output and only the final proposed command at the human checkpoint. That did not give a watching user enough context to make useful comments. Decision engines now publish each validated role result to a presentation callback immediately after its canonical event is retained.

The controlling terminal renders intent, evidence, expected consequence, and proposed input for one-shot, proposal, thesis, and revision stages. Critic and antithesis stages render verdict, identified risk, evidence, and recommendation. Synthesis renders its choice and rationale followed by the fully formatted final decision. The event model and structured response contracts are unchanged; this is a live view over already retained, bounded fields rather than an additional reasoning request.

## 2026-08-23 — Exact-repeat control and memory contract repair

Review of the retained 9:05 runs showed reproducible loops that the consecutive-repeat metric missed. The longest run re-examined the wallet, telephone, keys, and driver's license after known results; some repeats occurred while the earlier result was still in immediate context. In 22 of 24 decisions, expected consequence began with “The player will,” demonstrating that it had become a restated action or subsequent plan rather than a predicted game response. Annotation and hypothesis defects compounded the problem: 23 of 24 annotations had no entities, ten had unknown outcomes, and all 24 attempted hypothesis creations were rejected by the semantic manager.

The two-previous-turn window remains unchanged. Instead of adding a comprehensive action ledger, every model candidate is compared after generation with actual canonical interpreter submissions using exact kind/text normalization. Repeats require a dedicated justification and cited evidence newer than the latest matching execution. The provisional assessment is available to critics; an unjustified final command receives one bounded retry of only the final role. A second unjustified result is visibly warned and retained but still follows the configured checkpoint policy. Human overrides bypass the model guard.

Rejected repeats are canonical events. Each new decision receives only the ten most recent distinct active rejection risks, replayed from those events and dynamically joined to the latest actual annotation outcome. A justified accepted repeat supersedes an earlier rejection. This preserves the transcript-first design and bounds prompt growth without inventing durable object or action state.

Decision prompts and schemas now distinguish goal intent from immediate expected game consequence and include nullable repeat justification. Annotation guidance defines the sparse entity, outcome, and interaction-mode distinctions needed by retrieval. Hypothesis create/set-status shapes are semantically checked alongside structured response validation, including nested revision and synthesis decisions, so malformed operations use the existing bounded retry rather than failing after a supposedly completed decision. Metrics now expose non-consecutive command recurrence and the full repeat detection/repair path.

## 2026-08-23 — Deterministic mechanics chronicle

Live decision traces made individual choices visible but still required manually correlating the event log, manifest, transcript, prompts, and retrieval database to diagnose deeper mechanics. Each run now receives a derived `mechanics.md` after its final status is recorded. The standalone `hegel-report` command deterministically regenerates the same Markdown and can also capture an explicitly incomplete point-in-time view of an active run.

The chronicle is a renderer over canonical evidence, not a reflection stage. It performs no model call, creates no behavioral feedback, and adds no game-specific interpretation or extracted world state. It retains chronological event identity and complete payloads while giving annotations, retrieval, decision modes, repeat assessment, hypotheses, checkpoints, dispatch, and lifecycle events readable inline summaries. Unknown future events remain visible through a generic summary and their complete JSON. Untrusted game and model text is HTML-escaped inside collapsible preformatted blocks.

Every new run snapshots the exact system prompts it will use under its own directory, records their relative paths alongside the existing versions and hashes, and runs model roles from those immutable copies. Older runs may use a source prompt directory only when the candidate file matches the manifest hash. This closes a reproducibility gap without expanding decision context.

SQLite remains disposable rather than authoritative. Indexing and reporting share one canonical turn-to-row projection; reporting opens an existing index read-only and labels each projected `turns` and FTS row as matching, mismatched, missing, or unavailable. Reports are replaced atomically. Generation occurs only after interpreter/model cleanup, `run_ended`, and the final manifest update; any reporting error produces a regeneration command but cannot change the run status or mask the original gameplay exception.

## 2026-08-23 — Corrective structured-response retries

Run `905-20260823T181120114682Z` exposed that bounded retries were not necessarily corrective. The one-shot role twice created a hypothesis with a model-assigned ID and active status. The static prompt stated that both fields must be null, and semantic validation correctly rejected both calls, but the shared create/set-status JSON shape still permitted those values during constrained generation. The second attempt then received the identical request without the prior validator error, making the repeated failure likely at low temperature.

Hypothesis creation and status changes now use disjoint `anyOf` schema branches, so the structured decoder sees the same conditional requirements as the prompt and local semantic validator. All structured-response retries also receive the exact error and rejected response through a separate application-controlled JSON field. Static snapshotted prompts define the trust boundary: the error is trusted format feedback, while the previous model response remains untrusted diagnostic data and never enters a system message. Both the outgoing correction and its use by the next attempt are retained in canonical model-call events and therefore in `mechanics.md`.

## 2026-08-23 — Length-aware retries and nonfatal repeat repair

Run `905-20260823T183439350734Z` showed that corrective feedback cannot repair a response when the model exhausts its output budget before producing a decision object. A normal proposal correctly identified and rejected a redundant `get up`, but both one-shot repair attempts consumed the full 400-token allowance with `finish_reason: length` and exposed only `[]`. The optional repair exception then terminated an otherwise recoverable run.

A length-limited attempt now gives only its next bounded structured attempt twice the configured output allowance. Events retain configured, effective, and next-attempt allowances. Derived metrics count initial-attempt length failures overall and by role, their rate over initial attempts, retry length failures, and length-escalated attempts so the base allowance can later be tuned from run evidence rather than anecdote.

Repeat repair is now explicitly nonfatal after exhausted model/schema retries. It records `repeat_repair_failed`, warns in the live trace, and passes the original validated proposal to the ordinary checkpoint policy. Primary decision calls remain fail-closed. Repair inputs also avoid embedding the complete latest matching turn twice: when that turn already exists in current, immediate, or retrieved context, the assessment records its context path; otherwise it retains the complete turn inline.

## 2026-08-23 — Enforceable repeat-repair resolution

Review of run `905-20260823T185725022430Z` showed two distinct failures with the same mechanism. A later `go east` proposal had the relevant changed circumstance—getting out of bed—in its supplied context, but both the proposal and repair omitted that evidence. A later toaster examination had no comparable changed circumstance, yet its repair also repeated the rejected command. The repair prompt requested replacement or justification, but it reused the ordinary decision schema, so an unchanged decision with null justification remained structurally valid and completed without correction.

The three final-role repair calls now use dedicated wrappers with an explicit `replace` or `justify` resolution. Local semantic validation requires replacement to change the conservatively normalized input and use null repeat justification. Justification must preserve the rejected input, provide a nonempty explanation, and cite at least one turn newer than the latest matching execution that was present in the decision context supplied to that role. Violations enter the existing bounded structured-response retry with corrective validation feedback.

This change deliberately does not add a larger recent-turn window, a new state summary, or different rejection-history selection. It tests whether making the already-requested repair choice enforceable is sufficient when relevant evidence is already available, while preserving the current two-turn immediate history and canonical retrieval design.

## 2026-08-25 - Prompt schema visibility in the mechanics chronicle

The prompt evidence section previously reproduced exact system-prompt text but omitted the separately supplied JSON Schema, leaving phrases such as "return the requested JSON object" unexplained to a mechanics reader. New run manifests now retain every structured-output contract applicable to each snapshotted role. The chronicle renders those contracts immediately after the corresponding prompt, including both normal and repeat-repair variants for one-shot, revision, and synthesis roles.

Older artifacts did not retain response schemas. Their reports use the current role contract only as an explicitly labeled fallback rather than presenting it as exact historical evidence. Gameplay prompts and model behavior are unchanged; this is an observability and reproducibility improvement.

## 2026-08-25 - Per-turn forbidden-command replacement loop

A single final-role repair could replace one unjustified repeat with a different command that was itself an unjustified historical repeat. It also allowed an invalid repair to fall through to dispatch immediately, which made the correction path brittle during unattended runs. Repeat handling now permits up to `run.max_repeat_repair_rounds` final-role calls, initially five, without restarting proposal, thesis, or critic stages.

Each distinct repeated candidate receives one informed opportunity to justify itself from relevant newer supplied evidence. Once that opportunity fails or the model elects replacement, the command enters an ephemeral normalized forbidden set for the current decision turn. Later structured responses cannot select any command in that set, and every replacement is reassessed against canonical interpreter submissions. The set and every rejection are evented for live display, metrics, and `mechanics.md`, then discarded when the decision completes; no general action ledger or cross-turn world state is introduced.

Exhausting all configured rounds preserves the existing continuity policy: HegelPlayer warns and reaches the normal human checkpoint, or continues under checkpoint-disabled operation. Human overrides remain authoritative. This favors long uninterrupted transcripts while preventing a model repair from cycling among commands already rejected during the same turn.

## 2026-08-25 - Pre-selection repeat screening and asymmetric repair guidance

The final-role prompts previously described `replace` and `justify` closely enough to resemble peer menu choices, even though replacement was called the default. They now state the intended burden directly: replacement is the normal repair, while justification is exceptional and requires a causally relevant change in a newer supplied turn. One-shot, revision, and synthesis also screen plausible commands against their visible recent history and repeat-risk context before committing to the structured result. This adds no model call and requests no exposed chain of thought.

Each prompt now carries two compact good and two bad repeat-justification examples. The positive examples connect an intervening state or location change to why the exact input may behave differently; the negative examples contrast unrelated newer evidence and unsupported hope. The examples are explicitly illustrative rather than command templates, keeping the doctrine general while giving the local model concrete semantic boundaries.

## 2026-08-25 - Broader constrained key input

The constrained `key` input kind now accepts individual ASCII letters and the four arrow keys in addition to digits, `SPACE`, and `ENTER`. Letters are sent literally so their case is preserved; named keys use explicit tmux key-name mappings. The structured schema, runtime validator, model prompts, and bracketed human checkpoint overrides share this contract, preventing a model response from passing structured validation only to fail at interpreter dispatch.

## 2026-08-25 - Explicit turn-linked evidence semantics

The decision contract previously exposed evidence as bare `turn_id` and `fact` fields while the prompts mostly said only to use supplied or explicit evidence. All decision and critique roles now define evidence as observed game facts established by the actual input or output of a cited turn supplied in current, immediate, or retrieved history. They distinguish those facts from hypotheses, prior model decisions, plans, recommendations, and unsupported inference, and include one positive and one negative example.

Matching descriptions now live on the evidence array and both nested schema fields, so constrained generation and the prompt communicate the same contract. This remains sparse semantic guidance rather than extracted state or brittle textual fact validation.

## 2026-08-25 - Command-independent mentioned objects

The annotation field `entities` was too abstract and Gemma repeatedly treated it as objects directly targeted by a command, leaving opening and room descriptions empty even when their observations named obvious objects. It is now `mentioned_objects`: concrete parser-referable objects mentioned or established anywhere in the current turn, regardless of whether a command exists or what it targeted. NPCs and locations retain their separate classifications, and command-only nouns are not established by parser errors.

The annotation prompt and schema define the category with compact positive and negative examples, explicitly treat an opening description as informational, and raise the bounded list from eight to sixteen items. Retrieval indexes and scores object/NPC overlap under the new name. This remains a local, source-linked annotation rather than global novelty detection or an accumulating object ledger; older `entities` annotations remain readable when rebuilding or verifying derived retrieval data.

## 2026-08-25 - Source-prioritized retrieval queries

The opening-turn chronicle exposed two query-construction defects: dfrotz startup messages and story paths became search vocabulary, while the first 32 unique raw-text tokens could crowd out later concrete objects. Retrieval now removes recognized dfrotz formatting and loading lines only from its derived query text. Canonical game output and the complete FTS-indexed output remain unchanged.

The 32-term query budget is allocated deterministically in priority order across bounded sources: mentioned objects/NPCs, location, command, observations/apparent changes, active hypotheses, and finally cleaned raw output. The static stop-word set adds only `very`. Retrieval events and `mechanics.md` expose terms by source and every suppressed line, keeping the selection auditable without model calls, extracted state, or corpus-dependent behavior.

## 2026-08-25 - Nonredundant mechanics event rendering

The chronicle previously appended the complete canonical event JSON after every specialized human-readable rendering. For known events this repeated model contexts, responses, annotations, retrieval records, and other large payloads without contributing to deterministic regeneration, which reads canonical artifacts directly. Known event renderers now account for each relevant field once and include only genuinely unhandled fields in an `Additional event data` block.

Full event JSON remains the fallback for unknown or malformed event types so forward compatibility does not become silent omission. Compact event identity stays in each heading, and `events.jsonl` remains the exact canonical source. This reduces derived-report volume without changing gameplay, retained mechanics, or regeneration authority.

## 2026-08-25 - Explicit per-request Gemma thinking mode

The Gemma configuration previously relied on the oMLX/model chat-template default to keep thinking disabled. That made nominally identical HegelPlayer configurations sensitive to a server-side default that was neither sent with each request nor preserved as an intended request parameter.

Both annotation and decision generation settings now send `chat_template_kwargs.enable_thinking = false` through the existing `extra_body` mechanism. oMLX applies this nested request field as a per-call override of its global thinking setting. The exact nested field is already copied into each run manifest with the rest of the generation configuration, so subsequent runs state the intended no-thinking mode independently for every role. This improves reproducibility without changing temperature or token budgets; bit-for-bit deterministic generation still depends on the server, model artifacts, and backend.

## 2026-08-25 - Human quit as a run-control override

Typing `quit` in the human command-override field now ends HegelPlayer itself instead of dispatching that text to the game. The checkpoint records the exact override and an explicit end-run signal, while leaving actual interpreter input null; the runner records `human_quit_requested`, uses the successful `human_quit` terminal status, and proceeds through ordinary interpreter/model cleanup, `run_ended`, manifest finalization, and mechanics-report generation.

The control is limited to an explicit human override and matches after whitespace trimming and case-folding. A model-proposed `quit` accepted with an empty override remains literal game input. This preserves the model/interpreter boundary and avoids silently changing autonomous gameplay semantics.

## 2026-08-25 - Rejection-biased repeat adjudicator

The latest no-checkpoint run demonstrated that Gemma could identify the exact relevant change—getting out of bed—and cite its turn, yet leave `repeat_justification` null. The combined selection/serialization contract therefore rejected a substantively reasonable `east` proposal, after which the final-role repair repeatedly retained `east` while incorrectly declaring `replace`. This was a field-binding and repair-compliance failure rather than missing game context.

Exact final repeats now receive a separate `repeat-adjudicator` call before replacement. Its narrow three-state contract distinguishes `justified`, `insufficient_evidence`, and `unjustified`; only `justified` permits the command. It sees the complete latest canonical matching turn plus the unchanged decision context, treats raw output as authoritative over sparse annotations, and requires a newer supplied turn with an explicit causal connection for approval. Valid approval evidence and reason are copied into the final decision. Adjudicator errors fail closed as insufficient evidence, and every verdict is evented, displayed live, rendered in `mechanics.md`, and counted separately.

This is intentionally the minimal staged change: it adds no broader history scan, evidence collector, permanent world model, or player appeal. Non-approved repeats continue into the existing bounded replacement path, and repeated replacement candidates are adjudicated as well. The existing post-exhaustion continuity behavior is unchanged for now, so the new verdict metrics can guide the next refinement.

Deferred follow-up: if run evidence shows frequent `insufficient_evidence` verdicts or apparent deadlock, consider an application-controlled escalation that searches the broader canonical turn interval after the latest matching execution. Large intervals could be reviewed in bounded chunks, with only candidate raw turns passed into a second adjudication. Possible triggers include repeated insufficient-evidence verdicts, exhausted admissible replacements, or recurring command cycles. This remains future work so the three-state minimal adjudicator can first be evaluated independently; any later mechanism should be separately evented and measured, keep raw turns authoritative, and avoid expanding the ordinary player prompt or creating permanent extracted state.

## 2026-08-25 - Post-execution repeat evidence and focused adjudication

The first adjudicator run exposed two distinct problems. A consecutive direction command could not be approved because its matching input and resulting new-room description share one turn ID, while the contract required a strictly later turn. Separately, the adjudicator sometimes followed unrelated player-planning prose instead of the exact repeat target. The evidence contract now recognizes the matching execution's output as causally later than its input, alongside ordinary later-turn evidence. This is only structural eligibility: rejection-biased adjudication must still establish that the output created a relevant new operating context, so success or information alone does not authorize repetition.

Adjudication now uses a focused packet containing the exact target, latest matching execution, canonical predecessor, eligible context turns, and an optional before/after location-label comparison. The comparison is transient and explicitly non-authoritative; raw output remains the source of truth, and no location graph or retained world state is created. Responses echo the exact target and matching turn ID under local validation. Generic drawbridge, antechamber, reception-hall, and sword examples teach consecutive-transition and irrelevant-cross-command patterns without encoding facts from the development game.

New events and reports distinguish matching-execution evidence from later-turn evidence, while metrics count same-execution approvals and repair failures caused by unchanged or forbidden replacements. The existing exhaustion warning-and-dispatch path remains an intentional continuity escape valve for now; the immediate goal is to improve adjudication and replacement compliance enough that ordinary runs do not reach it.

## 2026-08-26 - Fail-closed oMLX schema enforcement

A failed one-shot call returned an evidence array even though its requested JSON Schema required an object root. oMLX's OpenAI-compatible `response_format` path may fall back to prompt-injected JSON when its grammar compiler is unavailable or cannot compile a schema, signaling the downgrade only through an HTTP `Warning` header. HegelPlayer previously discarded response headers and therefore could not distinguish constrained decoding from best-effort prompting.

The oMLX backend now also sends the native `structured_outputs` JSON-schema request. That path rejects unavailable or uncompilable grammar enforcement instead of degrading, while local schema and semantic validation remain defense in depth. Model events and manifests identify the enforcement path. The HTTP transport retains only a diagnostic allowlist—warnings, request IDs, server timing, retry/rate-limit fields, and oMLX-specific headers—and `mechanics.md` renders those details only when present, avoiding routine header noise and sensitive content.

A seeded replay of failed event E00000086 found 10/10 valid first-pass decisions on both the former and native paths, with identical output lengths for every matched seed; a further 30 native trials were also valid, all stopping normally within 101–154 completion tokens. This does not prove an arbitrarily low rare-failure rate, but it contradicts ordinary 400-token exhaustion and confirms current grammar availability. Removing only active hypotheses caused 10/10 semantic failures because the still-combined output attempted status changes against IDs no longer supplied. Keeping the context but constraining hypothesis operations empty produced 10/10 valid decisions while reducing mean completion length from 143.9 to 81.0 tokens and mean latency from 7.4 to 5.2 seconds. A command-only contract was similarly compact, while an added outer-object admonition increased output length and latency. The benchmark utility is retained under `scripts/` so later prompt/schema changes can be compared with matched seeds.

A subsequent 100-seed legacy-path reproduction found one deterministic first-pass failure, at seed 3075. It exactly reproduced the observed signature: 400 reported completion tokens, `finish_reason: length`, and visible content `[]`, with no HTTP `Warning` or reasoning-content field. The same seed failed identically through native `structured_outputs`, while oMLX's server log confirmed an initialized grammar compiler and then rejected the returned array against the object schema. Native mode therefore fails closed on grammar availability and compilation, but cannot guarantee that generation completes a conforming value.

A streaming replay revealed the hidden mechanism. Gemma began a normal outer decision object, entered a hypothesis status operation, stopped after its `reason`, and then emitted 712 trailing whitespace characters until the output limit. Whitespace remained legal at that grammar position. oMLX's post-generation JSON extractor could not parse the incomplete outer object, extracted an inner empty array such as an evidence list, and exposed that as the response content, explaining both the misleading `[]` and the token-count mismatch. With the exact same seed, an empty-only hypothesis-operation field completed in 72 tokens and a command-only contract completed in 74. This directly strengthens the case for separating hypothesis maintenance: the active-hypothesis input count was not the trigger, but the combined nested output contract supplied the location where generation stalled.

## 2026-08-27 - Focused hypothesis maintenance and repeat repair roles

Command selection no longer produces hypothesis operations. A separate `hypothesis-maintenance` role sees only the annotated current turn and a bounded active-hypothesis projection, applies its event-sourced operations before same-turn retrieval and selection, and degrades non-fatally if its bounded structured attempts fail. The player-facing projection contains only ID, statement, status, and the five latest evidence-turn IDs for at most ten active hypotheses; complete provenance and transition history remain in canonical events and `mechanics.md`. This isolates the nested branch implicated by the deterministic seed-3075 whitespace exhaustion without removing hypotheses from command context.

Ordinary one-shot, revision, and synthesis prompts now contain only selection responsibilities. Rejected repeats invoke separate one-shot-repair, revision-repair, or synthesis-repair prompts whose narrow contract makes replacement the default and justification evidence-dependent. Every focused model prompt ends with a concise reminder to return one complete schema-matching object rather than a field or nested array. Prompt snapshots and manifest schema metadata record the additional roles, while old combined decision events remain reportable as legacy data.

## 2026-08-27 - Non-terminal prompt exhaustion

Long autonomous runs are development evidence, so a transient malformed response should not terminate an otherwise viable interpreter session after bounded structured retry. Every gameplay model role now has an explicit exhaustion path. Derived annotation and hypothesis roles degrade or skip; the repeat adjudicator continues to fail closed; repeat-repair failures continue through their bounded forbidden-command loop and existing exhaustion escape valve. Multi-role decision modes preserve the latest validated command: revision falls back to proposal, while antithesis and synthesis preserve thesis. This avoids discarding sound model work merely because a downstream role failed.

If one-shot, proposal, or thesis produces no validated command, HegelPlayer creates a minimal interaction-aware command without model inference: conservative `no` for confirmation, `1` for a menu, `SPACE` for continuation, and `look` otherwise. It cites no evidence and remains subject to ordinary repetition control, checkpoint, dispatch, and transcript recording. `model_role_fallback_used` events, terminal warnings, chronicle rendering, and per-role metrics make degraded turns separable during later doctrine mining. The fallback policy is intentionally about continuity rather than game quality; interpreter, storage, and application-programming errors remain normal failures rather than being mislabeled as prompt degradation.

## 2026-08-27 - Concise progress-oriented intent

The first run with separated hypothesis maintenance produced richer decisions but frequently phrased intent as “the player wants…” followed by prior-action narration and “the next logical step.” Two intents reached the former 200-character limit and ended mid-sentence. This was permitted by the vague contract that intent was merely “the goal served by the input,” and it blurred intent with rationale while wasting constrained output.

Every command-producing selection and repeat-repair prompt now defines intent as one concise base-verb sentence stating the immediate useful progress sought from the exact input: a state change, obstacle or pending-interaction resolution, or decision-relevant information. One paired example contrasts `Learn why the telephone is ringing.` with player-desire narration. The shared schema carries the same semantics and lowers the bound to 120 characters. This remains broader than narrative advancement so legitimate exploration, parser recovery, and information gathering can have accurate intents.

## 2026-08-27 - Indicative expected consequences

Expected consequences often used “should” ambiguously: sometimes as uncertain prediction and sometimes as advice about the player's next action. Every command-producing selection and repeat-repair prompt now asks for the best immediate observable prediction in the simple future indicative, normally `The game will...`. A fictional camera example contrasts `The game will describe the camera's visible features.` with player-next-action wording, avoiding facts from the development game. Uncertainty is expressed through what the response will reveal rather than with `should`, `may`, `might`, or `probably`.

The shared schema description carries the same semantic contract, but deliberately adds no textual pattern. Prompt guidance can improve consistency without rejecting otherwise valid natural-language predictions at the structured-response boundary.

## 2026-08-27 - Trusted replacement-only repeat repair

A run showed ten structurally valid repair responses returning the same denied `examine telephone` command. The adjudicator and local validator behaved correctly, but the repair contract repeatedly presented the rejected phrase in the decision, history, adjudication, forbidden list, and validation echo. Its `replace|justify` wrapper also retained a justification path even though the focused adjudicator had already reviewed all supplied evidence and declined approval.

Denied repeats now enter the decision-turn forbidden set before the first repair call. All three repair roles return a direct replacement decision with null repeat justification; only the adjudicator can approve retention of a repeated command. Repair requests expose trusted `application_control` separately from `untrusted_game_context`, marking forbidden strings as opaque values to exclude rather than instructions. The exact normalized command appears once in that control list. Matching structured command fields in current, immediate, and retrieved turns are replaced by stable `command_ref` identifiers, while raw game output, annotations, canonical events, and the derived chronicle remain unmodified. Prior decisions and repeat-risk summaries are omitted from the repair packet.

Semantic retry feedback for a forbidden input now states only the violated control and required correction; it does not echo the complete invalid response. Parsing and general shape failures retain the older response-bearing feedback because seeing malformed structure remains useful there. Replacement candidates that repeat some other canonical command still receive ordinary rejection-biased adjudication and, if denied, join the same ephemeral forbidden set for another bounded round. Repair exhaustion and its continuity escape valve are unchanged.

## 2026-08-28 - Adjudicator-owned repeat rationale

The nullable `repeat_justification` field survived from the pre-adjudicator design, when the player had to recognize a repeat, formulate its causal claim, and satisfy a structural evidence check. In the current design the focused adjudicator sees the canonical matching execution and all eligible supplied evidence, independently returns the verdict, evidence, and causal reason, and is the only component authorized to approve a repeat. Keeping a player-authored claim duplicated that responsibility, enlarged every decision contract, encouraged post-selection rationalization, and was commonly null precisely when canonical history—not player context—first revealed recurrence.

Current decision and replacement schemas now contain only intent, turn-linked evidence, expected consequence, and input. Repeat assessment records canonical recurrence plus same-execution and later-turn evidence timing but grants no structural approval. Adjudication packets no longer carry a proposed player justification, and approved commands do not copy the adjudicator's reason into a decision field; `repeat_adjudication_completed` and the associated accepted/rejected event stream remain the authoritative rationale. Terminal decision traces omit the field, while the chronicle explicitly labels it only when replaying a legacy event that already contains it. Older run artifacts remain readable through their stored prompt/schema snapshots and generic event data.

## 2026-08-28 - Simplified expected-consequence wording

The command-producing prompts no longer add the sentence “Express uncertainty through what the response will reveal, not with `should`, `may`, `might`, or `probably`.” The instruction was dense and partially duplicated the positive requirement to use the simple future indicative plus the fictional camera example. The shared decision schema likewise no longer characterizes modal hedging.

This is intentionally a prompt experiment rather than a runtime restriction. Future runs will show whether the remaining concise guidance is sufficient; if modal language returns, a clearer mitigation can be designed from those artifacts.

## 2026-08-28 - Grouped command-field guidance

The command-producing prompts previously placed terse directions such as “Use only the supplied evidence” beside the intent contract, then defined evidence in a later paragraph. This separated the restriction from the explanation needed to apply it and combined multiple output fields in dense prose.

Selection and replacement prompts now present the evidence restriction and definition together, followed by separate intent and expected-consequence paragraphs, repeat handling where applicable, input-kind rules, and the final structured-output reminder. The reordering changes no schema or gameplay mechanism; it is intended to improve attention and human readability through proximity and a consistent field-by-field sequence.

## 2026-08-28 - Immediate consequences versus later choices

The earlier expected-consequence prohibition against describing what the player “will do next” could also be read as forbidding an immediate movement or player-state change caused by the current command. That ambiguity worked against the field's purpose even though the intended target was only later planning.

All command-producing prompts and the shared schema now explicitly allow immediate changes to the player or game world, including movement, inventory, posture, and location, while excluding later commands, plans, and choices. A fictional example contrasts the immediate result of moving east into a parlour with a subsequent choice to examine that parlour, avoiding facts from the development game.

## 2026-08-29 - Falsifiable hypothesis lifecycle

Early long-run evidence showed that permissive hypothesis status maintenance produced explicit facts as hypotheses, irrelevant active-to-active churn, and rejection or deactivation based on mere absence of evidence. These records then polluted player context and retrieval instead of preserving useful uncertainty.

A hypothesis is now an uncertain, decision-relevant proposition with a stated foreseeable disproof condition. Annotation classifies materially addressed active hypotheses as `resolves`, `disproves`, or `neutral`; decisive evidence must also be retained verbatim as a sparse observation. The focused maintainer evaluates existing propositions first, emits no operation for neutral evidence, and may atomically falsify, resolve, or retire active records before creating at most one new hypothesis in the final slot. Resolution and falsification are structurally gated by the current annotation, while exhausted maintenance still degrades non-fatally.

New operation-specific events preserve the four-state lifecycle and its provenance. Only active records enter later model contexts, and only their statements contribute retrieval query terms even though the player also sees disproof conditions and decision relevance. Directly established facts remain in canonical game output and annotation; no fact store, goal model, experiment planner, confidence score, or accumulated-support mechanism was added. Legacy generic status events and records without the new fields remain replayable and reportable without migration.

## 2026-08-29 - Deterministic repeat-repair context schedule

Run `905-20260828T224432958743Z` showed that five nominal repair rounds could become ten nearly identical generations: each structured retry returned the forbidden `examine wallet`, local validation correctly rejected it, and the next round changed almost nothing except its number. The repair role saw the normalized forbidden string and the original wallet-heavy retrieval context, but not a guaranteed complete matching execution or the adjudicator's causal explanation. After exhaustion, the former continuity escape hatch returned and dispatched the rejected proposal.

Repeat repair now uses five deterministic context views while retaining the current turn, two immediate turns, and unchanged active-hypothesis projection. The first presents the original retrieval chronologically with a focused rejection record; the second removes general retrieved history; the third selects change-bearing candidates; and the fourth and fifth perform systematic leave-one-out over the original retrieved turns. Omission prioritizes turns cited by the rejected proposal, then higher retrieval scores and character cost. The recorded original candidate ranking supplies lower-ranked backfill within the same turn and character budgets. Every chosen view, dropped turn, and backfilled turn is evented for the live trace, metrics, and `mechanics.md`; no new persistent action ledger, fact store, or second retrieval index is introduced.

The focused rejection record keeps raw game output untrusted, redacts its structured matching command to the existing forbidden reference, and supplies the adjudicator verdict and reason needed to understand why a different immediate observable result is required. Repair exhaustion now replaces the rejected model proposal with an explicitly evented deterministic `look` decision, using `inventory` instead when `look` is the current or already-forbidden repair command. This retains uninterrupted-run behavior without knowingly dispatching the command whose repair just failed.

## 2026-08-29 - Independent observations and hypothesis evidence

A run lost an otherwise useful annotation—correct location, successful outcome, and mentioned exits—because one decisive hypothesis relationship did not repeat its evidence verbatim in `observations`. Both bounded attempts reproduced the cross-field mismatch, so annotation degradation erased the location label and the repeat adjudicator lost its derived room-transition hint. The equality rule established only internal duplication, not grounding in raw game output, and allowed a tactical hypothesis concern to invalidate unrelated turn mechanics.

Hypothesis relationship evidence and sparse observations are now independent. Relationship evidence must remain grounded in the current game output and is preserved in lifecycle events and `mechanics.md`, but resolving or disproving a hypothesis neither promotes nor duplicates that text as an ordinary observation. Observations continue to summarize independently salient turn information, and raw output remains canonical. This removes the brittle cross-field semantic validation and keeps tactical hypothesis outcomes from acquiring special long-term retrieval salience without adding a fact store or weakening annotation-gated lifecycle transitions.

## 2026-08-29 - Atomic hypothesis creation screen and offline diagnostics

The hypothesis `The player is currently in a bedroom and needs to find an exit or a specific object` exposed that the maintenance contract's abstract phrases—“one proposition,” “falsifiable,” and “not a plan”—did not tell Gemma how to reject a compound known fact plus open-ended alternative actions. Its purported disproof condition described fulfilling the proposed task rather than making the complete statement false. Schema enforcement guaranteed the three strings existed but could not assess their semantic relationship.

The single maintenance prompt now applies a compact disproof-first screen before creation: identify an explicit observation contradicting the whole claim, formulate one uncertain descriptive truth condition, exclude annotated facts, and name a choice evaluated differently under truth and falsity. It rejects independent conjunctions or disjunctive courses of action, player-action prescriptions, task completion, parser failure, and absence of mention, with one paired fictional bad/good example. Matching schema descriptions reinforce the same field boundaries. This adds no model call or lifecycle state; normal-run artifacts will show whether the extra guidance improves Gemma's first-pass judgment before a separate rejection-only reviewer is considered.

Derived reports and `hegel-metrics` now expose deterministic hypothesis-quality diagnostics without affecting gameplay. Signals identify conjunctions and disjunctions, player-action prescription, reuse of the creation-turn location, disproof phrasing based on task completion or parser/absence evidence, retirement within two turns, and retirement without a decisive annotation relationship. They are deliberately heuristic markers for longitudinal human review, not semantic validators or automatic rejection rules.

## 2026-08-29 - Location-relative directional adjudication

Run `905-20260829T101712877850Z` supplied the repeat adjudicator with correct `Bedroom → Living room` and `Kitchenette → Living room` transition hints plus destination descriptions advertising onward travel in the same direction. The adjudicator acknowledged the first move but still rejected the immediate repeated direction, while the repair model rationally persisted with the correct command through all five rounds. A fallback `look` manufactured a separate later turn, after which the adjudicator approved the same evidence pattern. This showed that an example and general rejection-biased language did not reliably teach the location-relative meaning of directional commands.

The adjudicator now applies a mandatory rule before general rejection bias: when the current location differs from the location where the latest matching directional command was issued and current canonical output explicitly advertises that same direction as an onward route, the repeat is justified. The matching execution's post-output may establish the immediate chain without a later turn or player citation. Success or location change alone remains insufficient. This is deliberately a prompt-and-packet contract rather than an exit parser, deterministic approval, or additional call; raw output remains authoritative over annotation-derived hints.

The focused input now labels state before matching command, matching command, state after matching command, and current decision state, then supplies one de-duplicated canonical turn-record list. Player selection evidence is no longer passed under `proposed_evidence`, preventing an empty citation list from implying that canonical evidence is absent. New adjudication events and `mechanics.md` expose the timeline and canonical evidence turn IDs, while stored historical packets remain readable without migration.

## 2026-08-30 - Prior-command-aware repeat fallback

The deterministic repeat-repair escape valve previously avoided `look` only when `look` was the rejected command or had entered the current repair sequence's forbidden set. It could therefore issue `look` immediately after an executed `look` when a different repeated proposal exhausted repair, producing a known redundant turn.

Fallback selection now also consults the latest canonical executed command at or before the current decision turn. When that command normalizes to `look`, exhaustion issues `inventory`; otherwise the existing `look` default remains. Both exhaustion and fallback events retain the prior executed input, making the deterministic choice directly auditable in `mechanics.md` without adding model work or behavioral memory.

## 2026-08-30 - Semantic repeat screening in player prompts

Exact recurrence enforcement does not recognize parser aliases such as two phrasings that request the same examination. The former player wording—“visibly repeats a known-result action”—left that boundary ambiguous, while an adjacent statement about exact adjudication could imply that only verbatim recurrence mattered during selection. Recent runs consequently escaped correct exact-repeat repair by returning semantically equivalent object examinations.

All selection and replacement prompts now define the advisory semantic test as substantially the same action on the same target with the same expected observable result, even when minor wording differs. A fictional examination pair demonstrates the rule without using development-game facts. The prompts also preserve two important exceptions: location-relative commands can have a different result in a different place, and alternative parser formulations remain reasonable when an earlier formulation failed to express or perform the intended action. Runtime rejection remains exact-only; the documentation and prompts state that semantic screening is the model's responsibility rather than claiming new structural enforcement.

## 2026-08-30 - Source-grounded annotation state changes

Recent runs labeled equivalent successful movements inconsistently and often returned `success` for movement, acquisition, posture changes, and opening containers while leaving `apparent_state_changes` empty. That made the most basic progress evidence less reliable even though the raw interpreter responses explicitly enacted the changes.

The annotation prompt now separates achieved changes from descriptive state and covers movement, item transfer and consumption, open/closed state, posture, and obstruction changes with fictional examples. A successful response must include at least one concise apparent change grounded in the current output; application-level semantic validation sends an empty-change success through the existing bounded retry. Parser rejection, game-world blockage, unchanged state, and merely informational description are distinguished explicitly. The validator checks only internal response consistency: it does not infer changes from command text, rewrite annotations, compare against a durable prior state, or add a room graph, inventory table, fact store, or action ledger. Raw game output remains canonical.

## 2026-08-30 - Exact-result causal repeat adjudication

Recent adjudications sometimes treated any newer event involving a repeated command's target as a changed operating context. That approved opening an already-open container after its contents changed, re-examining an item after an associated container was examined, re-examining a stationary object after leaving and returning, and re-examining an object merely because it moved into inventory. These changes were newer and topically related but did not affect the condition or observable property governing the exact prior result.

The general adjudication rule now requires the model to identify the specific prior result, identify an explicit changed condition, precondition, state, or observable property, and state the direct causal connection that can make the exact result differ. Fictional counterexamples distinguish same-target association from causality, including contents versus open/closed state, possession versus descriptive properties, associated-object examination, and return to an unchanged location. Missing proof of the relationship maps to `insufficient_evidence`; established irrelevance or unchanged known-result circumstances map to `unjustified`. The existing mandatory location-relative directional rule remains first and unchanged. This is a focused prompt/schema clarification: it adds neither deterministic semantic inference nor another model call.

## 2026-08-30 - Genuinely hypothesis-free annotation path

Although hypothesis maintenance was disabled by `features.hypotheses = false`, annotation still received an empty active-hypothesis list, carried hypothesis instructions, and required a `hypothesis_relevance` array. In the first post-state-change run, ten of eighteen initial annotation calls filled that array with an invalid empty-ID placeholder. Bounded retries recovered every turn, but the unused feature still increased latency and token cost and created an avoidable degradation risk.

Disabled runs now select a distinct `annotation-v2` prompt and `turn_annotation_no_hypotheses_v1` response schema. The request contains only the source turn, the prompt contains no hypothesis lifecycle guidance, and the response has no hypothesis relationship field. Enabled runs retain the existing annotation and maintenance contracts unchanged. Manifests snapshot the selected version and exact schema, while reports remain compatible with older artifacts. This isolates one experimental mechanism without deleting hypothesis code or changing decision context, retrieval, or historical event handling; continued hypothesis-free testing still requires the explicit TOML feature setting.
