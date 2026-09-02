# Prospective promotion-shaped input-resolution evaluation

## Locked before diagnostic execution

This corpus was selected and gold-labeled from three retained runs before invoking either frozen diagnostic prompt on any selected turn.

Frozen treatments:

- v3 SHA-256 `379d11c14afe7f094339b652a723cfd14118366d710962f1e65c92242a3115e4`
- v4 SHA-256 `203c83db5224c5955ed56b290a6ecb0ba2228f4d077d21b61e5d35c3a6e6d4d7`

Eligibility required a submitted command, a retained production annotation other than `parser_error`, and zero effective supported state changes. Selection used command/response semantics and boundary diversity only. Exact and near-exact repeat-loop duplicates were excluded. Neither v3 nor v4 output was available during selection or gold labeling.

The locked corpus contains 45 distinct turns:

- 15 from Savoir-Faire;
- 20 from Weather; and
- 10 from Something Under the Window (`sutwin.z5`).

There are 24 gold-resolved and 21 gold-unresolved inputs. Something Under the Window is retained as a separately reported stress-test stratum because it uses focus words and narrative concepts rather than ordinary verb-object commands. Its responses nevertheless explicitly establish whether submitted input was accepted under its interaction grammar.

## Prospective acceptance criteria

- At least 98% first-attempt diagnostic validity.
- Zero false promotions among gold-resolved eligible turns.
- At least one correct promotion, because this locked corpus contains production false negatives.
- Positive net improvement over retained production annotations.
- Subtype accuracy is reported but has no acceptance authority.
- V3 and v4 are evaluated independently on the identical locked corpus; neither prompt may be revised during the test.

Promotion-only remains the sole integration policy. Existing production `parser_error` judgments are outside this corpus and remain authoritative.
