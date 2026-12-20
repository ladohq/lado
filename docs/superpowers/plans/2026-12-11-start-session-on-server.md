# start_session on the server: implementation plan

**Goal:** in `server` mode `start_session` runs in `lado server` as a long operation
(deadline 120 s), acting for the calling session: the new session records the caller's
record (socket, mode, timings, the sources of its agents' environment), its layers resolved
once from it; nothing of the start runs in the agent's process tree but through a server
its `lado mcp` started on demand (detached later); a cut start is made
once; a session name is started by one call at a time; `lado mcp` never loads the MCP SDK;
only `lado attach` forces the server's start. The default mode keeps its process for the
agents' calls.

**Architecture:**
- `agent_client.py`: `start_session` in `SERVER_TOOLS`, `LONG_TOOLS` (120.0),
  `ENVIRONMENT_TOOLS`, `WHERE_SEEN` (D1).
- `mcp_stdio.py`: the front relays every request with an id, sends notifications nowhere,
  never opens its SDK backend in `server` mode (D5).
- `server/agent_socket.py`: `/mcp/call` takes any tool name, `/mcp/answer` any method but
  `tools/call` (D5).
- `mcp_server.py`: `start_session` inside the caller's layers' binding (D3).
- `runtime.py`: `recorded_environment` and the mode check read the bound record while
  acting (D2); `spawning` generalised, `agent_layers` returns the bound layers (D3); the
  set of names being started (D4); the "already running" branch's `loop.ensure` without
  force (D6).
- `agent_env.py`: `recorded()` returns the bound record's `RECORDED` keys while acting (D2).
- `loop.py`: `ensure(session, who, force=False)`, the keeper woken in the server's own
  process; `cli.py`: `lado attach` forces (D6).

**Tech stack:** Python 3.10+ standard library; pytest with the fake agent, real tmux, real
git and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/start-session-on-server/` and
`docs/superpowers/specs/2026-12-11-start-session-on-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead; more than
  one: ask the human).
- A hook or a simple call in the default mode over 10 % slower than on `main` (median of
  20): stop and ask the human. `start_session` in `server` mode over 20 % slower than in the
  default mode: a finding for the lead with the timings. A `start_session` that may pass
  120 s: stop and ask the human, with the measurement and the options.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run, and report each run's cost.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red on `main`'s code before its fix, and the build report (or
  the pull request) shows the command and the output, or an `xfail(strict=True)` commit
  comes first.
- Tests and manual checks write only under their own temporary folders and use their own
  `LADO_HOME` and `LADO_TMUX_SOCKET`; never the working `lado` socket.

## Review focus

