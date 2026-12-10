# Public-release review and documentation change map

Review date: 2026-12-10. Scope: working-tree documentation, current tracked files, relevant source/tests, committed experimental records and selected locally retained artifacts. This is not a comprehensive Git-history security or copyright audit. No runtime, prompt, schema, gold label, result, test, repository setting, or CI workflow was changed. No additional run artifact was published and no license was selected during that restructuring. The subsequent MIT licensing update is recorded below.

## README structure and information preservation

The public README now leads with purpose and research motivation, then capabilities/status, a runtime diagram, selected findings, quick start, representative usage, artifacts/trust boundaries, tests/limitations and author context. It distinguishes inference-time adaptation from model training, and current defaults from optional features and rejected experiments.

Whitespace-delimited word counts (`len(text.split())`, including code and table markup): original README **6,913**; revised README **1,532**. This counting convention is reproducible and is not a prose-only editorial count.

| Original README material | Current location |
| --- | --- |
| Opening, status, intended usage and principles | [README](../README.md); detailed principles in [architecture](ARCHITECTURE.md#principles) |
| Installation, CLI ablations, feature switches, model request settings | [Usage](USAGE.md) |
| RemGlk routing, build/smoke commands, input recovery, display rendering, binary provenance | [Usage](USAGE.md), with existing [transport reference](../REMGLK_PROTOTYPE.md) retained |
| Presentation survey, epoch calibration, failed presentation contracts and player-context comparisons | [Research](RESEARCH.md#presentation-and-interface-experiments), linked to the unchanged fixture records |
| Interface-player v1/v1.1/v1.2, expanded and unusual-interface results | [Research](RESEARCH.md#presentation-and-interface-experiments) |
| Integrated opt-in intake, application objectives and identical-return guard | [Usage](USAGE.md#gameplay-and-experimental-switches) |
| Run artifacts, reporting, prompt/schema snapshots, metrics and reconstruction commands | [Architecture](ARCHITECTURE.md#run-artifacts-and-reporting) |
| Turn lifecycle, role degradation, structured retries, exact-repeat adjudication/repair and deferred escalation | [Architecture](ARCHITECTURE.md#turn-lifecycle) and [repeat handling](ARCHITECTURE.md#repeat-adjudication-and-bounded-repair) |
| Annotation, optional hypotheses, FTS query/ranking details and module map | [Architecture](ARCHITECTURE.md#annotation-and-hypotheses) and subsequent sections |
| Safety boundary, input/key contracts, checkpoint comments/overrides and human quit | [Safety](SAFETY.md) |
| Model-free checks, decision ablation, annotation/replay/rescore command sequences and benchmark interpretation | [Benchmarking](BENCHMARKING.md) |
| Candidate verifier treatment history/hash/schema, parser diagnostics/prospective test, actor identity, taxonomy and review-only boundaries | [Research](RESEARCH.md#annotation-and-input-resolution-experiments); taxonomy materialization/benchmark commands remain beside their research history |

Every substantive paragraph after the original opening/status was transferred, with relative Markdown links repaired, terminology clarified and a small number of tense/accuracy corrections. Exact benchmark commands, prompt hashes, schema versions, fixture identities and artifact references were retained. No fixture or script was moved. Chronological PROJECTLOG entries remain intact; a new entry records the documentation restructuring.

Created: `docs/ARCHITECTURE.md`, `docs/RESEARCH.md`, `docs/BENCHMARKING.md`, `docs/USAGE.md`, `docs/SAFETY.md`, and this review. Modified: `README.md`, `HANDOVER.md`, `ANNOTATION_DOCTRINE.md`, `REMGLK_PROTOTYPE.md`, and `PROJECTLOG.md`.

## Corrections and inconsistencies

- **Current transport:** RemGlk is the sole supported transport, not an optional second backend. The old prototype filename remains for link stability. The historical dfrotz comparison utility has been retired; its fixtures remain evidence, not an executable current benchmark route.
- **Default scope:** one-shot, hypotheses off, candidate verification on, checkpoints/retrieval on, general display/annotator window context and intake off. An enabled interface specialist replaces ordinary command selection; its calls are not extra general-player reasoning stages.
- **Candidate-verifier history:** setup notes list 22 supported/15 unsupported candidates; a later documented full-output audit corrected one Curses gold label, yielding 23/14. Early setup wording gives 0.90 call validity, while later approved results and final executable criteria use 98%. The final-treatment summary uses the latter; neither historical passage was rewritten.
- **Gate provenance:** actor identity has a documented target gate, but no separate locked numerical threshold was found. Taxonomy records report semantic rejection without a separately stated numerical adoption threshold. The research guide does not invent either protocol.
- **Stale orientation:** HANDOVER's 177-test checkpoint predates the final transport cutover. A dated note identifies the currently verified 267-test suite and directs readers to current guides. Earlier chronology and experimental figures remain intact.
- **Prospective outcome:** annotation doctrine's matched input-resolution success is now accompanied by the later prospective failure and continued non-adoption.
- **Story title:** historical notes and prospective result documents call `sutwin` “Something Under the Window”; the retained opening and ABOUT text identify **The Space Under the Window**. New reader-facing guides use the observed title; historical fixtures/results remain unchanged.
- **Input validation:** the old “printable line” description is narrower than the code's actual guarantee. The safety guide now states the implemented nonblank/200-character/no-code-point-below-U+0020 rule; it does not claim complete Unicode printability validation.
- **Taxonomy evidence alignment:** a blank-output continuation gold label uses following-turn evidence absent from the evaluated online input. This known limitation remains visible; no label, criterion or result was changed.

## Public availability and publication concerns

- **Licensing:** the initial review found no LICENSE/COPYING file. Following explicit author approval, the project now includes the [MIT License](../LICENSE) for original software and documentation, with [separate third-party notices](../THIRD_PARTY_NOTICES.md). Third-party story/build dependencies retain their own rights and terms.
- **Local paths:** removed the absolute checkout path from HANDOVER. Startup output retained in several annotation, parser-validation, prospective and taxonomy fixtures includes an author-local path; `tests/test_memory.py` contains a local-path example. These were not rewritten because tests and historical evidence are outside scope. They are publication hygiene concerns, not a credential finding.
- **Sensitive material:** a targeted scan of tracked text found no obvious quoted credential assignments. This heuristic does not establish absence of secrets. No secret values are reproduced here. A full history/secret audit would be a separate task.
- **Third-party content:** no tracked story binaries were found. Tracked fixtures do contain substantial exact game text and presentation/protocol excerpts, including from Beyond Zork and other third-party works. Review redistribution rights and attribution separately; ignoring binaries does not settle rights in excerpts. No legal conclusion is inferred and no historical content was removed.
- **Available evidence:** fixtures, gold labels, prompt variants and Markdown result summaries are committed. Several presentation/interface experiments also include scored raw JSON under `fixtures/`. For example, [presentation v2 results](../fixtures/presentation-annotation-gold/RESULTS-v2.md) and [raw responses](../fixtures/presentation-annotation-gold/RESULTS-v2.json) permit public inspection without a private run directory.
- **Local-only evidence:** the headline candidate, actor, taxonomy and prospective raw benchmark JSON live under ignored `runs/`. Their figures were checked against those local files during this review, but those files are not newly published. Original story files, most whole-run transcripts and reports, and several prerequisite benchmark artifacts are also local-only.
- **Reproduction limits:** many materializers read ignored retained runs or saved annotations. Published fixtures can be inspected directly; running a materializer in a fresh checkout may fail or overwrite fixtures. Rescoring needs the original saved response artifact, and rerunning a treatment needs an appropriately configured model/server. Matching seeds is not a guarantee of matching outputs across inference environments.

## Recommendations deliberately outside this change

Repository description: **Experimental framework for evidence-grounded agentic AI using interactive fiction.** The package metadata currently says “Transcript-first local-model player for parser interactive fiction,” which accurately describes gameplay but omits the research emphasis. The live GitHub description is “Experimental Interactive Fiction Learning Framework,” with no topics or detected license at the time of the initial review. It conveys the experimental domain, but “learning” may suggest training that this repository does not implement. The recommended description is more specific about evidence grounding and avoids that ambiguity. Remote repository settings were read only and were not changed.

Suggested GitHub topics: `agentic-ai`, `interactive-fiction`, `large-language-models`, `local-llm`, `retrieval`, `reproducible-research`, `python`, `remglk`.

1. MIT licensing has been adopted; review attribution/redistribution terms for retained story excerpts separately.
2. Review local-path retention and run a dedicated tracked-file/history secret audit if desired; sanitizing evidence requires an explicit provenance policy.
3. Consider a small curated example mechanics report and a compact raw-result package with model/server provenance, after content/rights review. An example would make observability more accessible, but none was published here.
4. The 267 model-free standard-library tests are a practical CI candidate. Add CI separately if desired; interpreter builds and model benchmarks should have separate dependency/cost gates.
5. Improve fresh-checkout reproducibility by documenting or packaging prerequisite artifacts and inference-environment versions. The current docs explicitly flag the gaps rather than promise complete historical replay.

## Validation

The model-free suite passed all 267 tests. CLI examples were checked against argument parsing/configuration and transport routing; 24 Python script command examples also passed static path/option checks. The diagram was reviewed against runner/decision flow: ordinary repeat handling precedes checkpoint review; the enabled specialist replaces ordinary selection, while final kind validation/recovery still applies. Reports and metrics are derived and do not enter decision memory. Numerical headline claims were checked against primary fixture/result documents and the available local raw JSON. All 99 relative documentation links/fragments passed a local existence/heading check; referenced tracked paths were checked; the README preservation check found only the explicitly explained tense/wording corrections. Compilation and `git diff --check` were also run. No model benchmark or interpreter rebuild was required.


## Subsequent MIT licensing update — 2026-12-10

After the documentation restructuring was pushed, the author approved MIT licensing. Added the standard root `LICENSE` with `Copyright (c) 2026 Jack Welch`, linked it from README, and added `THIRD_PARTY_NOTICES.md` to clarify that third-party game content and dependencies are not relicensed. Package metadata now declares the SPDX expression `MIT` and includes both notice files in distributions. The setuptools build requirement is raised to 77.0.3 to support these PEP 639 fields; runtime dependencies and Python requirements are unchanged. The earlier README word count above describes the completed restructuring before this licensing addition.

This update does not settle third-party excerpt redistribution rights or constitute a complete attribution audit. No fixture, historical result, repository setting or Git history was changed, and no commit or push was made by the agent.

Licensing validation passed TOML/relative-path checks and `git diff --check`. An isolated wheel build using local setuptools 84.0.0 confirmed the MIT license expression and inclusion of both exact notice files. No package installation or inference was required.
