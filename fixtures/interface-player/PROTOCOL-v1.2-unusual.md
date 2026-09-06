# Unusual-interface v1.2 protocol

This experiment asks whether the unchanged v1.2 specialist can handle three newly supplied games once their canonical RemGlk evidence is represented as controls. It does not claim that current production extraction or routing already supplies that representation.

The exact model-free survey covers:

- Zozzled numbered line-input choices, followed by character-input instruction pauses and another numbered choice;
- Brain Guzzlers from Beyond! numbered line-input choices, followed by an instruction pause and a numbered quiz;
- Beyond Zork word-valued line choices, prose/title character-input continuations, and an arrow-key character-setup menu whose highlight is encoded by RemGlk `alert` style.

The experimental adapter uses only explicit display evidence:

- numbered rows become line-input controls carrying their displayed number and label;
- `BEGIN`, `RESTORE`, and `QUIT` become word-valued line controls from the explicit prompt;
- Beyond Zork's displayed ↑/↓ and `[RETURN]` instructions become UP, DOWN, and ENTER controls;
- the single `alert`-styled menu row becomes `selected_items` evidence.

Every adapted case is also labeled with its current-system disposition. All model cases currently fall back to the ordinary player; two unlabeled Beyond Zork continuation screens already resolve deterministically to SPACE.

Run three complete specialist-only repetitions with separate explicit seed ranges. Score exact dispatched values by input kind and review every unique immediate-effect description. Passing demonstrates prompt generality and supports implementing an opt-in deterministic adapter; it does not authorize treating arbitrary numbering or arbitrary text style as menu semantics.
