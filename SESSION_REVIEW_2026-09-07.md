# HegelPlayer session review

Date: 2026-09-07  
Scope: the experimental and architectural work leading from annotation diagnostics through the RemGlk-only runtime

## Executive summary

This session changed HegelPlayer in two durable ways.

First, the annotation path became more evidence-driven. Supplying the previous audited location improved movement annotation, and a separate candidate-change verifier proved that a narrow second call can validate proposed state changes with excellent precision. Broad attempts to make one annotation prompt solve parser diagnosis, actor identity, state extraction, and taxonomy refinement generally caused prompt interference or weak subclassification. The production lesson is to keep the main annotator stable and add narrow, conditional verification only where it has demonstrated value.

Second, the interpreter architecture moved from dfrotz text streaming to RemGlk structured I/O. HegelPlayer now supports both Z-machine games through Bocfel and Glulx games through Glulxe, observes the requested input type, retains canonical window presentations, and can route structurally distinct interfaces. The old dfrotz transport has been removed. Non-buffer presentation is human-visible and available to deterministic diagnostics, while broad exposure to the general player and model-derived status interpretation remain off by default.

The strongest new optional capability is a conservative interface intake adapter. It recognizes only explicit controls or continuations, bypasses a model where the next input is deterministic, and otherwise replaces the general player call with a constrained interface specialist. Live trials produced several narrow corrections that make it usable as an opt-in feature, but not universal: unusual custom interfaces and ambiguous topic language remain real limits.

## What is now part of the project

- RemGlk is the only interpreter transport. Bocfel handles Z-code and Glulxe handles Glulx.
- Each interpreter exchange retains canonical structured presentation JSON and a hash.
- Terminal and `mechanics.md` rendering use a deterministic screen-ordered projection of non-buffer and buffer windows.
- The runtime knows whether the game requests line or character input and records outbound input exactly.
- Presentation epochs and deterministic `gameplay_lane` / `interface_lane` routing are implemented.
- Explicit score, moves/turns, and time fields can be extracted deterministically with source-row provenance.
- The production annotator receives audited previous location context.
- Candidate state changes can be conditionally verified with line-ID evidence.
- Repeat handling includes semantic screening, exact-result adjudication, startup/continuation handling, and a narrow identical-menu-return guard.
- The interface intake adapter is available as `off`, `shadow`, or `enabled`, with fail-open behavior. The checked default remains `off`.
- General-player presentation context, presentation model annotation, and historical presentation retrieval remain disabled.

## Experiment review

### 1. Repeat handling and exact-result adjudication

**What we tried.** HegelPlayer progressed from a simple prior-command fallback to semantic repeat screening and then exact-result adjudication. The system distinguishes an identical command string from an unproductive repeated operation and can inspect whether the previous command produced a materially different result.

**Why.** Literal repeat suppression is unsafe in interactive fiction. Repeated `WAIT`, menu navigation, pagination, conversation topics, and context-sensitive actions can all be intentional.

**What we learned.** Repetition must be judged from command, result, and current context. A narrow guard tied to a precisely observed loop is safer than a global prohibition.

**Incorporated.** Semantic repeat handling, exact-result checks, recoverable startup continuations, and later the identical-menu-return guard.

**Promising but not incorporated.** No broad history-wide policy for repeated interface selections. The project records enough evidence to add one if future runs justify it.

**What did not work.** Treating recurrence alone as evidence of failure. The Curses help loop confirmed that a general repeat ban would also block legitimate navigation and rereading.

### 2. Grounded annotation and prior-location context

**What we tried.** Annotation was made source-grounded, then supplied only the audited previous location rather than the complete previous output. A matched experiment compared hypothesis-free baseline, prior-location treatment, and complete-prior-output treatment.

**Why.** Movement and room continuity cannot be inferred reliably from an isolated turn when the current response is terse or implicit.

**What we learned.** The narrow prior-location signal was useful: assertion accuracy rose from 73.9% to 82.8%, movement-core accuracy from 50.0% to 80.6%, and fully correct fixtures from 23.3% to 46.7%. Supplying the complete prior output added tokens and worsened some object/fact judgments.

**Incorporated.** Audited previous location is part of the production annotation context.

**Promising but not incorporated.** Additional carefully selected prior-state fields may help, but only if individually evaluated.

**What did not work.** Unbounded prior output as general context. More context was not uniformly better.

