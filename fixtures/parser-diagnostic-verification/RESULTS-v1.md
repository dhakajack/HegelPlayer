# Template-independent conditional parser diagnostic v1

This experiment retained the exact production annotation control and exact production candidate-change verifier. After candidate verification, it invoked a new parser diagnostic on every commanded turn with zero effective supported state changes. The application trigger inspected no raw-output words and used no parser-message templates.

The diagnostic received the previous raw turn for pending-input provenance, numbered current-output lines, and the first annotation's evidence fields as explicitly untrusted proposals. It returned factorized action and referent resolution, a binary parser verdict, a conservative failure subtype, and current-output line IDs. Production remained unchanged.

## Result

- The trigger selected 33/47 turns, or 70.2%.
- It covered all 18 gold parser failures.
- All 33 diagnostic calls were structurally and semantically valid.
- Promotion-only integration corrected Bronze `listen carefully` and introduced no false parser promotions.
- Binary accuracy rose from 45/47 (95.7%) to 46/47 (97.9%); parser-failure recall rose from 16/18 to 17/18 while precision remained 100%.
- The diagnostic still missed Violet `read message on white rubber square`.
- Symmetric authority was harmful: it incorrectly demoted three existing parser errors and fell to 43/47 (91.5%). Any viable integration must therefore be asymmetric and preserve existing parser-error annotations.
- Failure-subtype accuracy on the 18 reviewed parser cases was 13/18 (72.2%): 7/8 `command_not_understood`, 5/9 `referent_unresolved`, and 1/1 `clarification_requested`.

The diagnostic averaged 961.3 prompt tokens, 72.2 completion tokens, and 4.85 seconds. Amortized over all 47 turns, it adds about 675 prompt tokens, 50.6 completion tokens, and 3.41 seconds per turn. Relative to annotation alone, that is approximately +54% prompt tokens, +58% completion tokens, and +84% latency. Including the already-production candidate verifier, the parser call would increase the observed annotation-related pipeline by roughly 39% prompt tokens, 42% completion tokens, and 59% latency on this corpus.

The retained artifact is `runs/conditional-parser-diagnostic-v1.json`. Diagnostic prompt SHA-256: `35ee693295bfa0f5f808aaba9df92d7a449b1dde676704e676e4f4818567adac`.

## Decision

The treatment is promising but not approved for production. It demonstrates that a template-independent trigger plus conservative promotion can improve parser recall without a false promotion in this repetition, and its subtype output is materially better than the rejected rich taxonomy resolver. The gain is only one corrected turn, the other known miss remains, and the call rate and latency are substantial. A matched multi-repeat confirmation should be required before integration. Demotion of existing parser errors and authoritative subtype migration remain rejected.

The first execution completed its model calls but hit an offline metrics-helper mismatch before writing the artifact. The harness now checkpoints every completed turn and supports resume; the retained result comes from the clean checkpointed rerun.
