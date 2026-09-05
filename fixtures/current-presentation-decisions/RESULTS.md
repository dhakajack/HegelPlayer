# Current presentation player-context evaluation v1

Date: 2026-09-05  
Decision: **failed; remain opt-in and default-off**

## Protocol

The locked corpus contains 48 paired decisions: ten exact recorded contexts from each of Bronze, Violet, Hoosegow, and Stew, plus eight help/interface states from the six-game RemGlk survey. Control calls received the existing player context. Treatment calls added exact current non-buffer rows, deterministic routing and counter fields, provenance, and precedence guidance. Both arms used the unchanged one-shot prompt, schema, model, generation settings, and a matched seed.

The initial 48 pairs were run once. All 26 pairs whose commands differed were then repeated twice with new matched seeds. The three JSON artifacts retain every response, token count, duration, and seed. Output was checkpointed after every pair.

## Results

- All 200 calls were structurally valid: 48/48 initial pairs and 26/26 pairs in each repeat.
- The treatment changed 26/48 initial commands. It changed 23/26 and 25/26 of that subset in the two repeats; 23 fixtures differed in all three comparisons and 25 differed in at least two.
- Initial mean prompt use rose from 3,011.0 to 3,386.0 tokens, an increase of 375.0 tokens (12.5%). Repeat-subset overhead was 384.3 tokens. This is large relative to the projection's mean 40.5 displayed characters because the structured envelope carries window, routing, provenance, and guidance fields.
- The display-text budget passed. No fixture exceeded 275 of the allowed 1,000 characters and none was truncated.
- Across all calls, the experiment used 629,956 prompt tokens, 10,311 completion tokens, and 1,850.46 measured call-seconds. Arm latency is not interpreted causally because each pair ran control first and model warm-up affected the initial pass.

## Changed-command review

There were real benefits:

- Violet turn 18 used the displayed `(last try: word processor not open)` hint to replace the repeatedly ineffective `write` with `open word processor` in all three treatments.
- Hoosegow's split help screen used `SPACE` to select the highlighted `How do it work?` topic in all three treatments; controls either sent a line or an unrelated key.
- The initial Bronze turn 30 treatment used the displayed east exit, and the initial Savoir-Faire treatment used displayed `Q = resume game`. Those gains did not persist across both repeats.

The broad treatment also caused material regressions or unsupported interpretations:

- Bronze turns 12 and 24 selected `north` and `up` in all three treatments even though the displayed exits were east and down. Turn 6 treatments repeated or paraphrased the just-issued `look` instead of advancing the investigation.
- Violet's opening had no non-buffer rows, but the treatment's empty structural envelope changed the decision in all three comparisons and still produced a line command for a character-input request.
- The one-word `violet` grid caused stable but presentation-ungrounded command changes across several turns. Its useful two-row failure hint and its uninformative one-row title are too different to expose unconditionally through the same treatment.
- Anchor treatments consistently claimed `SPACE` would return to the game, while the display said `BACKSPACE` returns and the allowed key contract cannot express BACKSPACE. On Stew, `ENTER` selects the highlighted topic rather than exiting help as one treatment claimed.
- Compact Hoosegow and Stew location/score rows repeatedly changed otherwise plausible commands even when they added no decision-relevant fact beyond buffer prose.

The structured evidence arrays themselves contained no unsupported factual citation in the initial treatment. The failures were selected inputs and their stated intent/expected interpretation. Existing deterministic input recovery would prevent some wrong-kind dispatches, but that does not make the underlying decision acceptable for this gate.

## Gate decision and follow-up

Budget compliance and structured validity passed, and at least three initial decisions showed grounded benefits across multiple games. The treatment nevertheless fails the required zero wrong-kind/unsupported-interpretation and zero material-regression conditions. `presentation.player_context_mode` therefore stays `off` in checked configuration; no historical or retrieval presentation is added.

One implementation correction follows directly from the test: live context now omits `current_presentation` entirely when no non-buffer row survives projection. The locked v1 corpus remains unchanged as the exact evaluated treatment.

A future comparison should be smaller, not another broad presentation prompt: expose exact controls during structurally routed interface epochs, and expose gameplay rows only when a deterministic change filter finds novel text beyond a stable title/location/counter baseline. Use a much smaller envelope and add BACKSPACE to the character-input contract before retesting Anchor-like menus. Do not promote unconditional current grids.
