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
| Goal and "done" | missing: a step — the plan's M2a gate above, one step per task |
| Users and how they use it | missing: a step — native installs see a background `lado server` at the flip (M2a-12), a feed notice when it is unreachable or a token is refused (M2a-3b, 3c); Docker users see nothing |
| Scope and what is out | missing: a step — M2a-1…12, 11b, 14; out: M2a-13 (to M2b), M2b and later (the boundary, a socket in a container, a separate uid, session access) |
| Data and migrations | missing: a step — schema 45 → 46 in M2a-3a (event ids), tool call ids (M2a-7b) and long operations (M2a-10) unless an earlier bump carries them; the way back is `lado update <older>` with the migration's copy |
| Secrets and credentials | missing: a step — a token on every Agent API request, refused before any read of `lado.db`; the socket 600 in a 700 folder under `/tmp/lado-<uid>`; key rotation (M2a-14); the heavy tools' environment is the session's recorded one, never the server's (row 8) |
| Update and rollback | missing: a step — `LADO_AGENT_API=inprocess` is the way back; new code accepts the previous hook shape until a session restarts (plan §4.1 at d59ab4a1); the old path stays a minor release after the flip (Q-1) |
| Removal | missing: a step — `lado uninstall` stops the server (M2a-12); `lado loop` and the in-process path go in M2a-13 (M2b) |
| Platforms | missing: a step — native macOS and Linux (the human's Mac and the Linux host `lado-check` at every product-code step), LADO's Docker image (the server is its process), WSL2 as Linux (no machine now); the macOS keychain when the server starts agents (M2a-10, 11) |
| Observability | missing: a step — client errors to the server's error journal (M2a-2), the feed notices, `lado doctor`'s server check (M2a-4) |
| Tests and what only a human can check | missing: a step — integration suite in both modes (M2a-5), the gate's crash test, the session-isolation test, smoke and live per provider, M2a-11b's measurements on a Mac and Linux; a manual check on both machines per product-code step |
| Documentation | missing: a step — docs/design/agents.md, agent-api.md, ui.md, cli.md, install.md, the specs each step touches; the CHANGELOG line at the flip |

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
