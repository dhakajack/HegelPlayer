# Compact interface player-context evaluation v1

Date: 2026-09-06  
Decision: **failed strict gate; retain as evidence for a prompt-aware follow-up**

## Protocol

The locked corpus contains 18 decisions: every character-input exchange in the six-game menu survey plus Violet's line-input inline-help negative control. Deterministic Stage 2 routing selected 17 interface-lane fixtures. Twelve fixtures had nonempty non-buffer rows and received `current_interface_display`; six buffer-only or out-of-lane fixtures had byte-identical arm contexts and reused one response.

Both arms used the exact production `prompts/one-shot-v1.system.txt` prompt. The only treatment difference was at most 600 characters of screen-ordered exact `{window_id, row_id, text}` records. Both arms used the same application-generated input-kind constraint. The 18 initial pairs were run once, and all eight initially changed pairs were repeated twice with new matched seeds.

## Quantitative results

- All 34 evaluated pairs were valid and used the required input kind. Because identical contexts were reused, this required 62 actual model calls.
- The initial treatment changed 8/18 commands. It changed 6/8 and 7/8 of that locked subset in the repetitions.
- The 12 populated displays contained a mean 125.8 and maximum 275 displayed characters. None was truncated or exceeded the 600-character limit.
- Initial treatment overhead among the 12 nonidentical pairs averaged 156.8 prompt tokens (range 101–271), narrowly exceeding the 150-token gate. The repeat subset averaged 180.3 tokens because it overrepresents the longer displays.
- All calls together used 89,346 prompt tokens, 2,781 completion tokens, and 297.88 measured call-seconds. Latency is descriptive rather than causal because arms ran sequentially.

## Changed-command review

The exact display produced four stable, grounded corrections across two games:

- On both Anchor help states, control treated character input as ordinary play and chose `H` or north. Treatment chose the explicitly displayed `BACKSPACE` in all three passes and correctly returned to the game.
- On Savoir-Faire's menu entry, control chose `ENTER` as a gameplay action. Treatment chose the explicitly displayed `Q = resume game` in all three passes.
- On Savoir-Faire's navigated menu, control treated `n` as movement north. Treatment chose the explicitly displayed `N = next subject` in all three passes.

The unmodified player prompt did not reliably distinguish exact key assignments from menu-topic text:

- Hoosegow treatment chose `G` to learn how to play in all three passes, although the screen assigns only `N`, `P`, `Q`, and `SPACE`. Its unchanged navigation decision similarly claimed `H` selected “How do it work?” without a displayed `H` binding.
- Rover treatment twice chose `E` as an invented shortcut for Entomology, then chose `DOWN` despite the display assigning `N`, `P`, `Q`, and `ENTER`. Rover's other unchanged decision claimed an unsupported `H` shortcut.
- Stew's initial `N` was a supported next-item operation, but its stated intent overclaimed that this would itself teach the game. The second repeat used `ENTER` while Introduction—not Instructions—was selected.
- On Anchor's opening, the treatment once chose `R` while claiming it would begin the game even though the buffer explicitly says `R` restores and any other key begins. Both repeats chose `ENTER`, making this a sampling-sensitive perturbation, but it still violates the zero-regression gate.

The input-kind schema prevented line/character transport mistakes. It could not prevent a character of the correct type from having an unsupported meaning.

## Gate decision

| Requirement | Result |
| --- | --- |
| Valid response and required input kind | Pass |
| Every claimed key meaning supported by current text | **Fail** |
| No material treatment regression | **Fail** |
| Two repeatable grounded improvements across two games | Pass |
| At most 600 displayed characters | Pass |
| At most 150 mean prompt-token overhead | **Fail: 156.8** |

The compact interface treatment is not promoted to live player context and checked configuration remains off. Unlike the broad current-presentation experiment, however, this comparison isolates a useful effect: exact current controls repeatedly corrected decisions in two games, while the main failures came from interpreting unassigned topic initials as keys. This supports a small prompt-aware comparison rather than abandoning the direction.

The recommended follow-up is to shorten the envelope enough to meet the token gate and test concise guidance in the main player prompt: treat the field as exact current screen text, use explicit displayed key bindings rather than inferred topic initials, distinguish menu navigation keys from world directions, and describe only the immediate one-key effect. The candidate prompt should be reviewed before any further model calls.

