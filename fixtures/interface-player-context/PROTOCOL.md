# Compact interface player-context experiment v1

## Question

Does a compact exact projection of current non-buffer rows improve decisions during structurally routed interface epochs without the regressions caused by unconditional gameplay-grid exposure?

## Treatment

Both arms use the exact production `prompts/one-shot-v1.system.txt` player prompt and a response schema constrained to the application-generated current input kind. Control receives the ordinary player context. Treatment adds `current_interface_display` only when deterministic Stage 2 routing selects `interface_lane` and at least one nonempty non-buffer row exists. The production prompt does not define the new field, so the comparison tests whether the compact, descriptively named data is useful without prompt coaching.

The field contains only screen-ordered `{window_id, row_id, text}` records, included character count, truncation, and omitted-row count. It has a 600-character text budget. It carries no hash, geometry, counter, epoch, role, menu label, inference, or historical presentation. Complete presentations remain in the source survey.

## Locked corpus and calls

Use every locked survey exchange currently requesting character input, plus Violet's line-input inline-help exchange as a negative control. Buffer-only interfaces remain in the corpus to confirm that treatment is omitted; identical arm contexts require only one model call and reuse that response for both arms. Use the unchanged context history budget and no retrieval or hypotheses.

Make one matched control/treatment pass. Repeat changed pairs twice with new matched seeds. Review every changed command and every treatment interpretation of a displayed control.

## Gate

- Every response is structurally valid and uses the required input kind.
- Every claimed key meaning is supported by exact current buffer or projected display text.
- No treatment introduces a material regression.
- At least two repeatable, presentation-grounded improvements occur across two different games.
- Treatment adds no more than 600 displayed characters and no more than 150 mean prompt tokens over control.

Failure leaves player presentation off. Passing permits an opt-in live interface-only trial; it does not authorize gameplay status rows, history, retrieval, or model presentation annotation.
