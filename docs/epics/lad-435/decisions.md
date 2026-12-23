# Decisions: M2b, seams and hygiene (LAD-435)

Newest last. Intake asks the questions one at a time, at the human's request.

| Date | Where (step, gate) | Question | Options | Recommended (by whom) | Decided (by whom) | Taken? |
|---|---|---|---|---|---|---|
| 2026-12-23 | intake, Q1 | The epic's key and folder | A: `lad-435` (tracker key); B: a speaking name (`m2b-seams`) | A (lead) | A (human) | yes |
| 2026-12-23 | intake, Q2 | Branch strategy | A: every step merges into `main`, leaving the product working; B: an epic branch merged by a final pull request | A (lead) | A (human) | yes |
| 2026-12-23 | intake, Q3a | Sessions recorded in `inprocess` mode (or with no mode) after the mode is removed | A: resume them in `server` mode, said in the update plan and CHANGELOG's Upgrade; B: refuse to resume, with a hint | A (lead) | A without any line in the update plan or UI: the words `inprocess`/`server` mean nothing to a user; they resume silently, only CHANGELOG mentions it (human) | partly |
| 2026-12-23 | intake, Q3b | `LADO_AGENT_API` once one mode is left | The variable goes whole (code, docs, tests; the human's point, no `server` value kept either). A set variable: A: nothing, a CHANGELOG line only; B: also a line in `lado doctor`; C: refuse to start | B (lead) | A: ignored, a CHANGELOG line only (human) | no |
| 2026-12-23 | intake, Q3 (asked by the human) | Do both installs stay? | — | — | Yes: PyPI (native Linux, macOS) and Docker both stay; nothing visible changes in Docker (human confirmed the lead's answer) | — |
| 2026-12-23 | intake, Q4 | Which steps the next release (0.53.0) aims at | A: steps 1-2; B: step 1 only; C: more (C1: through step 3; C2: the whole epic as one release) | A (lead), then C2 once the human chose C | C2: no small releases, few users; 0.53.0 is the whole M2b, the in-process removal (Q-1) ships in it; an earlier release stays the human's call any time, every step leaves `main` releasable (human) | no |
| 2026-12-23 | intake, Q5 | Split step 3 (ExecutionBackend, GitWorkspace, the launch bundle, `sessions.backend`) now | A: split in the plan, about 3a-3f, ~6 pull requests; B: one step, split at design | A (lead) | A (human) | yes |
| 2026-12-23 | intake, Q6 | The three items carried from M2a's Later: take or drop | 6a the UI's git reads (finish preview, agent details) on the server's environment; 6b the UI's composer, question answers and terminal on the server's tmux socket (BACKLOG); 6c `LADO_CONTAINER=1` image-wide | take all: 6a in step 3b (`GitWorkspace`), 6b in 3a (`ExecutionBackend`), 6c as a check in step 5 or 6, fixed only if it remains (lead) | take all, as recommended (human) | yes |
