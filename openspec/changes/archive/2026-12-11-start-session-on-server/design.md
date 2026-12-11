## Context

The code at `f392666e` (main after the run tools moved to the server):

- `mcp_server`'s `start_session(name, question)` calls `runtime.start_approved_session`:
  `running_session` of the caller, the name's check, the approved question and its
  attached brief, then `runtime.start_session(path, name, permission_mode, provider, kits,
  without, resume=False, first=..., project=...)` with the caller's settings. It is in
  `COMMAND_TOOLS` (a read-only supervisor is refused) and not in
  `agent_client.SERVER_TOOLS`: in `server` mode the front loads its SDK backend on this
  call (`mcp_stdio.Front._relay_take`, the branch for "any other request") and runs it in
  the agent's own process.
- `runtime.start_session` for a new name: `providers.base.agent_api_env()` (reads
  `agent_env.setting`), `check_repo`, `check_new_session` (the kits, the author's git
  config, `agent_layers(project)`: the login shell once, `agents_env`, `_check_commands`,
  `_start_model`, `check_login`), then in `server` mode `server_run.ensure("cli:start")`
  (read from `os.environ`), then `recorded_environment()` (reads `tmux.socket()`,
  `agent_client.mode()`, the timings and `LADO_TEMP_PARENT` from `os.environ`, and
  `agent_env.recorded()` from `os.environ`), `state.add_session` (the one atomic step that
  takes the name), the brief copied and queued, the supervisor's config, `tmux.new_session`
  (with `gui_session.ensure_server(tmux.socket())`), `_keychain_warnings`, then
  `server_run.wake()` or `loop.start`. A failure after `add_session` is undone (`_undo`);
  a killed process is not.
