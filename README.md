# HegelPlayer

HegelPlayer is a greenfield, transcript-first local-model player for parser-based interactive fiction. It keeps raw game turns as the source of truth and treats annotations, hypotheses, and lexical retrieval as lossy, replaceable decision aids.

The initial baseline supports one-shot, critique/revise, and Full Hegel decision modes over one loaded OpenAI-compatible local model. A tmux-backed `dfrotz` session is the first interpreter implementation. Model output can only become validated literal interpreter input; it is never executed by a shell.

## Status

The initial baseline is implemented. Per-run reflection is deliberately omitted: planned reflection will primarily compare evidence across runs rather than create a mandatory retrospective for each run.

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

Other feature switches and budgets live in `hegelplayer.toml`. In particular, `features.hypotheses`, `run.immediate_context_turns`, and `retrieval.use_annotations` allow hypothesis-free, context-window, and raw-lexical retrieval comparisons without code changes.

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

Metrics include retry and degraded-annotation counts, making transient structured-output failures visible across runs. Hypothesis creation, falsification, resolution, retirement, and degraded maintenance are counted separately. Initial-attempt `finish_reason: length` failures are counted overall, by role, and as a rate over initial model attempts; retry length failures and length-escalated attempts are reported separately for later token-budget tuning.
They also distinguish adjacent repeats from recurrence anywhere in the run and report repeat proposals detected, justified, rejected, repaired, forbidden for the current decision, or left unresolved after all configured repair rounds. Repeat-adjudicator verdicts are counted separately as `justified`, `insufficient_evidence`, and `unjustified`, with failed calls counted as fail-closed insufficient-evidence results. Additional counts identify approvals based on matching-execution output, repair failures caused by unchanged or already-forbidden replacements, each repair context view used, and deterministic continuity fallbacks after repair exhaustion.

If every repeat-repair round is exhausted, the deterministic continuity fallback normally issues `look`. It issues `inventory` instead when `look` was the immediately preceding executed command, the rejected command, or one of the commands already forbidden during that repair sequence. The selected fallback and prior executed input are retained in the event stream for review.

## Turn lifecycle

For each opening or command response, HegelPlayer appends the exact output, performs one sparse annotation call, and indexes the completed turn for future retrieval. When hypotheses are enabled, annotation also classifies any materially addressed active proposition as resolved, disproved, or neutral. A separate focused maintenance call then applies qualifying lifecycle changes and may create one new falsifiable proposition. HegelPlayer applies those event-sourced changes before retrieval and command selection, constructs immediate plus retrieved context, and invokes the selected decision mode. The final model proposal then passes through the optional user checkpoint before literal interpreter submission.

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

```sh
tmux attach -f ignore-size -t <printed-session-name>
```

Do not attach with `-r`. In current tmux, a read-only client attached to the game session causes external `send-keys` commands to fail too. The printed viewer command uses `ignore-size` without read-only mode, so it does not resize the game pane but can technically send input; use it only for viewing and detach with `Ctrl-B`, then `D`.

If a read-only client is nevertheless attached when HegelPlayer dispatches a command, the run records the blocked dispatch, pauses without discarding the model proposal or human override, and asks you to detach the viewer before retrying the same literal input.

Controller subprocesses also discard inherited `TMUX` and `TMUX_PANE` client identities while preserving `TMUX_TMPDIR`. This handles the separate case where HegelPlayer itself was launched from tmux.

With hypotheses enabled, each nonterminal decision turn first makes one separate hypothesis-maintenance call. One-shot then normally makes one command-selection call. Critique/revise normally makes a proposal and one combined critique/revision call. Full Hegel normally makes thesis, antithesis, and synthesis calls. Unjustified final exact repeats may add multiple calls to that mode's dedicated repair role, up to `max_repeat_repair_rounds`; thesis, proposal, antithesis, and the broader reasoning cycle are never restarted. Recursive recycling remains rejected by configuration.

Annotations contain only a possible location label, explicitly mentioned objects and NPCs, interaction mode, outcome category, concise observations, apparent changes, and—when hypotheses are enabled—links to relevant hypotheses. `mentioned_objects` captures concrete parser-referable objects established anywhere in the turn output, independent of the submitted command, while excluding NPCs, locations, directions, actions, events, times, and abstractions. It is a per-turn mention list, not a global novelty check or durable object ledger. Annotations do not create authoritative rooms, exits, inventory, objects, or actor state. Observations are selected independently from hypothesis relationships; resolving or disproving a tactical hypothesis does not promote or duplicate its evidence as an observation. Relationship evidence remains source-linked in hypothesis lifecycle events, while neutral or irrelevant output never accumulates support.

With `features.hypotheses = false`, annotation uses a separate snapshotted `annotation-v2` contract. The request omits `active_hypotheses`, the prompt contains no hypothesis instructions, and the response schema omits `hypothesis_relevance`. Enabled runs retain the original `annotation-v1` relationship path. The configured feature flag, selected prompt version, hash, snapshot, and exact schema remain recorded in the run manifest.

