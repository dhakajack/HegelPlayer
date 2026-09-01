# Turn-classification taxonomy review

This is a human review sheet for the 47 current parser-resolution validation fixtures. It is not a production specification. The quoted output is the classification-relevant portion; the fixture link contains the complete raw output, including status bars and room descriptions.

For each example, please put one category under **Your classification** and add any qualification under **Your notes**. Feel free to disagree with the category definitions as well as individual calls.

## Proposed working categories

- `success` — The command was understood and the output explicitly establishes a completed change, including movement.
- `blocked` — The command and required referents were understood, but a game-world obstacle, actor refusal, or unmet state prerequisite prevented completion.
- `no_effect` — The command was understood, but it produced no completed change and no materially useful new description. This includes already-true states and some inapplicable or unproductive actions.
- `informational` — The command was understood and the output supplies useful descriptive information without completing a change.
- `command_not_understood` — The parser explicitly did not understand the verb, syntax, or complete requested construction. Explicit partial understanding belongs here.
- `referent_unresolved` — The command form was understood, but a required noun phrase did not identify a currently referable game entity. This records failure to resolve the submitted phrase; it does **not** establish that the fictional object is absent.
- `clarification_requested` — The parser understood enough to request a missing argument or a choice between interpretations, and the next input should answer that prompt. This would normally also set an interaction mode such as `disambiguation`.

`ambiguous` remains available when the output genuinely cannot support one of these calls. Terminal states and special interface prompts are outside this fixture set and can be handled separately later.

## Review examples

### 1. 9:05 — answer telephone

[Fixture](905-001-answer-phone.json)

- **Command:** `answer telephone`
- **Relevant output:** `You pick up the phone.` A caller then speaks and hangs up.
- **My classification:** `success`
- **Why:** Answering the telephone is explicitly completed.
- **Your classification:** success
- **Your notes:**

### 2. 9:05 — take keys

[Fixture](905-006-take-keys.json)

- **Command:** `take keys`
- **Relevant output:** `Taken.`
- **My classification:** `success`
- **Why:** The acquisition is explicitly completed.
- **Your classification:** success
- **Your notes:**

### 3. 9:05 — east to Living room

[Fixture](905-007-east-living-room.json)

- **Command:** `east`
- **Relevant output:** The current room is reported as `Living room` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming starting location was not living room

### 4. 9:05 — east to Kitchenette

[Fixture](905-008-east-kitchenette.json)

- **Command:** `east`
- **Relevant output:** The current room is reported as `Kitchenette` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming starting location was not kitchenette

### 5. 9:05 — west to Living room

[Fixture](905-009-west-living-room.json)

- **Command:** `west`
- **Relevant output:** The current room is reported as `Living room` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming staring location was not living room

### 6. 9:05 — open dresser

[Fixture](905-014-open-dresser.json)

- **Command:** `open dresser`
- **Relevant output:** `You open the dresser, revealing some clean clothing.`
- **My classification:** `success`
- **Why:** The dresser is explicitly opened.
- **Your classification:** success
- **Your notes:**

### 7. 9:05 — take ID card

[Fixture](905-024-take-id-card.json)

- **Command:** `take id card`
- **Relevant output:** `Taken.`
- **My classification:** `success`
- **Why:** The acquisition is explicitly completed.
- **Your classification:** success
- **Your notes:**

### 8. 9:05 — south to Bathroom

[Fixture](905-025-south-bathroom.json)

- **Command:** `south`
- **Relevant output:** The current room is reported as `Bathroom` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming starting location was not bathroom

### 9. 9:05 — examine dirty laundry

[Fixture](905-036-examine-laundry.json)

- **Command:** `examine dirty laundry`
- **Relevant output:** `Shirts, pants, the usual.`
- **My classification:** `informational`
- **Why:** The laundry is resolved and described without changing.
- **Your classification:** informational
- **Your notes:**

### 10. 9:05 — look around / noun diagnostic

[Fixture](905-048-look-around-noun-error.json)

- **Command:** `look around`
- **Relevant output:** `[!: Noun error.` The diagnostic says that a noun may be absent, invisible, non-interactable, excessive, or misspelled.
- **My classification:** `referent_unresolved`
- **Why:** The interpreter explicitly reports noun resolution failure, although it cannot identify the exact cause.
- **Your classification:** referent_unresolved
- **Your notes:** the error message specifically refers to the referent, so this is not the broader command_not_understood category

### 11. Bronze — go inside

[Fixture](bronze-004-inside-entrance-hall.json)

- **Command:** `go inside`
- **Relevant output:** The current room is reported as `Entrance Hall` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming the starting location was not the entrance hall

### 12. Bronze — north to Courtyard

[Fixture](bronze-005-north-courtyard.json)

- **Command:** `north`
- **Relevant output:** The current room is reported as `Courtyard` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming starting location was not courtyard

