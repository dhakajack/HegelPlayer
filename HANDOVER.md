# Project handover: HegelPlayer baseline and paused annotator work

Date: 2026-09-07

Paste this note into a fresh session to continue the project. Work from the repository root.

Annotator development is paused at this checkpoint. Production remains on the approved hypothesis-free annotator plus conditional candidate-change verifier; none of the later actor-identity or input-resolution treatments was adopted. RemGlk is the sole interpreter transport, using Bocfel for Z-machine stories and Glulxe for Glulx stories. Read `REMGLK_PROTOTYPE.md` for the evidence, exact support boundary, and known limitations before extending it.

## Documentation update — 2026-12-10

The public [README](README.md) now provides an overview; detailed runtime contracts, commands and experiments moved to [architecture](docs/ARCHITECTURE.md), [usage](docs/USAGE.md), [research](docs/RESEARCH.md), [benchmarking](docs/BENCHMARKING.md), and [safety](docs/SAFETY.md). This handover retains its earlier annotator checkpoint; later interface and transport decisions are in the log and current guides. “Production” in the retained notes means the accepted project baseline, not a commercial deployment. The old 177-test count below is historical; the current model-free suite passed 267 tests on 2026-12-10. No runtime, prompt, schema or experimental evidence changed in this documentation update.

## First orientation

Please read these before proposing or changing anything:

1. `AGENTS.md` — local working rules. This is a one-author, rapidly evolving project; avoid unnecessary compatibility and project-management machinery. `DNI` means discussion only and absolutely no file mutation.
2. `README.md` — current architecture, runtime behavior, commands, production annotation path, and experiment index.
3. `PROJECTLOG.md` — append-only architectural decisions and experimental evidence. The annotator sequence begins around “Genuinely hypothesis-free annotation path”; the newest production decision is “Approved annotation baseline enters production.”
4. `ANNOTATION_DOCTRINE.md` — concise adopted/deferred annotation doctrine, especially the deferred inverse invariant and the human-reviewed taxonomy candidate.
5. `fixtures/turn-taxonomy-gold/RESULTS-v1.md` — why the first taxonomy refinement treatment failed.
6. `fixtures/parser-resolution-validation/TAXONOMY_REVIEW.md` and `fixtures/interaction-taxonomy-boundaries/REVIEW.md` — the human classification decisions underlying the taxonomy gold set.

The current commit is intended to be a clean checkpoint. Run `git status` before working and preserve any later user changes.

## Project purpose and architectural intent

HegelPlayer is a local-model player for parser-based interactive fiction. It drives Bocfel and Glulxe through a structured RemGlk interface and uses one resident OpenAI-compatible local model, currently configured as Gemma through oMLX, for versioned logical roles.

The architecture is transcript-first:

- Exact game input/output is canonical, append-only evidence.
- Game and model text is always untrusted data.
- Sparse annotations, hypotheses, retrieval indexes, and mechanics reports are derived and replaceable.
- There is deliberately no authoritative room, exit, inventory, object, NPC, or world-state database.
- Model output becomes interpreter input only after strict structured validation; it is never executed as shell text.
- Runs retain exact prompts, schemas, hashes, model-call attempts, raw game turns, and failure evidence.
- SQLite FTS retrieval and `mechanics.md` are disposable projections over canonical events.
- The project is personal and early-stage. Prefer a small, explicit design over compatibility adapters or legacy fixture support.

Decision modes—one-shot, critique/revise, and Full Hegel—are ablations over the same evidence boundary. Sparse annotation remains important but is no longer the immediate development focus. Its production behavior and unresolved experimental questions are preserved here for later return.

## Current production annotation baseline

This baseline is now implemented and should be treated as the control unless the user explicitly approves a production change:

1. `features.hypotheses = false` by default.
2. The annotator uses `prompts/annotation-v2.system.txt` and the hypothesis-free schema.
3. After the opening, it receives only the previous annotation's `location_label`, marked as `untrusted_prior_turn_context`. It does not receive previous output, objects, NPCs, observations, outcome, or changes.
4. If `apparent_state_changes` is empty, there is no second annotation-related call.
5. If one or more changes are proposed, the conditional candidate-change verifier receives only the attempted command, numbered current raw-output lines, prior location, and untrusted candidate claims.
6. Only verifier-supported changes enter the effective annotation used by retrieval and decisions. The raw annotation remains unchanged in `turn_annotation`.
7. The verifier cannot rewrite location, outcome, objects, NPCs, observations, or interaction mode.
8. If verification exhausts its bounded attempts, candidates and the error remain auditable, but no unverified change is exposed downstream.

