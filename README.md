# HegelPlayer

**An experimental framework for evidence-grounded agentic AI in interactive fiction**

HegelPlayer is a Python-based interactive fiction player and research framework for investigating how large language models make sequential decisions, maintain context, evaluate evidence, and adapt their behavior during extended interactions.

Parser-based interactive fiction consists of text adventures in which a player submits commands such as `examine desk` and receives descriptions from a game interpreter. HegelPlayer connects a local language model to that interpreter, preserves its observations, retrieves relevant prior interactions, and selects subsequent inputs. Configurable decision architectures and memory treatments support comparisons without model training or weight updates.

Raw observations remain authoritative. Model-generated annotations and optional hypotheses are fallible, replaceable decision aids. The framework emphasizes evidence provenance, versioned prompts, structured output, bounded execution, human oversight, and explicit evaluation before adopting architectural changes.

## Why interactive fiction?

Unlike static question answering, an agent's actions influence its subsequent observations. Text adventures offer a tractable environment for studying sequential decisions under partial observability: the agent must retain useful context, retrieve evidence, distinguish observation from inference, manage uncertainty, and recognize unproductive repetition while continuing to act.

Extended play exposes cumulative errors and context degradation. Alternative reasoning stages and memory strategies can be compared under matched experimental conditions. This is a useful experimental domain; findings require separate validation before generalization to other environments.

## Capabilities and current status

The current baseline is implemented; annotation development is paused after the September 2026 evaluations.

- **Decision architectures:** one-shot selection (default), critique/revise, and Full Hegel (thesis, antithesis, synthesis), using one resident model in separate logical roles.
- **Evidence and memory:** exact raw turns, sparse annotations, conditional verification of proposed state changes, the current observation plus two preceding exchanges, and bounded SQLite FTS5 retrieval. No authoritative world-state database is inferred.
- **Experimental controls:** configurable prompts, generation parameters, feature switches and budgets; scripts for matched-seed comparisons, repeated trials, ablations, sequential replay, and gold-labeled validation with explicit acceptance criteria.
- **Observability and oversight:** append-only events, transcripts, prompt/schema snapshots, manifests, deterministic reports and metrics; schema validation, bounded retries/recovery, repeat adjudication, and human checkpoints (on by default).
- **Local execution:** OpenAI-compatible inference, with optional oMLX lifecycle management. RemGlk is the sole interpreter transport: Bocfel handles Z-machine stories and Glulxe handles Glulx.

Hypothesis maintenance is implemented but **off by default**. General non-buffer display context and annotator window context remain experimental and off. A conservative interface specialist is opt-in (`shadow` or `enabled`); it handles only recognized controls and falls back to the ordinary player when recognition or specialist execution fails. Rejected parser-resolution, actor-identity, taxonomy, and presentation-annotation treatments are retained as experiments. Recursive decision recycling is unsupported; per-run reflection is deliberately omitted.

## Architecture

Solid arrows carry runtime evidence or control. Dashed arrows record events for analysis; reports and metrics do not feed decisions. Optional branches are labeled explicitly.

```mermaid
flowchart TD
    I["Interpreter: Bocfel or Glulxe via RemGlk"] --> R["Raw observations: authoritative evidence record"]
    R --> A["Sparse annotation + conditional change verification"]
    R --> C["Immediate context + bounded historical retrieval"]
    A --> C
    A --> H["Optional hypothesis maintenance: off by default"]
    H --> C
    C --> D["One-shot / critique-revise / Full Hegel"]
    R --> S["Optional recognized-interface replacement: off by default"]
    D --> V["Structured validation + repeat review/repair"]
    S --> K["Input validation/recovery for requested kind"]
    V --> K
    K --> U["Human checkpoint: default on"]
    U --> L["Final input validation/recovery + literal dispatch"]
    L --> I
    R -.-> E["Append-only events + manifest / prompt snapshots"]
    A -.-> E
    H -.-> E
    V -.-> E
    S -.-> E
    U -.-> E
    L -.-> E
    E -.-> P["Post-run reports + metrics: no behavioral feedback"]
```