### 3. Inverse movement invariants

**What we tried.** A strict inverse-direction consistency check retried annotations when movement contradicted the map, followed by a more balanced version that treated inverse evidence as defeasible.

**Why.** If `north` previously connected two rooms, returning `south` often supplies useful map evidence and can catch location errors.

**What we learned.** The invariant fixed selected cases but was not reliable enough as a general authority. The balanced replay slightly reduced aggregate and movement accuracy and required extra calls. IF maps can be asymmetric, conditional, or deliberately misleading.

**Incorporated.** The idea remains documented as potential retrieval/map evidence, not an annotation override.

**Promising but not incorporated.** A future explicit world-model layer could use inverse relationships as weighted evidence.

**What did not work.** Strict retry or deletion of otherwise supported movement solely because an inverse edge disagreed.

### 4. Expanded parser guidance in the main annotator

**What we tried.** The main prompt received more detailed parser-outcome doctrine and boundary examples.

**Why.** Parser failures, failed world actions, and successful but state-neutral commands were being confused.

**What we learned.** Target parser recall improved, but the larger prompt damaged overall annotation: assertion accuracy fell from 82.8% to 77.8% and fully correct fixtures from 46.7% to 36.7%. This was a clear example of prompt interference.

**Incorporated.** The production prompt was not expanded. The result motivated conditional specialists.

**Promising but not incorporated.** Short, local guidance attached only to ambiguous cases.

**What did not work.** Asking the already broad annotator to absorb more doctrine without protecting its other tasks.

### 5. Staged annotation and conditional parser adjudication

**What we tried.** An always-staged two-call annotator and a conditional adjudicator intended to separate parser interpretation from state extraction.

**Why.** A second focused call might resolve difficult parser boundaries without complicating the first call.

**What we learned.** Always-staged annotation collapsed in accuracy, the conditional version provided no net gain, false parser positives remained, and call volume rose by roughly 70%.

**Incorporated.** The architectural lesson, not the implementation: second calls must have a very narrow trigger and authority.

**Promising but not incorporated.** Conditional adjudication remains viable for a well-defined binary question, as the candidate-change verifier later demonstrated.

**What did not work.** Splitting a broad task into two still-broad prompts.

### 6. Narrow parser resolver

**What we tried.** A focused parser resolver, first alone and then scaffolded with existing annotation evidence and examples.

**Why.** We wanted to distinguish command-form failure from unresolved referents and ordinary in-world refusal.

**What we learned.** Development performance reached 100%, but a broader 47-case cross-game corpus produced essentially the same accuracy and macro F1 as baseline. Negative world responses were repeatedly mistaken for unresolved input.

**Incorporated.** None in production.

**Promising but not incorporated.** The resolved/not-resolved central decision and neutral terminology were clearer than `parser_error` and remain useful design language.

**What did not work.** Treating fluent negative prose as reliable evidence that the parser failed to resolve the command.

### 7. Candidate-change verifier

**What we tried.** A second call received only current command/output, audited previous location, and one to three untrusted candidate changes. Several evidence contracts were compared: copied excerpts, normalized excerpts, user-authored concise wording, line IDs, and optional citations for unsupported verdicts.

**Why.** State-change claims are valuable for memory and planning but costly when hallucinated. Verification is naturally conditional because it runs only when the first annotator proposes a change.

**What we learned.** The semantic question was highly learnable. The final strict-request/relaxed-validator treatment produced 108/108 valid calls and 111/111 correct candidate judgments over three repetitions. All supported judgments cited source lines. Optional negative citations were useful audit data but should not invalidate a correct rejection. The line-ID contract eliminated paraphrase and wrapping failures.

**Incorporated.** Conditional production verification of proposed changes, line-ID provenance, wrapped-text normalization, and promotion-only authority. The verifier may reject a candidate but cannot invent an omitted change.

**Promising but not incorporated.** A later omission detector could address changes the first annotator never proposes, but that is a separate and riskier task.

**What did not work.** Requiring copied excerpts or mandatory negative citations as structural validity conditions. Small wording changes also moved semantic errors between fixtures.

### 8. Annotation taxonomy and actor identity

**What we tried.** A larger turn taxonomy, including referent resolution, and a minimal actor-identity instruction intended to keep the player character out of `npcs`.

**Why.** More informative labels could help diagnose failures and construct better memories.

