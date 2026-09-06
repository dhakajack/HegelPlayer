# Expanded dedicated interface-player evaluation v1.2

Date: 2026-09-06  
Decision: **generality evidence is favorable; retain for a live opt-in design**

## Why the corpus was expanded

The original strict score treated two defensible menu interpretations as outright failures. Hoosegow uses dialectal, game-world-styled labels even in its extradiegetic help interface. Rover's `What is this?` could also reasonably be opened before `How does this work?` when the objective is broadly to learn how the game works.

The expanded evaluation therefore preserved a preferred key while prospectively marking those two cases as permitting a plausible alternative. It added exact RemGlk menu states from three more games:

- Lost Pig, targeting both `About this game` and `How to play Interactive Fiction`;
- Curses, targeting both its basic instructions and common commands;
- When in Rome 2, targeting its introduction and instructions for play.

Each new game contributed a navigate-to-next-topic decision, the resulting select-target decision, a select-current-topic variant, and an exit-interface variant. The final corpus contained 25 decisions from eight games: 23 clear expectations and two explicitly ambiguous expectations. The v1.2 prompt was unchanged.

## Results

Three full specialist-only repetitions produced 75/75 valid constrained responses:

| Measure | Result |
| --- | --- |
| Preferred-key matches | 69/75 (92%) |
| Prospectively acceptable matches | 72/75 (96%) |
| Clear-fixture preferred matches | 66/69 (95.7%) |
| Twelve newly added fixtures | 36/36 (100%) |
| Select-target decisions | 30/30 |
| Exit-interface decisions | 21/21 |
| Startup/continuation decisions | 3/3 |
| Navigate-to-target preferred keys | 15/21 |
| Navigate-to-target acceptable keys | 18/21 |

Every immediate-effect description was grounded in the selected binding. No navigation operation was said to open a topic, and no Select operation was described as merely navigating.

The three runs were unusually stable. Every new decision used the preferred key in every repetition. Rover consistently selected the currently highlighted `What is this?`, which was one of its prospectively accepted choices. Hoosegow consistently selected its initial `What the Sam Hill is this?` rather than navigating to `How do it work?`; this was not prospectively accepted, though it is plausibly useful under a broad information-seeking objective.

Across an earlier seed, Hoosegow showed the inverse failure: it navigated correctly on the initial state but moved past `How do it work?` once that topic was highlighted. Thus Hoosegow's full sequence has not succeeded under any of the four tested seeds, but the particular misunderstanding varies. This supports treating Hoosegow as a real language/target-resolution outlier rather than evidence that control dispatch is generally broken.

Mean prompt use was 1,633.0 tokens and mean completion use was 31.8 tokens. The 75 calls took 287.94 measured call-seconds. Production controls were not rerun because the prior comparison already established their baseline; this experiment measured specialist generality and seed stability.

## Interpretation and limits

The added evidence changes the practical conclusion. The specialist handled conventional and moderately varied menu labels very reliably. Its errors were concentrated entirely in the two games whose broad objectives admit neighboring, semantically overlapping topics—especially Hoosegow's stylized wording. There was no background rate of random control errors in the newly added games.

This corpus expands language and layout evidence, but not every possible interface architecture. Several games use related Inform-style Next/Previous/Select/Quit conventions. It does not cover numeric menus, cursor-only arrow navigation, hierarchical submenus, disabled choices, paginated prose without a highlight, or interfaces where selecting a topic changes the available bindings. Those should be evaluated from future naturally encountered games rather than synthesized into an apparently broad corpus.

## Recommendation

Do not abandon the dedicated interface-player branch or add more prompt wording now. The current prompt and constrained dispatch are reliable enough to justify designing an opt-in live trial, with these safeguards:

- record the objective, selected row, supplied control, immediate effect, and resulting interface state;
- allow repeated navigation when the selected row actually changes;
- regard opening a plausible adjacent help topic as recoverable exploration, not immediate failure;
- preserve the application-owned objective after opening a topic so the player can continue if the resulting text does not satisfy it;
- bound consecutive interface operations and retain an explicit displayed exit route;
- fall back to the ordinary player on incomplete bindings or unsupported interface structures.

Before production authority, run the specialist opt-in in at least one conventional menu game, Hoosegow, and a newly encountered structurally different interface. The key live question is now recovery across multiple interface turns, not single-step key selection.
