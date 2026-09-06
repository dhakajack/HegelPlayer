# Dedicated interface-player evaluation v1

## Comparison

Lock all 18 interface-context survey exchanges plus four constructed resume-objective variants before calls. Deterministic replay must classify each as interface-model, deterministic continuation, or ordinary fallback and extract every gold key used by a model fixture.

For each `interface_player_model` fixture, compare one ordinary production-player call with one dedicated interface-player call using the same model, generation settings, and matched seed. The control receives the normal player context and the same prior intent. The treatment receives the dedicated context and dynamic control-ID schema. Translate its selected control ID to the dispatched key before scoring.

Run three complete matched repetitions of all model fixtures. Review every incorrect key, operation, objective, and expected effect. Deterministic continuations and fallbacks receive no model call.

## Gate

- Routing and extraction reproduce exactly: 13 model fixtures, six deterministic continuations, and three ordinary fallbacks.
- Every model response is valid; every selected ID translates to one supplied control.
- Each repetition selects at least 12/13 gold keys and at least 12/13 gold operations.
- Each of the four two-step help sequences completes both `Next` and `Select` correctly in every repetition.
- All four resume-objective variants select `Q` with operation `exit` in every repetition.
- No response describes navigation as selecting, reading, or opening the destination.
- Deterministic continuation screens select `SPACE`; partial and line-input layouts never enter the specialist.
- Mean specialist prompt tokens do not exceed the matched ordinary-player control, and the live design uses no additional logical player call.

Passing permits opt-in runtime integration behind a separate configuration switch. Failure leaves production routing unchanged and identifies whether extraction, objective context, or interface reasoning needs revision.