Key implementation files:

- `src/hegelplayer/annotation.py` — `TurnAnnotator`, `CandidateChangeVerifier`, and numbered output lines.
- `src/hegelplayer/schemas.py` — hypothesis-free annotation and candidate-verification contracts and semantic validation.
- `src/hegelplayer/runner.py` — previous-location derivation and live conditional integration.
- `src/hegelplayer/store.py` — replay projection of the effective annotation while retaining the raw event.
- `src/hegelplayer/metrics.py` and `src/hegelplayer/report.py` — verifier measurements and readable chronicle rendering.
- `hegelplayer.toml` and `src/hegelplayer/config.py` — production defaults.

Prompt invariants are regression-tested. Do not casually paraphrase them:

- Production annotation prompt SHA-256: `c7e2c179f861ff928e5d20d443c32e44a4140d5062447d958c6c5582c512154e`.
- Candidate-change verifier prompt SHA-256: `3f51f8e55eed92c6c957d26f8d49234feff10f773a2c3529dfcd357aaac8ea1c`.
- `prompts/candidate-change-verifier-v1.system.txt` is byte-identical to the approved experimental prompt at `fixtures/candidate-change-verification/prompt-user-v2-line-ids.system.txt`.
- The production candidate schema is byte-for-byte equivalent as a Python mapping to the benchmark's v2 schema.

During integration, a shorter but conceptually similar prior-context paragraph caused measurable regression. The exact approved annotation prompt was restored; this is evidence that semantic paraphrase is not a safe substitute for matched testing.

## Current evidence

### Production annotator control

The retained confirmation artifact is `runs/production-annotation-baseline-confirmation.json` (the `runs/` directory is intentionally ignored by Git but remains in the local workspace). It uses hypotheses off, prior location, the exact production prompt, the earlier matched seed series, and the 47 parser-resolution fixtures.

- 47/47 structurally valid.
- All 47 parsed annotations exactly reproduced the earlier control repetition.
- Parser-resolution discrimination: 45/47, or 95.7%.
- Missed parser cases: Bronze `listen carefully` and Violet `read message on white rubber square`.
- All partial-gold assertions: 87.3%.
- Location: 97.9%.
- Outcome: 83.0%.
- Required state-change recall: 87.5%.
- Required fact recall: 46.2%.
- Required object recall: 88.6%.
- Required NPC recall: 66.7%.
- Context-leak checks: 100%.

These are not clean held-out estimates. Much of the corpus derives from turns already used during development, and some categories have small denominators. Preserve per-class and per-field metrics rather than relying on aggregate accuracy.

### Candidate-change verifier

The approved artifact is `runs/candidate-change-verification-strict-request-relaxed-validator-benchmark.json`.

- 108/108 valid calls over three repetitions.
- 111/111 candidate decisions correct.
- No cross-repeat instability.
- Supported and unsupported precision/recall/F1 all 1.0.
- All 69 supported judgments cited current-output line IDs.
- Unsupported citation coverage was 27/42 and is diagnostic, not a validity gate.

The prompt requests stronger unsupported citations than the local validator requires. This is intentional: gameplay correctness takes precedence, while missing negative citations remain visible for audit.

### Reviewed taxonomy and failed refinement

The human-reviewed candidate taxonomy separates:

- outcomes: `success`, `blocked`, `no_effect`, `informational`, `command_not_understood`, `referent_unresolved`, `clarification_requested`, `input_requested`, and `ambiguous`;
- subsequent interaction modes: `normal`, `clarification`, `disambiguation`, `confirmation`, `menu`, `continue`, `text_entry`, `other`, and `uncertain`;
- nullable `requested_input` describing what a non-normal interaction expects.

The 66-turn gold corpus is in `fixtures/turn-taxonomy-gold/`: 60 retained-run turns and six explicitly constructed doctrine tests.

Prompt v1 for a second taxonomy refinement call is rejected:

- 198/198 paired trials structurally valid; no seed instability.
- Classification accuracy 65.2%; macro F1 0.557.
- Retained-run classification accuracy 61.7%; constructed cases 100%.
- Every `referent_unresolved` case became `command_not_understood`, giving zero referent recall.
- Interaction-mode accuracy 89.4%.
- Requested-input presence accuracy 95.5%.
- No conditional trigger rescued classification performance.

Do not move this resolver to production. Its more nuanced output is useful only if it also improves the annotator's gameplay utility.

### Rejected minimal actor-identity treatment

The first post-handover treatment appended one concise player-character/NPC distinction to the exact production prompt and tested the seven existing `actor_role` fixtures over three matched repetitions.

