# Server mode by default: design

Task: LAD-412. Change: `openspec/changes/server-mode-by-default/`.

## What the user sees

- A LADO started without `LADO_AGENT_API` runs its agents through `lado server`: the
  server starts by itself in the background when a session starts (or at an agent's first
  hook) and keeps running while sessions run. `lado start` says
  `lado: started the LADO server for the agents: <url> (pid <n>)` when it started it.
- Why: one stuck session no longer slows the others, agents of new Claude Code versions
  (MCP protocol 2026-07-28) get LADO's tools faster, and the hooks and `lado mcp` touch no
  file of LADO themselves, which the next stage builds on (one session shared without the
  rest of LADO).
- `lado update` from 0.51.0 brings every session back through the server; so do a stopped
  session's resume (UI or `lado start`) and a container's new image. A session the user
  started with `LADO_AGENT_API=inprocess` stays in that mode, at later updates too.
- The way back, for now: `LADO_AGENT_API=inprocess` before `lado start` (or in the
  shell's profile), or `lado update 0.51.0`, which resumes the sessions the old way unless
  the shell sets `LADO_AGENT_API`.
- `lado doctor` on a machine with no session says `[info] LADO server: not running (a
  session's start starts it)`; `FAIL` only while sessions need a server that is down.
- `lado server stop` while sessions run names them "started in server mode".
- The UI shows nothing new: while the server is down, its top bar already says
  "reconnecting…" (the UI is served by the same server); a hook's outage stays a line of
  `lado log` (mock-up `mockup-server-notice.html`, the human chose this).
- CHANGELOG.md, 0.52.0: one line on the new default (text chosen by the human); the other
  0.52.0 lines lose "With `LADO_AGENT_API=server`".

## Where the default lives

Before: "unset means `inprocess`" in `agent_client.mode()`, `providers.base.agent_api_env`
(unset: no variable given to the agent), `runtime.recorded_environment`, `lado start`'s
check (`agent_env.setting(...) == SERVER`), `tool_timeout`, `resume_command`, `doctor`.

After: one function of the launch side, the mode a start of this process takes
(`LADO_AGENT_API` or `server`), read by all of them except the client
(design.md D1). The client's `mode()` keeps "unset means `inprocess`", which from now on
only an agent launched before the change can meet, as every launch writes its mode
(design.md D2).

Options weighed: the launch decides (taken); the client flips too (breaks a running agent
whose package is replaced by hand); the installers and image set the variable (a second
source of truth, hand installs left behind). Long-term: the function goes with the old
path in the next stage, when `inprocess` is removed.

## Against ROADMAP and the principles

- Neutral core: nothing above `providers/` learns about a CLI; the default works for the
  four CLIs alike, and the live run covers each.
- One source of truth: the default in one function; the session's record keeps the mode
  each session runs in.
- No silent drops: an unknown value is refused as now; a rollback to a release before the
  default says in its plan which mode the sessions resume in.
- Only what is used: no new option; `LADO_AGENT_API=inprocess` and CI's `inprocess`
  dimension stay only until the old path is removed.

## The update across the flip

| From → to | Who resumes the sessions | Their mode after |
|---|---|---|
| 0.51.0 → 0.52.0 | 0.51.0's updater, with its own environment | `server` (unset), or the shell's value |
| 0.52.0 → later | the updater of 0.52.0, each session's record | as recorded |
| 0.52.0 → 0.51.0 | the updater of 0.52.0, rollback rule | `inprocess`, or the shell's value |
| a container's new image | the new server at its start, its own environment | `server` |

0.51.0 resumes the sessions before `lado ui`: the first resumed session brings the server
up on the default address, and `lado ui --host/--port` then moves it to where it ran. This
is checked by hand from a real 0.51.0 (design.md D5).

## Test layers

| Behaviour | Layer |
|---|---|
| launch environment by mode, the refusal, `inprocess` written out | unit (`tests/test_providers.py`) |
| the client's fallback for an agent without the variable | unit (`tests/test_agent_client.py`) |
| the record and the server check of `lado start` without the variable | unit (`tests/test_runtime.py`) |
| the rollback rule, the printed command | unit (`tests/test_self_update.py`) |
| doctor's check | unit (`tests/test_doctor_server.py`) |
| `lado server stop`'s text | unit (`tests/test_server_run.py`) |
| a session started without the variable: passes in the server, no `lado loop`, hooks over the socket | integration, fake agent (`tests/integration/test_agent_api_modes.py`) |
| the update's resume in recorded mode and the rollback mode | integration (`tests/integration/test_update_process.py`) |
| both modes of every integration test | CI matrix (`--agent-api`) |
| real CLIs on the default | live (`make test-live-local`), smoke in CI |
| the image | container tests, manual check |
| an update from a real 0.51.0 with running sessions | manual checklist (Linux, Mac, Docker) |