1. Every read of the process's environment on `runtime.start_session`'s path while acting
   for a caller: the record's value or none, never the server's (task 3, the "server
   started elsewhere" test).
2. One login shell per call: `check_new_session` and `start_session` take the bound layers
   (task 3, a counting fake `from_shell`).
3. The name guard released after every exception, and never held across `add_session`'s
   decision by another process (task 3).
4. The front in `server` mode: no path left that opens the SDK backend; a notification and
   a client's answer go nowhere (task 2).
5. `loop.ensure` in the server's own process starts no process (task 4).

## Task 1. Timings and the red tests

- Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only, median
  of 20: `start_session` (fake agent, an approved question with a brief) in the default
  and in `server` mode; the turn-end hook and `list_agents` in the default mode; one real
  `start_session` per CLI to hold against 120 s.
- Red on `main` (integration; the caller started with `LADO_ENV_DIR` naming a folder that
  holds `MARK`, its `SHELL` a login shell wrapper that writes a mark file when it begins
  and its process's ancestry, and can be held; `lado server` started from a shell with
  `SERVER_ONLY=1`, another `PATH`, `HOME` and the default socket):
  1. `server` mode: the start's login shell has the supervisor's `lado mcp` among its
     ancestors, and the front loads an SDK module (red: both);
  2. `server` mode: the server killed (`kill -9`) once the held login shell's mark is
     there, started again: "LADO server restarted during start_session; check …", no
     session, and the same call again starts one (red on main: the start is in the front,
     so the kill does not cut it; the test asserts the call reached the server);
  3. `server` mode: a caller whose record lacks `LADO_AGENT_ENV` refused naming
     `start_session` with no row, copy or window made (red: the front starts it);
  4. unit: `runtime.start_session` of a running `server`-mode session within 10 s of the
     last server start asks the starter without force (red: `force=True`).

## Task 2. The call route and the front

**Files:** `src/lado/agent_client.py`, `src/lado/mcp_stdio.py`,
`src/lado/server/agent_socket.py`; tests `tests/test_agent_client.py`,
`tests/test_agent_socket.py`, `tests/test_mcp_stdio.py`.

- `SERVER_TOOLS += ("start_session",)`, `ENVIRONMENT_TOOLS += ("start_session",)`,
  `LONG_TOOLS["start_session"] = 120.0`, `WHERE_SEEN["start_session"] = "with the human
  whether the new session runs (lado ls)"`.
- Unit: `cut(RESTARTED, "start_session")` reads "LADO server restarted during
  start_session; check with the human whether the new session runs (lado ls) before
  calling it again"; the front sends its environment with `start_session`.
- The front: every request with an id relayed (`tools/call` to `mcp_call`, any other to
  `mcp_answer`), notifications and client answers dropped, the SDK branch of
  `_relay_take` gone in `server` mode. Unit: after `start_session`, an unknown tool,
  `resources/read` and `notifications/cancelled`, no `mcp` module in `sys.modules` of the
  front's process (as the existing test checks), and each answer the server's.
- The routes: `/mcp/call` accepts any tool name, `/mcp/answer` any method but
  `tools/call`. Unit: an unknown tool gets the SDK's error as the in-process SDK does;
  `resources/read` the in-process SDK's answer; an unreadable message still 400.

## Task 3. Acting for the caller

**Files:** `src/lado/runtime.py`, `src/lado/agent_env.py`, `src/lado/mcp_server.py`; tests
`tests/test_runtime*.py`, `tests/test_agent_env.py`, `tests/test_mcp_server.py`,
`tests/test_runtime_start_approved.py`.

**Interfaces:**
- `agent_env.recorded()`: while acting, the bound record's `RECORDED` keys (and
  `LADO_AGENT_ENV`); else as today.
- `runtime.recorded_environment()`: while acting, `tmux.socket()` (bound), and
  `agent_env.setting` for `LADO_AGENT_API`, `TIMING_VARIABLES` and `LADO_TEMP_PARENT`.
- `runtime.spawning` generalised (a name fit for both, e.g. `acting_layers(session)`);
  `agent_layers(project)` returns the bound layers while bound.
- `runtime._session_starting: set[str]`, its lock; refusal "start_session of <name> is
  still running; check with the human whether the new session runs (lado ls)".

Steps, each red first:
- A record made while acting for a bound record equals the record's keys, whatever the
  process's environment holds (`monkeypatch.setenv` of every key to other values).
- The mode check before `server_run.ensure` reads the bound mode.
- One login shell per `start_session` call (a counting fake); a caller without the record
  refused naming `start_session`, `state` unchanged, no artifact copied.
- The name guard: a held name refused before any check; released after an exception;
  `SessionExists` from a second process unchanged.

## Task 4. The forced start

**Files:** `src/lado/loop.py`, `src/lado/cli.py`, `src/lado/runtime.py`; tests
`tests/test_loop.py`, `tests/test_server_ensure.py`.

- `loop.ensure(session, who, force=False)`: `server/run.STARTED` set → `server_run.wake()`;
  else `server_start.start(who, force=force, folder=...)`; a default-mode session as
  today. `lado attach` passes `force=True`.
- Unit: the start's "already running" branch asks without force; `lado attach` with
  force; in the server's process no `Popen`.

## Task 5. End to end

**Files:** `tests/integration/test_session_start.py`, `tests/integration/
test_mcp_tool_calls.py`.

