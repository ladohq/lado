# Plan: Session isolation, M2a — the Agent API in `lado server` (LAD-349)

## State
Phase: steps · Epic run: epic/epic-isolation-m2a · Branch: base (main)
In work: none (S19 merged as #457, 6abb57bc; every step of the plan done) · Next: the readiness check again · Open checks until release 0.52.0 (in `docs/releases/0.52.0.md`, section 0.52.0rc1): (1) the Docker update from the published 0.51.0 image with running sessions, run by the human with their Claude Code token; (2) the release 0.52.0 by docs/release.md, an RC first, one release with the fixes since 0.51.0 and the flip (#13183), its RC needs a green CI on its commit (S19 gave the margin); (3) LAD-318 still Backlog: closing it is a tracker write, asked of the human 2026-12-20 (recommended: close, with PR #456); (4) the integrator's question #13301 (a new task for the cut shard) open: recommended no, a comment on LAD-405 instead; (5) integrator-2's question #13349 (a task for the flake at main's run after #457: the test's `lado server` did not end in 10 s) open: recommended create, linked to LAD-412, since that stop is the one `lado update` uses
OpenRouter budget: $10 for the epic, not a hard limit (the human can top it up); spent ≈ $6.33 (S1: live run of the four CLIs, 6:29, $0.117; Linux checks in LADO's container, free; S3 on PR #411 head 73e46a59: live run of the four CLIs in the container $0.183, Codex by hand in `server` mode $0.030, Kilo and OpenCode on `lado-check` in both modes $0.072; S4 on PR #412: live run of the four CLIs in the container with the developer's Linux check $0.157, Kilo and OpenCode on `lado-check` in both modes $0.051; S5b on PR #416: live run of the four CLIs in the container $0.176, Kilo and OpenCode on `lado-check` in both modes $0.032; S6 on PR #417: live run of the four CLIs in the container $0.154, Kilo and OpenCode on `lado-check` in both modes twice (before and after the review's fixes) $0.047; S7 on PR #418: live run of the four CLIs in the container $0.135, Kilo and OpenCode on `lado-check` in both modes $0.039; S8 on PR #419: live run of the four CLIs in the container twice (before and after the review's fixes) $0.223, Kilo and OpenCode on `lado-check` twice $0.081; LAD-377 (outside the steps): free; S8b on PR #422: live run of the four CLIs in the container $0.156 (one Kilo-only run before), Kilo and OpenCode on `lado-check` twice $0.030; S9 on PR #423: live run of the four CLIs in the container $0.118, Kilo and OpenCode on `lado-check` twice (before and after the review's fixes) $0.056; S10 on PR #424: live run of the four CLIs in the container $0.108, Kilo and OpenCode on `lado-check` $0.135; S11 on PR #425: live run of the four CLIs in the container twice (the first red on the new case's own error) ≈ $0.31, the developer's Kilo checklist a few cents, Kilo and OpenCode on `lado-check` in both modes with Kilo's tool timeout measured (≥ 55 s) $0.068, live run again on the final head $0.03, `lado-check` again on the final head $0.187; RC 0.51.0rc1 (outside the steps): live.yml ≈ $0.29, `lado-check`'s two checks of its list $0.03 (the shared account's drop, others' use may be in it); S12 on PR #434: live run of the four CLIs in the container ≈ $0.11, the developer's checklist with Kilo in the container ≈ $0.08, Kilo and OpenCode on `lado-check` ≈ $0.034; S13 on PR #437: live run of the new case on the four CLIs ≈ $0.00, Kilo and OpenCode on `lado-check` ≈ $0.10 (the shared account's drop); S14a on PR #438: the CLIs' timeouts measured, live run of the new case on the four CLIs and the developer's checklist with Kilo ≈ $0.07, Kilo and OpenCode on `lado-check` ≈ $0.059; S14a2 on PR #439: live run of the new case on Codex, Kilo and OpenCode and the developer's checklist with Kilo ≈ $0.09, Kilo and OpenCode on `lado-check` ≈ $0.096; S14b on PR #441: live run of the new case on the four CLIs ≈ $0.012 and the developer's checklist with Kilo ≈ $0.02, Kilo and OpenCode on `lado-check` ≈ $0.018; S15 on PR #445: live run of the new case on Codex, Kilo and OpenCode twice and the developer's checklist with Kilo ≈ $0.09 (before this line's count), Kilo and OpenCode on `lado-check` ≈ $0.083, the live run again on the final head ≈ $0.023; S17 on PR #446: the developer's checklist with Kilo in the container ≈ $0.06 (the account 7.56 → 7.50, others' use may be in it), Kilo and OpenCode on `lado-check` (40 cold starts, steps 2–9) ≈ $0.042 (7.503 → 7.461), no live run (no hook number or timeout changed); S18a on PR #447: live run of the four CLIs and the developer's checklist with Kilo ≈ $0.28 (the account 7.461 → 7.171, others' use may be in it), Kilo and OpenCode on `lado-check` ≈ $0.043 (7.171 → 7.128); LAD-404 (outside the steps): free; S18a2 on PR #449: live run of the four CLIs ≈ $0.215, the developer's checklist with Kilo ≈ $0.053, Kilo and OpenCode on `lado-check` ≈ $0.045 (the account 7.128 → 6.418 over the step, ≈ $0.71: others' use is in it); S18a3 on PR #452: live run of the four CLIs ≈ $0.251, Kilo and OpenCode on `lado-check` ≈ $0.038 (the account 6.418 → 6.101 over the step, ≈ $0.32); S17b on PR #453: live run of the four CLIs ≈ $0.235 (the developer's Kilo checklist a few cents in it), Kilo and OpenCode on `lado-check` ≈ $0.021 (the account 6.101 → 5.799 over the step, ≈ $0.30: others' use is in it); S17c on PR #454: no live run (no path to a CLI changed), the developer's checklist with Kilo in the container a few cents, Kilo and OpenCode on `lado-check` ≈ $0.020 (the account 5.799 → 5.760 over the step, ≈ $0.04); S18a4 on PR #455: no live run (no path to a CLI changed), the developer's checklist with Kilo in the container a few cents, Kilo and OpenCode on `lado-check` ≈ $0.045 (the account 5.760 → 5.687 over the step, ≈ $0.07: others' use may be in it); S18b on PR #456: live run of the four CLIs ≈ $0.337 (Claude Code's rerun on the human's subscription) and again on the fix's head (Kilo, OpenCode, Codex) ≈ $0.23, Kilo and OpenCode on `lado-check` twice ≈ $0.113 (≈ $0.051 at cdde986e, ≈ $0.062 at 8c374d0e; the account 14.9996 → 15.0620 for the second); the readiness check: the update from 0.51.0 in a container with Kilo ≈ $0.017; S19 on PR #457: CI only, $0 (no live run, no manual check, by the human's waiver at #941). The $5 warning given to the human on 2026-12-15 at ≈ $4.95. What runs out is the OpenRouter ACCOUNT, shared with CI's weekly live and other sessions, not the key's own limit: on 2026-12-07 the account had ≈ $0.015 left and refused a run while the key showed $4.75; the account's balance is checked before each live run or Linux check); warn the human at $5; every live run and Linux check adds its cost here
Standing rules of the human:
- One step at a time: the next starts only after the previous one merged and passed its manual check (LAD-321, kept for LAD-349 without simplification).
- Merge into main only by a pull request with a green `ci-ok` and the human's explicit "merge".
- Every step leaves LADO working and releasable; no release plan up front; the CHANGELOG line in the step that changes what users see.
- A step that changes how LADO talks to an agent CLI (hooks, `lado mcp`, MCP tools, the agent's environment) gets a live run before its merge: Claude Code on the human's subscription, once per step; the other CLIs on a cheap OpenRouter model.
- A step that changes product code carries a detailed manual checklist, written for an agent on the human's other machine, run on a build of the pull request's branch before the merge, native and Docker installs where the step touches them; in `server` mode where the step builds it (`LADO_AGENT_API=server`), and in the default mode too.
- The manual checklist rules of LAD-321 hold as written there (docs/epics/lad-321/plan.md, State): a wheel with the web UI (`make dist`, `uv tool install --force dist/lado-*.whl`), the branch's build told from the release, a trial `LADO_HOME` with its own tmux socket and UI port, the trial repository's own commit author, a cleanup that leaves the machine as it found it.
- A step with a manual check is checked on two machines: the human's macOS with an agent of their choice, and the supervisor's own run of the same checklist on the human's Linux host (`lado-check`, Kilo or OpenCode on OpenRouter), written as the run's artifact `linux-check`; WSL2 is added as a third platform when a machine appears. The supervisor tells the integrator both results with the merge.
- Every code step has a negative test seen red first.
- Review findings go into the next steps; a wrong plan is fixed by a separate docs pull request.
- Before each stage the plan, its goal and its tasks are reviewed and what is not needed is struck out; details only for the nearest steps (docs/research/isolation-plan.md, Rules).
- The manual checks go in order: first the supervisor's run on `lado-check`, then the checklist fixed from what it found, only then the human's Mac run (the human, 2026-12-09, S12).
- From the release right after S11 the human's own LADO runs with `LADO_AGENT_API=server` (dogfooding); its problems become findings of the next step.
Last review: 2026-12-20 (the review after readiness's gap; before it the S18b review), base at 14a0f11e (0.51.0 released 2026-12-10, 0.52.0 open with S12–S18b, no release since; schema 47); the human's LADO on `server` mode since 2026-12-09 evening: no problems seen (the human, 2026-12-10)

## Steps

The source of each step's scope is the task of the same M2a number in
[the development plan at d59ab4a1](https://github.com/ladohq/lado/blob/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research/session-isolation-dev-plan.md#32-m2a-the-agent-api-in-lado-server)
(section 3.2; section 4 for compatibility and migration) and its one-line row in
[docs/research/isolation-plan.md](../../research/isolation-plan.md). The approved sources
win over both: `openspec/specs/agent-api/spec.md` ("the spec"),
`docs/design/agent-api.md` ("row N"), `docs/epics/lad-321/`. Each step rechecks the
line numbers it uses: the code moves. Every step from S2 on keeps
`LADO_AGENT_API=inprocess` the default until S18b; with `server` a client never falls back.
Step order after the plan review of 2026-12-02: the integration fixture (M2a-5) right after
the first hook path (S5), so every later step's server-mode checks run on it.

**The isolation requirement** (the human, 2026-12-02): one session never slows or blocks
another through the server: per-session threads and deadlines, no lock or thread shared
across sessions while a call waits. **Its test** ("session A held mid-call, session B
answers in its normal time") starts in S4 for hooks and grows with every step that adds
work to the server (S9 passes, S11 tool calls, S13 `finish_worker`, S14a-S15 long
operations; S12 says why `list_models` needs none or adds a case); it is in the gate.
**Threshold:** B's hook answers within 2× its baseline measured in S3 and under 1 s; B's
pass within its normal interval plus 1 s; B's simple tool call within 2× its baseline and
under 1 s. S3 records the baselines in its pull request and this plan; a later step that
finds them wrong asks the human before changing them.

### S1 — The agent CLIs' hook facts the design leans on, checked first
Status: done (LAD-350, PR https://github.com/ladohq/lado/pull/408, merged 17a99f07)
Check: every row of the hook events table in docs/design/agents.md that the spec's
requirement "The protocol leans on no fact of a CLI nobody checked" names has "not checked"
replaced by what the real CLI does, with its version, date and platform, or says why it
cannot be checked: (a) **past a hook's limit, for every row of Claude Code and Codex other
than `Stop`**, `notification` rows included (a hook that sleeps past the limit: what the CLI
does with the turn and the output; for async hooks the CLI does not wait, which is the row's
reason); (b) whether Kilo and OpenCode wait for the plugin's `chat.message` and `event`
handlers before they go on (a handler that sleeps 15 s: does the turn wait); (c) whether
their `dispose` runs at exit. **Each fact for Linux and macOS** (the smoke's two OS cells);
the row says when they differ. Each fact comes from a test that can be rerun (smoke where
the fake endpoint suffices, live otherwise) or, where no test can tell, from the CLI's
source or bundle with the place read. A fact that contradicts the spec's design (the queue,
the deadlines, a `needs_answer` hook's retries) is a finding for S2-S7, with what it
changes. The step reports its live runs' cost to the lead, who adds it to the State.
Touches: tests/smoke/, tests/live/, docs/design/agents.md, possibly openspec/specs/agent-api (wording only)
Notes: moved from M2a-11b to the start (the human's yes, 2026-12-02), because the hook
client's retries and queue (S3-S7) rely on these facts. M2a-11b keeps the measurement of the
spec's numbers, which needs the built server (S17). No product code: no manual check by
the human (as LAD-321's S1); a live run of all four CLIs. The supervisor runs what can run
on Linux itself (the host `lado-check`, LADO's container); anything the human must run
(Claude Code on their subscription, a macOS fact the CI cell cannot show) gets a clear
checklist to follow (the human, 2026-12-02).

### S2 — M2a-1: the Agent API entry in `lado server`
Status: done (LAD-351, PR https://github.com/ladohq/lado/pull/409, merged 263aa25a; manual check passed on macOS and Linux)
Check: `lado server` listens on `/tmp/lado-<uid>/api-<h>.sock` (600, folder 700, Q-12),
a thread per connection, beside the UI's port, in both modes; a UI route on the socket is
404, an Agent API route on the UI's port 404; a request without a token is 401 and reads
nothing of `lado.db`; each version case of the spec (409 naming N and N-1); oversize 413,
unknown field and malformed JSON 400, never applied in part; a `lado-<uid>` made by another
user or not a folder stops the server loudly naming the path; a socket removed under a
running server is made again by its chores. Unit and integration
(`test_server_process.py`). **Users see it in the default mode:** `lado server`/`lado ui`
may now refuse to start on a foreign `/tmp/lado-<uid>`: a CHANGELOG line, and the docs
describe the socket's place and the refusal (docs/cli.md, docs/install.md,
docs/design/ui.md). Manual check on macOS and Linux (the socket's path and modes; a foreign
folder refused; `/tmp` cleaned on macOS).
Touches: src/lado/server/run.py, src/lado/agent_api.py, src/lado/agent_token.py, providers/base.py (the folder check), docs/design/agent-api.md, docs/design/ui.md, docs/cli.md, docs/install.md, CHANGELOG.md

### S3 — M2a-2: the client transport and the light client entry
Status: done (LAD-353, PR https://github.com/ladohq/lado/pull/411, merged c5055ae4; manual check passed on macOS with Claude Code and on Linux `lado-check` with Kilo and OpenCode, both modes; live run of the four CLIs green; hook time, median of 20: container main 81 / default 72 / `server` 39 ms, Mac 120 / 108 / 61 ms, `lado-check` 345 / 292 / 158 ms; Claude Code's `SessionEnd` timeout 4 s, #10118)
Check: with `LADO_AGENT_API=server` the hook and `lado mcp` reach the server over the socket
(address from `LADO_AGENT_API_ADDRESS`, never computed); the headers and the retry
budgets per class as the spec says, with G1 (a 5xx other than 503) made exact in the
spec; client errors reach the server's journal; the light entry imports no `lado.cli`,
`state`, `runtime`, `tmux` or MCP SDK (`tests/test_lazy_imports.py`); a hook of the old
argv shape still works; `make test-js`; **the hook's time measured** in both modes on Linux
and macOS and recorded as the baseline of the isolation test; **threshold:** the default
mode's hook not slower than today's (the light entry is meant to make it faster, the
prototype: 22-27 ms against 85-96 ms), else stop and ask the human. Live run; manual check
on both machines in both modes (the default path's hook argv changes).
Touches: src/lado/agent_client.py, a new client entry module, src/lado/hooks.py, providers/base.py, src/lado/telemetry.py, the JS plugins' argv, openspec/specs/agent-api
Notes: the first end-to-end path through the server (the walking skeleton) together with S4.
From S1 (finding 1 in docs/design/agents.md, Notes): Claude Code waits for `SessionEnd` only
1.5 s, as LADO writes no `timeout` for it, while `claude.hook_limit("SessionEnd")` says
600 s; a notification's one attempt of 2 s would be killed. This step makes the limit true
(`hook_limit` gives 1.5 s, or LADO writes a `timeout`) and derives the client's deadline
for it from that limit less the reserves; the smoke test
`hook_waits::test_claude_code_waits_for_a_session_end_hook_1_5_s_at_its_exit` changes
with it (its window 1.0-1.9 s is narrow: a flake on a slow runner is fixed here).
From S2 (its proposal's Out of scope, archived `2026-12-03-agent-api-entry`): the entry
answers `POST /errors` 404 until this step builds it (client errors to the server's
journal), and gives no 503 while the server stops: this step adds the 503 together with
the client that retries on it. The entry as built: `src/lado/server/agent_socket.py`,
`agent_client.API_VERSION = 1`, the checks' order route → version → token → signature →
size → body → launch (docs/design/agent-api.md, "The entry as built").

### S4 — M2a-3a: hook events through the server, processed once
Status: done (LAD-356, PR #412, merge 9076617e; schema 46: `agent_requests` holds hook ids now and fits tool calls and long operations without another bump)
Result: isolation in LADO's container, B's real hook 103 ms median both before and while A's session-start hook is held. Hook time, median of 20 (main → branch): LADO's container default 72.4–73.6 → 69.6–69.7 ms, `server` 39.0–39.5 → 36.5 ms; `lado-check` default 287.9/282.2 → 269.6/282.3 ms, `server` 170.8/154.8 → 131.7/143.3 ms; the human's Mac default 108.1/107.8 → 100.7/100.2 ms, `server` 61.7/61.0 → 54.6/54.3 ms. Manual check passed on the Mac (Claude Code) and on `lado-check` (Kilo, OpenCode), both modes. The late turn's end was not hit live on any CLI (Claude Code refuses an unknown `/model`; Kilo holds the next prompt): only the integration test, red first in both modes, holds it.
Check: in `server` mode every hook event is one request, processed exactly once (event ids
kept 24 h with the stored answer; G4: effects and id in one transaction); a live event dated
by its age; `Lado-Wait` bounds every wait; the session-start wait for MCP inside the
request (a slow MCP start of 15 s still answered); a lost answer re-sent hands nothing over
twice; **the first isolation test**: session A's hook held in the server, session B's hook
answers within the threshold. Until S5 the step's integration tests start the server
themselves, as `test_server_process.py` does. The way back: schema 45 → 46 with its
`MIGRATIONS` step and `previous_schema`; `lado update <0.50.x>` restores the migration's
copy, checked on a test home. Live run; manual check on both machines.
Touches: src/lado/agent_api.py, src/lado/hooks.py, src/lado/state.py, src/lado/server/run.py, tests/agent_helpers.py
Notes: the design decides whether one table holds hook event ids and tool call ids (saves S11 a bump) and long operations (S14a).
From S1 (finding 2 in docs/design/agents.md, Notes): a turn's end can reach LADO after the
next turn's start (Claude Code does not wait for `StopFailure`, Kilo and OpenCode not for
`session.idle`). The server orders a launch's live events by their age, or a turn end that
began before the latest turn start does not set the agent idle. Today's in-process path has
the same race (`hooks.handle` sets idle at any turn end; it needs a prompt typed while the
turn-end hook runs), so the fix covers both modes, with an integration test seen red first
in the default mode (the human approved it at S2's `step_ok`, gate #721).
From S3 (hook timing, median of 20, `Stop` of an idle worker): LADO's container main 81 ms,
default 72 ms, `server` 39 ms; `lado-check` (x86_64, slower) main 342–349 ms, default 288–297 ms,
`server` 156–160 ms; the human's Mac main 120 ms, default 108 ms, `server` 61 ms. The isolation test's threshold (2× the baseline, under 1 s) is taken on
the machine it runs on, not from these numbers.

### S5 — M2a-5: the integration suite with a server per test, in both modes
Status: done (LAD-357, PR #414, merge 414b5f4d)
Result: `--agent-api inprocess|server`, a server per test in `isolated`, markers `own_server`
and `agent_api(mode, reason=...)`; CI's `integration` runs 12 cells. Longest shard 449 s
against 388–466 s on main (+2 %); the sum +88…116 % (a second full run). Q-3 decided
(#10307). 26 tests pinned to one mode in 6 files, each a server-mode gap (D, E, F, G below,
placed in S5b and S8) or a path that exists in one mode only.
Check: `tests/integration/conftest.py` brings up a server per test home in `server` mode
(S4's own server starts move onto it); CI's `integration` job runs both modes and is
green; the extra time measured on CI and written into the task and this plan; Q-3 decided
by the human with that number. docs/testing.md describes the second mode. No product code:
no manual check.
Touches: tests/integration/conftest.py, .github/workflows/ci.yml, tests/test_ci_workflow.py, docs/testing.md
Notes: moved before the queue and the delivery rules (plan review P6), so S6 on runs the suite in both modes.

### S5b — the hook's server half uses the launch's facts, not the server's environment
Status: done (LAD-370, PR #416, merge c8bf0e12; schema 47: `sessions.environment`, a JSON record per session, today `LADO_TMUX_SOCKET`; every Agent API request names its agent in headers `Lado-Session`/`-Agent`/`-Instance`, 401 "another launch" otherwise; manual check passed on macOS with Claude Code and on `lado-check` with Kilo and OpenCode, both modes; live run of the four CLIs green; hook time unchanged, container default 74 / `server` 39 ms on main and the branch; no CHANGELOG line, `server` mode unreleased)
Check: in `server` mode a hook's server half takes from `lado.db` (the agent's launch, its
model server, its session) what it now reads from `os.environ`: a model server's key
echoed in a refusal is scrubbed (`***`) in the human's message, `lado.db` and the journal;
Claude Code's 402 on a model server reaches the human; a session on a tmux socket other
than the server's gets its hand-over typed on its own socket; the telemetry choice for a
hook's error is the server's own and the docs say so (or the launch's, as the design
decides). `lado mcp` in `server` mode refuses a token whose claims are not its
`LADO_SESSION`/`LADO_AGENT`/`LADO_INSTANCE` (agent-token spec). A hook of a session under an
upgraded LADO logs "LADO was upgraded under a running session" in `hooks.log`, not "500".
The tests S5 pinned for these gaps run in both modes; a negative test seen red first. A
schema bump only if the launch's facts are not in `lado.db` yet (its way back as S4's).
Live run (Claude Code on a model server: the 402 path; Kilo or OpenCode: the key's
scrubbing, with a canary key); manual check on both machines in both modes. CHANGELOG: a
`### Fixed` line if 0.51.0 is released with `server` mode before this step.
Touches: src/lado/providers/base.py, src/lado/providers/claude.py, src/lado/providers/opencode_family.py, src/lado/tmux.py, src/lado/runtime.py, src/lado/server/agent_socket.py, src/lado/mcp_stdio.py, possibly src/lado/state.py
Notes: from S5's build (PR #414, "Left over", the list of server-half reads of the
process's environment at a56d07ad, files and lines): `base.without_keys`
(`LADO_MODEL_KEY_*`) for `claude._refusal`, StopFailure's details and
`opencode_family.turn_error`; `claude._refusal` (`LADO_MODEL_SERVER`); `tmux.socket()`
(`LADO_TMUX_SOCKET`) in the hook's hand-over and sweep; `telemetry.state()`. Not affected:
`codex.py:814` (its caller passes the keys), `runtime`/`loop` timing variables (tests only).
Decision 8 of docs/design/agent-api.md ("the session's, recorded with it, never the server
process's own environment") is built here for what the hook path needs; S12 records the
rest of the session's environment (layers, `LADO_ENV_DIR`, `LADO_REPOS`,
`LADO_AGENT_ENV`) on top of it. Must be merged before the human's own LADO runs `server`
mode (after S11) and before S18b.

### S6 — M2a-3b: the on-disk queue and the receipt apart from the answer
Status: done (LAD-371, PR #417, merge 71937c77; the queue `<agent state>/agent-api-queue/<launch>/` from `LADO_AGENT_API_QUEUE`, caps 1 MiB per entry, 1000 entries and 16 MiB per launch; read at the server's start, before a launch's live request and every 2 s, applied in order and once; a failure outside the event's handling is 503 `event not processed`; the print confirmed by the messages' ids in both modes; the notice, by the lead's call at the review, says what it measures: "LADO server could not be reached from <agent>: its hooks tried for <n> s, <w> of its events waited in its queue"; no schema change; manual check passed on macOS with Claude Code and on `lado-check` with Kilo and OpenCode, both modes, `main` red in `server` mode; live run of the four CLIs green; hook time unchanged, container default 80 / `server` 38–39 ms on main and the branch)
Check: the gate's test: the server killed mid-turn; the turn ends; the agent stops as if it
had no messages; a message sent meanwhile is delivered once after the server is back; no
event applied twice; at most one feed notice per agent and outage ("LADO server was
unreachable from <agent> for <n> s"); the queue's path from a launch variable, read with
no `LADO_HOME`; oversize, malformed and another agent's entries refused and journaled.
Manual check on both machines (stop the server mid-turn).
Touches: src/lado/agent_client.py, src/lado/agent_api.py, providers/base.py, src/lado/runtime.py, src/lado/server/feed.py
Notes: from S3's checks (Kilo, OpenCode, Codex in `server` mode): a turn end lost while the
server is down leaves the agent shown busy, and a message to it stays pending until a turn
starts in its own terminal. The queue must cover exactly this case.
From S4's review (F2, declined there as a protocol change): an error outside the event's own
handling (the write lock's `BEGIN IMMEDIATE` timing out, `COMMIT` failing, `prepare`
failing) answers 200 with no answer and no stored id, so the client does not retry and the
event is lost (journaled). With the queue, such a failure should be a retryable answer
(503) the client queues; the design decides.

### S7 — M2a-3c: no retyping after a server start; refused agents get no message typed again
Status: done (LAD-372, PR #418, merge db3addc9; in `server` mode no retyping or failing while the server is down and for up to 60 s after its start (`server.json` field `started`); a launch whose hooks are refused for a gone or unreadable key, or a version not served with a valid token, is marked by the agent's event `hooks_refused` until its next `spawned`: `waiting` with the reason, its messages fail at once, senders told, one notice and one journal line, a `### Fixed` CHANGELOG line; the launch's key id recorded in its config folder; `POST /errors` to the journal only; F3 not closed, its boundary pinned by a unit test (#10436); no schema change; manual check passed on macOS with Claude Code and on `lado-check` with Kilo and OpenCode, both modes, `main` red (ping typed 4 times); live run of the four CLIs green; hook time unchanged, container default 68 / `server` 36 ms on main and the branch)
Check: the spec's scenarios (the key gone; a forged token; an earlier launch; a message
taken while the server was down not typed again 15 s later; no receipt in 60 s and the
retyping goes on); in both modes a refused launch's messages fail at once with their senders
told and one feed notice naming the way out (`lado stop`, then `lado start`). Users see the
notice in the default mode: a `### Fixed` CHANGELOG line, wording by the human; the docs
describe it. Manual check on both machines (S5's observation of LAD-321: the key removed
under a running agent).
Touches: src/lado/runtime.py, src/lado/agent_api.py, src/lado/agent_token.py, src/lado/server/run.py, src/lado/server/feed.py
Notes: from S2's review (E6, declined there as the client's): an agent retrying with a
refused token writes a line to `errors.jsonl` per request; the journal keeps one line per
launch and reason, as the feed keeps one notice.

From S3's Mac check (Claude Code, `server` mode, server stopped mid-turn): a message an agent
sent through `lado mcp` while the server was down was typed to its recipient twice (the
receipt comes by a hook the server did not hear, so the loop typed it again after the
restart), and the answer to it twice as well. This step's "not typed again" covers it; its
test includes a message sent while the server is down.

From S6 (out of its scope, named in its pull request and the archive's "Out of scope"):
until this step a message the agent took during an outage longer than the first retry
delay (15 s) may be typed again once before the queue's receipt is read (seen on the
developer's run with Claude Code). A queued entry whose token is refused is moved aside
today; this step adds the launch's refused mark.

From S6's review, F3 (declined there, the human accepted it at `merge_ok` #741 as a residual
risk for this step): a queued turn start is dated by the queue's read (S6 decision D7), so a
live turn end in the last fraction of a second of its 10 s retry window may be taken as
late and leave the agent busy. Not reproduced on a live server. This step touches the
dating after a server start: either close it (a sequence number on each live request,
D7's option b) or record why not, with a test of the boundary.

From the Later note on agents' errors in the statistics (S3): `/errors` gets its next change
here (one journal line per launch and reason): keep the errors of agents' processes in the
journal only, or record why not.

### S8 — M2a-4: automatic start and `lado doctor`
Status: done (LAD-374 and LAD-373, PR #419, merge 28004326; in `server` mode `lado start` (every form) starts the server and waits up to 15 s, `lado attach` starts it without waiting; a hook or `lado mcp` that finds no server asks the light starter `lado.server_start` once per process (only with its `LADO_HOME`, not while the lock is held, at most one start per `LADO_HOME` in 10 s); an agent's stop hook (`SESSION_END`, every provider, `--stop`) starts none and queues (the human's option A, 2026-12-07); `lado server stop` also stops a server still starting; `lado update` and `lado uninstall` keep it down by its lock; `lado doctor` has a `LADO server` line (`ok`/`FAIL` in `server` mode, `info` in the default); `server:died` and `server:start` in the journal; LAD-373 fixed in the test (20 of 20); the update and uninstall tests in both modes; a container test of the image's socket; CHANGELOG `### Improved`; no schema change; hook time default 79 → 80 ms, `server` 37 ms both, a hook that starts the server 0.38 s; manual check passed on macOS with Claude Code (the login window not opened, Docker skipped) and on `lado-check` with Kilo and OpenCode, both modes, `main` red; live run of the four CLIs green on the final head)
Check: in `server` mode `lado start`, CLI commands that need it, the hook client and
`lado mcp` start the server when it is down (a client only with the launch's `LADO_HOME`,
once, within its budget); `lado doctor` says whether the server is up and its socket
answers: in `server` mode a failing check, in the default mode an informational line (the
server is optional there), and the docs describe both (docs/cli.md); a CHANGELOG line (doctor shows the server in
both modes); a crash goes to the error journal; the image's
server answers on the socket (container test). Manual check on both machines and the
Docker image.
Touches: src/lado/cli.py, src/lado/server/run.py, src/lado/doctor.py, the client entry, docs/cli.md, CHANGELOG.md
From S5's build (LAD-357): `test_update_process.py` and `test_uninstall_process.py` are
pinned to the default mode, since their sessions start before any server and nothing
starts one on demand yet; this step unpins them and runs them in both modes.

From S7 (its archive's "Out of scope"): until this step a `server`-mode launch whose server
never comes back keeps its typed messages unconfirmed, neither retyped nor failed, and their
senders are told nothing. The start on demand ends that; the check includes it (the server
stopped, a message typed, the hook starts the server, the message confirmed once).

LAD-373 (created by S7's integrator on the human's yes, #10458): the integration test
`test_server_outage.py::test_a_queue_is_read_when_the_socket_is_made_again` (S6) fails about
1 run in 3 in `server` mode, on `main` too (no `server_unreachable` notice). It reddens
`ci-ok` on every pull request; this step touches the server's start and its socket, the
same path: fix it here (the step's run takes LAD-373 along) or record why not.

LAD-366: became step S8b (below) at S8's review.

### S8b — LAD-366: what the core refuses is said, not a 500
Status: done (LAD-366, PR #422, merge 601605b6; one rule of the core's refusals, `runtime.REFUSALS` and `refusal_reason`, taken by the UI server's one exception handler (`core()` removed), the MCP tools and the CLI; the UI answers a missing tmux and every `LadoError` 400 with its reason and notes and journals none; a message to an agent whose window is closed in a running session is refused naming it, for the UI and an agent's `send_message`; the UI's change feed keeps only `TmuxMissing` out of the journal (found by the human's Mac check, two `merge_ok` rejections #761, #764); a `### Fixed` CHANGELOG line; no schema change; manual check passed on macOS with Claude Code and on `lado-check` with Kilo and OpenCode, both modes, `main` red; live run of the four CLIs green)
Check: the UI's endpoints answer every refusal of the core (`LadoError`, `ArtifactError`,
`KitError`, `ModelRefused`, `tmux.TmuxError` with `TmuxMissing`) with 400, its reason and
its notes (`__notes__`, as `cli.py` prints them), and journal none of them as LADO's bug;
a message to an agent whose window is gone in a running session names the agent, its fate
left to the loop's check; one rule (one type or one function) that the Agent API's tool
route reuses from S11 on, its socket keeping 500 "internal error" for LADO's own bugs only;
red first: `POST /api/sessions` and `/resume` with no tmux on the server's `PATH`, a message
to a closed window, a rollback's notes in the 400; the in-process MCP tools' answers
unchanged in both modes; a `### Fixed` CHANGELOG line. Manual check on both machines (the
UI started without tmux on its `PATH`; an agent's window killed, then a message from the
UI). A live run only if the step changes what agents' tools answer.
Touches: src/lado/server/app.py, src/lado/runtime.py, src/lado/tmux.py, src/lado/mcp_server.py (reuse only), src/lado/server/agent_socket.py (reuse only)
Notes: LAD-366's description (found 2026-10-04, 2026-10-06, 2026-11-07) is the source;
`core()` in `server/app.py` catches `LadoError` and `ArtifactError` only, the session
endpoints `LadoError`, `KitError` and `ModelRefused`; `mcp_server._reasons` already maps
`TmuxError` for agents' tools. The step must not widen into the tool calls' move (S11).

### S9 — M2a-6: the sessions' passes in the server
Status: done (LAD-378, PR #423, merge 0f8611e1; in `server` mode a session's passes run in `lado server`, a thread per session (`server/run.Keeper`) under the session's lock, one pass body (`loop.passes`) shared with `lado loop`; the session's mode and timings recorded in `sessions.environment` (no schema change), bound per thread with its tmux socket; no `lado loop` for a `server`-mode session (`lado start`, `start_session`, `lado attach`, the container's resume); a session started before keeps its `lado loop`; `lado ls` names the server when no thread holds the lock, `lado attach` starts the server past the start throttle (F8, found on `lado-check`); hook time unchanged (85/86 ms default, +1 % server), a pass +13 % at most in a thread; the server's idle CPU about 0.4 s/min per session at five (1.8× a `lado loop`'s); no CHANGELOG line; manual check passed on macOS with Claude Code and on `lado-check` with Kilo and OpenCode, both modes, `main` red; live run of the four CLIs green)
Check: in `server` mode the session loop's pass runs in `lado server`, a thread per session
under `loop.take_lock`; a `lado loop` process and the server never run one session's pass
at once (a test); `test_session_loop.py` green in both modes; the isolation test extended:
A's pass made to hang (a lock held, a fake agent that never answers), B's pass within its
interval plus 1 s and its hooks within the threshold. Manual check on both machines (one
fewer process per session in `server` mode).
Touches: src/lado/loop.py, src/lado/server/run.py, src/lado/runtime.py
Notes: from S5b (PR #416, out of scope): the session loop's import-time delays
(`runtime.RETRY_DELAYS`, `HOOK_OUTPUT_WAIT`, `HOOK_OUTPUT_BACKSTOP`, `RESUME_DELAYS`,
`loop.INTERVAL`) are read from the process's environment; only tests set them, but once the
passes run in the server they must be the session's (or fixed), not the server's. Binding
`tmux.using` around a pass: mind `NoSocket` under `TmuxError` (S12's note, E1).

### S10 — M2a-7a: `lado mcp` answers MCP itself; the server owns the tool list
Status: done (LAD-379, PR #424, merge 5615e11d; in `server` mode `lado mcp` relays the MCP housekeeping (`initialize`, `server/discover`, the lists, `ping`, `subscriptions/listen`) to the server's `/mcp/answer`, whose SDK answers from a memo of built servers per agent and launch (the human's #10846: no second copy of the protocol in the front); no SDK loaded in the front until the first tool call (about 0.35 s once per launch until calls move), no `mcp-cache`; `tool_set` moved into `agent_api`; F7 fixed in both modes (#10848: a line being written gets 1 s at the input's end); the first `tools/list` in `server` mode 41 ms against `main`'s 37 for a handshake client (accepted, #10875) and 41 against 379 ms for Claude Code on 2026-07-28 (Mac: 55 against 384 ms); LAD-318 commented, closed by S18b; no CHANGELOG line; manual check passed on macOS with Claude Code 2.1.337 and on `lado-check` with Kilo and OpenCode, `main` red; live run of the four CLIs green)
Check: in `server` mode the front answers `initialize`, `tools/list` and the protocol's
housekeeping with the standard library, serving the protocol versions the CLIs send,
2026-07-28 included (LAD-318's cause); no cache folder written; no server at the start:
exit within 11 s with the error on stderr; F7 (a client that never reads does not hold the
exit); `agent_api` no longer loads `mcp_stdio`; `tests/smoke/probe_mcp.py` in CI: each real
CLI lists the tools; the first `tools/list` time before and after (openspec
`mcp-server-start`). Live run; manual check on both machines.
Touches: src/lado/mcp_stdio.py, src/lado/agent_api.py, src/lado/mcp_server.py, openspec/specs/mcp-server-start, openspec/specs/mcp-front-halves
Notes: **LAD-318 in the default mode** (plan review P10): the in-process path keeps the
slow start with protocol 2026-07-28 until the flip; the human decided it does not bother
them (2026-12-02), so the old path gets no fix and LAD-318 is closed by S18b's merge, with a
comment at S10's merge that server mode fixes it.

### S11 — M2a-7b: the simple tools on the server, one request per call
Status: done (LAD-380, PR #425, merged b82d5d65 on 2026-12-08). In `server` mode the ten tools
run in the server through `POST /mcp/call`, one request per call with its id; writing calls
recorded `started`/`answered` in `agent_requests` (no schema bump), a reading call keeps its
answer only when it carried the queue; `lado mcp` loads no SDK and opens no LADO file for them;
the front waits 50 s per call (Codex 60 s, OpenCode 60 s, Kilo 7.8.40 measured ≥ 55 s on
`lado-check`). Figures: a simple call 3.6 ms (default) against ≈ 7 ms (server; 7.6 ms at the
build, 1.65× at the review), over the brief's 20 % and accepted at #791 (a SDK session per call
≈ 3.2 ms); the first call after `lado mcp`'s start 282 ms on main against 8 ms. S10's F1, F2, F3,
F6 fixed; F4 untouched; S9's `check_starts`/`check_turns` read line by line: no write
transaction across a tmux call. Live 4/4 twice (the second on the final head, the server-mode
case green for all four); manual checks passed on macOS (Claude Code 2.1.339) and `lado-check`
(Kilo, OpenCode) on the final head c6698847.
Check: `send_message`, `read_messages`, `ask_human`, `recommend`, `list_agents`,
`list_artifacts`, `read_artifact`, `write_artifact`, `flow_status`, `flow_advance` run in
the server in `server` mode; the spec's scenarios (an outage over 10 s, a 4 s restart made
once, a send cut by a crash sent once, a call that never started made once);
`write_artifact(file=)` read by the front from the agent's folders and sent as bytes; a
refusal of the core (no tmux, a closed window, `LadoError`) reaches the agent as its reason
in both modes, by S8b's rule, never "internal error"; the
isolation test extended to tool calls (B's call within the threshold while A's is held);
`test_mid_turn_messages.py`, `test_human_messages.py`, `test_flow_runs.py` in both modes.
Live run, with a `server`-mode case: the live tests drop `LADO_AGENT_API`
(`tests/conftest.py`), so no live run has yet seen a real CLI's tool call in `server` mode,
and the human's LADO switches to it after this step's release; manual check on both machines. Then a release (RC) on the human's word, after
which the human's LADO runs in `server` mode.
Touches: src/lado/mcp_stdio.py, src/lado/mcp_server.py, src/lado/artifacts.py, src/lado/agent_api.py, possibly src/lado/state.py
Notes: S4's table `agent_requests` holds tool call ids (`kind`, `state`): no schema bump
for it. From S4's review (F1, a hidden risk): inside `state.transaction()` a nested
`COMMIT`/`ROLLBACK` without its own `BEGIN IMMEDIATE` would end the whole event's
transaction; no function does it today. Tool calls moving into the transaction add such
paths: the step checks each, or makes the nested form refuse it. From S9's review (not
checked): that no write transaction of `check_starts` and `check_turns` (and what they call)
is held across a tmux call was not read line by line; S9's isolation test hangs only
`list-windows`. Tool calls joining the server's passes make it matter: check it here.
From S10's review (declined minors in the code this step changes): F2, `Front._record_ready`
swallows a failed `mcp_ready` with no test; F3, `/mcp/answer` turns any `ValueError` into a
400 "not a request the SDK reads" with nothing journaled on the server, so a `build` bug
would look like a bad request; F1, `agent_client.mcp_tool_set`'s docstring names the moved
`mcp_stdio.tool_set`; F4, after an `initialize` that got no answer the next requests go
without the handshake; F6, the memo of built SDK servers is pruned only when another
agent's is built. The tool route reuses `/mcp/answer`'s shape: F3 and F2 are fixed here,
the rest where the code is touched.

### S12 — M2a-8: `list_models` on the server, and the session's recorded environment
Status: done (LAD-383, PR #434, merged dc058f35 on 2026-12-10, after the final 0.51.0). The
session's record (`sessions.environment`, no schema bump) holds where its agents' environment
comes from (`LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS`, the login shell's start variables),
never a secret's value; an `inherit` session's front sends its environment with the call, kept
in memory only; `agent_env.acting_for` binds it per call; a session without the record is
refused naming `lado stop`/`lado start`, never the server's environment; `list_models` in
`SERVER_TOOLS` (no `started` row); `lado ls`/`lado stop`/`stop --all` and the plan of `lado
update` follow the recorded tmux socket; the tmux checks let `NoSocket` through. Figures,
median of 20, `list_models` in `server` mode main → branch: container 2.69 → 2.44 s, Mac 3.51 →
3.19 s, `lado-check` (Kilo) 9.95 → 8.21 s: most of it is the CLIs' own lists, not the SDK's
load (the 4.4 s of S11 was the SDK's cold load plus them); hook and `list_agents` unchanged. A
defect found by the developer's checklist and fixed (a start from an agent's process lost
`LADO_ENV_DIR`). Live 4/4 with a `server`-mode `list_models` case; manual checks passed on
`lado-check` (Kilo 7.8.40, OpenCode 1.19.6) and macOS (Claude Code 2.1.341) on head e2eae1e6;
the first `merge_ok` rejected (#816) for a checklist with a fake agent only. Declined: F1 (a
literal variable name in `state`), F2 (below, S18a; S18a3 since the S17 review), E6-E9 (checklist minors).
Check: **the session's environment is recorded** when a session starts (row 8: the
environment's layers, `LADO_ENV_DIR`, `LADO_REPOS`, `LADO_AGENT_ENV`, the tmux socket),
where the design says (in `lado.db` or the session's state folder), with its way back
(a schema bump: `lado update <previous>` restores the migration's copy, checked on a test
home); a session started before has no record: it gets one at its next start (`lado update`
restarts every session), and a heavy tool asked for a session without one refuses loudly
naming `lado stop`/`lado start`, never using the server's own environment; in `server` mode
`list_models` runs in the server with that recorded environment; `test_mcp_server.py`,
`test_worker_model.py`, `test_session_model.py` in both modes; the isolation test: a case,
or the reason `list_models` cannot hold another session. Live run; manual check on both
machines.
Touches: src/lado/runtime.py (start_session, list_models), src/lado/mcp_server.py, src/lado/state.py, tests/agent_helpers.py
Notes: S5b built `sessions.environment` (JSON, schema 47) with the tmux socket; this step
adds the rest of the session's environment to that record, not a second one (whether
secret layers may go there is this step's decision). From S5b (PR #416, "Reads of the
process's environment left"): `providers/base.agent_env` (`LADO_AGENT_API`, the launch's
variables, `TMPDIR`), Codex's `spec.environ or os.environ`, `gui_session`'s place,
`runtime.check_repo`'s `PATH` belong to the tools that start agents. From S5b's review
(E1, declined there as unreachable): `tmux.NoSocket` is a `TmuxError`, so the wrappers
`has_session`, `window_names`, `pane_pids`, `popup` and `loop.tmux_gone` would read it as
"the session is gone" once `tmux.using` binds a session's socket around the UI's or the
loop's calls; this step (and S9, S11 where they bind it) handles it. From S5b's manual
checks: `lado stop --all` on one tmux socket also stops a session recorded on another
socket while saying "Only sessions on tmux socket … are seen", and `lado ls` from a shell
on another socket shows such a session as "tmux session is gone": the commands should
follow the session's recorded socket and say so. The UI's server types on its own socket,
not the session's (BACKLOG entry of PR #416). From S8 (its design D4 and its manual
check): the server is now started on demand by a session's hook or `lado start`, so a
server first started by a session with its own `LADO_TMUX_SOCKET` keeps that socket and a
session the UI starts then runs on it; this step's recorded socket per session ends that.
From S11: `list_models` moves to the route `POST /mcp/call` S11 built (its `started`/`answered`
rows, the front's texts, the 50 s wait); on the human's Mac it took 4.4 s in `server` mode,
the SDK and LADO's modules loaded cold in `lado mcp` for it alone. S11's declined minors in
that route, fixed where touched: X3, a `started` row stays after a 500, so a repeat of the id
says "restarted during" (the front does not repeat after a 500); X4, a `write_artifact` file is
read and encoded even when the tool refuses. **If the RC of 0.51.0 is cut after S11**, main is
frozen until its final (docs/release.md, "The freeze"): this step's run goes up to `merge_ok`
and merges after the final, or as an RC fix only if it is one.

### S13 — M2a-9: `finish_worker` on the server
Status: done (LAD-387, PR #437, merged 4676ffff on 2026-12-10). In `server` mode `finish_worker`
(with `discard` too) runs in the server through `/mcp/call`, recorded `started` before it acts;
its git runs on the session's agents' environment resolved once per call from the record
(`runtime.git_environment`, `agent_env.acting`), its windows close on the session's socket; a
session without the record is refused before any change; a repeat after a cut says "restarted
during finish_worker; check list_agents" and does nothing twice; S11's X3 fixed (a started call
that fails keeps its failure as its answer); the advice "check … before calling it again" only on
5xx (F1); the isolation test waits for a mark of A's hold (F3). Figures, median of 20: a warm
`finish_worker` 19 ms default against 26 ms `server` (+37 %, accepted at #828), the first call in
`server` mode 375 → 29 ms; hook and `list_agents` unchanged. Live: the new case on the four CLIs.
Manual checks passed on `lado-check` (Kilo 7.8.40, OpenCode 1.19.6) and macOS (Claude Code
2.1.341) on head 92f9f6eb, the checklist fixed between them (6 fixes). LAD-386's cause found (not
this step's code): the session's pass takes a dead supervisor's queue between the sender's queue
commit and its own `hand_over`, so `_deliver` sees it `sent`.
Check: in `server` mode `finish_worker` (git on worktrees, `tmux kill-window`) runs in the
server; `test_agents.py` finish and discard in both modes; the isolation test: A's
`finish_worker` on a slow git (a hook that sleeps) does not hold B's hooks and calls past the
threshold. Live run; manual check on both machines.
Touches: src/lado/runtime.py (finish_worker, close_worker, remove_work), src/lado/mcp_server.py
Notes: from S12, the session's record and `agent_env.acting_for` exist: `finish_worker` binds
the session's tmux socket and recorded environment (git runs with the session's, not the
server's). The checklist traps of S12's Mac run go into the brief: in zsh a tmux target
`-t '=name'` is quoted (an unquoted `=word` is zsh's equals expansion), measurements run
`awk`/`sort` under `LC_ALL=C` (a Russian locale reads 3.41 as 3), each trial repository has
its own commit author, leftovers are found with `find`, not bare globs (zsh's "no matches
found"). LAD-386 (a message to a closed window sometimes not refused in `server` mode) sits in
the code `finish_worker` closes windows with: the step looks at it, as a finding if it is
the product's.

### S14a — M2a-10, part 1a: long operations, on `finish_worker`
Status: done (LAD-388, PR #438, merged f5d954cc on 2026-12-10; the former S14a split in two at
S13's review, approved at #832). In `server` mode a long call (`LONG_TOOLS`: `finish_worker`, 120 s)
runs on a thread of its own; within 2 s the server answers its result or its operation (the call's
id, 202), and `lado mcp` polls `POST /mcp/operation` in 10 s waits to the result or the deadline:
409 `restarted`, 404 `unknown operation`, a result kept 10 min; a second finish of the same worker
while one runs is refused; LADO's tool timeout 150 s written into each CLI's config in `server`
mode only (Claude Code `timeout`, Codex `tool_timeout_sec`, Kilo and OpenCode `timeout`). No
schema step: the operation is the call's row in `agent_requests`; no CHANGELOG line. The CLIs'
default tool timeouts measured (task 1.1): Kilo 7.8.40 and OpenCode 1.18.35 cut at 60 s, Codex
0.162 waited past 200 s, Claude Code 2.1.295 waits and does not background the call (the design
had assumed Codex at 60 s). Figures, median of 20 (main → branch): a quick `finish_worker` in
`server` mode 28.0 → 26.8 ms; the hook 96.3 → 96.8 ms and `list_agents` 3.5 ms in the default mode.
Live: the new case (a finish held 70 s) on the four CLIs, red without LADO's timeout on Kilo.
Manual checks passed on `lado-check` (Kilo 7.8.40, OpenCode 1.19.6) and macOS (Claude Code
2.1.341) on head 9eca98b9, the checklist fixed between them (3 fixes). Declined: F1 (minor,
#834): a lado.db busy over 2 s on a call's first write gives "no longer knows … check
list_agents" instead of the automatic repeat.
Check: long operations as the spec says (the result within 2 s, else an operation id polled
up to the tool's deadline; a result kept 10 min; another launch's id 404; an unknown id
after a restart ends the call with "check list_agents"; the operation not stopped), with
their table's way back (a schema bump unless an earlier one carries it, `lado update
<previous>` on a test home), built on the one heavy tool already in the server that can run
past 50 s: `finish_worker` on a slow git (S13's "did not answer within 50 s" ends); the
isolation test with a held long operation; `test_agents.py` in both modes. Live run; manual
check on both machines.
Touches: src/lado/agent_client.py, src/lado/agent_api.py, src/lado/mcp_stdio.py, src/lado/state.py, src/lado/runtime.py (finish_worker)

### S14a2 — M2a-10, part 1b: `spawn_worker` on the server
Status: done (LAD-389, PR #439, merged 62de0f6e on 2026-12-10; started without a gate after
S14a's review). In `server` mode `spawn_worker` (plain and for a run) runs in the server as a long
operation (`LONG_TOOLS`, 120 s), its whole start on the session's recorded environment and socket:
one resolution of the layers per call (`runtime.spawning`), all its git on it, the providers'
git too (`gitpaths.GIT_ENV`); `LADO_AGENT_API`, `LADO_ENV_DIR`, `LADO_REPOS` from the record;
Codex without the `os.environ` fallback; no login shell, secret layer or git in the agent's
tree (a test). One start of a name at a time ("still running; check list_agents"); a retry with
the name of a cut start clears its empty leftover (no commit beyond the session's `HEAD`,
nothing uncommitted or ignored), one with work is refused naming the git to remove it; both
modes (#11620). No schema step, no CHANGELOG line. Figures (container, main → branch): a
default-mode spawn 43.3 → 47.5 ms, a `server`-mode spawn 43.8 → 82.5 ms (+74 % against the
default mode, ≈ 35 ms, accepted at #841; a real CLI's start 0.5-1.7 s), the hook 99.6 → 106.2 ms
(+6.6 %, under the 10 % threshold), `list_agents` 5.6 ms. Live: the new case on Codex, Kilo and
OpenCode; Claude Code skipped (the live token's supervisor cannot spawn, on `main` too: BACKLOG).
Manual checks passed on `lado-check` (Kilo 7.8.40, OpenCode 1.19.6) and macOS (Claude Code
2.1.341, the keychain read from a server an agent's process started) on head 7cdd6bda, the
checklist fixed between them (3 fixes; its step 3 had killed the server before git began, so on
Kilo the leftover's clearing went unexercised). Not checked: the login window and its write to
the keychain (optional, the human's choice, #11622) → S15. Declined: E2 (two processes starting
one name at once; one process starts a session's workers in each mode).
Check: on S14a's long operations, `spawn_worker` runs in the server with the session's recorded
environment (S12); no `$SHELL -ilc`, secret layer or `git worktree add` in the agent's
process tree; `test_agents.py` and the canaries `test_project_secrets_canary.py`,
`test_model_settings_canary.py` in both modes; the isolation test with a slow spawn.
**macOS:** a worker spawned by a server started from a hook and from ssh can read its login
from the keychain (`gui_session.py`). S8's Mac check proved only the read (a server a hook
started shows Claude Code logged in from the login keychain); the login window and its
write to the keychain from such a server stay to check here, on an account where logging
out is acceptable. Live run; manual check on both machines.
Touches: src/lado/runtime.py (spawn_worker, agent_layers), src/lado/mcp_server.py, src/lado/mcp_stdio.py
Notes: from S12's proposal ("Out of scope"): the variables only a launch needs (the agent's
`TMPDIR` under the layers', `LADO_AGENT_API`, the launch variables, Codex's `spec.environ or
os.environ`, where `gui_session` places the agent, `PATH` in `runtime.check_repo`) move here.

### S14b — M2a-10, part 2: `flow_start` and `flow_cancel` on the server
Status: done (LAD-390, PR #441, merged f392666e on 2026-12-11; approved at step_ok #843). In
`server` mode `flow_start` and `flow_cancel` run in the server as long operations (120 s); a
start's git and a run's end (`flow_advance`) on the session's recorded environment, resolved
before anything is stored (a session without the record refused, the run left as it was); one
start per run folder, one cancel per run; a retry clears a cut start's empty leftover, never a
branch a run or worker of the session has (review F4, fixed); a repeated cancel closes the
workers a cut cancel left. In both modes the UI's Finish and a gate's answer that ends a run act
for the session (its environment and tmux socket; refused for a session without the record,
#845), and a finish is refused while another of the same worker runs in any process (a lock
file per worker). The isolation test shown red once (A's start holding the run guard: B's
cancel 6.5 s), then green. CHANGELOG line under 0.52.0 (Fixed). Figures (medians of 20):
default-mode hook 90.5 → 92.1 ms (+1.8 %), `list_agents` 3.9 → 4.0 ms; `flow_start` 19.1 →
20.9 ms default, 26.0 ms `server` (+24 % over the default, ≈ 5 ms, past the brief's 20 %:
accepted with the merge #854); the UI's Finish with the session's login shell 60.5 → 73.3 ms.
Live: the new case on the four CLIs. Manual checks passed on `lado-check` (Kilo 7.8.40,
OpenCode 1.19.6, 16/16) and macOS (Claude Code 2.1.341, 8/8) on head 2a4b3f12, the checklist
fixed between them (the gate's id taken by a command) and after the Mac (zsh does not split
`$ours`). Declined: F2 (a session from before the recorded socket), F3 (no integration test of
a restart during `flow_cancel`), F5 (locks at `forget`), F6 (a run start and a worker start of
one folder at the same instant) → Later. Ignored files at a finish stay in BACKLOG (#11812).
Out of scope: the UI's git reads (the finish preview, an agent's details) stay on the server's
environment → Later.
Check: in `server` mode `flow_start` and `flow_cancel` run in the server as S14a's long
operations; `test_flow_runs.py` in both modes; a run started by a supervisor whose call was
cut by a server restart is found by `flow_status`, never started twice; the isolation test
with a slow `flow_start`, shown red once (A's held call made to block B: the test catches it).
Live run; manual check on both machines.
Touches: src/lado/runs.py, src/lado/mcp_server.py
Notes: from S13 (the human's answer #11523, 2026-12-10): `flow_advance` already runs in the
server (S11), and at a run's end state it removes the run's worktree and branch and closes
its workers' windows with git on the server's own environment (PATH, HOME, git config and
hooks), not the session's; the product's docs name it under "Not built yet". This step moves
that git onto the session's recorded environment with `flow_start`/`flow_cancel`, with an
order for a session without the record (its refusal must not leave a run half closed).
From S13's review (found on the way): the UI's Finish button (`server/app.py`, the worker's
finish) runs its git on `lado server`'s own environment too, older than the epic; the same
rule (a server's git for a session runs on the session's recorded environment) covers it here.
From S14a's ledger ("Not checked"): `lado finish` from the CLI and the UI's Finish button run in
another process and are not kept out by the server's one-finish-at-a-time set (its design's D5);
decide here whether the button polls the same operation (S14a's "Out of scope").
From S14a2's ledger ("Not checked"): no step has shown the isolation test red: the test is
carried from S4 on and only ever passed; this step makes it fail once on purpose (A's long
call holding what B needs) and records the command and output. From S14a2's checks: a
checklist that kills the server mid-call waits for a mark of the call's held part (git's hold
began), never a fixed sleep: a CLI's model check before git takes seconds (Kilo ≈ 5.5 s).

### S15 — M2a-11: `start_session` on the server
Status: done (LAD-395, PR #445, merge 3cd015df; in `server` mode `start_session` is a long call made by `lado server`, acting for the calling session: the new session records the caller's record (#12083), its folder check, commit authors and workspace (`LADO_REPOS`) come from it; `lado mcp` in `server` mode loads no MCP SDK for any call; one start of a name at a time; only `lado attach` forces the server's start (F10); the isolation test shown red once (B's `list_agents` 7.07 s against 0.03 s); `start_session` in `server` mode 0.070 s against 0.054 s in the default mode (+30 %, over the brief's 20 %, accepted by the human); hook and `list_agents` unchanged; no schema change, no CHANGELOG line; the spec's sentence on the supervisor's `lado mcp` process tree narrowed: a server that `lado mcp` started on demand is its child (the human's 2a; the detach in S18a); declined F5 (the human's own `lado start` of a name being started gets the agent's wording), F9 (no test of the narrowed scenario); manual check passed on `lado-check` (Kilo 7.8.40, OpenCode 1.19.6) and macOS (Claude Code 2.1.345, keychain login; the login window not run, the human's choice); live 3 of 3 on the final head, Claude Code skipped: the live token has no login)
Check: in `server` mode `start_session` runs in the server, which runs the new session's
pass itself (S9); no process of an agent's tree is the parent of a loop (a test);
`test_session_start.py` in both modes; the isolation test with a slow start, shown red once
(as in S14b); the keychain
check on macOS as in S14a. Live run; manual check on both machines.
From S14a2 (#11622, the human's choice): the login window and its write to the keychain from a
server an agent's process started were not checked (the read was); offer it here again as an
optional last step of the Mac check, with the logout's warning.
From S14b: the helper that acts for a session outside an agent's call
(`runtime.acting_for_session`, the UI's Finish and gate answer) is the one to reuse for a
session started from the UI; `docs/design/agent-api.md` says "`lado update` starts every
session again" (two places): it starts again only the sessions running at the update, the
others get the record at their next `lado start`; correct the wording with this step's docs.
Decide which environment the new session records when the server starts it: the calling
session's recorded one (as the default mode takes the supervisor's `lado mcp`'s), never the
server's own.
Notes: from S9's review (F10, declined there): `loop.ensure(force=True)` also serves
`start_session`'s "already running" branch, so an agent's `start_session` of a running
session passes the server's 10 s start throttle; `force` belongs to `lado attach` only
(`ensure(force=...)`), decided when `start_session` moves here.
Touches: src/lado/runtime.py (start_approved_session), src/lado/loop.py, src/lado/mcp_server.py

### S16 — M2a-14: agent key rotation
Status: moved to M2b (the human, step_ok #867, 2026-12-11), after M2b-8; not a step of this epic any more: every agent runs as LADO's user and can read `LADO_HOME/agent-api/keys`, so a rotated key protects nothing until M2b takes `LADO_HOME` out of the agents' reach (M2b-5, M2b-8)
Check: a new key made current on demand (a CLI command or a doctor action: the design
proposes, the human chooses); new launches signed by it; a token of the old key verifies
while its launch runs; the old key retired after its last launch ends; a rotation under a
running session changes no agent's status and fails no message; never sets S7's refused
mark; a requirement added to `openspec/specs/agent-token`; the docs describe the command;
CHANGELOG `### Added` if users get a command. Manual check on both machines.
Touches: src/lado/agent_token.py, src/lado/runtime.py, src/lado/cli.py or src/lado/doctor.py, openspec/specs/agent-token

### S17 — M2a-11b: the spec's numbers measured before the default
Status: done (LAD-397, PR #446, merge 5f641766 on 2026-12-14; approved at step_ok #867). Every
number of the spec measured and kept (one rule: a bound kept while the slowest run on the slowest
machine takes at most half of it; the table in `docs/design/agent-api.md`, "The numbers,
measured"); the hook table has no "not checked" row left; the false `server_unreachable` at a
start fixed in its cause: `lado server` loads the MCP SDK before it takes agents (Kilo's
`tui.ready` answered in 0.044 s against 0.48 s on `lado-check`), so the server starts 0.2–1.2 s
later and holds about 27 MB more, in either mode (the human's A, 2026-12-13; CHANGELOG
`### Fixed`); the unit test red on main; no schema change. Figures (`server` against the default
mode): `list_agents` container 5.8/3.5 ms, `lado-check` 31.9/17.6, Mac 11.6/6.8 (accepted, the
machine); `list_models` 2.3 s, 7.9 s (Kilo 5.17 + OpenCode 2.63, one after the other: LAD-399),
3.0 s; the server's CPU at rest with 0/1/5 sessions: container 0.32/0.58/2.98 s/min, `lado-check`
0.44/1.04/4.48 (Kilo) and 5.42 at five (OpenCode), Mac 0.80/1.48/5.34 (LAD-400); `lado start`
`lado-check` 3.0 s median (3.3 slowest, 10.05 the host's first), Mac 1.22 s (3.51 first);
`flow_start` +5.6 ms, `start_session` +31 %, Finish 18.7 ms, Kilo's model check 1.6 s (container)
and 5.17 s (`lado-check`); a message no server confirmed typed again 75.2 s after the start
(`START_HOLD` 60 s kept). No false notice in 40 cold starts on `lado-check` (Kilo 7.8.40,
OpenCode 1.19.6) and 23 on the Mac (Claude Code 2.1.345, 3 with the UI's page open). Not
measured: 24 h of `KEEP_EVENTS` over a night, a 10-minute outage (both kept, risk named). Tasks
born: LAD-398, LAD-399, LAD-400, LAD-401, LAD-402 (Later or the steps below)
Check: the spec's numbers (10 s, 2 s, 60 s, 25 s, 24 h, 10 min, 120 s, the queue's caps)
measured in `server` mode on Linux (the supervisor) and on the human's Mac (by a checklist
the step writes), changed in the spec where the measurement says so; the hook table has no
"not checked" left in the rows the spec names (S1 did them; any CLI version change since,
rechecked); the dogfooding's findings since S11 resolved or placed.
Notes: from S4: the late turn's end (a turn end reaching LADO after the next turn's start)
was never hit by hand: Claude Code refuses an unknown model in `/model`, and Kilo held the
next prompt. A way to provoke it (an unreachable `ANTHROPIC_BASE_URL` for a turn, or a
CLI's error injected) belongs to the hook table's recheck here. From S9: the server's CPU
at rest with sessions in `server` mode (one measurement each): 0.38 s/min with none, 0.62
with one, 2.44 with five, i.e. about 1.8× a `lado loop`'s per session at five; measure
it as a median here and say whether it needs work before the default. From S11: a simple
tool call in `server` mode ≈ 7 ms against 3.6 ms in the default mode (a SDK session per call
≈ 3.2 ms; keeping it between calls is the known way to save it), accepted for now at #791;
measure it with the rest. From S11's Mac check: a message whose typing a killed server left
unconfirmed is typed again only after `START_HOLD` (60 s after the new server's start) plus
the first retry delay (15 s), and the agent shows `busy` meanwhile (≈ 75–80 s seen); by design
(S7), but measure whether 60 s is the right hold.
From the RC 0.51.0rc1 check on `lado-check` (2026-12-09): 16 s after a session's first start in
`server` mode the feed showed `server_unreachable (… its hooks tried for 3 s, 1 of its events
waited in its queue)` while the server was up: it did not answer Kilo's `tui.ready` event in
the hook's time (`hooks.log`); nothing lost, but a false outage notice. Measure the first
events' answer time after a start and fix the notice's threshold or the cause.
From S12: `list_models` in `server` mode takes 2.4-8.2 s (Mac 3.19 s, `lado-check` 8.21 s),
nearly all of it each installed CLI's own list run one after another (`kilo models`,
`opencode models`, `codex debug models`); measure it with the rest and say whether a cache
of the lists or asking the CLIs in parallel is worth a task. From S14a2: each spawn runs the
CLI's model check (Kilo's `kilo models` ≈ 5.5 s, in both modes); and a `server`-mode spawn is
≈ 35 ms over the default mode's (accepted at #841); measure both here. From S14b: `flow_start`
in `server` mode ≈ 5 ms (+24 %) over the default mode's, and the UI's Finish 60.5 → 73.3 ms
with the session's login shell; measure with the rest. From S15: `start_session` in `server`
mode 0.070 s against 0.054 s in the default mode (+16 ms: the long call's thread, the HTTP
round trip, the server's resolve; accepted by the human); measure with the rest.
Touches: openspec/specs/agent-api, docs/design/agents.md, tests/smoke/, tests/live/

### S18a — M2a-12, part 1: a server started on demand outlives the agent that started it
Status: done (LAD-403, PR #447, merge f937ad81; design #872, merge #876; a launcher in a session of its own starts the server and exits, so the system adopts it: parent 1 (`systemd` on `lado-check`, `launchd` on the Mac), its pgid and sid its own pid, with Kilo, OpenCode and Claude Code; `Started` carries the server's pid; the 10 s start stamp goes once uvicorn serves (`app.Server(serving=…)`; review F1: before, right after `server.json`, a server failing at its start was restarted by every client); `lado stop` of A leaves the server, the same pid, and B's held `spawn_worker` ends, 0 "restarted during", 0 `server:died`; a server killed 3.4–4.4 s after its start came back 0.5–0.7 s (Mac) and 1.1–1.7 s (`lado-check`) after the kill, 9 of 9 rounds, no notice on the Mac; the keychain login of a session the detached server starts (from the UI, on a fresh tmux server) works on the Mac; the `agent-api` spec's exception dropped, two requirements added; the start on demand +44 ms (604 → 648 ms, threshold +300), the turn-end hook +4.3 % (44.6 → 46.5 ms, threshold +10 %), `list_agents` 0 %; smoke `-k outlives` on the four CLIs; live run of the four CLIs green before the last fix (it changes only when the stamp goes); CHANGELOG 0.52.0 Fixed; no schema change; one OpenCode notice on `lado-check` (an agent's `lado mcp` started the server while its `tui.ready` hook found no socket and queued): S17b; CI red on the archive commit for fastq@1.20.4 without provenance: LAD-404 merged first, the human's option 2)
Check: a server a hook or `lado mcp` started on demand is no child of it (its own session and
process group): stopping the session whose agent started it ends no other session's work, with
all four CLIs (Kilo seen killing its MCP child's tree, S14a); the `agent-api` spec's exception
for that server in "start_session runs in the server on the calling session's record" dropped;
a server that died within 10 s of its start comes back for a hook within the hook's budget (not
held by the start throttle). Negative test red first; integration tests in both modes; manual
check on `lado-check` (Kilo, OpenCode) and the human's Mac (Claude Code).
Touches: src/lado/server_start.py, src/lado/agent_client.py, openspec/specs/agent-api, tests/integration/test_server_on_demand.py
Notes: from S14a's check on `lado-check` (2026-12-10, found on the way, outside its PR): a server a
Kilo agent's `lado mcp` started on demand ends ("Shutting down" on a signal, no `server:died`)
3 s after `lado stop` of that agent's session, so stopping session A ends the server for every
session and a long operation of session B ends with "restarted during"; LADO recovers on the
next call. Likely Kilo killing its MCP child's process tree at its exit; not checked with
OpenCode or on `main`; `server_start.py` unchanged since LAD-374. The isolation requirement
covers it: a server started on demand must outlive the agent that started it (its own session
and process group); check all four CLIs here. From S15 (the human's 2a, 2026-12-11): `server_start.start`
(Popen with `start_new_session`, no double fork) leaves the server a child of the `lado mcp`
that started it, so the processes of a call it serves have that `lado mcp` among their
ancestors; the `agent-api` spec's requirement "start_session runs in the server on the
calling session's record" names it as the exception: detach the server here and drop the exception.
The start throttle (10 s after the last start): a `lado mcp` started within 10 s of a server's
start that then died exits "unreachable" (BACKLOG, PR #424; seen in S10's checks on both
machines); `lado attach` passes it since S9 (F8). From S17 (BACKLOG, "A server that dies within
10 s of its start comes back only after the throttle"): with the fake agent a server killed 2.6 s
after its start came back 7.9 s after the kill, the hook answered at 8.5 s of its 10 s; a cold
start of 3.5 s on `lado-check` would pass the budget and queue with a notice. Decide here that a
hook's start is not held by the throttle of a start whose server is gone (or the throttle is
shorter than the hook's budget less a cold start).
Left by S18a (its proposal's "Out of scope"): a long-lived `lado mcp` that started a server
which later died starts no second one (at most once per process); the `lado loop` that
`start_session` starts in the default mode stays a child of the supervisor's `lado mcp`; a CLI
that adopts orphans (`PR_SET_CHILD_SUBREAPER`) would stay the server's parent (none of the four
does: the manual checks print it).

### S18a2 — M2a-12, part 2: stopping, updating and uninstalling around sessions
Status: done (LAD-406, PR #449, merge a0f62aee; design #884 with the human's #12534 — refuse only while `server`-mode sessions run, `--force` — and #12536 — `lado ui --host/--port` moves a running server, in this step; merge #885; `lado server stop` refuses (exit 1) naming the sessions, `lado stop --all` and `--force`; the default mode, the container and no sessions as before; the dialog "Open LADO on another device" and the version banner say `lado ui …`; a client queues at once (or `lado mcp` fails) while the server's lock and `update.lock` are both held: the hook 9626 → 102 ms, `lado update` with sessions 21.2 s on the Mac, 30–35 s on `lado-check`, 4.46 s = main in the container, no hook waited; a dead server's socket goes with its `server.json` (`running()`, `serve()`, `lado uninstall`), none left on either machine; "transport write blocked" came from each `subscriptions/listen`, not the stop (1.0 s → 0.006 s, 0 lines); what a stop waits for unchanged and written in the spec; hook 118 → 109 ms, `list_agents` 7 → 6 ms; live run of the four CLIs green; `lado-check` (Kilo, OpenCode) and the human's Mac (Claude Code, auto-updated 2.1.346 → 2.1.347 mid-run) passed with no product defect; CHANGELOG 0.52.0 two Improved, one Fixed; no schema change; the integrator's flake: LAD-407)
Check: `lado server stop` with sessions running behaves as Q-2 decides, in both modes;
`lado update`, `lado uninstall` and the session stop paths stop and start the server in
order (`test_update_process.py`, `test_uninstall_process.py`); `lado uninstall` leaves no
`/tmp/lado-<uid>/api-<h>.sock` and no queue folder; the docs describe it (docs/cli.md);
a CHANGELOG line for the changed `lado server stop`. Manual check on both machines and the
Docker image, including an update with running sessions in `server` mode (the human's
dogfooding).
Touches: src/lado/server/run.py, src/lado/cli.py, src/lado/self_update.py, src/lado/uninstall.py, docs/cli.md, CHANGELOG.md
Notes: from S8's Mac check: while the server is held down by its lock (`lado update`,
`lado uninstall`), each hook retries for its 10 s before it queues, so a Claude Code turn
(two hooks) takes about 20 s longer; measure it on an update with running sessions and
decide whether a hook that sees the lock held queues at once. A server killed with
`kill -9` leaves its socket file `/tmp/lado-<uid>/api-<h>.sock` (S8's checks; on macOS S17's
run saw `lado server stop` remove its own); whoever clears the dead server's `server.json`
could remove it too (with this step's "no socket left").
From S13's Mac check: `lado server stop` did not wait for a git a hook held (the cut call
ended in 3.66 s on macOS, 5-10 s on Linux, where the stop waited); the result was right (the
orphaned git finished, the repeat saw it done); and each stop writes `shutdown error response for
request 'listen:0' gave up: transport write blocked` into `server.log` (four times for one
server). Decide here what a stop waits for and silence or explain the line.

### S18a3 — M2a-12, part 3: commands follow a session's recorded tmux socket
Status: done (LAD-408, PR #452, merge d5d14f62; split from the former S18a at the S17 review, approved at step_ok #870; design #896 with the human's #12764 — `start` over a session running on another socket refuses naming the socket, with `lado attach`; merge #898; `lado update` and its rollback resume each session with `LADO_TMUX_SOCKET` set to its recorded socket (no new option, so an update back to an older LADO resumes right too), `lado attach` and the session's `lado loop` run on the recorded socket (the loop brought back by `attach` from another shell no longer ends at once), `start` over a running session on another socket refuses with exit 1, every printed resume command (`runtime.resume_command`, the UI's update plan too: review F1) starts with `LADO_TMUX_SOCKET=<sock> ` when the socket is not the shell's; a session that recorded none as before; live run of the four CLIs green; `lado-check` (Kilo 7.9.0, OpenCode 1.19.6) and the human's Mac (Claude Code 2.1.348 → 2.1.351 auto-updated mid-run despite `DISABLE_AUTOUPDATER=1`) passed with no product defect, no `errors.jsonl`, update from another socket 4.4 s (`server`) and 1.1 s (default) on the Mac; spec `session-stop` three requirements; CHANGELOG 0.52.0 Fixed; no schema change)
Check: `lado update` (and its rollback), `lado attach` and `lado start` over a running session
use the session's recorded `LADO_TMUX_SOCKET`, not the caller's: an update from a shell on
another socket resumes the session on its own socket; `attach` from another socket attaches;
`start` over a running session on another socket refuses or attaches instead of starting a
second one; tests in both modes; manual check on both machines.
Touches: src/lado/self_update.py, src/lado/cli.py, src/lado/runtime.py
Notes: from S12 (F2, and its proposal's "Out of scope"): a `lado update` from a shell on another
`LADO_TMUX_SOCKET` now sees a session on its recorded socket running, stops it there and
resumes it with `lado start` on the updater's socket (the session moves tmux servers;
`self_update.command` and the rollback path carry no socket); `lado attach` from another
socket reads the session as gone, and `lado start` over a running session on another socket
marks it stopped and starts a new one while its old windows run. S12's analyst asked the human
(a separate task, recommended); no task was created; at S13's `step_ok` (#824, 2026-12-10)
the human chose S18a (now this part).

### S17b — the notice tells "unreachable" from "answered late"
Status: done (LAD-398, PR #453, merge 0892663e; created 2026-12-13; made a step before the default at the S17 review, approved at step_ok #870; questions #12919 — a late answer shows nothing in the feed — and #12921 — the queue entry's optional `cause` field is part of the step; design #905 approved with the human's rule: events queued as `late` or `starting` for over a minute still give the notice, with its old text; merge #907. A hook writes the cause of each queued event (`late`: the server took the connection and answered past the budget or 503 busy; `starting`: nothing listened while this process's server ran or the server's lock was held; `unreachable` otherwise; an entry without the field reads as `unreachable`, `FORMAT` 1), and a hook that finds a server starting retries within its own budget, a one-attempt notification too; the feed's notice counts only `unreachable` entries, lost ones and those waiting over 60 s (`agent_socket.WAITED_LONG`); `hooks.log` lines end `; queued (late)` / `; queued (starting)`; budgets unchanged; hook time unchanged (default 0.1009/0.1005 s, `server` 0.1082/0.1078 s, main/branch); live run of the four CLIs green; `lado-check` (Kilo 7.9.0, OpenCode 1.19.6) and the human's Mac (Claude Code 2.1.351, not updated) passed with no product defect, no `errors.jsonl`; a self-started server answered the hook live in 0.8 s on the Mac (`server.json` 0.7 s after the hook's start) and was always `queued (starting)` on `lado-check`, where the server listens ~2.04 s after its start, past the hook's 2 s; CHANGELOG 0.52.0 Fixed; no schema change; the merge's CI met a new flake, `test_no_tmux_is_told_as_its_reason` (`integration (3.10, inprocess, 3)`, run 50268694705, passed on one rerun) — the integrator's question #13015 about a task for it waits for the human)
Check: a hook whose server takes the connection but answers past the hook's budget gives no
"could not be reached" notice (or one of its own, honest wording); a socket with nothing
listening still gives it; a hook that started the server waits for it within its budget before
it sends, so its event is not queued (S8's N1, met again in S17's Mac run, 7a); negative tests
red first; manual check on both machines.
Touches: src/lado/agent_client.py, src/lado/server/agent_socket.py, src/lado/server_start.py, openspec/specs/agent-api
Notes: from S17: the developer's container check held the database 3 s while Kilo's `tui.silent`
came: the server ran, answered past 2 s, the event queued and the feed showed the RC's very
text. From S8 and S17's Mac run (7a, round 2): `PostToolUseFailure` started the server and
queued its own event at once (`started lado server (pid …)`, then `nothing listens at the
address; queued`), a notice one second wide. Both seen by every user once `server` mode is the
default (the human, 2026-12-13 and 2026-12-14). From S18a: on `lado-check` (OpenCode) an agent's
`lado mcp` started the server while the same agent's `tui.ready` hook found no socket yet and
queued: one notice for worker w1, the same class; and a hook that started a server which died
before answering starts no second one and queues (the developer's build note).

### S17c — the server's CPU at rest
Status: done (LAD-400, PR #454, merge 1706165d; created 2026-12-14, low priority; made a step before the default at the S17 review, approved at step_ok #870; the human's bar #13055 replaced the Check's "within 25 %": with 5 sessions at most 3.05 s/min on every machine and at most half of main's on the same machine; design #917 (hotfix session-passes-keep-connection), merge #918. Cause: every `state` call opened a new connection to `lado.db` and SQLite parsed the whole schema each time, about eight times per session's pass every 2 s; `state.kept_connection()` keeps one connection per thread block, with no transaction or read snapshot between calls, the schema checked at each call and a replaced or removed `lado.db` opened again; `loop.passes` (the server and `lado loop`) and `Keeper.run` use it; intervals, checks, delivery and notices unchanged. The server's CPU at rest with 0/1/5 sessions, main → branch: container (fake agent) 0.16/0.28/2.02 → 0.12/0.08/0.46, container (Kilo) 0.32/0.62/3.60 → 0.20/0.32/0.60, `lado-check` Kilo 3.42 → 0.78 and OpenCode 3.70 → 0.76 at five, the Mac (Claude Code) 0.52/1.20/7.38 → 0.24/0.54/1.48 (run 1: 8.20 → 1.88): 4–5 times less at five; delivery to an idle agent 0.073 → 0.064 s; the container tests' helper reads a copy of `lado.db` with its `-wal` (a killed `lado loop` keeps the WAL unmerged; accepted deviation); review: F1 and F2 declined ("Later"); no live run (no path to a CLI changed); manual check passed on `lado-check` (Kilo 7.9.0, OpenCode 1.19.6) and the human's Mac twice (Claude Code 2.1.351 → 2.1.353, updating itself mid-check both times); CHANGELOG 0.52.0 Fixed; no schema change; tasks born: LAD-410 (the JS flake of the OpenCode TUI plugin, the human's yes #13070); the `lado stop` failure in `terminal.close_viewers` with sessions left on the socket into BACKLOG)
Check: the server's CPU at rest with 5 sessions within 25 % of the earlier figures (2.44 s/min,
S9) on the Mac and `lado-check`, by S17's step 3; what the server does per session at rest named
(passes, tmux polling, the queue's read every 2 s).
Touches: src/lado/server/run.py, src/lado/loop.py
Notes: from S17: container 0.32/0.58/2.98 s/min with 0/1/5 sessions, `lado-check` 0.44/1.04/4.48
(Kilo) and 5.42 at five (OpenCode), Mac 0.80/1.48/5.34 (peak 8.76); past D6 on both machines; the
human: a task of low priority, before the default (2026-12-14).

### S18a4 — before the flip: what every user meets once `server` mode is the default
Status: done (LAD-411, PR #455, merge 44f868dd; split from S18b at the S17c review, approved at step_ok #924; the human's choices #13140 (`lado update` resumes each session in the mode it recorded, `inprocess` when none, the server first when any stopped session was in `server` mode; the printed "start it by hand" command names `LADO_AGENT_API=…` when the mode differs), #13142 (the `lado server` hint by situation: `open it with lado ui` for the same address, `lado ui --host … --port …` for another, in LADO's container that `.env` sets the address; then `lado server stop`, or the running `server`-mode sessions and `--force`), #13144 (`started by update` in `server.log`, through `LADO_STARTED_BY`, kept from the server's and the agents' environment; an older version ignores it), #13146 (the cold start measured only); design #927 (tweak server-hints-and-resume-mode), merge #928; `server.log`'s start line now comes before the start's warnings; cold start, median of 10 with `uv run`'s own start, main ≈ branch: container ≈ 0.6 s, `lado-check` Kilo 2.28/2.28 → 2.25/2.29 s and OpenCode 2.34/2.28 → 2.32/2.29 s, the Mac 0.546/0.547 → 0.546/0.546 s; a hook that started the server: the Mac 0.7 s, answered live; `lado-check` 2.0 s (Kilo, live) and 2.6 s (OpenCode, one event `queued (starting)`, no notice): known, measured only; figures in `docs/design/agent-api.md`; review: F1 (the container's hint) fixed red first, F3 declined ("Later"), the external round's E1–E3 refuted; no live run (no path to a CLI changed); manual check passed on `lado-check` (Kilo 7.10.0, OpenCode 1.19.6) and the human's Mac (Claude Code 2.1.353, no self-update this time), two macOS-only checklist defects fixed in the PR body; CHANGELOG 0.52.0 Fixed (three lines, the blank line closed); no schema change; no task born)
Check: `lado server` over a running server points to what works (`lado ui --host/--port` to
move it, or `--force`), not to `lado server stop` that refuses while `server`-mode sessions run;
the warning "listens on 0.0.0.0 …" reads as the new server's in `server.log`; the server an
update brings back is told from the human's `lado ui` in `server.log` (its own label, or why
not); `lado update` resumes each session in the Agent API mode it recorded, or the step says
why it keeps the updater's (the human's choice at design); a hook that started the server on a
slow host (`lado-check`, listening ~2.04 s after a cold start, past the hook's 2 s) gets its
event through without a notice, measured on `lado-check` and the Mac, with what was changed or
why nothing; the blank line inside 0.52.0's `### Fixed` closed. Negative tests red first; tests
in both modes; manual check on `lado-check` (Kilo, OpenCode) and the human's Mac (Claude Code);
a live run if a hook's path or budget changes; CHANGELOG lines for what users see.
Touches: src/lado/server/run.py, src/lado/self_update.py, src/lado/server_start.py, src/lado/agent_client.py, CHANGELOG.md
Notes: from S18a2 (PR #449's ledger, declined F4 and F1; the human's Mac report): `lado server`
over a running server still says "stop it with `lado server stop`" (`server/run.py`), which refuses
while `server`-mode sessions run — with the flip nearly every user meets it: point it to
`lado ui --host/--port` (the move) or `--force`; the warning "listens on 0.0.0.0 …" is written
into `server.log` before the new server's header line, so it reads as the old server's; the blank
line inside 0.52.0's `### Fixed` in CHANGELOG.md (any pull request may close it first).
From S18a3 (LAD-408's design, out of scope): `lado update` resumes every session in the
updater's Agent API mode, not the mode the session recorded (as before S18a3); with the flip
decide whether a resume keeps each session's recorded mode (the mode orders the whole update:
the server first in `server` mode). Until then the human runs `lado update` from a shell with
`LADO_AGENT_API=server`. From S18a3's Mac report: the server an update brings back is logged
`started by ui` in `server.log` (the resume's `lado start` starts it through the UI path), so the
log does not tell an update's restart from the human's `lado ui`; with the flip every update does
this — give the update its own label or say why not. From S17b (PR #453, `lado-check`): the
server listens ~2.04 s after a cold start there (0.7 s on the Mac, 0.8 s in the container), past a
hook's 2 s budget, so a hook that started it queues its event `(starting)` and it arrives a pass
later, with no notice: with the flip every first start on such a host does this — measure the
start on `lado-check` in this step's check and say whether it needs work (the MCP SDK load S17
moved before the server takes agents is part of it). From S17c (the proposal's "Out of scope"):
the default mode, the cold start, `server.log` marks and the `lado server` hint were left to "a
later change": this step and S18b.

### S18b — M2a-12: the flip — `server` mode by default
Status: done, checks open until release 0.52.0 (LAD-412, PR #456, merge 14a0f11e; the human's choices at design: sessions started before the flip move by the update itself, since 0.51.0's update resumes them in the updater's environment, i.e. `server`; no UI notice (the UI already shows "reconnecting…" while its server is down); a rollback to a release before the flip resumes sessions in `inprocess` unless the shell sets `LADO_AGENT_API` (`SERVER_DEFAULT_SINCE = 0.52.0rc1`, said in the update's plan); CHANGELOG 0.52.0 Improved option 1; `agent_env.agent_api_mode` is the one place that names a launch's mode, `server` when unset; unit tests pinned to `inprocess`, CI's default `server` with the `inprocess` dimension kept; LADO asks its own server past `HTTP_PROXY`; doctor makes no `lado.db` in an empty home (E1); review: F1–F4, E1, E3 fixed, F5, E2, F6 declined ("Later"), R1 carried and not seen in the checks; the lead's `lado-check` run at cdde986e found a defect: an agent resumed by the update from 0.51.0 whose `lado mcp` started while 0.51.0's `lado ui --port` moved the server got `KeptDown`, gave up and had no LADO tools, its hook's queue entry gave a false `server_unreachable`; gate #936 rejected for it; fixed (82f216f6 red, 8c374d0e: the front retries `KeptDown` within `MCP_RETRY_FOR` 10 s, such a queue entry is `starting`), CHANGELOG Fixed line; `lado-check` again at 8c374d0e: the update from the real 0.51.0 five times with a rollback each (Kilo 2, OpenCode 3), the race seen in all three OpenCode updates, `server_unreachable 0, mcp_ready 1` each time; the human's Mac (Claude Code 2.1.353): steps 2–6 passed, the race seen there too and held; Docker: the image, `make test-container` 67 passed and the image switch passed on the Mac, the update with sessions not run (the block's gaps); live runs green (Claude Code 10+11 passed over two runs, one model typo); merged on gate #937; LAD-318 not closed in the tracker (State); no schema change; tasks born: LAD-413, LAD-414, LAD-415 (CI flakes))
Check: `LADO_AGENT_API` defaults to `server`; a native install runs `lado server` in the
background whenever a session runs; the CI default flips, the `inprocess` dimension stays;
docs/install.md, docs/cli.md and the design docs say the server always runs and why, and
`LADO_AGENT_API=inprocess` as the temporary way back; the CHANGELOG line (wording by the
human); the way back: `LADO_AGENT_API=inprocess` and `lado update <previous>`, both tried;
LAD-318 closed. Manual check on both machines and the Docker image, including an update with
running sessions from the latest release (0.51.0 on 2026-12-19; 0.52.0 if it is released first)
in the default mode to the flip; each session's mode after that update as the human chose at
design (see Notes, from S18a4). The epic closes after its release.
Touches: src/lado/agent_client.py (default), docs/install.md, docs/cli.md, docs/design/, CHANGELOG.md, .github/workflows/ci.yml
Notes: from S6 (#10381, and its archive's "Out of scope"): the server outage notice
(`server_unreachable`) is only an event in `lado log` today, the UI shows no agent events;
decide here how the UI shows it once the server mode is the default. From S17: the spec's numbers
are measured and kept (`docs/design/agent-api.md`); S17b, S17c and S18a4 come before this step.
The papercuts of S18a2, S18a3 and S17b's cold start that were this step's notes moved to S18a4
(S17c review). From S17c: the server's CPU at rest is now 0.5–1.5 s/min with 5 sessions on the
three machines; the flip's check may repeat S17c's step 2 on the release build. No release before the
flip: the human, 2026-12-19 (#13183), "выпустить всё вместе с включением": the flip's release is
0.52.0 with S12–S18a4's fixes and the default's change; its update check starts from 0.51.0 (Open
questions 5).
From S18a4 (PR #455; the lead's recommendation on #13140; its proposal's "Out of scope"): `lado
update` now resumes each session in the mode it recorded, so after the flip a session recorded
in `inprocess` (every session started before the flip without `LADO_AGENT_API`) stays
`inprocess` across updates until the human restarts it: the design asks the human how old
sessions move (a one-time, loud move to `server` by the update to the flip's release; a hint in
the UI and `lado ls` to restart; or staying as they are until M2a-13 removes the old path), and
the manual check's update shows it. The UI server an update brings back keeps the updater's
mode (it records none); with the flip that is `server` anyway: say so in docs/cli.md or check it.
`server.log` labels (`ui`, `cli:start`, `cli:attach`, `update`, `hook:…`, `mcp:…`) and the
`lado server` hint are in place for the flip. The cold start (≈ 2.3 s on `lado-check`, past a
hook's 2 s: the first event of a cold start may arrive a pass later, no notice) stays as measured;
if the flip's check shows it often, a task of its own (lazy imports, the SDK's load).

### S19 — the CI budget of `server` mode
Status: done (LAD-405, PR #457, merged 2026-12-20 as 6abb57bc; approved at `step_ok` #941 with the waiver of the live run and the manual checks; question #13316 answered "6 server jobs per Python, hash split"; design #943, merge #945). Server mode's integration tests run in 6 shards per Python (`inprocess` stays on 3), `timeout-minutes` 15 unchanged. The longest integration job: 511, 467 and 491 s on three PR runs (890 s on main before); main's run after the merge (50649675673): every integration job 344–470 s, the longest `integration (3.10, server, 1)` 470 s; attempt 1 red on one flake in `(3.10, server, 5)` (the test's `lado server` did not end in 10 s, `test_update_process.py::test_update_to_an_older_schema_…`; question #13349), attempt 2 green. Q-3 met again. 39 jobs in ≈ 9 min on the PR, no queue; `ci-ok` needs the whole integration matrix; both splits cover the same 489 tests. Leftover: a new slow test may land in a long shard (margin ≈ 190 s).
Check: every `integration` shard of both modes finishes within Q-3's bar (the longest at most
+50 % over the 388–466 s baseline, about 700 s) on two full CI runs of the pull request and on
main's next run after the merge, with `ci-ok` green on each, and the jobs' `timeout-minutes` keep
a real margin over the longest shard (at least 3 minutes); the sum of the integration jobs'
time recorded for information (#10241). No product code changes: CI, `tests/shard.py` and the
test fixtures only, so no live run and no manual check on the Mac or `lado-check` (proposed by
the lead for the human to confirm at `step_ok`: the standing rules ask them of steps that change
product code or how LADO talks to an agent CLI).
Touches: .github/workflows/ci.yml, tests/shard.py, Makefile (if the local shard count follows)
Notes: from the readiness check (docs/epics/lad-349/report.md, 90330142; artifact
`delivery-report`): since the flip CI runs `server` by default, and its shards take 630–916 s
against 311–467 s for `inprocess`, +85–96 % on the longest; `integration (3.10, server, 3)` was cut
at its 15-minute limit on PR #449, #452, #454 and on main's merge of #456 (run 50613904695,
attempt 1; 890 s on the rerun); three of twelve shards sit within a minute of the limit; the RC
needs a green CI on its commit (docs/release.md, 2). S5 measured +2 % when the dimension came;
S6–S18b's server work grew it. The shards split by a stable hash of the node id (`tests/shard.py`),
not by time: a split by measured durations, or a fourth `server` shard, or both. The lead
recommends keeping Q-3's bar (the human's decision #10307) and meeting it by splitting, not by
raising `timeout-minutes` alone; the human may replace the bar at `step_ok`. CI flakes born in
S18b (LAD-413, LAD-414, LAD-415) stay their own tasks unless one is the cause of a slow shard.

## Open questions
1. **Q-3**: decided 2026-12-03 (#10307): up to +50 % on the longest `integration` shard while both modes exist (S5 measured +2 %: 449 s against 388–466 s); the old mode's run goes with the old path. Not met since the flip (readiness check, 2026-12-20: up to 916 s, +96 %): S19; the bar kept at #941; met again by S19 (#457: longest 470–511 s).
2. **Q-2**, `lado server stop` with sessions running: decided in S18a2; recommended: refuse
   naming the sessions and `lado stop --all`, `--force` stops anyway.
3. **The release after S11**: asked at S11's review (`step_ok`); an RC freezes main for its time,
   the next step's run may start meanwhile only on the RC's rules (docs/release.md).
4. **WSL2**: no machine now; when one appears it joins every later step's manual check as
   a third platform (the human, 2026-12-02).
5. **A release of 0.52.0 before the flip** (S17c review; asked at the S18a4 review's `step_ok`):
   0.52.0 holds S12–S18a4's fixes; released before S18b, the flip's release carries only the
   default's change, its way back `lado update 0.52.0` keeps those fixes, and its update check
   starts from 0.52.0. Recommended: now, before S18b merges. **Decided 2026-12-19 (#13183): no**,
   everything goes out together with the flip, in one release.

## Later
- **LAD-354**: Claude Code's dialog at its start ("Autocompact…") may take a message LADO
  types and change the user's global setting — outside the epic, a task of its own on the
  human's yes at S3's `step_ok` (#725); seen in S2's manual check on macOS.
- **LAD-352** (done, PR #410, 107aa55e): the hook-wait smoke's teardown missed a Codex
  `PostToolUse` hook that started as the CLI ended; fixed outside the steps on the human's
  yes (#10085), as it reddened `ci-ok` on S2's pull request.
- **M2a-13, removing the in-process path** (the transport, `InThreadBackend`, the front's
  cache, `lado loop`, the CI dimension) — one minor release after the flip (Q-1) — the
  first step of M2b's epic (decisions.md, intake round 1) — M2b builds on the server mode
  alone.
- **Q-1**, how long the old path stays — decided at M2b's start — recommended one minor
  release.
- **Agents' errors in the statistics** (S3's review, residual risk accepted at merge): a
  client's error sent by `POST /errors` is checked by shape, but an identifier-shaped secret
  (`ghp_…`) can pass as a type or function name and reach the statistics when the human
  turned sending on. The full fix keeps the errors of agents' processes in the journal only;
  carried into S7's notes at S6's review (S6 only queued `/errors` reports).
- **LAD-355** (created by S3's developer on the human's yes, #10160): the flaky test
  `test_a_home_deleted_under_a_running_loop_is_not_made_again`; no longer on the board after
  the backlog triage (LAD-348): the same flake was fixed as LAD-344 (PR #413).
- **A message typed into a CLI still starting** (S4's check on `lado-check`): OpenCode's
  very first start on a host spent 2 min 39 s installing its plugin; a message LADO typed
  meanwhile was marked delivered, stayed in the input box and went out with the next one as
  one prompt. Nothing lost; not compared with `main`; message delivery at a CLI's start,
  not the Agent API. A BACKLOG entry or a task on the human's word.
- **Two Claude Code sessions started back to back** (S5b's check in LADO's container,
  `server` mode): the second stopped at Claude Code's "Quick safety check" (trust in the
  folder, default "No, exit"); one at a time passes. Likely the two starts writing Claude
  Code's trust record at once; not in the Agent API's path. A task on the human's word.
- **"1 undelivered message dropped" after a 402** (S5b's check on macOS, both modes): a
  session whose turn ended on a model server's refusal reports one undelivered message
  when stopped, though its first message was typed. Not compared with `main`, not mode
  specific. Looked at in S6's review: `lado stop` counts the recipient's messages never
  confirmed as taken or whose body it never read (`state.drop_undelivered`); the model
  refused with 402 before it took the first message, so the count is most likely right and
  only the word "undelivered" misleads after a typed message. Not reproduced or compared
  with `main`; no task unless the human wants the wording changed. Seen again in S7's
  checks (macOS and `lado-check`): `lado stop` of a session whose launch was marked refused
  says "2 undelivered messages dropped" for messages already failed, and `lado log` then
  shows them `[dropped]`, not `failed` (the stop rewrites their state). Same count; a small
  task with the wording, on the human's word.
- **A second journal line of a refused launch at its stop** (S7's checks, the default mode):
  the marked launch's `SessionEnd` hook is refused at `lado stop` and writes a second
  `hook:token` line with the same fingerprint; the rule is one per launch and reason.
  Harmless; with the item above.
- **Declined findings of S7 accepted at merge (#746):** F2, any `OSError` reading the key
  (EMFILE, EIO) marks a healthy launch for good (the spec's "cannot be read"; the way out
  named); F5, a marked launch ignores its own exit hook (the session loop sees the closed
  window).
- **A hook that started the server queues its own event** (S8's Mac check, N1): the hook
  starts the server, sends before the server listens and queues the event; it is applied at
  the next request (one `server_unreachable` notice, "1 of its events waited"), nothing lost.
  Waiting for the server it started (within its budget) would save the notice; small, on
  the human's word.
  Met again in S17's Mac run (7a): added to **LAD-398** (the human's yes, 2026-12-14).
- **Declined findings of S8** (PR #419's ledger): F4, `lado doctor` says `FAIL` during the
  fraction of a second a server starts; E3, two racing starters both write
  `started lado server` (the lock decides); G1, one cheap lock check per attempt when the
  starter has nothing to do. Old agents' stop hooks lack `--stop` until their session
  restarts (`lado update` restarts every session).
- **The UI's feed while tmux is gone from a running server** (S8b's build, outside its
  frame by the lead's call): derived statuses fail every 3 s (statuses stale, the feed
  open), and a changing session row fails every pass (streams close and reopen about once a
  second; with `Last-Event-ID` the stream breaks and journals a `RuntimeError`). Rare (tmux
  removed or `PATH` changed under a running server); a BACKLOG entry of PR #422, next to
  "`lado server` does not start without tmux".
- **Leftovers of S8b** (PR #422's BACKLOG entries and the Mac checks): `lado server` does
  not start without tmux on its `PATH` (it ends naming tmux, then a `server:died` line);
  Claude Code's trust is written to `~/.claude.json` before a start checks tmux; a failed
  start leaves an empty `LADO_HOME/agents/<session>` folder; the session loop journals a
  message typed again into a closed window (`loop` `TmuxError`); once passes run in the
  server (S9), a missing tmux in a pass is journaled by the loop's own rule, decide there or
  later whether `runtime.REFUSALS` keeps it out.
- **Leftovers of S9** (PR #423's ledger, declined minors): F9, `Keeper.failed` is cleared
  only after a thread's passes return normally, so the same failure outside a pass after
  hours of work is not journaled again and records of deleted sessions stay (a one-line
  fix: pop before taking the lock); F11, the keeper reads each gone session's agent once a
  second, and `lado ls` shows a `lado loop`-held session running for 3 s. The stop test
  `test_stop_returns_once_the_servers_process_has_ended` failed in CI on the PR 2 of 2 and
  on `main` 0 of 30 before it was made to check the stop's contract (a zombie not yet
  reaped counts as ended); why the branch made it frequent is not explained. Seen again on
  PR #425 (S11, runs 48024369583 and 48027133815): **LAD-381** (derived from LAD-380, the
  human's yes #10985), outside the steps.
- **Manual checklists on macOS** (S9's Mac check): `/tmp` shows as `/private/tmp` in
  LADO's lines, `pgrep -fl` prints the whole command line, and a check's Claude Code
  session leaves its trust entry for the trial repo in `~/.claude.json` (LADO's one
  allowed write there): a checklist names it as a known trace, and does not edit the file.
- **Integration flake, a container's resume in the middle of a start** (S10's CI, PR #424,
  run 47883046196, `integration (3.10, inprocess, 1)`, green on rerun):
  `test_container_sessions.py::test_a_container_killed_without_its_stop_resumes_its_sessions`
  timed out in its FIRST `start`: the supervisor was spawned, its tmux session reported gone,
  and the server's resume "at the container's start" resumed the session while the start
  ran. A race of a start with the server's resume at its start; the container's resume was
  last changed in S9. Seen again in `server` mode on PR #434 (S12, run 48403034861,
  `test_the_containers_stop_closes_a_question_and_its_start_tells_the_new_supervisor`,
  `session_gone` right after the start): **LAD-384**, outside the steps. Seen a third time on
PR #438 (S14a, run 48577733812, `integration (3.10, inprocess, 1)`, the first test again, "waiting
for supervisor of s idle; agents: none", green on the next push): written into LAD-384 as a comment on the
human's yes (2026-12-10).
- **Declined finding of S14a** (F1, #834): a lado.db busy over 2 s on a long call's first write
  ends the call with "no longer knows … check list_agents" instead of the automatic repeat; the
  fix (the poll sending the call again) is a change of the poll's design.
- **The default mode's tool timeouts** (S14a's measurement): Kilo and OpenCode cut a tool call at
  60 s, so a default-mode `finish_worker` over 60 s under them is cut as before; LADO's 150 s is
  written in `server` mode only (its proposal), and the flip (S18b) ends it.
- **Found on the way in S14a2** (PR #439's BACKLOG entries): a Claude Code supervisor on the
  live tests' token cannot spawn a worker (both modes; the token seems not to reach its
  `lado mcp`), so the live case skips Claude Code; `finish_worker` counts an ignored file of a
  merged worker's worktree as no work and `git worktree remove` deletes it (a cut start's
  leftover counts it as work since LAD-389). Declined E2: two processes starting one name at
  once could take each other's half-made branch for a leftover. From the human's Mac check:
  `lado log` into a closed pipe (`| grep -q`, `| head`) journals a `BrokenPipeError` in
  `errors.jsonl`: LAD-394 (the human's yes, 2026-12-11).
- **Declined findings of S14b** (PR #441's ledger): F6, a `flow_start` and a `spawn_worker`
  whose worker's name equals the run's folder, made by one supervisor at the same instant,
  claim in two maps, so one may clear the other's empty worktree (a shared claim per
  `(session, folder)` would close it); F3, no integration test of a server restart during
  `flow_cancel` (the route is shared and tested with `finish_worker`/`spawn_worker`); F2, a
  gate's answer in the UI for a session from before the recorded tmux socket fails its
  delivery after the move is stored (the message stays queued; `lado update` restarts such
  sessions); F5, `forget` removes the finish-lock folder a finish may hold. The UI's git reads
  (the finish preview, an agent's details) stay on the server's environment for speed: a
  question for M2b's boundary. Tasks born in S14b, outside the epic (the human's yes,
  2026-12-11): **LAD-393**, the CI timing flake of
  `test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`; **LAD-394**, `lado
  log` journals a `BrokenPipeError` into a closed pipe.
- **Smoke flake, Kilo's plugin dispose** (S8b's CI, PR #422, run 47782015389):
  `tests/smoke/test_hook_waits.py::test_a_cli_of_lado_s_plugin_runs_its_dispose_at_its_own_exit[kilo]`
  timed out after 10 s waiting for the plugin's dispose; green on rerun, outside the diff.
  Seen again with OpenCode on PR #425 (S11, run 48037986008): **LAD-382** (derived from
  LAD-380, the human's yes #10997), outside the steps. Seen again with Kilo and a killed tmux
  on PR #434 (S12): commented on LAD-382.
- **More CI flakes of S12 and the release** (the human's yes, 2026-12-10), outside the steps:
  **LAD-385**, a `lado server` started by a hook left after the Kilo smoke on macOS in
  `server` mode (relates to LAD-381); **LAD-386**, a message to a closed window sometimes not
  refused in `server` mode (PR #435's CI; looked at in S13). Both fixed outside the steps
  (PR #440 and #442, merged before #441).
- **Manual checks that rest on a CLI's own behaviour** (S6's check on macOS): Claude Code
  2.1.336 refuses a standalone `sleep 60` in the foreground and runs it in the background,
  so the checklist's "a message taken in the middle of a turn while the server is down" did
  not happen on the Mac (covered by the gate's integration test and the developer's run).
  A checklist step that needs a long turn says how it knows the turn was long, and
  Claude Code's lines name the `tool_result` way of delivery too. On macOS the agents'
  temporary folders live under `$TMPDIR/lado-<uid>/`, not `/tmp/lado-<uid>/`: a cleanup
  removes both. Carried into S7's brief as rules.
- **Times in two zones** (S11's Mac check): `lado artifacts list` and `list_artifacts` show UTC,
  `lado log` local time; confusing when the two are compared. A BACKLOG entry or a small task
  on the human's word.
- **Declined findings of S15** (PR #445's ledger) and found on the way: F5, while a
  session's start runs, the human's own `lado start` of the same name is refused with the
  agent's wording ("start_session of <name> is still running…"), seconds wide, by design;
  F9, the narrowed scenario "A server the supervisor's lado mcp started" has no test of its
  own (it states a known limit, gone with S18a's detach). BACKLOG (the developer's, on the
  way): a session the supervisor starts gets no model of its caller (both modes; Kilo's own
  default had no tools in the developer's check); a half-made session after a start cut
  between its row and its window (the human's choice, #12085). A unit flake outside the
  diff: `tests/test_agent_socket.py::test_a_call_takes_a_body_over_the_other_routes_cap_up_to_a_file_s`
  (BrokenPipeError under load, passed alone twice): **LAD-396** (derived from LAD-395, the human's yes at #867).
- **A late answer shown as "server unreachable"** (S17): a hook whose server answers after
  its 2 s (the database held 3 s in the developer's check, Kilo's `tui.silent`) gets the feed's
  `server_unreachable` though the server runs; the event waits in the queue and arrives.
  S17 removes the cause at a start only. **LAD-398** (derived from LAD-397, the human's yes on
  2026-12-13): tell "unreachable" from "answered late"; before server mode becomes the default:
  step S17b (proposed at the S17 review).
- **S17's measurements past their thresholds** (D6, `lado-check` and the human's Mac):
  `list_models` 7.9 s on `lado-check` (Kilo 5.17 s + OpenCode 2.63 s, one after the other):
  **LAD-399** (a cache); the server's CPU at rest 60–120 % over the earlier figures on both
  machines: **LAD-400** (low priority, before server mode becomes the default: step S17c, proposed at the S17 review); `list_agents`
  31.9 ms against 17.6 ms on `lado-check`: accepted, the machine. The unit flake of PR #446's CI
  (`test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same`): **LAD-401**.
  All derived from LAD-397, the human's yes on 2026-12-14. The Mac's S17 run met the item
  "A hook that started the server queues its own event" again (7a, round 2).
  A second CI flake, `test_event_stream.py::test_the_server_stops_with_a_stream_open`
  (0.802 s against 0.8 s), added to LAD-401. Claude Code 2.1.346 defers the tools of a
  repository's `.mcp.json` behind ToolSearch (the Elicitation smoke fails on main too; CI pins
  2.1.295): **LAD-402**, with a check of kits' MCP servers on it. Both the human's yes, 2026-12-14.
- **Not measured in S17** (PR #446's ledger, risk named): `KEEP_EVENTS` 24 h over a laptop's
  night (the case it serves), a 10-minute outage of a busy agent (the queue's caps kept by the
  75 s run's 609 bytes and 2 entries). Declined findings: F5 (the integration test of the start is
  green on main too; the unit test guards the cause), F6 (the checklist's bare `rm` patterns
  match after a full run), E2–E4 (minor, reasons in the ledger).
- **S18a's leftovers outside the step** (PR #447): declined F4 (pid reuse within `wait_ready`'s
  seconds, theoretical). CI flakes met on its PR, each passed on one rerun and added to its task:
  the Kilo plugin's dispose teardown (`tmux server exited unexpectedly`, LAD-382),
  `test_the_server_stops_with_a_stream_open` (0.852 s, LAD-401), `test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`
  (1.514 s, LAD-393), `test_container_sessions.py::test_a_resume_that_fails_is_not_tried_again`
  in `server` mode (the container's resume read a fresh session as gone, LAD-384). BACKLOG gained
  "`make web` names no minimum Node, and an older one fails its tests" (jsdom 31 needs Node
  22.22; `lado-check` has 22.12; the checklists build the bundle with `npm ci && npm run build`).
- **LAD-404** (outside the steps, merged a9ace076 before S18a, the human's option 2 on
  2026-12-14): fastq@1.20.4 came without provenance and mise's `no-downgrade` trust policy
  refused the older openspec's install in a container test, red `ci-ok` for every pull request;
  the test excludes that one version for that one install, the image unchanged. Remove the
  exclusion once fastq publishes a trusted version (not recorded elsewhere). Born there:
  **LAD-405** (CI shard `integration (3.10, server, 3)` hit the job's 15-minute limit at 97 %, no
  test failed; the human's yes at #12488): raise the limit or rebalance the shards. Now step S19.
- **S18a2's leftovers outside the step** (PR #449): declined E1 (`lado ui`'s first throttle stamp
  outside the error handling: a `LADO_HOME` without write access gives a traceback instead of the
  refusal, where the start itself fails too), E4 (a session started in the same milliseconds as
  `lado server stop --force` is missing from its warning; its own start brings the server back),
  F2 (the uninstall's test does not time "each hook within 1 s"; the give-up is pinned by unit tests
  and timed in the update's test), F3 ("a hook's call cut by the stop" has no test of its own; the
  stop's waits are unchanged, the retry under the same id is tested). Found on the way (the
  developer, confirmed by the reviewer; not in BACKLOG): in LADO's container `LADO_CONTAINER=1` is
  image-wide (`docker/Dockerfile`, `docker/profile.sh`), so a server a hook of a trial
  `server`-mode session with another `LADO_HOME` starts takes itself for the container's server and
  its stop stops every session; not met in the supported setup (default-mode sessions, no
  `LADO_HOME` for agents); worth a look when the flip (S18b) runs the container's sessions in
  `server` mode. Born in the step: **LAD-407** (the integrator, the human's yes at #12642):
  `test_server_process.py::test_a_request_without_a_token_reads_nothing` measured `lado.db` while the
  server still made it (4 KB → 208 KB), a race in the test. CI flakes met on its PR, each passed on
  one rerun and added to its task: `test_a_container_killed_without_its_stop_resumes_its_sessions`
  (`server`, LAD-384), `test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same`
  and `test_the_server_stops_with_a_stream_open` (0.802 s, both LAD-401).
- **S18a3's leftovers outside the step** (PR #452): found on the way (BACKLOG, P3, ab036fca): the
  notice that a supervisor ended gives `lado start <repo> --name <s>` without the session's
  socket, unlike `runtime.resume_command`; only a session on another `LADO_TMUX_SOCKET` than the
  reader's meets it. Refuted E1 (a running loop keeps the socket it started on; no running loop
  can meet a re-record). A resume by hand of a stopped session from another shell runs on that
  shell's socket (the design's "Out of scope": moving a session between sockets is a feature of
  its own). CI: `integration (3.10, server, 3)` again at its 15-minute limit (14:49–14:56 on the
  first heads, 13:20 on the last) — LAD-405; `test_a_call_takes_a_body_over_the_other_routes_cap_up_to_a_file_s`
  (BrokenPipeError, `unit (3.14)`) passed on one rerun — LAD-396. The Mac checklist's cleanup
  leaves Claude Code's trust entries for the trial repositories in `~/.claude.json` (LAD-106's
  known exception) and does not say so; and the trial server took port 8000 on the Mac (on
  `lado-check` 8000 was busy and it took 8001): the LAD-321 rule wants a trial UI port of its
  own — both go to the next briefs' traps. Claude Code updated itself mid-run on the Mac in
  S18a2 (2.1.346 → 2.1.347) and again in S18a3 (2.1.348 → 2.1.351) though the checklist exported
  `DISABLE_AUTOUPDATER=1`: an agent's environment comes from the user's login shell
  (`agent_env.py`), not the shell that types the checklist — a pattern, in the next briefs'
  traps; no product change.
- **S17b's leftovers outside the step** (PR #453's ledger, declined minors, all bounded by a
  hook's 2 s budget and the one-minute rule): F1 — a full Linux AF_UNIX backlog fails at once
  with EAGAIN and reads as `unreachable` (a notice), while the code comment and
  `docs/design/agent-api.md` say "a connect that timed out (… its backlog full)" reads as `late`
  (backlog 128; the doc's line is wrong on Linux); F2 — a running server whose socket is gone
  reads as `starting`: each notification spends its 2 s and the notice comes after 60 s (the
  server remakes its socket every 2 s); F3 — a recycled pid of the started server reads as
  `starting`; F4 — every 503 but `server stopping` reads as `late`, so a future 503 text drifts
  silently. Out of scope by the design: a hook whose started server died before it listened
  starts no second one and queues `unreachable` (an honest notice). From the human's Mac
  report: the notice says "tried for 1 s" for a hook that took 0.0 s (the time rounds up); a
  checklist's `idle after 0 s` after a fast turn reads as "no turn" — the next briefs' traps
  (judge the turn by `lado log`). CI: a new flake `test_no_tmux_is_told_as_its_reason`
  (`send_message` answered `sent` with tmux off PATH; `inprocess`; passed on one rerun) — the
  integrator's question #13015 (a task of its own) waits for the human, outside the epic;
  `test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same` again in the
  developer's local run (LAD-401). The human read the epic's overview (`epic-overview`,
  2026-12-18) and kept the plan: S17c, then S18b. The integrator's question #13015: the human
  said yes, LAD-409 (Backlog).
- **Leftovers of S17c** (PR #454's ledger, its proposal's "Out of scope", the build report):
  F1 — under `state.kept_connection()` a `connect()` nested in another `connect()` block outside
  `transaction()` gets the same connection, and the inner block's release rolls back an outer
  manual `BEGIN IMMEDIATE`: the outer `COMMIT` fails and its writes are lost; unreachable today
  (no nesting in `state.py`, no `state.connect()` outside it, the pass path's callbacks make no
  `state` call); hardening: such a nested call fails loudly (a depth counter in `_Kept`, or a
  nested `connect()` raising), with a test; F2 — the kept connection's release checks only
  `in_transaction`, so an unfinished SELECT in autocommit would keep a read snapshot unseen
  (the docstring states the rule; a test proves the pass path leaves none). Out of scope by the
  design: the server's CPU with no session (0.2–0.3 s/min: the UI server's tick and the
  keeper's look), fewer calls per pass or passes on change only, a kept connection for the Agent
  API's and the UI's requests (no measured need). Found on the way: `lado stop` fails in
  `terminal.close_viewers` (`ValueError: not enough values to unpack`) when other sessions stay
  on the socket, on main too (BACKLOG, PR #454); the JS flake "an api with no renderer reports
  at once" (`tests/js/opencode_tui_plugin.test.mjs`), LAD-410 on the human's yes (#13070);
  `integration (3.10, server, 3)` past its 15-minute limit again (LAD-405). From the human's Mac
  runs: Claude Code updated itself mid-check twice (2.1.351 → 2.1.352, 2.1.352 → 2.1.353), and
  `~/.claude.json` kept trust only for the trial repository, not for the sessions' worktrees the
  checklist expected — the next briefs' traps.
- **Leftovers of S18a4** (PR #455's ledger, its proposal's "Out of scope", the manual checks):
  F3 — the start's warnings are lost when a start fails between its bind and its start line
  (the failure itself is reported; that server never served). Out of scope by the design: a
  faster cold start (lazy imports, the MCP SDK's load after the agents are taken; a task of its
  own if the numbers call for it), a longer wait for a hook whose own server starts (the spec
  forbids its budget to grow), the UI server's mode after an update (the updater's). From the
  checks: on `lado-check` the `started lado server` line in `hooks.log` may come from the
  agent's own hook that ran at that moment (Kilo 7.10.0: `session.idle`), not the check's; two
  macOS-only checklist defects (`"=$2:supervisor"` in zsh reads `:s` as a history modifier; macOS
  awk follows `LC_NUMERIC` and reads `0.546` as 0 under `ru_RU.UTF-8`) — the next briefs' traps.
- **Leftovers of S18b** (PR #456's ledger, its proposal's "Out of scope", the manual checks): F5 — the UI's update plan for a downgrade below 0.52.0rc1 does not say the sessions resume in `inprocess` (the CLI's plan does); E2 — a mistyped `LADO_AGENT_API` is printed as a mode in the downgrade's plan (each resume then fails loudly); F6 — the agent-api spec's requirement title "A client gives up at once while LADO keeps the server down" no longer matches its body (a RENAMED operation); R1 — right after 0.51.0's server move a waiting `lado mcp` may ask for a server while 0.51.0's `lado ui` starts its own (two starters, one lock: not seen in 5 `lado-check` updates and the Mac's). Out of scope by the design: removing the old path (`InThreadBackend`, the front's cache, `lado loop`, CI's `inprocess` dimension) — the next stage's first step; a faster cold start; a hint for sessions still `inprocess`; a UI notice of `server_unreachable`. Tasks born: LAD-413 (`test_the_server_stops_with_a_stream_open` past 0.8 s), LAD-414 (the first-run guide's Esc UI test), LAD-415 (ModelCards vitest past 10 s, with its BACKLOG entry); LAD-405 hit again at the merge (the integrator's question #13301). From the checks: the macOS checklist's `db.py` opened 0.51.0's WAL database with `mode=ro` and failed while no `-shm` existed (0.51.0 closes its connections), fixed in the PR body; the Docker block lacked the commit author, `--provider` and the agent CLI's login (0.51.0 starts no session without it), fixed in the PR body; Docker Desktop refused a recreated bind path of the same name (`bind source path does not exist`) — the release checklist's and readiness's traps; OpenCode's first start on `lado-check` took 177 s again (its config load; LAD-346).
- **CLI versions on `lado-check` ahead of CI's pins** (S11): Kilo 7.8.40 and OpenCode 1.19.6
  installed there against 7.8.8 and 1.18.35 in `scripts/smoke_ci.py`; the manual checks pass
  on the newer ones. OpenCode's very first start on a clean host took 3.5 and 8 min (LAD-346);
  LADO marked the agent `blocked` after 45 s and it went on by itself.
- **Leftovers of S19** (PR #457): the human's `.lado/sdlc.md` (Checks) still says "three shards per Python" — their file, changed on their word; docs/testing.md names Python 3.13 for the unit tests instead of 3.14 (a BACKLOG candidate, the reviewer's aside); the flake at main's run after the merge (`lado server` of `test_update_to_an_older_schema_…` did not end in 10 s; question #13349); the hash split leaves ≈ 190 s margin: a new slow test may land in a long shard.
