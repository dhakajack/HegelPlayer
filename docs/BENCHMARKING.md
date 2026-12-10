# Development, benchmarking and replay

[Overview](../README.md) · [Research and findings](RESEARCH.md)

## Availability and prerequisites

Commands are preserved from the original README and run from the repository root. Model-free tests require Python with SQLite FTS5, but no model server or game. Smoke tests require interpreters and a separately obtained compatible story. Model benchmarks require a compatible local inference server/model; several also require ignored retained runs or prior benchmark JSON. They are historical experiment recipes, not a clean-checkout pipeline.

Committed fixture JSON can be inspected without the original runs. Materializers may overwrite fixtures from local source artifacts; do not run them merely to inspect the published evidence. Offline rescorers need their original raw input artifacts. `RUN_DIRECTORY`, `EVENT_ID`, and angle-bracket paths below are placeholders. `.venv/bin/python` assumes a separately created virtual environment.

No inference benchmarks were rerun for this restructuring.

The implementation uses the Python standard library and `unittest`. The interpreter transport uses locally built Bocfel, Glulxe, and RemGlk binaries. oMLX is optional for managed model loading.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests scripts
git diff --check
```

The fake-model/fake-interpreter suite exercises complete runs without requiring a server. The RemGlk smoke utility needs only a story and the locally built interpreters. A complete local-model gameplay smoke additionally requires the configured oMLX server and model to be available.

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
