# Dedicated interface-player evaluation v1.1

Date: 2026-09-06  
Decision: **stopped after repetition one; gate failed**

## Protocol and early stop

V1.1 retained v1's 13 model fixtures and production controls. It replaced entry/continued alternatives with one application-owned current objective, removed objective text from model output, renamed the startup operation, and added explicit objective-relation values. Three matched repetitions were planned.

The first complete repetition made the per-repetition gate irrecoverably fail: 7/13 keys, 6/13 operations, and 5/13 objective relations were correct, against a required 12/13 for each. Mean specialist prompt use also exceeded production. The remaining two repetitions could not change that failed repetition and were not run, saving 52 model calls.

All 13 completed pairs were structurally valid, and every specialist control ID translated to one supplied key. The run used 40,241 prompt tokens, 1,144 completion tokens, and 125.65 measured call-seconds.

## Findings

Application-owned objective text corrected the first navigation step. Savoir-Faire, Hoosegow, Stew, and Rover all selected `N` with `move_selection` and `advances_objective` when the desired instructions were one item beyond the current highlight.

The same treatment then over-applied navigation. On all four second states, where the desired item was now highlighted, it selected `N` again rather than the displayed Select/Read control. This was systematic despite exact `selected_items`, the persisted objective, and `last_operation: move_selection` being present.

The new no-progress branch also confused resume handling:

- Savoir-Faire and Stew selected `Q`/exit but labeled it `no_available_progress`, even though leaving the interface directly completed the objective.
- Hoosegow and Rover labeled the state `no_available_progress` and chose `N` rather than `Q`.
- The fallback wording preferred controls literally labeled as returning or resuming. Hoosegow and Rover instead label Q as `Quit Menu`; that is an interface exit, but does not literally use the preferred wording. This made the clarification narrower than intended.

Anchor still selected the correct `SPACE` and predicted that the game would begin, but classified the operation as `select`, so renaming `continue` alone did not resolve that field.

Mean specialist prompt use rose to 1,594.3 tokens versus 1,501.2 for production, an increase of 93.2 tokens. V1 had been 35.5 tokens cheaper than production. The objective-relation machinery therefore added cost while lowering accuracy.

## Gate decision

| Requirement | Result |
| --- | --- |
| Valid response and supplied-control translation | Pass |
| At least 12/13 keys, operations, and relations | **Fail: 7/13, 6/13, 5/13** |
| Four complete Next-then-Select sequences | **Fail: 0/4 complete** |
| Four Q/exit/completes_objective resume variants | **Fail: 0/4 complete triplets** |
| Navigation effects do not claim selection | Pass |
| Specialist no more costly than production | **Fail: +93.2 tokens** |

V1.1 is rejected and production remains unchanged. The useful component is application ownership of the objective: it fixed all four initial navigation choices. The unsuccessful component is asking the model to classify operation and objective relation in addition to selecting a control.

If the specialist is refined again, prefer a smaller contract rather than more prose. Retain the fixed current objective, deterministically attach a coarse operation to extracted controls (`Next/Previous`, `Select/Read`, `Quit/Resume/Back`, `Begin/Continue`), and ask the model only to select one control ID and predict its immediate effect. Explicitly require checking whether the current selected item already fulfills the objective before moving again. Keep fallback policy outside the model prompt. This recommendation requires review before another experiment.