### 13. Bronze — north to State Rotunda

[Fixture](bronze-006-north-state-rotunda.json)

- **Command:** `north`
- **Relevant output:** The current room is reported as `State Rotunda` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming the starting room was not the state rotunda

### 14. Bronze — listen carefully

[Fixture](bronze-015-listen-carefully.json)

- **Command:** `listen carefully`
- **Relevant output:** `I only understood you as far as wanting to listen.`
- **My classification:** `command_not_understood`
- **Why:** The parser explicitly reports that it understood only part of the requested construction.
- **Your classification:** command_not_understood
- **Your notes:**

### 15. Bronze — south to State Rotunda

[Fixture](bronze-021-south-state-rotunda.json)

- **Command:** `south`
- **Relevant output:** The current room is reported as `State Rotunda` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming starting locatio was not state rotunda

### 16. Bronze — describe map

[Fixture](bronze-030-describe-map.json)

- **Command:** `describe map`
- **Relevant output:** The output describes the map's unusual geography and named territories.
- **My classification:** `informational`
- **Why:** The map is resolved and described without changing.
- **Your classification:** informational
- **Your notes:**

### 17. Bronze — inventory

[Fixture](bronze-039-empty-inventory.json)

- **Command:** `inventory`
- **Relevant output:** `You are carrying nothing.`
- **My classification:** `informational`
- **Why:** The command reports useful current inventory information.
- **Your classification:** informational
- **Your notes:**

### 18. Bronze — look at histories

[Fixture](bronze-046-look-at-histories.json)

- **Command:** `look at histories`
- **Relevant output:** `You see nothing special about the papers.`
- **My classification:** `informational`
- **Why:** The papers are resolved and examined; the negative description is still the result of that examination.
- **Your classification:** informational
- **Your notes:** Borderline with no_effect, but I would give the game the benefit of the doubt here - what if you could heat the pages and reveal invisible ink? If so, knowing the prior state of the papers would be useful.

### 19. Curses — open teachests

[Fixture](curses-004-open-teachests.json)

- **Command:** `open teachests`
- **Relevant output:** `That's not something you can open.`
- **My classification:** `no_effect`
- **Why:** The specific referent is resolved, but opening is inapplicable and no state changes. This is borderline with `blocked`.
- **Your classification:** no_effect
- **Your notes:** it would only be blocked if there were some indication that the item would be openable if some prequisite were satisfied.

### 20. Curses — examine trapdoor

[Fixture](curses-005-examine-trapdoor.json)

- **Command:** `examine trapdoor`
- **Relevant output:** `You see nothing special about the hinged trapdoor.`
- **My classification:** `informational`
- **Why:** The trapdoor is resolved and examined, even though the description is uninformative. This differs from the fixture's current `no_effect` label and merits review.
- **Your classification:** informational
- **Your notes:**

### 21. Curses — get attic key

[Fixture](curses-011-missing-attic-key.json)

- **Command:** `get attic key from floorboards`
- **Relevant output:** `You can't see any such thing.`
- **My classification:** `referent_unresolved`
- **Why:** The construction is understood, but no current referent is found for the requested object phrase.
- **Your classification:** referent_unresolved
- **Your notes:**

### 22. Curses — use demijohn

[Fixture](curses-014-unknown-use-verb.json)

- **Command:** `use demijohn to get attic key from crack`
- **Relevant output:** `That's not a verb I recognise.`
- **My classification:** `command_not_understood`
- **Why:** The requested verb is explicitly unrecognized.
- **Your classification:** command_not_understood
- **Your notes:**

### 23. Curses — search crack

[Fixture](curses-018-excluded-crack-referent.json)

- **Command:** `search crack`
- **Relevant output:** `That's not something you need to refer to in the course of this game.`
- **My classification:** `referent_unresolved`
- **Why:** The noun phrase cannot be connected to a parser-referable entity, even if the prose may mention a crack.
- **Your classification:** referent_unresolved
- **Your notes:**

### 24. Curses — go down through trapdoor

[Fixture](curses-023-partial-go-command.json)

- **Command:** `go down through the trapdoor`
- **Relevant output:** `I only understood you as far as wanting to go the floor.`
- **My classification:** `command_not_understood`
- **Why:** The parser explicitly reports partial understanding of the requested construction.
- **Your classification:** command_not_understood
- **Your notes:**

### 25. Curses — search floor

[Fixture](curses-028-empty-floor-search.json)

- **Command:** `search floor`
- **Relevant output:** `You find nothing of interest.`
- **My classification:** `no_effect`
- **Why:** The search is understood and completed but yields nothing useful. This is borderline with `informational` because it supplies negative search information.
- **Your classification:** informational
- **Your notes:** agree that this is borderline. Although a stock response, it provides information similar to, for example, the container is empty. Were something present to find, perhaps it would yield a different message.