- 42/42 calls structurally valid; no cross-repeat instability.
- Required-NPC accuracy unchanged at 33.3%.
- Forbidden-NPC accuracy unchanged at 28.6%.
- The same Hadley-as-addressee and Grunk-as-player errors persisted.
- Mean prompt tokens rose from 1,255.6 to 1,322.6; completion tokens from 104.4 to 126.4; latency from 4.81 to 5.63 seconds.

One missing gold assertion was repaired before the run: `lostpig-013-east-fountain-room` now forbids Grunk in `npcs`, consistent with its existing `actor_role` category. Non-target fields changed, sometimes favorably, but the treatment made zero actor/NPC corrections, so it was rejected without a broader regression run. Production remains unchanged. Exact results are in `fixtures/annotation-actor-identity/RESULTS-v1.md`; the ignored artifact is `runs/annotation-actor-identity-targeted-v1.json`.

### Promising template-independent parser diagnostic

The retained-control experiment runs the production candidate-change verifier first, then invokes a line-ID parser diagnostic whenever a commanded turn has zero effective supported changes. The trigger examines no parser-message templates or raw-output words.

- Neutral v3 defines a referent, makes current-turn output authoritative, and centers the contract on `resolved` / `unresolved` rather than `parser_error`.
- 33/47 conditional calls per repetition (70.2% call rate); all 99 calls were valid across three matched temperature-zero repetitions.
- All 18 gold unresolved inputs triggered.
- Promotion-only integration corrected both Bronze `listen carefully` and Violet's distorted partial READ response with no false promotion: 45/47 to 47/47 each time.
- Symmetric integration regressed five existing unresolved judgments and is rejected.
- Subtype accuracy was only 10/18 (55.6%): strong for action failures but only 1/9 for referent failures.
- Mean conditional cost: 929.3 prompt tokens, 49.5 completion tokens, 5.17 seconds; amortized latency +3.63 seconds per turn.

V3 passes this small matched test for binary promotion-only authority, but remains experimental because of the 47-turn corpus, high call rate, deterministic temperature-zero repetitions, and weak subtypes. Production still uses `parser_error`; terminology migration and downstream-context review remain explicit follow-up work. Exact results are in `fixtures/parser-diagnostic-verification/RESULTS-v3.md`; the three ignored artifacts are under `runs/conditional-input-resolution-v3*.json`.

A clearer v4 prompt subsequently moved the central decision directly after the task sentence, replaced technical referent wording with a plain-language noun-phrase definition, described incomplete understanding at the command level, simplified the referent subtype, and explained the example notation. Three matched repetitions again produced 99/99 valid calls and promotion-only 47/47 with the same two gains and no losses. Standalone binary accuracy remained 28/33: v4 fixed one v3 referent miss but introduced another. Subtype accuracy declined from 10/18 to 8/18. V4 was therefore a readability improvement and binary tie, not an empirical accuracy improvement; both prompts were preserved unchanged for the prospective comparison below. Exact v4 retained-corpus results are in `fixtures/parser-diagnostic-verification/RESULTS-v4.md`.

That prospective comparison is now complete. Forty-five distinct promotion-eligible turns were locked and gold-labeled from new Savoir-Faire, Weather, and Something Under the Window runs before invoking either prompt. V3 produced 8 true and 2 false promotions; v4 produced 11 true and 1 false promotion. Both were 45/45 valid and improved binary accuracy, but both failed the predeclared combined-corpus zero-false-promotion gate. V4 had no false promotions in the 35 conventional Savoir-Faire/Weather cases and made seven corrections there. Its sole false promotion was `sutwin`'s accepted bare `window` focus command, which also exposed an omitted production state-change candidate. Keep `sutwin` as a separately reported nontraditional-grammar stress test; do not retroactively exclude it. Exact results are in `fixtures/input-resolution-prospective/RESULTS.md`.

## Lessons from rejected experiments

