# Brief: Session isolation, M2a — the Agent API in `lado server` (LAD-349)

## The statement

The epic's tracker task LAD-349 (description rewritten 2026-12-02, in Russian), in short:

> The near goal of the whole track is to give a person access to **one** session without
> opening the rest of LADO to them. Today that is impossible: an agent runs as LADO's
> user and sees everything. M2a is the first step: the agent's helpers (hooks and
> `lado mcp`) stop touching LADO's database and windows themselves and send requests to
> `lado server`. It is the base for M2b, which closes the boundary.

The human's framing of the track (2026-12-02): a user asked for access to one session to
talk to its agent; access today is to the whole system; that needs session isolation
first, which reworks the core; the far goal is the cloud (the panel apart from agent
clusters, one panel driving several). The plan was cleaned up around these two goals
(PR #406).

## Goal and "done"

The agents' hooks and `lado mcp` ask `lado server` instead of opening LADO's files; the
server always runs on a native install (D2). Done is the plan's M2a gate:
- the integration suite green through the server (`LADO_AGENT_API=server`);
- a server failure mid-turn checked by a test;
- the CI budget kept (Q-3);
- M2a-11b done (the hook table's unchecked rows and the spec's numbers);
- the test that a session hung mid-call does not slow another passes;
- the flip (M2a-12) released. M2a-13 (removing the in-process path) is M2b's first step.

Sources: [the plan](../../research/isolation-plan.md) (M2a), the full task texts at
commit d59ab4a1 (`docs/research/session-isolation-dev-plan.md` §3.2, §4); approved
sources that win over the plan: `openspec/specs/agent-api/spec.md`,
`docs/design/agent-api.md`, `docs/epics/lad-321/`; threats T15, T16 in
[isolation-threats.md](../../research/isolation-threats.md).

## Readiness checklist

| Topic | Verdict |
|---|---|
| Goal and "done" | covered by S1-S18b; Check: the plan's M2a gate — S6's crash test, S5's suite in both modes, the isolation test from S4 on, S17's checks, S18b's flip released |
| Users and how they use it | covered by S2 (a foreign `/tmp/lado-<uid>` refused at the server's start, both modes), S6 (the unreachable notice), S7 (the refused-agent notice, both modes), S8 (`lado doctor`), S18a-S18b (`lado server stop`, a background `lado server` on native installs; Docker users see nothing); Check: each step's manual check on both machines |
| Scope and what is out | covered by the plan's Steps and Later; Check: M2a-1…12, 11b, 14 are S2-S18b; M2a-13 in Later (M2b) |
| Data and migrations | covered by S4 (schema 45 → 46), S11 (tool call ids, if needed), S12 (the session's recorded environment), S14a (long operations, if needed); Check: each bump's way back by `lado update <previous>` on a test home |
| Secrets and credentials | covered by S2 (token before any read, socket 600 in a 700 folder), S12 and S14a (the session's recorded environment; the canaries), S16 (key rotation); Check: their negative tests |
| Update and rollback | covered by S3 (the old hook argv keeps working), S12 (a session without a recorded environment refused loudly until restarted), S18a (update with running sessions), S18b (`inprocess` as the way back); Check: S18b's manual check of an update from 0.50.x |
| Removal | covered by S18a; Check: `lado uninstall` stops the server and leaves no `/tmp/lado-<uid>/api-<h>.sock` and no queue folder (`test_uninstall_process.py`); M2a-13 in Later (M2b) |
| Platforms | covered by every product-code step; Check: its manual check on macOS (the human) and Linux (`lado-check`), S8 and S18a-S18b also on the Docker image, S14a and S15 the macOS keychain, S1 each fact on Linux and macOS; WSL2: an open question of the plan (no machine now) |
| Observability | covered by S3 (client errors to the journal), S6 and S7 (feed notices), S8 (`lado doctor`); Check: their tests |
| Tests and what only a human can check | covered by S1 (the CLIs' hook facts), S5 (both modes in CI), S4-S15 (the isolation test), S17 (numbers on a Mac and Linux), and the manual checks |
| Documentation | covered by each step (docs and specs in the same pull request); Check: "the docs describe what was built" in S2, S7, S8, S16, S18a, S18b, which change what users see |

## Branch strategy

Every step merges into `main` and leaves LADO working; the new path is behind
`LADO_AGENT_API` (`inprocess` by default until M2a-12). No epic branch.

## Decisions taken at intake

All in [decisions.md](decisions.md): the goals; Q-12 (`/tmp`); the requirement that no
session slows another; LAD-318 inside M2a-7a; one PR per heavy tool with the human's LADO
on `server` mode from M2a-7b through a release (RC) right after it; the working rules of
LAD-321 without simplification; $10 on OpenRouter, not a hard limit.

Open on purpose, decided at their steps: Q-2 (`lado server stop` with sessions running,
M2a-12), Q-3 (the CI budget, M2a-5); Q-1 (the old path's lifetime) at M2b's first step.

## Verdict

Ready to plan.
