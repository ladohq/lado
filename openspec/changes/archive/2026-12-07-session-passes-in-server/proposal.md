Task: LAD-378

## Why

In `server` mode (`LADO_AGENT_API=server`) an agent's hooks reach LADO through
`lado server`, and the server is started on demand by whoever needs it. The session's
regular pass still runs in a process of its own per session, `lado loop <session>`
(`loop.run`: `check_windows`, `check_starts`, `check_turns`, `sweep`), started by
`runtime.start_session` (`loop.start`) and by `lado attach` and an already-running start
(`loop.ensure`). What it costs:

- **One more process per session**, started by whoever starts the session. When the
  supervisor's `lado mcp` starts a session (the `start_session` tool), a process of the
  agent's tree starts LADO's own detached process; the process model decided that this goes
  (`docs/design/agent-api.md`, decision 4: the passes run in `lado server`, a thread per
  session, under the same per-session lock).
- **The pass reads its settings from its own process.** The retry delays, the hook output's
  waits, the resume delays, the start hold and the loop's interval (`runtime.RETRY_DELAYS`,
  `HOOK_OUTPUT_WAIT`, `HOOK_OUTPUT_BACKSTOP`, `RESUME_DELAYS`, `START_HOLD`,
  `loop.INTERVAL`) are read from the environment at import. One server serves every
  session of its `LADO_HOME`, and whoever started it (a hook, `lado start`, `lado ui`)
  gave it its own environment: in the server they would be nobody's (decision 8).
- **The tmux socket.** The pass's tmux calls use the process's `LADO_TMUX_SOCKET`; in the
  server it is no session's. A session without a recorded socket would fail every tmux call
  with `tmux.NoSocket`, a `TmuxError`, which `loop.tmux_gone` and the tmux wrappers read as
  "the session is gone".

Root cause: the pass is written as the body of a process (`loop.run`: the process's lock,
its environment, `state.home_not_made`, its own telemetry kick), not as a job any LADO
process can run for one session.

Options weighed (`design.md` D1):

- A (taken, as the record decided): a thread per session in `lado server`, under the same
  lock file (`loop.take_lock`), the pass's body shared with `lado loop`. Long-term cost: one
  keeper of the threads in the server; `lado loop` stays only for the default mode and goes
  with the in-process path.
- B: keep `lado loop`, started by the server instead of by the agent's tree. The agent's
  tree no longer starts it, but a process per session stays, and its settings and socket
  are still the starter's.
- C: one thread in the server running every session's pass in turn. A hung pass of one
  session stops every other session's passes: against the decided isolation.

## What Changes

- **In `server` mode a session's passes run in `lado server`**, one thread per session; no
  `lado loop` process is started for it: not by `lado start`, nor by the supervisor's
  `start_session` tool, nor by `lado attach`, nor by the container's resume at start.
- **A session's mode is the one it was last started in.** `lado start` (the resume
  included) records the Agent API's mode beside the tmux socket in the session's record
  (`sessions.environment`); the server runs the passes of the sessions recorded in `server`
  mode, whatever its own mode. A session started before the record keeps `lado loop`
  until its next start.
- **One pass at a time per session.** The server takes the session's lock file
  (`LADO_HOME/loop/<session>.lock`) before its first pass and holds it until its thread
  ends; a `lado loop` that holds it keeps the session, and the server tries again each
  second; a `lado loop` started while the server holds it exits as today.
- **A thread lives with its session**: it ends, writing why to `loop.log`, as `lado loop`
  does (the session stopped or gone, its tmux session gone, another schema, LADO_HOME
  deleted), and when the server stops; the server takes every running `server`-mode
  session at its start and within a second of a start elsewhere.
- **No session holds up another.** Each session has its own thread and its own interval; a
  hung pass of one session delays neither another's pass nor its hooks; a pass holds no
  write transaction of `lado.db` across a tmux call.
- **The pass in the server acts on the session's record**: its tmux socket, and the timing
  settings LADO was started with (recorded only when set: the tests'), never the server's
  environment.
- **When the server is down** a `server`-mode session has no passes until it is started
  again, on demand as today (a hook, `lado mcp`, `lado start`, `lado attach`, `lado ui`);
  `lado attach` starts the server instead of a `lado loop`, and `lado ls` names the server
  in the line of such a session.
- **After a restart of the server** the passes go on and no message is typed twice (the
  existing start hold).
- Docs: `docs/design/agent-api.md` (decision 4 built, "Not built yet"), `docs/design/agents.md`
  (the session loop), `docs/design/modules.md` (`loop.py`, `server/run.py`), `docs/cli.md`
  (`lado ls`, `lado attach`, `lado loop` in `server` mode), `docs/testing.md` (the loop
  tests in both modes).

## Scope

In: the passes' threads in `lado server` and their keeper; the recorded mode and timing
settings; the shared pass body; `lado start`, `start_session`, `lado attach`,
`resume_at_start` and `loop.ensure` in `server` mode; `lado ls`'s line of a `server`-mode
session without passes; the start hold read from the server's own start in its process;
the isolation of passes and hooks across sessions; tests at the unit and integration layers
in both modes, a live run of the four CLIs, the manual check on macOS and Linux.

Out of scope:

- Removing `lado loop` and the in-process path: a later change, one minor release after the
  default flips (decision 5).
- Tool calls over the socket: later changes; the front's backend still runs in `lado mcp`.
- Moving `start_session` into the server: a later change; after this one the server runs
  the new session's passes, wherever the start ran.
- What `lado server stop` does while sessions run: a later change (decision 7). Until then
  the stop ends the passes too, and the next hook starts the server again.
- A watchdog that starts a stopped server in a silent session: the server is started on
  demand, as decided (decision 2); a silent session loses no message (the start hold), only
  notices a window closed without a hook at the next action (`design.md` D9).
- The UI's change feed without tmux: a backlog entry.
- The UI's wording for a session without passes (`session loop not running`): the UI runs
  in the server, so a `server`-mode session shows it only while another process holds its
  lock or its thread could not start; the words stay.
- A CHANGELOG line: nothing a user sees changes but one process fewer per session in a mode
  that is still a switch.

## Capabilities

### Modified Capabilities

- `agent-api`: the passes of a `server`-mode session run in the server, under the session's
  lock, isolated per session, on the session's recorded environment.
- `session-stop`: the loop a stop waits for may be the server's thread; a deleted home in
  `server` mode.

## Impact

- Code: `src/lado/loop.py` (the pass body shared by `lado loop` and the server; `ensure`
  by the session's mode), `src/lado/server/run.py` (the keeper, started and stopped with
  the server), `src/lado/runtime.py` (the recorded mode and timings, read through the
  session; `start_session`, `_hold_until`, `session_status`), `src/lado/agent_api.py` (the
  hook's server half binds the session's timings with its socket), `src/lado/cli.py`
  (`lado ls`, `lado attach`).
- No schema change (`sessions.environment` is JSON), no new dependency, no MCP tool or CLI
  option change. Version: the unreleased 0.51.0 already holds a minor; this change adds no
  further bump.
- Tests: unit (`tests/test_loop.py`, `tests/test_server_runs.py`, `tests/test_runtime.py`),
  integration with the fake agent in both modes (`test_session_loop.py`,
  `test_hook_events_server.py`, `test_server_outage.py`), a live run of the four CLIs.