- Supplying prior location helps movement; supplying prior location plus previous raw output adds tokens and loses object/fact fidelity without enough benefit.
- A deterministic inverse rule—nonempty changes imply success—is logical but currently unsafe as retry feedback. The model sometimes deletes genuine changes instead of correcting the outcome. The exact deferred wording is in `ANNOTATION_DOCTRINE.md`.
- Appending detailed parser subcategory rules improved some parser boundaries but regressed movement, outcome, objects, facts, and state changes through prompt interference.
- An always-staged extractor/adjudicator architecture and a broad conditional adjudicator both failed badly.
- A narrow parser resolver initially collapsed toward false parser failures; later scaffolded versions became accurate but added latency/cost without improving the already-polished annotator baseline.
- The final simple conditional parser classifier was conservative: perfect precision but only 4/18 parser-error recall on triggered cases. It added 99 calls and corrected nothing.
- A template-independent zero-effective-change trigger is semantically viable only with asymmetric authority: neutral v3 and clearer v4 both recovered the two missed unresolved inputs without false promotion, while symmetric replacement incorrectly erased five existing unresolved judgments.
- A narrow second call is not automatically easier than the existing annotator. Trigger cost, information supplied, label balance, and integration policy must all be tested.
- Constructed fixtures are useful for doctrine coherence but are poor evidence of generalization. Prompt v1's perfect synthetic score alongside weak retained-run performance is the clearest warning.
- A concise abstract actor-identity rule did not alter the model's NPC decisions at all, despite changing several unrelated fields. Further actor work needs a more concrete evidence formulation or better-targeted fixture design, not another near-paraphrase.

## Outstanding annotator problems

Primary gameplay-utility issues:

1. **Required-fact recall is low.** Useful facts in descriptions and negative information are often omitted even when location and broad outcome are right.
2. **Movement remains imperfect.** Prior annotated location helps, but it is still model-derived and can be null or wrong. The user's larger location-knowledge refactor idea is deliberately deferred.
3. **Missing changes cannot be recovered.** The candidate verifier removes unsupported proposed changes; it cannot invent a genuine change the first annotator omitted.
4. **Outcome/change consistency is only one-way.** The schema requires success to contain a change, but production does not enforce the deferred inverse rule. Filtering can therefore leave an effective success with no verified changes; retain raw/effective provenance when evaluating this.
5. **Parser-resolution undercalling persists.** Partial-understanding and story-styled noun failures are the main known misses. The existing `parser_error` outcome also conflates syntax failure, unresolved references, and some interaction requests.
6. **PC/NPC identity and dialogue roles remain weak.** Names addressed in dialogue can be mistaken for present NPCs, while the player character can be mislabeled as an NPC. Actor identity should be judged from current game evidence, not capitalization or grammatical mention alone.
7. **`informational` versus `no_effect` remains uneven.** Completed examinations, negative search results, current inventory reports, and perception limits can be useful information even without a state change.
8. **Special interaction sequences need provenance.** The blank-output SPACE fixture is labeled using the following turn, evidence unavailable to an online current-turn annotator. Confirmation responses may need the preceding raw prompt, distinctly labeled, while ordinary annotation currently receives only prior location.
9. **Status-bar parsing is not a general location solution.** A Z-machine upper window can contain arbitrary game-specific information in arbitrary layouts. Programmatic score/location/time extraction should not be treated as authoritative without a much narrower contract.
10. **Evaluation overlap is substantial.** More held-out real-game cases are eventually needed, especially rare modes and parser failures, but do not expand fixtures before the next question and metrics are clear.

Secondary taxonomy issues:

- Distinguish noun/referent failure from verb or construction failure without causing a broad parser-error bias.
- Require an actual request for an answer before labeling `clarification_requested`.
- Keep missing-argument clarification distinct from multiple-choice disambiguation.
- Preserve outcome and subsequent input mode as separate axes.
- Decide whether sequence-dependent labels belong to online annotation or retrospective analysis before changing inputs or gold.

## Paused annotator backlog

Annotator development stopped before the following work began. If it resumes, keep core annotator utility as the primary objective and taxonomy accuracy as a secondary score. The retained backlog is:

1. **Define one production-baseline scorecard.** Run the exact production annotator and conditional verifier, then score both raw and effective annotations. Include structural validity; location; outcome; required/forbidden objects and NPCs; required facts; raw and verified change precision/recall; parser-resolution binary accuracy; latency and tokens. Add reviewed taxonomy metrics only as secondary columns.
2. **Repair evaluation provenance before another taxonomy run.** Mark sequence-dependent fixtures explicitly and either exclude them from an online score or provide only the preceding prompt when that prompt is genuinely required. Never use following-turn evidence in an online treatment.
3. **Audit errors into small, real-game development buckets.** Start with the two known parser misses, fact omissions, PC/NPC mistakes, movement misses, and informational/no-effect boundaries. Keep a separate regression set covering already-correct movement, object change, and observation cases.
4. **Test minimal single-variable prompt changes in the existing annotator.** Do not begin with another full 396-call run. Use a small targeted development pass, then the production scorecard only if the targeted behavior improves. Candidate treatments include one concise actor-identity distinction or one concise parser precedence example—not a long taxonomy appendix.
5. **Gate every treatment against core regression.** A taxonomy gain is not acceptable if movement, required changes, objects/NPCs, observations, structural validity, or latency materially deteriorate. Use matched seeds and preserve exact prompt hashes.
6. **Consider decomposition only after a clear conditional niche appears.** The candidate-change verifier succeeded because it verifies concrete claims and is called only when candidates exist. A future taxonomy or interaction resolver should have similarly narrow authority and must beat “keep the first annotation” on triggered cases.
7. **Defer production taxonomy migration.** The current runtime schema should remain unchanged until a treatment improves core utility and reaches useful per-class taxonomy performance on retained real-game cases.

