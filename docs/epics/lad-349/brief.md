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
| Goal and "done" | covered by S1-S18; Check: the plan's M2a gate — S5's crash test, S8's suite in both modes, S9's isolation test, S17's checks, S18's flip released |
| Users and how they use it | covered by S6 (the refused-agent notice, both modes), S5 (the unreachable notice), S18 (a background `lado server` on native installs; Docker users see nothing); Check: each step's manual check on both machines |
| Scope and what is out | covered by the plan's Steps and Later; Check: M2a-1…12, 11b, 14 are S2-S18; M2a-13 in Later (M2b) |
| Data and migrations | covered by S4 (schema 45 → 46), S11 and S14 (if their ids need a bump); Check: each bump's way back by `lado update <0.50.x>` on a test home |
| Secrets and credentials | covered by S2 (token before any read, socket 600 in a 700 folder), S14 (the session's recorded environment; the canaries), S16 (key rotation); Check: their negative tests |
| Update and rollback | covered by S3 (the old hook argv keeps working), S18 (`inprocess` as the way back, `lado update` with running sessions); Check: S18's manual check of an update from 0.50.x |
| Removal | covered by S18 (`lado uninstall` stops the server); M2a-13 in Later (M2b) |
| Platforms | covered by every product-code step's manual check on macOS and Linux, S7 and S18 on the Docker image, S14-S15's macOS keychain check; WSL2: open until a machine appears |
| Observability | covered by S3 (client errors to the journal), S5 and S6 (feed notices), S7 (`lado doctor`); Check: their tests |
| Tests and what only a human can check | covered by S1 (the CLIs' hook facts), S8 (both modes in CI), S9 (isolation), S17 (numbers on a Mac and Linux), and the manual checks |
| Documentation | covered by each step (docs and specs in the same pull request); S6, S16, S18 change what users see: "the docs describe what was built" in their Check |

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