- Task 1's tests green.
- `server` mode, by the spec's scenarios: a session started (brief queued, passes in the
  server, the front with no SDK and no `lado.db` opened); nothing in the agent's tree
  (login shell, git, tmux, `lado loop`: the ancestry marks); a server started elsewhere
  (the new record names the caller's socket `other`, `server` mode and `LADO_ENV_DIR`; the
  new supervisor's window on `other` has `MARK`, no `SERVER_ONLY`); an `inherit` caller
  (the new session records `inherit`, its supervisor has a variable only the caller's
  front had, written nowhere: grep `lado.db`, the logs and the journal); a caller started
  from the UI (`POST` of the UI's start against the real server, then its supervisor's
  `start_session`: the same socket); a start held 55 s gets its result; with the deadline
  shortened (`short_deadline_mcp.py`), "still running" and the session started; the same
  name while held refused; the server killed after the supervisor's window opened, then
  the same call again: "exists already", one session.
- The isolation case: A's `start_session` held in its login shell with its mark; B's
  turn-end hook, `list_agents` and a poll of B's long call against B's baseline: within 2×
  and under 1 s. Shown red once: a temporary commit holds a lock B needs (e.g. the
  operations' map lock) for A's whole start; the command and the red output go into the
  pull request; the commit is reverted.
- The default mode: the existing `test_session_start.py` cases unchanged.
- Regression: `tests/integration/test_session_start.py` alone with and without
  `--agent-api server`; `make lint`, `make test`, `openspec validate --specs --strict`;
  CI's `make test-integration` and `make test-integration AGENT_API=server`; `ci-ok` green.

## Task 6. Live and timings

- `tests/live/`: a `server`-mode case per CLI where the supervisor asks the human (the
  test answers the question with "Start session <name>") and starts a session; its
  supervisor gets the brief and answers; no `lado loop` process; the call made by the
  server. Run with `make test-live-local` on the new case, OpenRouter's balance checked
  first, the cost reported; Claude Code if the live token allows, else named.
- Timings after, as in task 1, on the branch, against the thresholds.

## Task 7. Docs

- `docs/design/agent-api.md`: decision 4's row, "Tool calls in the server" (the tool
  list), "A long call" (`start_session` 120 s), "The client as built" (the front never
  loads the SDK; `start_session`'s `WHERE_SEEN`), a section "start_session in the
  server", "Not built yet" removed; both "`lado update` starts every session again"
  sentences corrected: it resumes the sessions that ran at the update, the others get the
  record at their next `lado start`.
- `docs/design/agents.md`, `docs/design/modules.md` (`mcp_stdio.py`, `runtime.py`,
  `loop.py`) where they name the SDK's load for `start_session` or the forced start.
- BACKLOG.md: the half-made session after a cut start (its row stored, no supervisor
  window): a repeat is refused as "exists already", and a resume does not queue the brief
  again (P3, both modes).

## Task 8. Manual checklist

In the pull request from the start, by the brief's standing rules (zsh and bash; `${var}`
before a colon; tmux targets `-t '=name'` quoted; lists looped, not word-split; `find -H
/tmp`; one-OS lines under `uname`; own `LADO_HOME` and `LADO_TMUX_SOCKET` in every command,
cleanup too; own commit author per trial repository; `env | grep LADO_` and `unset` first;
timings under `LC_ALL=C`; the server killed by the login shell's mark, never by `sleep`,
the round counted only when the mark was there; the sockets listed before and compared at
cleanup; idle waited up to 2 minutes after a kill). Run word for word on Linux in LADO's
container with a real agent before the review; then the lead on `lado-check` (Kilo and
OpenCode), the checklist fixed; then the human on macOS (Claude Code, sessions one at a
time, `send-keys` text and `Enter` in two calls 1 s apart). Each time:

1. a real supervisor asks for approval and starts a new session; its supervisor gets the
   brief and answers;
2. the new session's passes run in the server: no `lado loop` process, `lado ls` names the
   server;
3. the server killed during a held start, three times in a row: "check with the human
   whether the new session runs (lado ls)", one session;
4. on macOS: the new session's Claude Code supervisor is logged in (keychain read); as an
   optional last step, the login window and its keychain write from a server an agent's
   process started, with the warning that it logs Claude Code out first;
5. the default mode as before;
6. `cat errors.jsonl` whole.