The specialist uses a schema limited to recognized control IDs; explicit continuations can bypass model selection. Every model stage also undergoes structured validation. See [runtime architecture](docs/ARCHITECTURE.md) for role contracts, retrieval, repeat handling, failure policies, and modules; [RemGlk support](REMGLK_PROTOTYPE.md) defines transport limits.

## Selected experimental findings

These project-specific evaluations used `gemma-4-26B-A4B-it-qat-4bit` through oMLX. Repetitions test stability on the same examples, not independent validation. **Structurally valid and reproducible output need not be semantically correct.**

| Experiment | Research question | Key finding | Development decision |
| --- | --- | --- | --- |
| [Candidate-change verification](docs/RESEARCH.md#candidate-change-verification-evidence-and-gates) | Can a narrow verifier filter unsupported change claims? | Retrospective/development corpus: 36 fixtures, 37 gold candidates, three repetitions; 108/108 valid calls, 111/111 correct judgments, no instability, citations on all 69 supported judgments. | Adopted the final strict-request/relaxed-validator treatment after all gates passed; earlier variants failed. |
| [Prospective input resolution](fixtures/input-resolution-prospective/RESULTS.md) | Can a frozen diagnostic safely promote missed unresolved inputs? | One pass per treatment on 45 new eligible turns. V4 made 11 correct promotions and one false promotion; v3 made eight and two. | Neither met the [predeclared zero-false-promotion gate](fixtures/input-resolution-prospective/PROTOCOL.md). The Space Under the Window remained a stress-test stratum, including its false promotion. |
| [Actor identity](fixtures/annotation-actor-identity/RESULTS-v1.md) | Does a minimal player/NPC distinction repair actor errors? | Seven development fixtures × two arms × three matched repetitions = 42 valid, stable calls. Required-NPC accuracy stayed 33.3%; forbidden-NPC accuracy stayed 28.6%. | Rejected: no targeted semantic improvement and increased cost; broader regression testing was not triggered. |
| [Turn taxonomy](fixtures/turn-taxonomy-gold/RESULTS-v1.md) | Does a second classification stage improve outcome distinctions? | 66 fixtures × three repetitions: 396 calls, 198 valid pairs, 65.2% classification accuracy. | Rejected despite stability and better interaction-mode/input-presence scores; sequence-dependent gold/input mismatch also needs correction. |

[Research documentation](docs/RESEARCH.md) preserves treatment histories, protocols, hashes, acceptance criteria, negative results and limitations. Many raw benchmark artifacts remain local-only under ignored `runs/`; committed summaries and fixtures are available, but a fresh checkout cannot reproduce every historical analysis unaided.

## Quick start

Use Python **3.11+** with SQLite FTS5. The Python package has no third-party runtime dependencies. From a repository checkout:

```sh
python3 -m pip install -e .
scripts/bootstrap_remglk.sh
omlx start
hegel-play path/to/game.z8
```

The interpreter bootstrap downloads and builds pinned dependencies; it requires Git, curl, make, C/C++ compilers, tar, shasum and install. The documented native build was exercised on macOS ARM; other platforms are not established by that evidence.

Install and configure oMLX separately for this example, with the model named in [hegelplayer.toml](hegelplayer.toml) available to its server. The checked configuration uses `http://127.0.0.1:8000/v1`, managed loading, and `gemma-4-26B-A4B-it-qat-4bit`. Model-server/hardware requirements are separate from interpreter requirements. For another compatible local server, set `model.backend = "openai-compatible"`, `managed = false`, its `base_url` and `model_id`; remove model-specific request fields when inappropriate. See [model configuration](docs/USAGE.md#requirements-and-alternative-models).

Provide a story file obtained from its author, publisher, or an archive under its distribution terms. Supported extensions are `.z1`–`.z8` and `.zblorb` (Bocfel), `.ulx` and `.gblorb` (Glulxe). Ambiguous generic `.blorb` is rejected. Story binaries are not supplied.

## Basic usage

```sh
# Compare a three-stage decision architecture with the default one-shot mode.
hegel-play path/to/game.z8 --decision-mode full_hegel
# Run critique/revise without historical retrieval.
hegel-play path/to/game.z8 --decision-mode critique_revise --no-retrieval
# Run unattended for at most 20 submitted inputs.
hegel-play path/to/game.z8 --no-checkpoint --max-turns 20
```

At checkpoints, Enter accepts the proposal; plain text overrides line input, and `[SPACE]` or `[q]` supplies a key. A human `quit` override ends the run. [Advanced usage](docs/USAGE.md) covers budgets, intake experiments, transport smokes, and generation settings. These gameplay examples select treatments; controlled comparisons also require matched configuration and seeds.

## Artifacts and trust boundaries

Each `runs/<run-id>/` retains raw `transcript.txt`, canonical `events.jsonl`, `manifest.json` with configuration/provenance, and exact prompts/schemas. `retrieval.sqlite`, `mechanics.md`, and event-derived metrics are reconstructible aids. Annotation events preserve what the model said; their contents do not become authoritative observations. [Artifact details and commands](docs/ARCHITECTURE.md#run-artifacts-and-reporting) explain reporting and reconstruction.

Game and historical text are untrusted JSON data, separate from static instructions. Responses undergo local validation before literal interpreter-input dispatch; model output is never executed as shell commands. Rejected responses and failure records are retained, and humans can review or override input. Pre-dispatch recovery is recorded; uncertain failures after dispatch terminate rather than risk duplicate input. These constraints do not establish formal security guarantees. See [trust boundaries](docs/SAFETY.md).

## Testing and limitations

Model-free unit/integration tests use fake models and interpreters:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPYCACHEPREFIX=/tmp/hegelplayer-pycache python3 -m compileall -q src tests scripts
git diff --check
```

[Development and benchmarking](docs/BENCHMARKING.md) separates these checks from interpreter smokes and model-backed experiments.

Results depend on the model, prompts, domain-specific corpora, inference software and numerical environment; exact replay is best-effort. Known errors include actor confusion, missed facts/changes, parser/world-boundary confusion, and repeat-handling mistakes. Some gold labels require evidence unavailable to the evaluated online contract. Optional Glk graphics, sound, mouse, hyperlinks, timers, file prompts and simultaneous actionable requests are unsupported; unusual layouts can leave primary prose unavailable to the ordinary player. HegelPlayer is an experimental research framework, not a validated general-purpose agent or a system intended for high-stakes decisions.

## Documentation and development context

[Architecture](docs/ARCHITECTURE.md) · [Research](docs/RESEARCH.md) · [Benchmarking](docs/BENCHMARKING.md) · [Usage](docs/USAGE.md) · [Safety](docs/SAFETY.md) · [Public-release review](docs/PUBLIC_RELEASE_REVIEW.md)

[PROJECTLOG.md](PROJECTLOG.md) preserves chronological decisions; [ANNOTATION_DOCTRINE.md](ANNOTATION_DOCTRINE.md) distinguishes adopted and deferred policies; [HANDOVER.md](HANDOVER.md) provides internal development orientation.

HegelPlayer is an independent research project developed by Jack Welch, MD, PhD, a physician-scientist with a background in experimental therapeutics, computational biology and clinical research methodology. AI-assisted software development is combined with investigator-directed architecture, experimental planning, evaluation and interpretation, emphasizing provenance, reproducibility, and the distinction between structural reliability and semantic validity.

HegelPlayer's original software and documentation are licensed under the [MIT License](LICENSE), copyright © 2026 Jack Welch. Third-party game excerpts, interpreters and models retain their own rights and terms; see [third-party notices](THIRD_PARTY_NOTICES.md).