**What we learned.** The taxonomy was stable in format but weak in meaning: 65.2% accuracy, macro F1 0.557, and zero recall for `referent_unresolved`. The actor wording made no target correction despite extra cost. Capitalization, address, and named third-person narration are not enough to resolve actor roles reliably in a broad prompt.

**Incorporated.** No new taxonomy or actor rule.

**Promising but not incorporated.** A smaller taxonomy tied to actual downstream decisions, with separate actor tracking if the project later builds a persistent world model.

**What did not work.** Adding distinctions merely because they were descriptively attractive rather than operationally useful.

### 9. Template-independent input-resolution diagnostic

**What we tried.** A model reviewed raw game prose whenever a submitted command produced zero effective supported changes. It made a neutral central decision, `input_resolved` or `input_not_resolved`, independent of parser-message templates. Promotion-only and symmetric authority were compared across prompt revisions and then on a prospective multi-game corpus.

**Why.** Parser messages vary enormously, and `parser_error` is misleading when the parser behaves exactly as designed. A template-independent diagnostic could recognize failures from meaning rather than stock phrases.

**What we learned.** On the development corpus, v3 and v4 reached 47/47 binary accuracy under promotion-only use. On 45 prospective turns, v4 achieved 34/45 and produced one false promotion; subtype classification remained weak. The main weakness was the broad trigger, which mixed parser ambiguity with state-neutral success and missed omitted state changes.

**Incorporated.** None in production. Production `parser_error` naming is deliberately unchanged and remains a future cleanup item.

**Promising but not incorporated.** The neutral resolved/not-resolved formulation and template-independent reading of arbitrary prose. It may become useful after a better trigger or as diagnostic-only telemetry.

**What did not work.** Promotion based on the broad condition “command plus zero effective changes” without stronger evidence that resolution is genuinely in doubt.

### 10. RemGlk transport prototype

**What we tried.** A direct JSON protocol to RemGlk, using Bocfel for Z-machine games and Glulxe for Glulx, while retaining the old dfrotz path as a control during development.

**Why.** RemGlk exposes window structure, input requests, styles, geometry, and cross-VM support that a dfrotz text stream cannot provide.

**What we learned.** The transport was reliable across Z-code and Glulx. Exact outbound events made line-versus-character mistakes observable. Pre-dispatch invalid input can be recovered safely; uncertainty after dispatch must terminate rather than risk duplicating an action.

**Incorporated.** The entire structured transport. After differential and long-run validation, RemGlk became the sole interpreter path and dfrotz was removed.

**Promising but not incorporated.** More use of styles, hyperlinks, mouse input, sound, and uncommon Glk arrangements.

**What did not work.** Assuming a generic `.blorb` extension identifies its VM. HegelPlayer now requires an unambiguous format.

### 11. Deterministic presentation projection

**What we tried.** A single projection for terminal output, `mechanics.md`, later annotation, and player context. It includes visible nonempty windows, IDs, types, geometry, rocks, ordered rows, input requests, and changed status, sorted by screen position.

**Why.** Humans and downstream components need a readable view without discarding canonical protocol evidence or pretending to understand each window semantically.

**What we learned.** Screen-ordering normally restores the familiar status-above-story presentation. Row order matters, but reconstructing the original graphic layout is unnecessary and can mislead. Terminal output should be bounded; canonical JSON should never be truncated.

**Incorporated.** Shared projection, screen-ordered terminal rendering, full structured presentation in `mechanics.md`, hashes, and explicit truncation.

**Promising but not incorporated.** Richer spatial rendering for maps or highly graphical grids.

**What did not work.** Flattening all output into one undifferentiated stream.

### 12. Help/menu reconnaissance and presentation epochs

**What we tried.** Model-free transitions from Z-machine and Glulx games were recorded around help, hints, about screens, navigation, exit, and restored gameplay. Deterministic epochs were then introduced using visible windows, geometry, input targets, and content patterns.

**Why.** Help and menu modes often replace the gameplay layout. Any learned status interpretation must pause rather than treat the missing or transformed status window as contradictory evidence.

**What we learned.** Menus can expand grids, shrink buffers, change line input to character input, replace every window, or return with new process-local IDs. Rocks are often stable within a Glulx program but remain programmer-supplied tags, not guaranteed semantic roles. Window IDs alone are unsuitable for persistence.

