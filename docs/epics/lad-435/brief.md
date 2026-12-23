# Brief: Session isolation, M2b — seams and hygiene (LAD-435)

## The statement

The epic's tracker task LAD-435 (written 2026-12-23, in Russian), in short:

> The near goal of the track is to give a person access to **one** session without
> opening the rest of LADO to them. M1 (0.50.0) gave agents tokens; M2a (0.51.0–0.52.0)
> moved all the work of the hooks and `lado mcp` into `lado server` (LAD-349). M2b
> prepares the real boundary, "its own OS user or container per session", and the runner
> apart from the panel.
>
> **Honestly about what M2b gives.** Agents still run as LADO's user. So M2b takes away
> an agent's knowledge of where LADO's things are, not its access to them: `~/.lado`,
> `tmux -L lado` and other repositories stay reachable by their paths. Only step 2 (the
> server's git in folders an agent wrote) closes a real hole now. The rest is seams and
> hygiene the next stage cannot be built without. The docs and CHANGELOG say exactly so.
>
> What the user sees: in 0.53.0 the mode `LADO_AGENT_API=inprocess` goes (Q-1); the rest is
> almost invisible; nothing changes in Docker.

Its six steps, the items carried from M2a, the gate and the way of working are in the
task and in [the plan](../../research/isolation-plan.md), section "M2b: seams and hygiene".
The old task texts M2b-1…M2b-12 and M2a-13 are at commit d59ab4a1
(`docs/research/session-isolation-dev-plan.md` §3.3, §3.2, §4); `plan.md` brings them in,
refined against the new order, the old ids in brackets. Approved sources win over the
plan: `openspec/specs/agent-api/spec.md`, `docs/design/agent-api.md`,
`docs/epics/lad-349/` (its report and plan's "Later"); threats T13, T14 and the gap table
of the 2026-12-23 review in [isolation-threats.md](../../research/isolation-threats.md).

## Goal and "done"

The agent side reaches LADO only through the Agent API and needs none of LADO's paths;
execution and git go through one interface each; the server's git never runs code an
agent left in a worktree; the in-process path is gone. Done is the statement's gate:
- the CI cell "boundary" green on the container backend (Linux CI, and the human's Mac
  run, Q7b);
- the contract test green against both backends;
- the integration suite green;
- then one release, 0.53.0, with the whole epic (Q4).

## Readiness checklist

Intake has no steps yet: a topic the statement answers is "missing: a step"; `plan`
rewrites each as "covered by S<n>".

| Topic | Verdict |
|---|---|
| Goal and "done" | missing: a step (the gate above; steps 6 and the container backend prove it) |
| Users and how they use it | missing: a step. Users see almost nothing: `LADO_AGENT_API` removed (a CHANGELOG line only, Q3b); sessions recorded in `inprocess` resume silently in the only mode left (Q3a); PyPI and Docker installs both stay, Docker unchanged (Q3) |
| Scope and what is out | missing: a step. In: the six steps, step 3 split (Q5), the three carried items (Q6). Out: per-session secrets and narrow tokens (M2b-9), key rotation (M2a-14), the gaps only a separate OS user closes, a container backend for users (Q7a) — the stage "its own OS user or container per session" |
| Data and migrations | missing: a step (3f: `sessions.backend`, one schema bump, its way back by `lado update 0.52.x` on a test home) |
| Secrets and credentials | missing: a step (step 2's hardened git; step 5's credential helper through the Agent API, Q-7 at its design, Q8c; step 6's audit of argv and tmux `-e` and the canaries) |
| Update and rollback | missing: a step (step 1: `inprocess` sessions resumed in `server`, Q3a; step 5: an old agent's hook argv with `--home`; 3f: the schema's way back) |
| Removal | missing: a step (step 1 removes the in-process path, its transport, `InThreadBackend`, the answer cache, the `lado loop` command and the CI dimension; `loop.py`'s passes stay, the server uses them) |
| Platforms | missing: a step. Linux and macOS native, the Docker image; the container backend on Linux CI and on Docker Desktop for Mac (Q7b), which needs the agent reaching the server across the VM (Q8a, at step 6) |
| Observability | missing: a step (step 4: where `hooks.log` and the journal go for a client without `LADO_HOME`; step 5: an agent's failed call names why, Q8b) |
| Tests and what only a human can check | missing: a step. The human's standing rule (Q9): every step gets a full manual check after it, on Linux and the Mac, by a checklist, by another agent than the builder; before a step whose design rests on assumptions, a light experiment on both OSes |
| Documentation | missing: a step (each step's docs and specs in its own pull request; CHANGELOG under `## 0.53.0 (unreleased)`, a heading the first step adds) |

## Branch strategy

Every step merges into `main` and leaves LADO working and releasable (Q2). No epic branch.
The release is one, at the end (Q4); an earlier one stays the human's call at any time.

## Standing rules of the human

- Manual check of every step after it, on Linux and the Mac, by a checklist, by another
  agent than the builder, on another machine; a light experiment on both OSes before a
  step when its design rests on assumptions (Q9). On Linux a checker agent on `lado-check`;
  on the Mac the human runs a fresh Claude Code session through the lead's checklist, which
  tells it to write its report in Markdown to a temporary file the human hands back to the
  LADO chat.
- Before each step the plan is reviewed and what is no longer needed is struck out (the
  statement).
- The longest `integration` shard no longer than before (~470 s after S19); the removal of
  `inprocess` should shorten it (the statement).
- Texts for the human in plain words, behaviour first, technical details after.

## Decided at their steps (open questions of the plan)

- How an agent in a container reaches the server (record row 10; T13, T14): at step 6;
  leaning to the socket on Linux and TCP with the token on Docker Desktop (Q8a).
- Who brings the host's server back once agents have no `LADO_HOME`: at step 5; leaning
  to `lado start`, the UI and the sessions' passes only (Q8b).
- Q-7, which git servers a session's agents may use: at step 5; leaning to the hosts of
  the session repository's remotes (Q8c).

## Decisions taken at intake

All in [decisions.md](decisions.md), one row per question Q1–Q9.

## Tracker task

LAD-435 (Yougile), derived from LAD-349.

## Verdict

Ready to plan.