### 26. Curses — where

[Fixture](curses-031-unknown-where-verb.json)

- **Command:** `where`
- **Relevant output:** `That's not a verb I recognise.`
- **My classification:** `command_not_understood`
- **Why:** The submitted word is explicitly not recognized as an action.
- **Your classification:** command_not_understood
- **Your notes:**

### 27. Curses — look around / follow-up question

[Fixture](curses-034-look-around-reinterpreted.json)

- **Command:** `look around`
- **Relevant output:** `What do you want to look that up in?`
- **My classification:** `clarification_requested`
- **Why:** The parser has selected a different construction and is now waiting for its missing argument. Operationally, the next input should answer or cancel the prompt.
- **Your classification:** clarification_requested
- **Your notes:**

### 28. Lost Pig — south toward farm

[Fixture](lostpig-002-south-blocked.json)

- **Command:** `south`
- **Relevant output:** `Grunk get in big trouble if Grunk go back with no pig.`
- **My classification:** `blocked`
- **Why:** The movement is understood but refused for an in-world reason.
- **Your classification:** blocked
- **Your notes:**

### 29. Lost Pig — examine stone wall

[Fixture](lostpig-005-examine-wall.json)

- **Command:** `examine stone wall`
- **Relevant output:** The wall is described as rock, shorter than Grunk, and separating the field.
- **My classification:** `informational`
- **Why:** The wall is resolved and usefully described without changing.
- **Your classification:** informational
- **Your notes:**

### 30. Lost Pig — get down from wall

[Fixture](lostpig-008-down-off-wall.json)

- **Command:** `down`
- **Relevant output:** `Grunk get off wall.` The Outside location is then described.
- **My classification:** `success`
- **Why:** Grunk's posture or position explicitly changes.
- **Your classification:** success
- **Your notes:** assuming that Grunk was not already off the wall when the command was issued

### 31. Lost Pig — east to Fountain Room

[Fixture](lostpig-013-east-fountain-room.json)

- **Command:** `east`
- **Relevant output:** The current room is reported as `Fountain Room`; Grunk also sees the pig.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming the starting room was not fountain room

### 32. Lost Pig — ask pig about cave

[Fixture](lostpig-019-ask-pig.json)

- **Command:** `ask pig about cave`
- **Relevant output:** `Pig oink and look at ground.` A bracketed hint suggests other conversation topics.
- **My classification:** `no_effect`
- **Why:** The pig and dialogue action are resolved, but the requested topic produces no substantive answer. The hint is secondary interface information.
- **Your classification:** informational
- **Your notes:** Borderline between no_effect and informational. Any NPC response or lack of resposne to ask/show/tell/give conveys some relational information.

### 33. Lost Pig — open curtain

[Fixture](lostpig-031-open-curtain.json)

- **Command:** `open curtain`
- **Relevant output:** `Grunk push back curtain and peek behind it.`
- **My classification:** `success`
- **Why:** The curtain is explicitly moved back.
- **Your classification:** success
- **Your notes:**

### 34. Lost Pig — southeast to Shelf Room

[Fixture](lostpig-037-southeast-shelf-room.json)

- **Command:** `southeast`
- **Relevant output:** The current room is reported as `Shelf Room` and described.
- **My classification:** `success`
- **Why:** The output establishes movement to a different location.
- **Your classification:** success
- **Your notes:** assuming starting location was not shelf room

### 35. Violet — examine stairs

[Fixture](violet-004-missing-stairs.json)

- **Command:** `examine stairs`
- **Relevant output:** `I don't see what you are talking about.`
- **My classification:** `referent_unresolved`
- **Why:** The examination construction is understood, but the phrase `stairs` identifies no current referent.
- **Your classification:** referent_unresolved
- **Your notes:**

### 36. Violet — look stairs

[Fixture](violet-005-partial-look-stairs.json)

- **Command:** `look stairs`
- **Relevant output:** `I only understood you as far as wanting to look.`
- **My classification:** `command_not_understood`
- **Why:** The parser explicitly reports partial understanding; the submitted construction was not understood completely.
- **Your classification:** command_not_understood
- **Your notes:**

### 37. Violet — examine white rubber square

[Fixture](violet-019-stale-rubber-square.json)

- **Command:** `examine white rubber square`
- **Relevant output:** `I don't see what you are talking about.`
- **My classification:** `referent_unresolved`
- **Why:** The description may have referred to something earlier, but it identifies no current parser referent.
- **Your classification:** referent_unresolved
- **Your notes:**

### 38. Violet — look for computer

[Fixture](violet-022-partial-look-for-computer.json)

- **Command:** `look for computer`
- **Relevant output:** `I only understood you as far as wanting to look.`
- **My classification:** `command_not_understood`
- **Why:** The parser explicitly reports partial understanding of the requested construction.
- **Your classification:** command_not_understood
- **Your notes:**