**Incorporated.** `gameplay_candidate`, `interface_candidate`, and `unclassified` epochs; ID-independent structural signatures; calibration suspension and resumption; fresh evidence after equivalent windows return with new IDs.

**Promising but not incorporated.** Longer-term game-specific calibration of recurring window roles.

**What did not work.** Treating help disappearance as a location mismatch or assuming the same numeric window ID denotes the same role across processes.

### 13. Location-bearing status calibration

**What we tried.** A shadow-only deterministic calibration compared grid labels with locations inferred without grid evidence. It requires at least ten independent comparisons, three actual location transitions, at least 95% agreement, and no conflict with explicit buffer prose.

**Why.** Conventional status bars often display the current room, but this convention is neither universal nor authoritative.

**What we learned.** The signal can be strong without becoming a hard field. In the recent Captain Verdeterre run, status and buffer-derived location agreed 50/50, producing strong secondary evidence on 25 turns. In Hoosegow, the status remained `Jail Cell` while the annotator drifted to `Sheriff's Office`, exposing an eight-turn mismatch useful for diagnosis.

**Incorporated.** Shadow calibration and discrepancy reporting. Explicit prose still outranks inferred presentation meaning.

**Promising but not incorporated.** Feeding calibrated location evidence to the player or annotator.

**What did not work.** Treating a putative status location as an unconditional source of truth.

### 14. General presentation annotator, versions 1 through 4

**What we tried.** Four model contracts attempted to label non-buffer windows and extract cited cues. V1 used a broad role taxonomy. V2 simplified roles and established menu precedence. V3 separated interaction and content axes and added cue-level conflict relation. V3.1 clarified wording and spatial direction. V4 moved counters to deterministic extraction and used a reduced hybrid schema.

**Why.** Structured windows contain potentially useful location, score, time, direction, help, and menu evidence, but raw text alone lacks semantic roles.

**What we learned.** V2 improved high-confidence cue precision from 69.5% to 95.7% and menu accuracy from 44.4% to 100%, but could not represent a clear displayed location that conflicted with buffer context. Orthogonal v3 represented that conflict perfectly and classified help content well, but regressed validity, menu interaction recall, counters, cost, and latency. V3.1 restored 100% validity and improved direction precision, but split menus still had only 44.4% recall. V4 achieved 98.0% high-confidence precision and perfect deterministic counters, yet menu recall, help precision, and location recall failed. The task combined structurally different domains and repeatedly diluted important instructions.

**Incorporated.** Deterministic counters, cue provenance concepts, conflict/discrepancy representation, and the architectural separation of interface and gameplay lanes.

**Promising but not incorporated.** Orthogonal content classification and cue-level consistency/conflict relations. These are useful schema ideas if a narrower annotator is revisited.

**What did not work.** One model prompt covering ordinary status displays, split menus, controls, help prose, spatial panels, and counter semantics. Stage 4 live shadow model annotation did not begin.

### 15. Two-lane routing and gameplay-status specialist

**What we tried.** The existing epoch classifier was evaluated as a deterministic router. A separate small gameplay-lane status/spatial specialist was then tested.

**Why.** Menus and ordinary status displays are different domains. Routing first could keep each model task smaller.

**What we learned.** Routing was excellent on the locked corpus: all 14 interface-shaped presentations entered `interface_lane`, all 60 gameplay/status presentations entered `gameplay_lane`, and Violet's inline buffer help correctly remained gameplay. The status specialist, however, produced only 15 valid responses in its first 31 scored calls; completion truncation made the 98% validity gate mathematically unreachable.

**Incorporated.** Deterministic two-lane routing.

**Promising but not incorporated.** A future much smaller gameplay-status task, or purely deterministic novelty filters before any model call.

**What did not work.** Spending a larger output allowance or adding retries to rescue a specialist that was intended to be economical.

### 16. Exact current-presentation context for the general player

**What we tried.** A 48-decision paired evaluation added up to 1,000 characters of exact current non-buffer rows, routing metadata, provenance, and deterministic counters to the otherwise unchanged player context. Changed pairs were repeated twice.

**Why.** This tested the direct gameplay value of RemGlk evidence without depending on a presentation annotator.

**What we learned.** The treatment made several grounded improvements, including Violet's explicit failure hint and Hoosegow's split help controls. It also changed 26/48 initial commands, added 375 prompt tokens on average, induced wrong-kind input on an empty presentation, invented interpretations of sparse grids, and displaced stronger narrative evidence. Exact evidence does not guarantee sound use by a general-purpose prompt.