The annotation contract treats descriptive examinations as informational, explicitly achieved changes as success, unchanged responses as no-effect, game-world obstruction as blocked, parser rejections as parser errors, and confirmation questions as yes/no interactions. Movement, item transfer or consumption, open/closed state, posture, and obstruction changes are called out with fictional examples. Every `success` must name at least one sparse, source-grounded `apparent_state_changes` entry; an internally inconsistent response enters the existing bounded structured retry rather than being repaired by application inference. Commands alone never establish changes, and raw output remains authoritative. A hypothesis is an uncertain, decision-relevant proposition with a reasonably foreseeable observation that would disprove it. Each canonical record contains its statement, disproof condition, decision relevance, active/falsified/resolved/retired status, and source-linked history. Parser failure, absence of mention, compatible evidence, and unsuccessful tests are neutral unless the output explicitly states a decisive fact.

Hypothesis maintenance has its own short prompt and response schema rather than sharing command selection. It emits at most two atomic operations: existing active hypotheses may be falsified, resolved, or retired before at most one final creation. Before creation it must identify an explicit observation that would make the complete claim false, formulate one uncertain descriptive truth condition, exclude facts already established by the annotation, and identify a near-term choice evaluated differently under truth and falsity. Independent claims, alternative plans, player-action prescriptions, task completion, parser failure, and absence of mention are rejected by the prompt-level screen; a fictional paired example makes those boundaries concrete. Falsification and resolution must match the current annotation, every operation cites only the current turn, neutral evidence emits no operation, and invalid responses enter bounded structured retry.

Only active hypotheses reach annotation, retrieval, and the player. Their bounded projection contains ID, statement, disproof condition, decision relevance, status, and recent evidence IDs; only statement terms contribute to retrieval queries. Lifecycle evidence remains in canonical hypothesis events and the chronicle, but it is not converted into ordinary observations or a separate fact store. `mechanics.md` also derives non-authoritative offline quality signals for human review, including conjunction/disjunction, player-action prescription, creation-turn location reuse, disproof language based on player task completion or parser/absence evidence, and rapid or non-decisive retirement. These deterministic diagnostics never reject, alter, or rank a hypothesis. Formal goals, experimental-command generation, confidence scores, and accumulated support remain out of scope.

FTS5 retrieval returns complete old command/output turns. Query construction selects at most 32 distinct terms in source priority order: mentioned objects/NPCs, location, command, observations/apparent changes, hypotheses, then cleaned game output. Each source has its own cap, and known dfrotz startup lines such as formatting mode and loaded story paths are suppressed only from query construction; canonical output and FTS indexing remain exact. Ranking combines BM25 rank with bounded location, object/NPC, information-bearing outcome, apparent-change, and recency bonuses. Every query source, suppressed line, candidate, score component, exclusion, selected turn, and consumed budget is logged. With `retrieval.use_annotations = false`, query construction and lexical matching use only raw command/output text.

## Safety boundary

Game and historical text is serialized as JSON data in a user message, separate from static versioned system prompts that identify it as untrusted. Retrieved turns retain the same label. Strict schemas bound model responses, and rejected raw responses are preserved for diagnosis.

Ordinary interpreter inputs must be one printable line of at most 200 characters. Single-key input accepts one ASCII letter or digit, or the named keys `SPACE`, `ENTER`, `UP`, `DOWN`, `LEFT`, and `RIGHT`. Letter case is preserved. Model text is sent with literal tmux arguments and is never used as a shell command, path, SQL fragment, or executable configuration.

At a checkpoint, bracket syntax selects a human key override—for example `[q]`, `[A]`, `[SPACE]`, or `[LEFT]`. Comments are preserved exactly. Model proposal, optional comment, optional override, and actual input remain separate event fields.

Entering `quit` as the human command override ends the HegelPlayer run immediately without sending `quit` to the interpreter. Matching ignores surrounding whitespace and letter case. The run then follows normal cleanup: the interpreter and managed model are stopped, lifecycle events and final manifest status are recorded, and `mechanics.md` is generated. Accepting a model-proposed `quit` by pressing Enter is different—it remains ordinary game input.

## Main modules

- `store.py` — append-only events, hashed raw outputs, transcript, atomic manifest
- `interpreter.py` — narrow session API and tmux/dfrotz backend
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

The implementation uses the Python standard library and `unittest`. External runtime requirements are `tmux`, `dfrotz`, and optionally oMLX for managed model loading.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests scripts
git diff --check
```

The fake-model/fake-interpreter suite exercises complete runs without requiring a server. A real Lost Pig transport smoke requires permission to access the host tmux socket. A complete local-model gameplay smoke additionally requires the configured oMLX server and model to be available.

To replay a retained failed one-shot context across the structured-output ablations used during development:

```sh
.venv/bin/python -u scripts/benchmark_decision_ablation.py RUN_DIRECTORY --event-id EVENT_ID --trials 10
```

The utility loads the configured model once, uses matched explicit seeds across variants, prints per-trial progress and a final JSON summary, and unloads the model. `--variant native_full` restricts a longer reliability sample to one contract.
