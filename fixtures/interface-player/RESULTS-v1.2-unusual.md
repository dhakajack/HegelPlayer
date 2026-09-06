# Unusual-interface evaluation of interface player v1.2

Date: 2026-09-06  
Decision: **unchanged prompt passes; deterministic representation is the missing layer**

## Reconnaissance

The three newly dated games materially broaden the interface sample.

Zozzled and Brain Guzzlers from Beyond! begin in line-input choice mode. Their options are numbered in narrative buffer prose, and the player submits a number followed by Return. Both then switch to an unlabeled character-input instruction page before continuing. Later numbered choices include story actions and a personality quiz, not merely help topics.

Beyond Zork begins with a line-input terminal question, then an explicit `BEGIN`/`RESTORE`/`QUIT` prompt, two character-input continuation screens, and a full-screen character-setup menu. That menu says to use ↑ and ↓ and `[RETURN]`; its current highlight is not present in flattened text. RemGlk preserves it as an `alert`-styled span on exactly one grid row, and the style moves when DOWN is submitted.

Current v1.2 handles the two unlabeled continuation screens deterministically with SPACE. It does not route any of the 21 decision fixtures to the specialist: line input is outside its boundary, numbered and word-valued choices are not extracted, arrow wording is not recognized, and `selected_items` does not inspect style spans.

## Experimental adapter

A locked adapter represented only explicit canonical evidence. It produced direct numbered line controls for Zozzled and Brain Guzzlers, explicit word-valued line controls for Beyond Zork, UP/DOWN/ENTER controls from Beyond Zork's instructions, and the single `alert`-styled row as the current selection. The interface prompt and response schema were unchanged.

The 21 fixtures included ten line-choice decisions and eleven styled-arrow decisions. They tested both choices in the two opening prompts, story and quiz choices, Beyond Zork begin/restore, selection of all five character-setup rows, one-step navigation between every adjacent pair, and navigation toward targets several rows away.

## Results

All three repetitions were identical at the dispatch level:

| Measure | Result |
| --- | --- |
| Valid constrained responses | 63/63 |
| Correct dispatched values | 63/63 |
| Numbered/word line choices | 30/30 |
| Styled arrow-menu decisions | 33/33 |

Mean prompt use was 1,203.4 tokens and mean completion use was 29.2 tokens. The 63 calls used 75,813 prompt tokens, 1,842 completion tokens, and 153.09 measured call-seconds.

Sixty-two of 63 immediate-effect descriptions correctly characterized the selected operation. In one Beyond Zork `RESTORE` response, the model chose the correct RESTORE control but incorrectly said the highlight would move to the next item. The effect field is diagnostic and does not control dispatch, but this remains a real semantic error.

## Interpretation

The result is stronger than the earlier library-derived menu sample. The unchanged prompt handled:

- line submissions rather than single keys;
- controls that directly name choices rather than moving a highlight;
- numeric story and quiz choices;
- a visually selected row represented through style metadata;
- explicit arrow navigation;
- repeated DOWN operations whose validity depends on a changing selected row;
- targets multiple rows away, while still choosing only one immediate operation.

The current limitation is therefore chiefly deterministic intake, not specialist reasoning. It would be unsafe, however, to promote the experimental rules literally. A numbered list in prose is not always a menu, `alert` style is not universally a selection marker, and `[RETURN] to continue` can mean either select the highlighted row or advance a non-menu screen.

## Recommendation

Implement the next step as an opt-in adapter with narrow structural gates:

1. Recognize numbered line choices only when the current line-input presentation contains a compact choice block and other interface evidence.
2. Recognize explicit word choices only from imperative prompts that enumerate the permitted submissions.
3. Preserve row-level RemGlk style runs in deterministic projection metadata without reconstructing graphical layout.
4. Treat a distinguished styled row as a selection candidate only in a character-input epoch with explicit navigation/select instructions and a coherent menu-row block.
5. Parse arrow and Return bindings with source provenance and attach the required input kind to every control.
6. Keep incomplete or weakly supported cases on the ordinary-player path and record why adaptation was declined.

Before live authority, replay the adapter against all prior presentation fixtures as a false-positive regression test, then run it opt-in through the complete startup sequences of these three games. The prompt does not need revision based on this evidence.
