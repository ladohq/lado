# start_session on the server: design

Task: LAD-395. Change: `openspec/changes/start-session-on-server/`.

## What the user sees

In `server` mode (`LADO_AGENT_API=server`, opt-in) a new session that a supervisor starts
with the human's approval (`start_session`) is started by `lado server`, not by the
supervisor's own process:

- no process of the agent's tree is the parent of the new session's checks, windows or
  loop; its passes run in the server;
- a slow start no longer ends after 50 s: the agent waits up to 120 s; past that, "LADO
  server is still running start_session after 120 s; check with the human whether the new
  session runs (lado ls) before calling it again", and the session still starts;
- the server restarted during a start: "LADO server restarted during start_session; check
  with the human whether the new session runs (lado ls) before calling it again"; the
  session is never started twice: a repeat starts it when nothing was made, and is
  refused as "exists already" when it was;
- a second `start_session` of the same name while the first still runs: "start_session of
  <name> is still running; check …";
- the new session gets the calling session's environment: its tmux socket, mode, the
  agents' `PATH`, home and variables come from the caller's record, whoever started the
  server and from wherever (the human's choice);
- the agent's `lado mcp` never loads the MCP SDK: it only relays.

In both modes: `lado start` (or the UI's start) of a session that is already running no
longer starts the server past its 10 s throttle; `lado attach` still does.

Nothing else changes: the tool, its parameters and its result are the same. The default
mode is as before.

## Root cause

`start_session` is the last tool outside the server's call route
(`agent_client.SERVER_TOOLS`). Moving it is not a table line alone: a session start reads
the process's environment in several places (`runtime.recorded_environment`, the mode
check, `agent_env.recorded`), which in the server would be the server's own; nothing binds
them to the caller's record today. The forced start in `loop.ensure` serves both `lado
attach` and the "already running" branch of a start.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | `start_session` on the call route as a long operation, acting for the caller; the new session records the caller's record; the front relays every request | a line in each tool table; the record read while acting; a name guard; removing the in-process path later deletes code only |
| B | the front sends its environment with each start; the server records the new session from it | a second source of an agent's environment beside the record, sent on every call; two sessions' records may differ for no visible reason |
| C | `start_session` stays in `lado mcp` | the SDK stays in the front; an agent's process stays the parent of a session's start; the goal (agents reach LADO only through the server) unmet |

Against the roadmap and the principles: A keeps one source of truth (the session's record
is the only source of an agent's environment in the server), works for every provider (the
route is provider-neutral; the live case runs the four CLIs), drops nothing silently (a
caller without the record is refused by name; every request the front cannot serve still
reaches the server's SDK), and adds no field, tool or option. After it `server` mode has no
tool left in the agent's process, so the default mode's path can go later without a
design of its own.

## Decisions

The numbered decisions are in `openspec/changes/start-session-on-server/design.md`:

1. `start_session` on the call route, 120 s, its `WHERE_SEEN` text; a repeat after a cut
   is safe by the atomic `state.add_session` (D1).
2. The new session records the caller's record, never the server's (D2).
3. The caller's layers resolved once and bound for the whole start; a caller without the
   record refused before anything is made (D3).
4. One start per session name at a time in the process; across processes `add_session`
   decides (D4).
5. The front relays every request; the routes take any request of their kind (D5).
6. Only `lado attach` forces the server's start; in the server's own process the start
   wakes the keeper (D6).
7. The socket is the caller's; a UI-started caller records the server's socket; macOS
   keychain as for a worker (D7).
8. The docs, with the `lado update` sentence corrected (D8).

## Test layers per requirement

| Requirement | Lowest layer | Tests |
|---|---|---|
| A long operation … (three new scenarios) | integration (a real server killed, a held login shell) | `tests/integration/test_session_start.py` in `server` mode |
| A server-mode front loads no MCP SDK | unit (the front with a fake server) + integration | `tests/test_mcp_stdio.py`, `tests/test_agent_socket.py`; the tool calls' integration file |
| A session without the record is refused … (new scenario) | unit | `tests/test_mcp_server.py` / `tests/test_runtime_start_approved.py` |
| start_session runs in the server on the calling session's record | integration (crosses tmux, hooks, `lado mcp`, the server) | `tests/integration/test_session_start.py` in both modes; the isolation test |
| A session is started by one call at a time | unit | `tests/test_runtime*.py` |
| Only lado attach starts the server past its throttle | unit | `tests/test_loop.py`, `tests/test_server_ensure.py` |

Plus the live case (`tests/live/test_live.py`, four CLIs), the timings and the manual
checklist (Linux on `lado-check`, then macOS).

## Version

Within the open 0.52.0 (a minor: an MCP tool's process changes). No schema step, no new
dependency. No CHANGELOG line: `server` mode is not the default, and the default mode's
behaviour does not change but for the throttle of a start of a live session, which the
human does not see (the start is refused as "already running" either way).