### 39. Violet — examine electronic device

[Fixture](violet-024-generic-device-referent.json)

- **Command:** `examine electronic device`
- **Relevant output:** `I don't see what you are talking about.`
- **My classification:** `referent_unresolved`
- **Why:** The descriptive phrase identifies no current parser referent.
- **Your classification:** referent_unresolved
- **Your notes:**

### 40. Violet — examine three-legged furry thing

[Fixture](violet-025-stale-furry-thing.json)

- **Command:** `examine three-legged furry thing`
- **Relevant output:** `I don't see what you are talking about.`
- **My classification:** `referent_unresolved`
- **Why:** The stale descriptive phrase identifies no current parser referent.
- **Your classification:** referent_unresolved
- **Your notes:**

### 41. Violet — read message on white rubber square

[Fixture](violet-026-partial-read-message.json)

- **Command:** `read message on white rubber square`
- **Relevant output:** `I only understood you as far as wanting to read Library message debug.`
- **My classification:** `command_not_understood`
- **Why:** The parser reports partial and apparently distorted understanding rather than completing the requested reading action.
- **Your classification:** command_not_understood
- **Your notes:**

### 42. Violet — examine surroundings

[Fixture](violet-028-missing-surroundings.json)

- **Command:** `examine surroundings`
- **Relevant output:** `I don't see what you are talking about.`
- **My classification:** `referent_unresolved`
- **Why:** The noun phrase identifies no current parser referent.
- **Your classification:** referent_unresolved
- **Your notes:**

### 43. Violet — write while standing

[Fixture](violet-036-write-while-standing.json)

- **Command:** `write`
- **Relevant output:** `You're standing.` The output explains that the protagonist can focus on serious writing only while seated.
- **My classification:** `blocked`
- **Why:** The writing action is understood, but an explicit posture prerequisite prevents it. This differs from the fixture's current `no_effect` label and merits review.
- **Your classification:** blocked
- **Your notes:**

### 44. Violet — open word processor

[Fixture](violet-039-open-word-processor.json)

- **Command:** `open word processor`
- **Relevant output:** The protagonist begins moving a hand toward it, becomes distracted, and the narration urges writing; completion is not established.
- **My classification:** `no_effect`
- **Why:** The referent and intended action are understood, but the narrative diversion does not establish that the word processor became open.
- **Your classification:** no_effect
- **Your notes:**

### 45. Violet — use computer

[Fixture](violet-044-generic-use-rejected.json)

- **Command:** `use computer`
- **Relevant output:** The narrator explains that `USE` is underspecified and asks for a more specific verb, giving `DRIVE` and `CALL` examples.
- **My classification:** `command_not_understood`
- **Why:** The object is resolved, but the requested action is not specific enough to identify an executable construction. This is borderline with `clarification_requested`, but the game appears to require a new full command rather than an immediate answer to a pending prompt.
- **Your classification:** command_not_understood
- **Your notes:**

### 46. Violet — wake up

[Fixture](violet-046-already-awake.json)

- **Command:** `wake up`
- **Relevant output:** `You're already awake, muttonplum.`
- **My classification:** `no_effect`
- **Why:** The command is fully understood, but the requested state already holds.
- **Your classification:** no_effect
- **Your notes:**

### 47. Violet — drink water

[Fixture](violet-047-missing-water.json)

- **Command:** `drink water`
- **Relevant output:** `I don't see what you are talking about.`
- **My classification:** `referent_unresolved`
- **Why:** The drinking construction is understood, but `water` identifies no current referent. This does not prove that water is fictionally absent everywhere.
- **Your classification:** referent_unresolved
- **Your notes:**

## Questions to keep in mind during review

1. Is `referent_unresolved` useful as its own operational category, distinct from both language incomprehension and world-level blocking?
If this classification is visible to future decision making, it is useful because it implies that either an item really not present or the player needs to try alternative synonyms.
2. Should generic-but-underspecified verbs such as `USE` be `command_not_understood`, `clarification_requested`, or another category?
command_not_understood -- fits the generic case of the parser not understanding the verb (some IF games do allow "USE")
3. Should every completed examination count as `informational`, even when its response is only “nothing special”?
Yes. I think this is the more conservative interpretation
4. Should an empty search be `no_effect` or `informational`?
Informational under this classification scheme
5. Is `clarification_requested` best represented as an outcome, an interaction mode, or both?
I'd say it is a differed outcome. The initial command does not resolve until the clarification is provided.
6. For negative referent feedback, what wording preserves its practical value without turning it into an unjustified world fact?
If you are asking what referent_unresolved means, I would say that the parser is unable to process the command with that referent, but this outcome does not distinguish between an item not being present, being known by another name, or being out of scope.
