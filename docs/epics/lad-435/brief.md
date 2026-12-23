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

The plan review changed it: no schema change (B1), the skeleton right after S5 (C1), old agents after an outside upgrade fail cleanly (A2); see decisions.md.

## Readiness checklist

Rewritten at `plan` against [plan.md](plan.md); every step's check also includes the
manual check on both machines (the human's standing rule).

| Topic | Verdict |
|---|---|
| Goal and "done" | covered by S6b, S7, S15; Check: the contract test green on both backends (S6b), the cell "boundary" in `ci-ok` with its list of known findings empty (S15), the integration suite green; then 0.53.0 with the whole epic (Q4) |
| Users and how they use it | covered by S1 (`LADO_AGENT_API` gone, a CHANGELOG line only, Q3b; old-mode sessions resume silently, Q3a; old agents after an outside upgrade fail cleanly, A2), S2 (a CHANGELOG line: the server's git no longer runs what an agent left), S14 (what a user sees when the server is down; a CHANGELOG line); Check: S1's update by hand from 0.52.0; PyPI and Docker both stay (Q3) |
| Scope and what is out | covered by S1-S16 and Later; Check: the statement's six steps and the three carried items (S3, S4, S6b/S15) are in the steps; `sessions.backend` (B1), M2b-9, M2a-14, a user-facing container backend and the separate-user gaps in Later |
| Data and migrations | covered by S10 (the agent's queue, baseline and `hooks.log` move on disk) and S11 (the CLIs' folders move on disk); no schema change in the epic (B1); Check: each one's way back by `lado update 0.52.x` on a test home, by hand on both machines |
| Secrets and credentials | covered by S2 (the server's git), S6b (a TCP listener, if any, only when asked, not reachable from other machines, token required), S12 (the helper through the API, OQ3), S16 (no secrets in argv or tmux `-e`), S7 (the canaries); Check: their negative tests and the cell |
| Update and rollback | covered by S1 (old sessions resume; old agents fail cleanly), S10 and S11 (ways back), S12 (an old helper argv with `--home` keeps working until restart); Check: S1's update and rollback through a local index, the ways back in S10 and S11 |
| Removal | covered by S1 (the in-process path), S10 (the agent's own folder removed with the agent, its session and `lado uninstall`), S11 (the moved CLI folders the same); Check: S1's grep, S10's and S11's removal tests |
| Platforms | covered by every step's manual check on Linux and the Mac, S6b-S7 on Linux CI and Docker Desktop for Mac (Q7b, OQ1); Check: the manual check reports of both machines per step |
| Observability | covered by S10 (`hooks.log` and the journal through the server, OQ4) and S14 (an agent's failed call names why, OQ2); Check: `lado log` and the error journal show what they show today |
| Tests and what only a human can check | covered by S6b-S7 (contract test, the cell), and the human's rule: experiments before steps with assumptions (S2, S6b, S11 planned), the manual check after every step on both machines |
| Documentation | covered by each step (docs and specs in its own pull request); Check: S1's grep of the mode in docs and specs; CHANGELOG lines of S1, S2, S14 under `## 0.53.0 (unreleased)` |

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
- The longest `integration` shard no longer than before (~470 s after S19): the median of
  three runs of a pull request against three of `main` the same day, at most `main` + 5 %;
  the removal of `inprocess` should shorten it (the statement; the reading put to the human
  at `plan_ok`).
- Texts for the human in plain words, behaviour first, technical details after.

## Decided at their steps

The plan's open questions OQ1 (S6b), OQ2 (S14), OQ3 (S12), OQ4 (S10), each with the
direction the human approved (Q8).

## Decisions taken at intake

All in [decisions.md](decisions.md), one row per question Q1–Q9.

## Tracker task

LAD-435 (Yougile), derived from LAD-349.

## Verdict

Ready to plan.
