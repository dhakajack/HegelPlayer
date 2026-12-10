# Usage and configuration

[Overview](../README.md) · [Architecture](ARCHITECTURE.md) · [Transport reference](../REMGLK_PROTOTYPE.md)

All commands below run from the repository root. See the README for prerequisites.

## Requirements and alternative models

Python 3.11+ and SQLite FTS5 are required. The package uses the standard library; interpreter binaries and the inference server are separate installations. Run from the checkout root so the default relative configuration, prompt and executable paths resolve. Use `--config PATH`, `--prompts PATH` and `--runs-root PATH` to select other locations; executable paths in TOML are resolved from the working directory.

The bootstrap requires `git`, `curl`, `make`, `cc`, `c++`, `tar`, `shasum` and `install`, and network access to its pinned upstream sources. See [the bootstrap](../scripts/bootstrap_remglk.sh) and [native-build evidence](../REMGLK_PROTOTYPE.md#build-and-smoke-test). macOS ARM is the documented tested platform; the bootstrap currently supplies `-DOS_MAC` for Glulxe, so portable installation elsewhere has not been established.

For the checked oMLX setup, install the server separately, make the configured model available, and start it before gameplay. No model weights are distributed here. For another already-running local server, edit the existing model table (do not duplicate it):

```toml
[model]
backend = "openai-compatible"
base_url = "http://127.0.0.1:8000/v1"
model_id = "your-server-model-id"
managed = false
```

The server must support chat completions and the requested JSON-schema response format. The generic backend sends `response_format`; oMLX additionally requires its native grammar-constrained `structured_outputs` path. Compatibility is not established by accepting plain chat alone. Remove `chat_template_kwargs.enable_thinking` from both generation tables if your server/model does not support it. Inspect the response metadata and retained validation failures before assuming equivalent behavior. Model memory and hardware needs depend on the selected weights and server; the repository does not establish a universal minimum.

## Gameplay and experimental switches

Install in editable mode and update `hegelplayer.toml` if the configured Gemma model ID differs from the ID exposed by the local oMLX server:

```sh
python3 -m pip install -e .
scripts/bootstrap_remglk.sh
omlx start
hegel-play path/to/game.z8
```

Common ablations are direct CLI options:

```sh
hegel-play path/to/game.z8 --decision-mode full_hegel
hegel-play path/to/game.z8 --decision-mode critique_revise --no-retrieval
hegel-play path/to/game.z8 --no-checkpoint --max-turns 20
```

Other feature switches and budgets live in `hegelplayer.toml`. The baseline defaults keep hypotheses off and conditional candidate-change verification on. `features.hypotheses`, `features.candidate_change_verification`, `run.immediate_context_turns`, and `retrieval.use_annotations` remain explicit switches for focused comparisons.

Interface intake can be observed or enabled from the CLI:

```sh
hegel-play path/to/game.z8 --interface-intake shadow
hegel-play path/to/game.z8 --interface-intake enabled
```

The equivalent `[interface_player]` settings are `intake_adapter_mode = "off" | "shadow" | "enabled"` and `max_consecutive_operations = 12`. `events.jsonl`, `mechanics.md`, and `hegel-metrics` expose recognition, specialist decisions, deterministic continuations, and fail-open degradation separately.

Build the pinned interpreter stack and smoke-test a story without loading a model:

```sh
scripts/bootstrap_remglk.sh
PYTHONPATH=src python3 scripts/smoke_remglk.py path/to/game.z8 --input line:look
```

`.z1` through `.z8` and `.zblorb` route to Bocfel; `.ulx` and `.gblorb` route to Glulxe. Generic `.blorb` is rejected because its VM is ambiguous. There is no backend selector: configurations containing the removed `interpreter.backend`, `interpreter.dfrotz_path`, or `interpreter.quiet_period_seconds` fields fail with a migration message. Structured window updates are retained alongside the ordinary flat turn text. `features.window_context_annotation` is separately opt-in and false by default.

RemGlk's current line/character request is supplied to decision-making as an application-controlled constraint. If a model or checkpoint nevertheless returns a locally invalid or wrong-kind input, HegelPlayer records the original and a deterministic pre-dispatch replacement in `interpreter_input_recovered` and continues. Transport failures after dispatch remain fatal because automatic retry could duplicate an input in uncertain interpreter state.

Structured presentations retain exact compact outbound RemGlk JSON alongside parsed outbound events and incoming updates. Location-agreement metrics count only visible grids containing nonempty text, so an allocated but zero-height title-screen grid does not become a false mismatch.

For human review, RemGlk turns are rendered in screen order using window geometry: a conventional top grid therefore appears before its narrative buffer, followed by the current input request. Grid rows retain their order while incidental spacing is collapsed; this is a textual view, not a reconstructed screen image. Terminal rendering is bounded with an explicit truncation notice, while `mechanics.md` adds the readable view without removing the complete structured JSON or exact raw buffer output.

The bootstrap also writes `build/remglk-stack/build-manifest.json`. Run manifests use it to report Glulxe or Bocfel separately from RemGlk only when its executable hash identifies the selected binary exactly. The completed model-free dfrotz/Bocfel comparison remains as historical evidence in [fixtures/transport-differential/](../fixtures/transport-differential/); the executable comparison utility was retired with the dfrotz runtime.

The conservative intake adapter is now available for RemGlk runs and remains off by default. `shadow` records recognitions and decline reasons without affecting commands; `enabled` replaces the ordinary player only for tightly recognized interface displays. It accepts terminal consecutive numbered-choice blocks, terminal prompts that explicitly enumerate word-valued choices, literal character-key bindings, and arrow/Return menus with exactly one `alert`-styled selection. Arrow bindings may persist only while the same structural menu remains. Explicit continuation prompts use a deterministic key; unadvertised character requests use a separately labeled SPACE fallback whose semantics are not claimed to be understood. A complete terminal key prompt takes precedence over earlier instructional key mentions, while prose bindings require the explicit form `press KEY to …`. All actual choices use the unchanged v1.2 specialist with a response schema restricted to displayed controls. Incomplete evidence, specialist failure, and the consecutive-operation safety bound fail open to the ordinary player. The current 390-presentation replay and review are documented in [`fixtures/interface-player/INTAKE-ADAPTER.md`](../fixtures/interface-player/INTAKE-ADAPTER.md).

Consecutive recognized interface forms share one application objective even when a menu opens a differently structured article page. After Select/Read activates a highlighted item, an exact immediate return to the identical menu and selection withholds Select/Read for that decision only. Navigation, exit, ordinary gameplay, or any changed menu/selection clears the inhibition, so this is not a general repeat ban and does not prevent later context-dependent rereading. Each inhibition is retained as `interface_control_suppressed` evidence.

Generation settings are sent explicitly on every model request and copied into the run manifest. The checked-in Gemma configuration sends `temperature`, `max_tokens`, the structured-response contract, and `chat_template_kwargs.enable_thinking = false` for both annotation and decision roles, rather than inheriting oMLX's thinking-mode default. oMLX calls additionally use its native `structured_outputs` JSON-schema path: missing grammar support or schema-compilation failure is an HTTP error and cannot silently degrade to prompt-only JSON guidance. Native grammar acceptance does not by itself guarantee a completed valid value: a model can repeatedly choose schema-permitted whitespace until the output limit, so HegelPlayer's local parse/schema validation and bounded retry remain necessary. Any additional reproducibility-sensitive OpenAI-compatible request fields can be placed under the corresponding `[model.annotation.extra_body]` or `[model.decision.extra_body]` table, except fields HegelPlayer owns for schema enforcement. Exact replay is still best-effort because model-server version, model artifacts, and backend numerical behavior can affect generation even with identical request parameters.