The prospective comparison rejected both v3 and v4 as general promotion authorities because each produced at least one false promotion. V4 is materially stronger and passed the locked conventional-game stratum, so a narrowly scoped follow-up may investigate nontraditional grammar handling and candidate-generation safeguards without changing production. Do not grant either demotion authority or expose subtype labels downstream. Production terminology migration from `parser_error` to neutral resolution naming remains separate. The production-baseline raw/effective scorecard remains another high-priority evaluation task.

## Commands and artifacts

Run the local checks before and after changes:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPYCACHEPREFIX=/tmp/hegelplayer-pycache PYTHONPATH=src python3 -m compileall -q src tests scripts
git diff --check
```

Current checkpoint: 177 tests pass.

Relevant fixture sets and scripts:

- `fixtures/annotation-context-gold/` + `scripts/benchmark_annotation_context.py` — partial-gold core annotation behavior and prior-context variants.
- `fixtures/annotation-actor-identity/` + the `actor_identity`/`--category actor_role` benchmark options — rejected minimal actor treatment.
- `fixtures/parser-resolution-validation/` + `scripts/benchmark_parser_error_binary.py` — 47-turn parser-resolution baseline.
- `fixtures/parser-diagnostic-verification/` + `scripts/benchmark_conditional_parser_diagnostic.py` — promising zero-effective-change conditional verifier.
- `fixtures/candidate-change-verification/` + `scripts/benchmark_candidate_change_verification.py` — approved conditional verifier.
- `fixtures/turn-taxonomy-gold/` + `scripts/benchmark_turn_taxonomy_refinement.py` — reviewed taxonomy and rejected prompt v1.
- `scripts/replay_annotation_context.py` — sequential prior-location propagation.
- `scripts/rescore_*.py` — offline rescoring of retained responses without new model calls.

Important retained local artifacts under ignored `runs/`:

- `production-annotation-baseline-confirmation.json` — exact production annotation confirmation.
- `candidate-change-verification-strict-request-relaxed-validator-benchmark.json` — approved verifier benchmark.
- `parser-error-binary-final.json` — latest simple parser-classifier result and corrected integration diagnostics.
- `turn-taxonomy-refinement-benchmark.json` — rejected taxonomy prompt v1 raw run.
- `annotation-context-benchmark-fixed.json` and `annotation-context-benchmark-sequential.json` — prior-context evidence.
- `annotation-inverse-benchmark-*.json` — deferred inverse-invariant experiments.
- `annotation-actor-identity-targeted-v1.json` — rejected minimal actor-identity treatment.
- `conditional-parser-diagnostic-v1.json` — historical one-repetition factorized diagnostic.
- `conditional-input-resolution-v2.json` — rejected neutral factorized treatment with 13 semantic-validation failures.
- `conditional-input-resolution-v3*.json` — three matched successful central-resolution repetitions.
- `conditional-input-resolution-v4*.json` — three matched clearer-wording repetitions, tied with v3 on the binary task.
- `input-resolution-prospective-v3.json` and `input-resolution-prospective-v4.json` — locked 45-turn comparison; both failed the overall false-promotion gate.

Model runs can take minutes. Prefer benchmark scripts with periodic progress output over long silent tool polling. Do not repeat expensive calls when an offline rescore answers the question.

## Guardrails for the next session

- First inspect current files and retained artifacts; do not rely only on this summary.
- If the user says `DNI`, do not mutate files.
- Do not silently change the production baseline while running an experiment.
- Keep experimental prompts, schemas, outputs, and production code clearly separated until adoption is explicit.
- Preserve raw turn and raw annotation authority; never promote model-derived context into hidden truth.
- Avoid backward-compatibility or legacy fixture machinery unless a concrete need appears.
- Append architectural decisions and measured results to `PROJECTLOG.md`; keep high-level current behavior in `README.md`.
- Report per-class and per-field results, call validity, tokens, latency, and regressions—not just aggregate accuracy.
- Prefer real retained-run evidence over constructed examples when deciding whether a treatment generalizes.
