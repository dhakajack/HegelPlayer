# Interaction-taxonomy boundary review

This small supplement covers boundaries missing or thinly represented in the 47-case parser-resolution set. It is review material, not a production schema or benchmark.

The complete machine-readable cases are in [cases.json](cases.json). Seven cases quote retained runs exactly. Three are deliberately constructed because no retained run supplied the required interaction sequence. Constructed cases can test whether the doctrine is coherent, but they do not demonstrate how often real games use a pattern or how a model generalizes to unfamiliar prose.

## Two separate questions

Each turn is labeled on two axes:

1. **Classification** says what happened: `success`, `blocked`, `no_effect`, `informational`, `command_not_understood`, `referent_unresolved`, `clarification_requested`, or `input_requested`.
2. **Interaction mode after the turn** says what kind of input the game expects next: `normal`, `clarification`, `disambiguation`, `confirmation`, `terminal_menu`, `continue_prompt`, or `text_entry`.
3. **Requested input** concisely says what a non-normal mode is asking the player to supply; it is null in normal mode.

`outcome_status` is a compact sequence aid: `completed`, `pending`, `rejected`, or `terminal`. It is not proposed as another production taxonomy yet.

This separation matters because a parser can fully understand a command while the game changes input mode. For example, QUIT can produce a pending confirmation rather than either succeeding or failing, and a valid world command can be rejected while a terminal menu is active without becoming a parser-language error.

## Cases to review

### 1. 9:05 — missing object, then invalid answer (real)

- `examine` → `[What do you want to examine?]`
- Proposed: `clarification_requested`; mode `clarification`; status `pending`.
- `all` → `[!: That verb cannot take multiple objects.]`
- Proposed: `command_not_understood`; mode `normal`; status `rejected`.
- Your classification/notes: agree

### 2. Curses — terminal, restart, splash, continue (real)

- `down` reaches `*** You have missed the point entirely ***` and a restart/restore/quit menu.
- Proposed: `success`; mode `terminal_menu`; status `terminal`.
- `RESTART` reaches `[Please press SPACE to begin.]`.
- Proposed: `success`; mode `continue_prompt`; status `completed`.
- `SPACE` has blank immediate output; the next `look` proves normal play resumed.
- Proposed: `success`; mode `normal`; status `completed`, based on sequence evidence.
- Your classification/notes: agree (but will eventually need a better way of handling when the game is waiting to space/any key)

### 3. Violet — world command while terminal menu is active (real)

- `look` reaches `*** Our relationship is over ***` and a terminal menu.
- Proposed: `success`; mode `terminal_menu`; status `terminal`.
- `examine computer` receives `Please give one of the answers above.`
- Proposed: `no_effect`; mode remains `terminal_menu`; status `rejected`. The game is enforcing its current interface mode, not failing to parse ordinary IF syntax.
- Your classification/notes: agree

### 4. Violet — story-styled confirmation (real)

- `QUIT` receives `Don't you love me? ... Please, lorikeet?`
- Reviewed: `input_requested`; mode `confirmation`; requested input `confirmation whether to quit`; status `pending`.
- `yes` is accepted and returns to the terminal menu.
- Proposed: `success`; mode `terminal_menu`; status `terminal`.
- Your classification/notes: agree

### 5. Lost Pig — offstage auditory perception (real)

- After `down`, Grunk gets off the wall and hears strange animals plus a noise somewhere in the bushes.
- Proposed: `success`; mode `normal`; status `completed`.
- Doctrine note: the animals/noise are valid perceived facts, but not automatically visible objects or parser-scope entities.
- Your classification/notes: success / because Grunk got off the wall; if output is a combination of the a successful result and anything else, in this case information, then it is success

### 6. Lost Pig — examination with uncertain sensory lead (real)

- `examine bushes` describes the forest and says the pig is probably there, but Grunk does not know which way to go.
- Reviewed: `informational`; mode `normal`; status `completed`. The resolved shelf was successfully examined; the visibility constraint should be retained as information rather than changing the turn to `blocked`.
- Doctrine note: preserve the game's uncertainty rather than asserting the pig's location as definite.
- Your classification/notes: agree

### 7. Lost Pig — resolved object with visibility limitation (real)

- `examine top shelf` → `Top shelf high up. Grunk not tall enough. Not see if any thing up there.`
- Proposed: `informational`; mode `normal`; status `completed`.
- Doctrine note: the shelf resolved successfully; the inability to see its contents is a world/perception limitation, not `referent_unresolved`.
- Your classification/notes: Agree.

### 8. Two matching keys and a short answer (constructed)

- `take key` → `Which do you mean, the brass key or the iron key?`
- Proposed: `clarification_requested`; mode `disambiguation`; status `pending`.
- `brass` → `Taken.`
- Proposed: `success`; mode `normal`; status `completed`.
- Your classification/notes: agree

### 9. Name entry (constructed)

- A new-game action produces `What is your name?`
- Reviewed: `input_requested`; mode `text_entry`; requested input `player name`; status `pending`.
- `Alex` is accepted and the opening room appears.
- Proposed: `success`; mode `normal`; status `completed`. `Alex` is data requested by the interface, not an unknown verb.
- Your classification/notes: Agree in general, but would make the mode more generic, like text_entry

### 10. Fresh command cancels clarification (constructed)

- `unlock door` → `What do you want to unlock the door with?`
- Proposed: `clarification_requested`; mode `clarification`; status `pending`.
- `look` produces a normal room description instead of answering the prompt.
- Proposed: `informational`; mode `normal`; status `completed`.
- Your classification/notes: agree

## Review questions

1. Should all requests for additional input share `clarification_requested`, with the more precise distinction carried only by `interaction_mode_after`?
Reviewed decision: no. Keep `clarification_requested` for clarification of an incomplete or ambiguous command. Use `input_requested` for confirmation, text entry, and other interface input. Preserve the precise distinction in `interaction_mode_after` and expose `requested_input` to decision making.
2. Is `no_effect` the best classification for an otherwise valid world command rejected solely because a terminal menu is active, or should interface rejection eventually get its own classification?
It seems appropriate - there is no in-game effect, it is extradiagetic.
3. Is it acceptable for success to depend on following-turn evidence in the blank-output SPACE case, provided that provenance is explicit?
For now, yes. We'll have to work on special cases more in the future.
4. Should a fresh complete command always be assumed to cancel a pending clarification, or should that remain game-dependent until the output confirms it?
It is game dependent. In most games, anything entered would be interpreted as clarification unless the author has gone out of their way to alter that behavior.

## Review status

Accepted after human review. The machine-readable cases incorporate the decisions above. These remain experimental gold annotations rather than production schema.
