# HegelPlayer Project Log

## 2026-08-23 — Greenfield architecture and repository foundation

HegelPlayer was started as a new project after read-only inspection of IFPA and IFagent. The project adopts IFPA's proven literal tmux input and OpenAI-compatible oMLX patterns, plus IFagent's atomic artifact and process-lifecycle ideas, without inheriting either project's authoritative world model, scientist loop, doctrine registry, or game-specific knowledge structure.

The architectural source of truth is the append-only raw command/output record. Sparse annotations, hypotheses, prompt contexts, and FTS5 retrieval are explicitly derived and replaceable. One configured model is kept resident across annotation and decision roles. Decision mode is an ablation variable rather than a fixed identity: one-shot, critique/revise, and thesis/antithesis/synthesis share one interface and do not recycle.

Per-run reflection was intentionally left out of the initial implementation plan at the author's request. Future reflection is expected to operate mainly across retained runs. The event model and observability data are designed to support that later work without automatically changing prompts or doctrine.

