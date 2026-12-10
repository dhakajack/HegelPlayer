# Annotation Doctrine and Deferred Candidates

This document keeps concise annotation rules and candidates that should remain easy to find. A candidate is not production doctrine until its status explicitly says adopted.

## Deferred inverse outcome/change invariant

**Status:** Deferred; tested but not adopted.

Exact rule:

> If `apparent_state_changes` is nonempty, `outcome` must be `success`.

Balanced retry formulation:

> Your response is internally inconsistent: it reports a state change but classifies the turn as nonsuccess. Re-read the previous location and current output. If the claimed change occurred, classify the turn as success and retain the change. If it did not occur, remove the change and select the supported outcome.

The rule is logically coherent, but the current model does not reliably determine which side of the contradiction is wrong. In the 153-turn sequential experiment, balanced feedback correctly removed some spurious descriptive changes but deleted three genuine movement changes and corrected only one genuine movement outcome. Production therefore does not enforce the inverse rule.

Reconsider this candidate after location knowledge can independently establish whether a transition occurred. Compound actions with mixed outcomes are a separate future refinement.

Experiment artifacts are normally retained under ignored `runs/` paths:

- `runs/annotation-inverse-benchmark-targeted.json`
- `runs/annotation-inverse-benchmark-balanced.json`
- `runs/annotation-inverse-benchmark-sequential-balanced.json`

The architectural history and measured results are also recorded in `PROJECTLOG.md` under “Inverse annotation invariant experiment” and “Balanced inverse-invariant feedback.”

## Reviewed turn taxonomy candidate

**Status:** Human-reviewed experimental contract; not yet production doctrine.

The reviewed outcome categories are `success`, `blocked`, `no_effect`, `informational`, `command_not_understood`, `referent_unresolved`, `clarification_requested`, `input_requested`, and `ambiguous`.

- `command_not_understood` means the verb, syntax, or complete requested construction was not understood.
- `referent_unresolved` means a required noun phrase did not resolve to a currently referable entity. It does not establish why resolution failed or that the fictional object is absent.
- `clarification_requested` means an ordinary command remains incomplete or ambiguous and the parser requests a missing argument or disambiguating choice.
- `input_requested` means the game requests interface input that is not clarification of an ordinary command, such as confirmation or free text.

Outcome and subsequent interaction mode are separate. Experimental modes are `normal`, `clarification`, `disambiguation`, `confirmation`, `menu`, `continue`, `text_entry`, `other`, and `uncertain`. A nullable `requested_input` says what the player is being asked to supply. A turn may complete an action and still enter a non-normal mode; for example, restart can succeed and then request a continuation key.

If the attempted action demonstrably completes, `success` takes precedence over additional descriptive information. Completed information-seeking actions are `informational`, including negative results and stated perception limits. Thus examining a high shelf can be informational even when seeing its contents would require elevation; an attempt to take an unreachable item would instead be blocked.

Pending clarification is game-dependent. Do not assume that a fresh-looking command cancels it: subsequent output must establish whether the input answered, cancelled, or replaced the pending request.

## Deferred production parser terminology

**Status:** Deferred; the neutral binary diagnostic passed matched evaluation, but production migration and downstream review remain pending.

Production currently retains the `parser_error` outcome. That name does not imply a parser malfunction: it includes inputs the parser correctly reports as incomplete, unsupported, or unable to resolve to current game-world entities.

The experimental parser diagnostic instead uses `input_resolution` with `resolved`, `unresolved`, and `uncertain`, plus `resolution_kind` values `none`, `action_not_understood`, `referent_unresolved`, `clarification_requested`, and `unspecified`. This language describes what happened to the submitted input without suggesting that the parser behaved incorrectly.

The neutral contract passed its initial matched binary evaluation. Do not migrate the production outcome name until its downstream effect on decision and retrieval contexts is explicitly reviewed; weak experimental subtype accuracy also argues against exposing the finer labels yet.

## Subsequent evaluation and current navigation

The matched neutral input-resolution result above was followed by a [locked prospective evaluation](fixtures/input-resolution-prospective/PROTOCOL.md). Both v3 and v4 [failed the overall zero-false-promotion gate](fixtures/input-resolution-prospective/RESULTS.md), so neither became a general promotion authority. The matched result alone does not establish prospective reliability; the existing runtime terminology remains unchanged. See [research methods and treatment history](docs/RESEARCH.md) and [the current annotation path](docs/ARCHITECTURE.md#annotation-and-hypotheses).
