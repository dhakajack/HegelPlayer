# Actor-identity annotation prompt v1 result

Prompt v1 tested one isolated addition to the exact production annotation prompt. The addition defines `npcs` as non-player game-world characters, excludes the controlled player character even when named in third-person narration, and warns that a capitalized or addressed name is not automatically an NPC.

The benchmark selected the seven existing `actor_role` fixtures from `fixtures/annotation-context-gold/` and compared the unchanged prior-location production control with the treatment over three matched temperature-zero repetitions. One missing gold assertion was repaired before the run: `lostpig-013-east-fountain-room` now forbids Grunk in `npcs`, consistent with its existing `actor_role` category and the accepted player-character doctrine. Production remained unchanged.

## Result

- All 42 calls were structurally valid.
- No fixture varied across the three repetitions in either arm.
- Required-NPC accuracy was unchanged at 33.3%.
- Forbidden-NPC accuracy was unchanged at 28.6%.
- The treatment still labeled Hadley as an NPC when a caller addressed the player by that name.
- The treatment still labeled Grunk as an NPC in the same four Lost Pig fixtures as the control and still omitted the pig from the same two offstage-reference fixtures.
- Mean prompt tokens rose from 1,255.6 to 1,322.6; mean completion tokens rose from 104.4 to 126.4; mean latency rose from 4.81 to 5.63 seconds.

The addition changed several non-target fields. On this small slice, all-assertion accuracy rose from 55.2% to 67.2%, including gains in location, observations/facts, one forbidden-object check, and one outcome. Those incidental changes do not rescue the treatment: its predeclared purpose was actor identity, and it made zero actor/NPC corrections while increasing cost. A broader regression run was therefore not triggered.

Prompt addition SHA-256: `1899ab355c7f7671b3a924e0447a5e92259c50416845fb0bcdc825639179c85e`.

Combined treatment prompt SHA-256: `90730a3cf9c5cfb47bb1b671e6825489a15e4d9b4821c76cbd7b3bcd121fd77e`.

Retained ignored artifact: `runs/annotation-actor-identity-targeted-v1.json`.

## Decision

Reject prompt v1. Do not change the production prompt or schema. The model did not operationalize the abstract player/NPC distinction even when it was the only new instruction, so another wording-only iteration should first be motivated by a more concrete, balanced evidence formulation or a better-defined actor fixture set.
