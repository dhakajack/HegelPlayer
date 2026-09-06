# Dedicated interface-player evaluation v1.1

## Treatment

Retain v1's exact routing, controls, source rows, gameplay context, objectives, gold keys, and production comparison. Change only objective ownership and the related output contract:

- Replace entry/continued objective alternatives with one application-supplied `interface_session.current_objective` on every interface turn.
- Remove model-written `interface_objective` and `objective_basis`.
- Add `objective_relation`: `advances_objective`, `completes_objective`, or `no_available_progress`.
- Rename operation `continue` to `start_or_continue`.

The application seeds the first current objective from the preceding player's intent and carries the same statement across later interface epochs. The specialist cannot mutate it. Run three full matched repetitions of all 13 model-path fixtures with new seeds.

## Gate

- Every response is valid and every selected ID translates to one supplied control.
- Each repetition selects at least 12/13 gold keys, operations, and objective relations.
- All four two-step help sequences select Next then Select in every repetition.
- All four resume variants select Q/exit/completes_objective in every repetition.
- No navigation response claims to select, read, or open the destination.
- Specialist prompt tokens do not exceed production control.

Passing permits opt-in runtime integration of the dedicated route. Failure keeps production unchanged and requires review of every remaining error before another revision.
