# Trust boundaries and failure handling

[Overview](../README.md) · [Runtime recovery](ARCHITECTURE.md#turn-lifecycle) · [Transport limits](../REMGLK_PROTOTYPE.md)

These are implementation constraints, not formally verified security guarantees. Schema validity does not establish semantic correctness.

Game and historical text is serialized as JSON data in a user message, separate from static versioned system prompts that identify it as untrusted. Retrieved turns retain the same label. Strict schemas bound model responses, and rejected raw responses are preserved for diagnosis.

Ordinary interpreter inputs must be a nonblank line of at most 200 characters with no character below Unicode U+0020. The validator uses this explicit control-character check rather than a complete Unicode printability test. Single-key input accepts one ASCII letter or digit, or the named keys `SPACE`, `ENTER`, `BACKSPACE`, `UP`, `DOWN`, `LEFT`, and `RIGHT`. `BACKSPACE` maps to Glk's Delete keycode. Letter case is preserved. Model text is serialized as RemGlk protocol data and is never used as a shell command, path, SQL fragment, or executable configuration.

At a checkpoint, bracket syntax selects a human key override—for example `[q]`, `[A]`, `[SPACE]`, or `[LEFT]`. Comments are preserved exactly. Model proposal, optional comment, optional override, and actual input remain separate event fields.

Entering `quit` as the human command override ends the HegelPlayer run immediately without sending `quit` to the interpreter. Matching ignores surrounding whitespace and letter case. The run then follows normal cleanup: the interpreter and managed model are stopped, lifecycle events and final manifest status are recorded, and `mechanics.md` is generated. Accepting a model-proposed `quit` by pressing Enter is different—it remains ordinary game input.
