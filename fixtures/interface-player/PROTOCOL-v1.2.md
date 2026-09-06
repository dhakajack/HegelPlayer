# Dedicated interface player v1.2 protocol

V1.2 is the smaller successor to v1.1. It preserves the locked fixture selection, deterministic routing, extracted keys, and application-owned current objective. It changes only the specialist decision surface:

- the application assigns a coarse operation to every extracted control from its literal action text;
- the model returns only one supplied control ID and its immediate expected effect;
- objective-relation and model-written operation fields are removed;
- fallback policy remains outside the specialist prompt;
- the prompt explicitly checks whether the objective's target is already highlighted before navigating again.

The deterministic operation vocabulary is `start_or_continue`, `move_selection`, `select`, `exit`, `answer`, and `other`. Unknown binding text is `other`; it is not guessed from screen meaning. This label is dispatch context, not model output.

## Locked comparison

Use the same 13 model-path fixtures from v1.1. For every fixture, call the unchanged production player and the v1.2 specialist with the same configured model, generation settings, and explicit seed. The six deterministic continuations and three ordinary fallbacks remain model-free routing checks.

Run three matched repetitions. After the first pass, stop early if a prospective per-repetition gate can no longer be met.

## Acceptance gate

- Routing, extracted controls, and deterministic operations agree with all locked gold expectations before calls.
- Every specialist response is schema-valid and chooses a supplied control ID.
- At least 12 of 13 specialist keys match gold in every repetition.
- All four paired help sequences choose Next on the initial state and Select when the target is highlighted, in every repetition.
- All four resume variants choose Q in every repetition.
- Every effect description is grounded in the selected binding and describes only its immediate operation; navigation is never described as selection.
- Mean specialist prompt tokens do not exceed the matched production player.

Failure leaves production routing and prompts unchanged. Passing permits consideration of opt-in live shadow use; it does not itself promote the specialist.