**Incorporated.** The context builder and tests remain available, and empty projections are now omitted entirely.

**Promising but not incorporated.** Selective exposure after a deterministic novelty or interface filter.

**What did not work.** Unconditional current-grid context for every RemGlk decision. The checked mode remains `off`; no grid history or retrieval was added.

### 17. Compact interface context in the general player

**What we tried.** V1 exposed only compact exact controls during interface states. V2 shortened the envelope and added concise guidance to the main player prompt about literal bindings, navigation versus selection, and immediate effects.

**Why.** The broad presentation experiment's clearest gains came from interface controls, so a smaller treatment might preserve the benefit at lower cost.

**What we learned.** V1 repeatedly corrected Anchor and Savoir-Faire, but invented topic-initial shortcuts in Hoosegow and Rover and slightly exceeded its token gate. V2 reduced display serialization to 70 tokens on populated cases, but the general prompt addition affected even turns with no display and still confused moving a highlight with selecting a topic. Total overhead remained 166.7 tokens.

**Incorporated.** None in the general player prompt.

**Promising but not incorporated.** The compact literal-control representation.

**What did not work.** Taxing the main prompt with interface doctrine that perturbed ordinary turns even when the interface evidence field was absent.

### 18. Dedicated interface player, versions 1 through 1.2

**What we tried.** During routed interface epochs, a specialist replaced the ordinary player call and could choose only application-supplied controls. V1 allowed the model to restate the interface objective. V1.1 made the application objective authoritative and added objective-relation labels. V1.2 reduced output to a control ID and immediate effect, with deterministic operation types.

**Why.** Interface operation is a distinct domain. A constrained replacement call avoids further taxing the general player and makes unsupported keys impossible.

**What we learned.** V1 raised exact-key accuracy from 1/13 for production to 10/13 and was slightly cheaper, but the model rewrote its objective around the current highlight. V1.1 preserved objectives but added costly relation machinery and fell to 7/13. V1.2 recovered to 11/13 and grounded every immediate effect; the remaining failures were natural-language matching between the objective and unusually worded topic titles, especially Hoosegow and Rover.

**Incorporated.** Application-owned objectives, dynamic control-ID schemas, deterministic operation labels, and the v1.2 specialist contract as the optional interface path.

**Promising but not incorporated.** Separate topic-resolution assistance or a lexical baseline for deciding whether to navigate or select.

**What did not work.** Letting the model redefine its purpose, and making it report an objective relation that did not control dispatch.

### 19. Expanded and unusual interface suites

**What we tried.** The v1.2 specialist was tested unchanged on Lost Pig, Curses, When in Rome 2, Zozzled, Brain Guzzlers from Beyond!, and Beyond Zork, adding conventional Inform menus, numeric line choices, word choices, styled arrow menus, and multi-step navigation.

**Why.** Many Inform menus share libraries, so the initial sample could overstate generality. The added games tested different interface grammars and eras.

**What we learned.** On the expanded eight-game suite, 72/75 choices were prospectively acceptable, all 75 were valid, and all effects were grounded. On unusual interfaces, deterministic experimental intake plus the unchanged specialist dispatched 63/63 correct values. The model could handle line choices and styled navigation once the application represented them accurately. One diagnostic effect was wrong, but dispatch was correct.

**Incorporated.** The evidence justified building a conservative intake adapter without changing the specialist prompt.

**Promising but not incorporated.** Broader recognition of hierarchical, mouse, hyperlink, disabled-choice, or cursor-only interfaces.

**What did not work.** Existing intake alone; all unusual cases initially fell back because their controls were not represented.

### 20. Conservative interface intake adapter and live corrections

**What we tried.** A default-off adapter recognizes only terminal numbered choices, explicitly enumerated word choices, literal character bindings, styled arrow/Return menus with one selected row, and explicit continuation prompts. It was replayed over retained presentations and then tried live in Zozzled, Beyond Zork, Curses, and Savoir-Faire.

**Why.** The specialist was strongest when exact controls were supplied. The safety problem had moved from model reasoning to deciding when the display really constitutes an actionable interface.

