# HegelPlayer

HegelPlayer is a greenfield, transcript-first local-model player for parser-based interactive fiction. It keeps raw game turns as the source of truth and treats annotations, hypotheses, and lexical retrieval as lossy, replaceable decision aids.

The initial baseline supports one-shot, critique/revise, and Full Hegel decision modes over one loaded OpenAI-compatible local model. A tmux-backed `dfrotz` session is the first interpreter implementation. Model output can only become validated literal interpreter input; it is never executed by a shell.

## Status

The first implementation is under construction. Per-run reflection is deliberately omitted: planned reflection will primarily compare evidence across runs rather than create a mandatory retrospective for each run.

## Intended usage

Install in editable mode and update `hegelplayer.toml` with a model ID exposed by the local oMLX server:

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

Run data is written under `runs/<run-id>/`:

```text
manifest.json       reproducibility metadata and final run status
events.jsonl        canonical append-only typed event log
transcript.txt      human-readable raw command/output transcript
retrieval.sqlite    rebuildable FTS5 index
```

Story files and local run data are ignored by Git.

## Principles

- Raw game text is authoritative and always treated as untrusted data.
- Immediate context includes the current output and two preceding exchanges by default.
- Older context is selected through bounded SQLite FTS5 retrieval.
- Hypotheses are lightweight, evidence-linked memory aids rather than world state.
- One model remains loaded and performs logical roles through versioned prompts.
- Failed and interrupted runs are retained.
- Prompt and feature changes are recorded so architectural effects can be compared.

## Development

The implementation uses the Python standard library and `unittest`. External runtime requirements are `tmux`, `dfrotz`, and optionally oMLX for managed model loading.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
git diff --check
```