- A start of an existing name with `resume=False` (every `start_session` call) is refused
  with `SessionExists` before anything else; the "already running" branch with
  `loop.ensure(session, "cli:start")` is reached only by `lado start` (`resume=None`) and
  the UI's start, and `loop.ensure` always starts the server with `force=True`. `lado
  attach` calls `loop.ensure(name)` too.
- In the server, a tool call runs under `agent_api._environment`: `runtime.
  session_environment` (the caller's socket and timings) and `agent_env.acting_for` (the
  caller's record; `inherit`: the front's `environ`, sent only for `ENVIRONMENT_TOOLS`).
  `runtime.spawning` resolves the caller's layers once and binds them for a worker's start
  (`_spawn_layers`) and its git (`git_environment`). `runtime.acting_for_session` does the
  same for the UI's own actions.
- `server/agent_socket.py` accepts on `/mcp/answer` only `agent_client.HOUSEKEEPING`
  methods and on `/mcp/call` only `SERVER_TOOLS` names (400 otherwise).

## Goals / Non-Goals

Goals: in `server` mode `start_session` runs in the server as a long operation, acting for
the calling session, and the new session's record is the caller's; nothing of it runs in
the agent's process tree but through a server the agent's `lado mcp` started on demand (its
child until the server is detached, a later change); a cut start is made once; a name is started by one call at a time;
the front never loads the SDK; only `lado attach` forces a server start. Non-goals: a
half-made session's repair, the default mode's process for the agents' calls, the epic's
later work (key rotation, the spec's timings, a stop that stops an agent-started server).

## Decisions

### D1. start_session joins the call route as a long operation

`agent_client.SERVER_TOOLS` gains `start_session`; `LONG_TOOLS` gains it at 120.0;
`ENVIRONMENT_TOOLS` gains it (an `inherit` caller's new session starts from the front's
environment, as a worker does); `WHERE_SEEN["start_session"]` is `with the human whether
the new session runs (lado ls)`, so a cut reads "LADO server restarted during
start_session; check with the human whether the new session runs (lado ls) before calling it
again". The agent has no tool that lists sessions, and `list_agents` shows only its own
session's agents; the human sees every session in `lado ls` and the UI. It stays in
`COMMAND_TOOLS`. The rest is the mechanism as built: the `started` row before the call
acts, 200 within 2 s or 202, the poll to 120 s, "still running", "restarted during", "no
longer knows", the kept failure of a 500. `TOOL_TIMEOUT` stays 150 s.

A repeat after a cut is safe by itself: a start cut before `state.add_session` made nothing
and a repeat starts the session; one cut after it finds the name taken and is refused as
"exists already" (`SessionExists`). No leftover rule is needed for "never twice".

### D2. The new session records the caller's record

While acting for a session (`agent_env.acting()`), `runtime.recorded_environment()` returns
the bound record's values, not the process's: the tmux socket bound by
`session_environment` (the caller's), `LADO_AGENT_API`, the timings and `LADO_TEMP_PARENT`
through `agent_env.setting`, and `agent_env.recorded()` the record's `RECORDED` keys
(`LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS`, the shell's base variables). The mode
check before the server's `ensure` in `runtime.start_session` reads `agent_env.setting` too.
Every other read of `os.environ` on the start's path is checked against the record (the
developer lists them in the build report; the "server started elsewhere" test pins it).

Why the caller's record (option A) and not a fresh record from the front's environment
(B): the record is the only source of an agent's environment in the server; the new
session runs in the same repository, project and tmux server as its caller, which is what
the default mode gives in practice (its `lado mcp` runs on its launch's environment, made
from the same sources). B would send the agent's environment with every call and record a
second, possibly different, copy. The human's choice (question 1).

### D3. One resolve, bound for the whole start

`mcp_server`'s `start_session` opens a binding of the caller's layers around
`start_approved_session`: `runtime.spawning` generalised (renamed to fit both, e.g.
`runtime.acting_layers(session)`) resolves the layers once before anything is read or
made, binds them for git (`git_environment`) and for the start's own resolves:
`agent_layers` returns the bound layers while acting, so `check_new_session` and
`start_session` take them and start no second login shell. The new session is in the
caller's project, so the caller's layers are its layers. A caller without the record meets
`agent_env.NotRecorded` there, named `start_session`, before any row, copy or window.
Outside the server nothing is bound, as today.

### D4. One start per session name at a time

`runtime.start_session` keeps a process-wide set of names being started, under a lock held
only to look up and change it (as `runtime._starting` for workers): a start of a name in
the set is refused with `start_session of <name> is still running; check with the human
whether the new session runs (lado ls)`, before any check runs, and the name leaves the set
in a `finally`. All starts in `server` mode run in the server (the agent's call and the
UI's), so one set covers them; across processes (`lado start` by hand) `state.add_session`
stays the one atomic step that decides, and the loser is refused as "exists already". The
refusal text is the same in both modes.

### D5. The front relays every request

In `server` mode `mcp_stdio.Front._relay_take` sends a `tools/call` with an id to
`/mcp/call` whatever its name, and any other request with an id to `/mcp/answer`; a
notification (a message without an id) and a client's answer (no method) go nowhere. The
SDK backend (`InThreadBackend`, `_load_server`) is never opened in `server` mode. The
server's routes widen accordingly: `/mcp/call` takes any tool name (a name outside the
agent's tool set or unknown gets the SDK's error, as a tool outside the set does today),
`/mcp/answer` any method but `tools/call` (an unknown method gets the SDK's "method not
found"). Both keep the 400 for a message the SDK cannot read. `HOUSEKEEPING` stays as the
list of requests a front may send before its first call (the readiness record and the
tests use it); the route stops refusing by it. Answers stay the SDK's, one source for both
modes.

### D6. Only lado attach forces the server's start

`loop.ensure(session, who, force=False)`: for a session whose passes run in the server, in
the server's own process (`server/run.STARTED` set) it calls `server_run.wake()` and starts
nothing; elsewhere `server_start.start(who, force=force, ...)`. `cli.py`'s `lado attach`
passes `force=True`; `runtime.start_session`'s "already running" branch passes none. A
default-mode session keeps `loop.start` when its loop is gone.

### D7. The socket and macOS

The new session's windows open on the caller's recorded socket: `session_environment`
binds `tmux.using` for the call, and `recorded_environment` records it (D2). A session the
UI started records the server's own socket at that start (`tmux.socket()` in the server),
so its `start_session` gives the same socket; an integration test pins it. On macOS
`tmux.new_session` keeps `gui_session.ensure_server(tmux.socket())`: the caller's tmux
server runs already, so the new supervisor starts in its graphical session and Claude Code
reads its keychain login, as a worker does since the server's spawn; `check_login` runs in
the server as `spawn_worker`'s does. Checked by hand on the Mac; the login window and its
keychain write are an optional last step there, with the warning that it logs Claude Code
out first.

### D8. Docs

`docs/design/agent-api.md`: decision 4's row (no agent's process starts LADO's processes),
"Tool calls in the server" (the tools list), "A long call" (`start_session` 120 s), "The
client as built" (the front never loads the SDK; the `WHERE_SEEN` text), "Not built yet"
removed or emptied, a section "start_session in the server"; the two sentences "`lado
update` starts every session again" become "`lado update` resumes the sessions that ran at
the update; the others record it at their next `lado start`". `docs/design/agents.md` and
`docs/design/modules.md` where they say the front loads the SDK for `start_session`.

## Risks / Trade-offs

- A start slower than 120 s (a login shell at its 10 s, a CLI's model list, a slow
  provider login check): measured on `main` first (tasks 1.1); a real one near 120 s stops
  the build and goes to the human.
- The widened routes accept requests no CLI sends today; the SDK answers them as in one
  process, and a request the SDK cannot read is still 400.
- The half-made session after a cut between `add_session` and the supervisor's window is
  left as it is (proposal, Out of scope); its BACKLOG entry names the lost brief on resume.