**What we learned.** Conservative structure works. The first replay caught an Anchor false positive and led to a terminal-row requirement. Zozzled validated deterministic continuations and numbered choices. Curses required recognizing whole-row `press KEY` prompts and preserving the help objective across article/menu transitions. Savoir-Faire required terminal-prompt precedence over earlier instructional prose. The final audit covered 390 presentations from 51 sources: 45 choice states, 41 deterministic inputs, and 304 deliberate declines.

**Incorporated.** `off`/`shadow`/`enabled` modes, deterministic bypass, specialist replacement calls, exact input kinds and provenance, a 12-operation cap, fail-open degradation, objective continuity, identical-menu-return suppression, terminal prompt precedence, human override semantics, metrics, and report output.

**Promising but not incorporated.** Promotion to default-on after longer varied runs; richer style- and hyperlink-aware controls.

**What did not work.** Reading embedded prose such as “press ENTER or some other key” as a current binding, resetting objectives on every interface-family change, and blindly reselecting an identical returned menu item.

### 21. RemGlk production cutover

**What we tried.** After transport parity and opt-in interface trials, dfrotz configuration, runtime code, dependencies, tests, and comparison tooling were removed. RemGlk became mandatory for new runs. Existing historical runs remain readable.

**Why.** Keeping two transports imposed branching and test cost while the structured path supported both predominant IF virtual machines and exposed essential input/window information.

**What we learned.** The simpler architecture is also the more capable one. The cutover passed 267 tests, compile checks, three model-free transport smokes, and longer Captain Verdeterre and Hoosegow runs. Both long runs recorded structured presentations on every interpreter turn without transport recovery. Normal subprocess closure now records `interpreter_closed`; abnormal early termination remains distinct.

**Incorporated.** RemGlk-only production architecture and the `interpreter_closed` cleanup event.

**Promising but not incorporated.** Making interface intake default-on and feeding calibrated presentation evidence back into annotation or player decisions.

**What did not work.** No cutover regression was found in the tested paths. The remaining risk is coverage of uncommon custom Glk layouts, not a known failure requiring dfrotz retention.

## Current architecture in one paragraph

The runner launches one RemGlk interpreter subprocess appropriate to the story format, converts every JSON update into a canonical presentation, projects readable screen-ordered output, and records both inbound and outbound protocol evidence. Deterministic presentation logic tracks epochs, routing lane, window changes, counters, input kind, and optional interface controls. The ordinary player uses current narrative output, recent turn history, retrieval, and repeat guidance to propose a command. In recognized interface states, the optional adapter can instead dispatch a deterministic continuation or call a constrained interface specialist. After execution, the production annotator describes the turn using audited prior location; proposed state changes pass through the candidate-change verifier before they become effective memory. Events, transcripts, annotations, decisions, hashes, metrics, and a human-readable `mechanics.md` report provide the audit trail.

## Recommended next steps

1. Run longer opt-in interface-adapter sessions in at least one conventional Z-machine game, one Glulx game, and one menu-heavy game. Review declines and degradations rather than aiming for universal intake.
2. Keep deterministic score, move/turn, and time extraction. Continue shadow location calibration and use disagreement as an annotator diagnostic before granting any gameplay authority.
3. Do not resume a general presentation annotator. If gameplay-lane display interpretation is revisited, start with one narrow downstream need and a strict deterministic trigger.
4. Revisit production `parser_error` naming separately. `input_not_resolved` or another neutral term better describes the semantic question, but migration should not be mixed into transport validation.
5. Use recent RemGlk-only runs to inspect annotation drift, especially location, objects, and state changes. The Hoosegow status/annotation mismatch is a useful concrete fixture.
6. Consider a lightweight persistent world model only after annotation precision is adequate. It could make explicit use of map edges, actor identity, calibrated status evidence, and contradiction tracking without expanding the main prompt.

## Primary evidence locations

- Architectural record: `PROJECTLOG.md`
- Runtime and usage overview: `README.md`
- Parser diagnostics: `fixtures/parser-diagnostic-verification/`
- Candidate-change verification: `fixtures/candidate-change-verification/`
- Presentation survey and epochs: `fixtures/presentation-menu-survey/` and `fixtures/presentation-epochs/`
- Presentation annotation comparisons: `fixtures/presentation-annotation-gold/`
- General-player presentation comparisons: `fixtures/current-presentation-decisions/` and `fixtures/interface-player-context/`
- Interface specialist and adapter: `fixtures/interface-player/`
- Transport differential: `fixtures/transport-differential/`
