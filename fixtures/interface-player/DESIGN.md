# Dedicated interface player: model-free design

## Boundary and routing

The interface player is a replacement decision path, not an annotator and not an additional call. The application selects it only when all of these deterministic conditions hold:

1. Stage 2 routes the current presentation to `interface_lane`.
2. RemGlk requests character input.
3. Current buffer and non-buffer rows yield a usable control set.

Explicit forms initially recognized are `KEY = action`, `press KEY to action`, and `any [other] key to action`. `RETURN` normalizes to the transport's `ENTER`. The extractor retains source rows and exact action wording. It does not infer topic-initial shortcuts or reconstruct graphical layout.

A character-input screen with no marked selection and no labeled controls gets one explicitly labeled protocol-continuation fallback, `SPACE`. If that is its only control, the application may dispatch it without a model call. A screen with a `>` selection marker but without both navigation and selection bindings is `partial_bindings`, not ready. This deliberately leaves Anchor's unlabeled help navigation on the ordinary fallback path while retaining its exact `BACKSPACE` evidence. Line-input interfaces and unclassified epochs also remain on the ordinary path in v1.

## Purpose and objective lifecycle

The specialist receives the preceding decision intent that entered the interface, the previous interface objective when the interface episode continues, current exact interface rows and controls, current selection markers, and bounded ordinary gameplay context. Objective priority is:

1. Continue the active interface objective when it remains applicable.
2. Use the entry decision's intent.
3. Infer the narrowest useful objective from current interface and gameplay evidence.

An interface session spans consecutive interface-lane epochs, so opening a topic or changing layout does not erase its objective. The application ends the session when gameplay routing returns, and archives rather than injects the old objective into later interfaces. Every specialist response restates the objective and one immediate operation; this becomes the next turn's continued objective.

The locked corpus tests both sides of purpose. Four retained menu sequences seek their highlighted instructions and require `Next` followed by `Select`. Four constructed variants reuse the exact entry screens but carry a continued objective to resume gameplay and therefore require `Q`. These variants test objective-dependent action on identical evidence; they are not frequency evidence.

## Contract and dispatch

The model returns an `interface_objective`, its basis, one operation, one application-supplied `selected_control_id`, and the immediate expected interface effect. The schema enum contains only current control IDs. The application converts the selected ID to its associated key, making an invented key structurally impossible.

Operations are `continue`, `move_selection`, `select`, `exit`, `answer`, or `other`. Next/Previous is one highlight movement. Select/Read acts only on the currently marked item. The interface path does not use ordinary semantic repetition rejection: repeating `N` after the highlight changes is not the same interface action state. An unchanged display after a key is instead retained as interface-local failure evidence.

## Failure behavior

- Pre-call unsupported layout: record routing, extraction result, and fallback reason, then use the ordinary player path. Do not make both calls.
- One unambiguous continuation: dispatch the deterministic control and record that the model was bypassed.
- Invalid specialist response: use the existing bounded structured-response retries with the same specialist role and dynamic schema.
- Exhausted response: prefer an explicit resume/quit/back control; otherwise prefer a reversible displayed navigation control over selection. Record the original response, chosen fallback, objective, controls, and presentation hash. Never dispatch an unrecognized key.
- Interpreter transport uncertainty after dispatch remains fatal to automatic retry, because retry could duplicate a successful key.

Production integration is deliberately absent from this stage. The locked experiment must establish control selection, one-step semantics, objective dependence, stability, and cost first.
