Task: LAD-395

## Why

In `server` mode (`LADO_AGENT_API=server`) every tool of LADO but one is already made by
`lado server`. `start_session`, the supervisor's start of a new session the human approved,
still runs in the supervisor's own `lado mcp`: its call loads the MCP SDK there, the new
session's checks (the login shell, the provider's login and model, git's config) run in the
agent's process tree on that process's environment, a start slower than 50 s cannot be told
apart from a failure, and a start cut by a restart of `lado mcp`'s parent has no answer to
repeat. So `lado mcp` cannot yet be a pure relay, and the SDK still loads in it.

Two smaller defects sit on the same path. The "already running" branch of
`runtime.start_session` (a `lado start` or the UI's start of a live session) brings the
session's loop back with `loop.ensure`, which in `server` mode starts the server forced past
the 10 s throttle meant only for the human's `lado attach`. And `docs/design/agent-api.md`
says twice that `lado update` "starts every session again", while it resumes only the
sessions that ran at the update.

Root cause: `start_session` is the last tool outside `agent_client.SERVER_TOOLS`; a start
in `lado server` would read the server's own environment (`os.environ`: the tmux socket,
the mode, the timings, the agents' environment's sources) wherever `runtime.start_session`
and `runtime.recorded_environment` read it, as nothing binds them to the caller's record.

Options weighed (`design.md` D1, D2):

- A (taken): `start_session` on the call route as a long operation, acting for the calling
  session: the new session's record is the caller's record (its socket, mode, timings,
  sources of the agents' environment), its layers resolved once from it; the front relays
  every request and never loads the SDK. Long-term cost: one line in each tool table, one
  binding in `recorded_environment` and the mode check, a guard of session names; removing
  the in-process path later deletes code only.
- B: the front sends its environment with every `start_session`, and the server records
  the new session from it, as the default mode does. Rejected: the agent's environment
  would be a second source beside the caller's record, sent on every call, and the two
  sessions' records could differ for no reason the human sees.
- C: leave `start_session` in `lado mcp` and document it. Rejected: the SDK stays in the
  front, an agent's process stays the parent of the new session's checks, and the epic's
  goal (agents reach LADO only through the server) is not met.

## What Changes

- **`start_session` runs in `lado server` in `server` mode**, as a long operation (deadline
  120 s): the server answers within 2 s with the result or an operation id, and `lado mcp`
  polls. The supervisor's `lado mcp` runs none of the new session's login shell, git, tmux
  or `lado loop`, itself or below it, but through a server it started on demand (its child
  until the server is detached from its starter, a later change). Results, warnings and refusals are the default mode's.
- **The new session records the caller's environment**: its tmux socket, mode, timings and
  the sources of its agents' environment are copied from the calling session's record,
  never `lado server`'s own; an `inherit` caller's agents' environment is the one its
  `lado mcp` sends with the call. A caller without the record is refused naming
  `start_session` before anything is made.
- **A cut start is never made twice**: after a restart the call ends with "LADO server
  restarted during start_session; check with the human whether the new session runs (lado
  ls) before calling it again"; a repeat starts it when nothing was made and is refused as
  "exists already" when it was.
- **One start per session name at a time**: "start_session of <name> is still running;
  check with the human whether the new session runs (lado ls)".
- **`lado mcp` in `server` mode never loads the MCP SDK**: every request goes to the
  server (`tools/call` to the call route, any other request to the housekeeping route,
  which the server's SDK answers), a notification goes nowhere.
- **Only `lado attach` starts the server past its throttle**: the start of a live session
  (`lado start`, the UI) brings its loop back within the throttle; in the server's own
  process it wakes the keeper instead of starting a server.
- **Docs**: `lado update` resumes the sessions that ran at the update; the others get the
  record at their next `lado start`.

## Scope

- `start_session` on the call route; its environment, record, socket, guard and repeat
  rules; the front without SDK; the forced start limited to `lado attach`.
- The socket of a session started from the UI and then starting another: checked, as it
  records the server's own socket at the UI's start.
- macOS: the new session's Claude Code supervisor, started by a server that an agent's
  process brought up, reads its login from the keychain (as for a worker); the login
  window and its keychain write, an optional last step of the Mac checklist.
- Tests at the lowest layers, the integration files of session starts and tool calls in
  both modes, the isolation case shown red once, a `server`-mode live case per CLI, the
  timings, the manual checklist (Linux first, then macOS).
- Docs: `docs/design/agent-api.md` (decision 4's row, "Not built yet", the long tools,
  the `lado update` sentence), `docs/design/agents.md`, `docs/design/modules.md`.

## Out of scope

- **Detaching a server an agent's `lado mcp` started on demand** from that `lado mcp`
  (today its child): a later change (the human's choice); BACKLOG.md has it.
- **A half-made session after a cut start** (its row stored, its supervisor's window not
  yet open): a repeat is refused as "exists already", the human resumes or forgets it, and
  a resume does not queue the brief again. The window is seconds wide, and the default mode
  has it too when the agent's process dies there; a BACKLOG entry (the human's choice).
- **Rotating the agents' key**, **the numbers of the spec's timings**: later changes.
- **A stop of a session that stops a server an agent started**; **`lado update`, `attach`
  and `start` from another tmux socket**: later changes.
- **Removing the in-process path** (the front's SDK backend and cache for the default
  mode): when `server` becomes the only mode.

## Impact

- Code: `agent_client.py` (`start_session` in `SERVER_TOOLS`, `WHERE_SEEN`, `LONG_TOOLS`,
  `ENVIRONMENT_TOOLS`), `mcp_stdio.py` (the relay of every request), `server/agent_socket.py`
  (the routes take any request of their kind), `mcp_server.py` (the tool acts for the
  caller), `runtime.py` (the record and mode while acting, the name guard, `ensure`'s
  force), `loop.py` (`ensure(force=...)`), `cli.py` (`lado attach` forces).
- Specs: agent-api, mcp-front-halves.
- No schema step, no new dependency, no new MCP tool, parameter or CLI option.
  `TOOL_TIMEOUT` stays 150 s.
- Version: within the open 0.52.0 (a minor). No CHANGELOG line: `server` mode is not the
  default and nothing changes in the default mode.
