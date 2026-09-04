# Z-machine transport differential

Date: 2026-09-04  
Fixture: `cases.json`  
Interpreters: system dfrotz; pinned Bocfel 2.5 with RemGlk 0.3.2

This is a fixed-command promotion check, not a claim that terminal and structured renderings are byte-equivalent. Each game was started independently, then received `look`, `inventory`, `examine me`, `wait`, and `look`.

Both transports completed the opening plus all five commands in Bronze and Lost Pig: 12 comparable exchanges, with no transport failure, missing response, or unexpected termination. In 11 of 12 exchanges, the normalized RemGlk main-window text was wholly contained in dfrotz's flattened text. The expected extra dfrotz material was status-window text.

The exception was a Bronze `look` response. The room description matched, but the independently started processes selected different ambient messages: dfrotz emitted a ground-tremor message and Bocfel emitted `Your heart beats harder.` Repetitions while checking the harness varied which Bronze ambient events appeared, confirming that exact equality is not a stable criterion for these independently started game processes. There was no evidence of a lost command or malformed RemGlk exchange. The retained JSON report under `runs/transport-differential-20260904T155902Z.json` contains exact output, overlap measurements, and structured presentation data; `runs/` is intentionally ignored.

Conclusion: this small promotion-shaped comparison found no transport blocker. It also confirms that future semantic differential evaluations should compare shared response content and separately report unsolicited game events, rather than require exact text identity across independently started processes.
