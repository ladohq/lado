## Context

The code at `73544264` (main after LAD-437). `lado.tmux` is used outside `tmux.py` in 21
modules, 132 uses (`S`: the session's recorded socket bound for the context by
`runtime.session_environment`, `acting_for_session`, `on_socket` or `on_its_socket`; `D`:
nothing bound, so the process's own socket — in `lado server` the server's; `caller`: as
the caller binds):

| Module | Uses (line: name — purpose, socket) |
|---|---|
| `runtime.py` | 153 `VARIABLE`, `socket` — record the socket at start; 170 `using` — `session_environment`; 425 `TmuxMissing` in `REFUSALS`; 1517 `new_session` — the session's host and the supervisor's window (D, the socket it records), 1522 `socket` for `gui_session.ensure_server`; 1859 `new_window` — a worker's window, 1867 `kill_window` on its rollback (caller, S from tools); 2007 `has_session` in `migration_due` (D); 2094 `using` — `on_socket`; 2101-2118 `VARIABLE`, `socket` — `on_its_socket`, `foreign_socket`, `resume_command`; 2128 `has_session` — `session_status` (S); 2402 `kill_window` — `close_worker` (caller), 2407 `socket` in its error; 3121-3163 `TmuxError`, `TmuxMissing`, `list_windows` — `_deliver`'s window check (caller); 3263 `send_text`, 3264 `NoSocket` — `_type` (caller); 3617 `list_windows` — `check_windows` (S); 3904 `has_session` — `stop_session` (S); 4007-4013 `has_session`, `kill_session` — `stop_for_container` (D); 4103 `kill_session` — `_kill_for_migration` (S); 4118 `has_session` — `_alive` (S); 4128-4138 `kill_session`, `socket` — `_mark_stopped` (S); 4648 `socket` — `_keychain_warnings` |
| `terminal.py` | 69 `VIEWER_TABLE`; 79 `version`; 84 `new_viewer`, 87 `link_viewer`, 88/179/213 `window_size`, 104 `clean_env`, 107 `attach_viewer_argv`, 129 `kill_session`, 235 `has_session`, 237 `window_names`, 248 `sessions_with` — all D: `open` and `ended` from `server/terminals.py` (a worker thread), `close_viewers` S from `_mark_stopped`, D from `stop_for_container`, `server/run.py:750` (the server's start) and `uninstall.py:488` |
| `logins.py` | 269 `sessions_with`, 316 `pane_text`, 323/354/382/393 `kill_session`, 366 `new_labelled_session`, 371 `socket` — login windows, D (they live on the process's socket) |
| `cli.py` | 1085, 2431 `has_session`, 2435 `attach_argv` — `lado attach` (S) and `lado start`'s attach (D); 1110 `socket` in `lado stop`'s line; 3199 `TmuxError` |
| `runs.py` | 824 `TmuxError`; 916 `socket`, 917 `popup` — a gate's popup (S from tools and the UI's gate answer) |
| `uninstall.py` | 166/498/501 `socket` in its lines; 374 `pane_pids`; 490 `server_running`; 494 `sessions_with`; 503 `kill_server`; `TmuxMissing`, `TmuxError` (D) |
| `loop.py` | 79-85 `TmuxError`, `TmuxMissing`, `NoSocket`, `has_session` — `tmux_gone` (S in the server's keeper, else caller); 237 `NoSocket` |
| `agent_api.py` | 176/197/214 `NoSocket`; 621 `using(None, session)` — a session of another schema |
| `server/run.py` | 219 `VARIABLE` — the keeper's binding; 275 `has_session`, 276 `TmuxError` — `_tmux_there` (S) |
| `self_update.py` | 175 `socket`; 412, 727-728 `VARIABLE`; 623 `TmuxError` |
| `doctor.py` | 211/659 `parse_version`, 213/220 `POPUP_VERSION`, `POPUP_BORDER_VERSION`, 346/676 `socket`, 327/424 `TmuxError` |
| `gui_session.py` | `server_running`, `_run_once`, `TmuxError`, `TmuxMissing`, `clean_env` — every call on a socket passed in; allowed whole |
| `agent_env.py` | 277 `without_agent_vars` |
| `providers/base.py` | 787 `socket` — the agent's `LADO_TMUX_SOCKET` |
| `mcp_server.py` | 42 `TmuxError` |
| `server/app.py` | 1249 `TmuxError` (around `logins.open_window`) |
| `server/feed.py` | 318 `TmuxMissing` (the journal's quiet list) |

`state.py` reads the literal `"LADO_TMUX_SOCKET"` (2102) and does not import `lado.tmux`;
`agent_client.py` and `server/terminals.py` do not import it.

The UI's routes without a binding: `POST /api/sessions/{name}/messages`
(`runtime.write_as_human`, `app.py:1799`) and `POST /api/sessions/{name}/answers`
(`runtime.answer_questions`, `app.py:1811`) reach `_deliver` → `hand_over` →
`after_commit(_type)` → `tmux.send_text` on D; the terminal's websocket
(`server/terminals.py:72`, `:203`) runs `terminal.open` and `terminal.ended` in a worker
thread on D, and the `Terminal`'s `follow_window` and `close` run there later. Finish and
the gate's answer are wrapped in `acting_for_session` (S).

`tests/conftest.py`'s `fake_tmux` replaces `tmux.new_session`, `new_window`, `send_text`,
`kill_session`, `kill_window`, `popup`, `has_session`, `list_windows` (replayed from the
recorded calls), `gui_session.server_place`, `terminal.close_viewers` and
`logins.end_windows`. 24 test files replace other `tmux` functions directly; eight lines in
five files reach the module as `runtime.tmux` or `projects.runtime.tmux`
(`test_server_projects.py` ×3, `test_project_variables_core.py`, `test_hook_halves.py` ×2,
`test_cli.py`, `test_server_launch.py`).

## Goals / Non-Goals

Goals: one interface every action on an agent's process goes through, its only
implementation today's tmux, enforced by a test; a session's verbs reach the socket it
recorded whoever calls and in any thread (the UI's composer, answers, terminal and the
viewers' close); the whole suite green with no test changed for behaviour; no verb
visibly slower.

Non-goals: a second backend; paths as handles of a place; `GitWorkspace`; a schema change;
removing `LADO_TMUX_SOCKET` from the agent's side; login windows or the uninstall's
teardown as verbs of the interface.

## Decisions

### D1. One interface, `ExecutionBackend`, and its local implementation

Taken: option B of the proposal. `src/lado/execution.py` holds an abstract base class
`ExecutionBackend` (`abc.ABC`: a backend that lacks a required verb cannot be made, loudly)
and `LocalBackend`. Options: A (bind the socket in the three routes) leaves the rule "each
caller remembers" and no seam; C (a socket argument on every `tmux` function) spreads a
local backend's detail through the core and changes every fake's signature. An ABC over a
`typing.Protocol`: a missing verb fails at construction, not at the first call (no silent
drops).

### D2. A backend carries its place; got per session from the record

`execution.for_session(session: str | state.Session) -> ExecutionBackend` builds a
`LocalBackend(socket)` from the socket the session recorded (`sessions.environment`,
`LADO_TMUX_SOCKET`); `execution.local() -> ExecutionBackend` is the backend of this
process's own place (`LocalBackend(None)`). Each verb of a `LocalBackend` holding a socket
runs its tmux calls inside `tmux.using(socket)`; one holding `None` binds nothing, so the
context's binding (a hook's server half binds `None` for a session without a record, which
raises `NoSocket`) or the process's socket applies, exactly as today. Because the place is
in the object, a `Terminal` used later in another thread keeps reaching the right server.
`for_session` given a name reads the session's row; callers that hold a `state.Session`
pass it (D10). No row: `local()`.

Found in the build: a context that acts for a session already keeps its binding. A hook
handled in the agent's own process acts on its environment's socket, not the record's
(`test_hook_halves.py`, unchanged); so `for_session`, inside a binding (`tmux.bound()`),
returns `LocalBackend(<the bound socket>)` without reading the row, and the agent's process
binds its environment's socket for the event (`agent_api._socket`). Bindings are made only
by session-scoped code (a hook's server half, the session's passes, `acting_for_session`,
`on_its_socket`), always to that session's socket; the UI's request threads and the
terminal's worker thread bind nothing, so they get the record's.

### D3. The verbs and what each calls

| Verb | Local implementation (today's call) |
|---|---|
| `start_host(session, agent, cwd, command) -> list[str]` | `tmux.new_session(..., before_attempt=lambda: gui_session.ensure_server(tmux.socket()))`, the lines it said |
| `launch(session, agent, cwd, command)` | `tmux.new_window` |
| `alive(session) -> bool` | `tmux.has_session` |
| `agents(session) -> list[str]` | `tmux.list_windows` (raises on any failure, never an empty list) |
| `kill(session, agent)` | `tmux.kill_window` |
| `kill_session(session)` | `tmux.kill_session` |
| `type_text(session, agent, text)` | `tmux.send_text` |
| `open_terminal(session, agent, labels, options, ignore_size) -> Viewer` | `tmux.version` check, `new_viewer`, `link_viewer`, `window_size`, `attach_viewer_argv` (the viewer's labels and options as `terminal.py` sets them today) |
| `terminal_size(viewer) -> tuple[int, int]` | `tmux.window_size(f"={viewer}:")` |
| `close_terminal(viewer)` | `tmux.kill_session(viewer)`, a gone one ignored |
| `close_viewers(labels, home, session \| None) -> list[str]` | `tmux.sessions_with(VIEWER, HOME, SESSION)` and `kill_session` per labelled viewer |
| `popup(session, title, argv, env) -> int` | `tmux.popup`; optional (D6) |
| `attach_command(session) -> list[str]` | `tmux.attach_argv` |
| `socket` (attribute) | the socket it acts on, for lines that name it and the popup's `LADO_TMUX_SOCKET` |

`Viewer` is a small dataclass: its name, the attach argv, its size. A tmux older than 3.2 makes
`open_terminal` raise `Unsupported` with today's text ("an agent's terminal needs tmux 3.2
or later (see `lado doctor`)"), which `terminal.open` gives as `NoTerminal` unchanged; any
other failure is wrapped as today (`agent "<name>" has no window: <error>`). `terminal.py` keeps
the pty, `Terminal`, `NoTerminal`, the checks and the stream; it gets a backend from
`for_session` and keeps it in the `Terminal` (`follow_window` → `terminal_size`, `close`
→ `close_terminal`). `terminal.ended` uses `alive` and `agents` (a failure other than a
missing tmux read as "no window", the outcome `window_names` gave after `alive`).
`terminal.close_viewers(session=None)` stays the entry `runtime`, the server and
`uninstall` call (and `fake_tmux` replaces): with a session, on `for_session(session)`;
with none, on the process's socket and on each distinct socket recorded by a session not
stopped (D8).

The verbs keep today's names of failures: `tmux.TmuxError` and its kinds, re-exported (D5).

### D4. The host's own operations are functions, not verbs

Login windows (`logins.open_window`, `windows`, `look`, `close_window`, `end_windows`) and
the uninstall's teardown (`server_running`, `sessions_with`, `pane_pids`, `kill_server`)
act on LADO's own tmux server, never on a session's agents, and a container backend has no
login windows. They become module functions of `execution.py` on this process's socket
(`execution.host_*`, names left to the build), not verbs of `ExecutionBackend` (only what
is used). `uninstall`'s pane pids are taken per session on `for_session(sess)` through
the host function bound to its socket.

### D5. Names that are no verb: re-exported, or allow-listed by name

Re-exported from `execution.py` under neutral names, so callers stay neutral for a second
backend: `ExecutionError = tmux.TmuxError`, `Missing = tmux.TmuxMissing`,
`NoSocket = tmux.NoSocket`, `SOCKET_VARIABLE = tmux.VARIABLE`, `socket()`, `using()` (the
context binding `session_environment` and `on_socket` use), `without_agent_vars`,
`clean_env`. They are the same objects, so `except tmux.TmuxError` in tests still matches.
Allow-listed (the test's table, with the reason): `doctor.py` — `parse_version`,
`POPUP_VERSION`, `POPUP_BORDER_VERSION`: the doctor checks the installed tmux program
itself, no agent verb. `gui_session.py` and `tmux.py` are allowed whole (the task).

### D6. Popup is optional and told when missing

`ExecutionBackend.popup` has a default that raises `execution.Unsupported("popup",
backend)` (an `ExecutionError`); `LocalBackend` overrides it. `runs._popup` catches
`Unsupported`, records one line with `telemetry.record` (the error journal) and returns;
the gate is already open in `lado.db`, so the UI and `lado ls` show it. Nothing changes for
the local backend.

### D7. Every caller, mechanically

Each use of the Context table becomes the verb of D3 on `for_session(...)` (a session's
work) or `local()` (before a record exists is never the case: `_start_session` records
first, then calls `for_session(name).start_host`), the host function of D4, or the name
of D5. The S/D bindings that stay (`session_environment`, `on_socket`, `on_its_socket`,
the keeper's) keep binding through `execution.using`: they still decide `socket()` for
`recorded_environment`, `foreign_socket` and the lines that name a socket. Two D uses
become S as a side effect, correct for a session on another socket and unchanged for one
on the process's: `migration_due`'s `has_session` and `stop_for_container`'s
`has_session`/`kill_session`/`close_viewers`.

### D8. Viewers are closed on their session's socket

A viewer is made on the session's socket (D2), so it is closed there: `_mark_stopped` and
`stop_for_container` call `terminal.close_viewers(session)`; the server's start
(`server/run.py:750`) and `lado uninstall` call `close_viewers(None)`, which goes over the
process's socket and every distinct socket recorded by a session not stopped, labels
deciding as today (this `LADO_HOME`'s viewers only).

### D9. The grep-style test

`tests/test_execution_imports.py` parses every module of `src/lado/` with `ast`: an
`import lado.tmux`, `from lado import tmux` (also inside a function or a parenthesised
list) or `from lado.tmux import ...` outside `execution.py`, `tmux.py`, `gui_session.py`
fails, unless the module has an allow-list entry; such a module may use only the names
its entry lists (`tmux.<name>` attributes, or the names imported). The table maps module
to names and a reason. A unit test, no process.

### D10. Speed

The new costs: one `state.get_session` per verb when got by name. The hot routes hold the
row already or read it once per request: `_deliver` is made to read the session once and pass it to `_type` and the window check;
the terminal gets its backend once at open. No cache is added unless the measurement asks
for one. Measured (the plan's Task 0 and Task 6): the UI terminal's open (websocket to
first output) and a delivery (`POST .../messages` to the text in the window), median of
15, branch against `main` alternated, on Linux and the Mac; threshold +20 %. The longest
`integration` shard: the median of three CI runs of the pull request against three of
`main` the same day; threshold `main` + 5 % (521.5 s on 2026-12-24/25).

### D11. Tests that reach `tmux` through `runtime`

`runtime` no longer imports `tmux`, so `runtime.tmux` is gone. The eight lines that use it
change to `tmux` (a reference, not a behaviour); the build report lists them. No other
test changes.

### D12. Docs and the version

`docs/design/agents.md`: a section "Where agents run: the execution backend" (the
interface, `for_session` and the recorded socket, the host functions, the popup's refusal,
where it sits between the core and `tmux.py`). `docs/design/modules.md`: an entry for
`execution.py`; `tmux.py`'s entry says only `execution.py`, `gui_session.py` and the
doctor's check call it; `terminal.py` and `logins.py` say they go through it. AGENTS.md:
`execution.py` joins the `tmux.py` line (the file stays at 200 lines). BACKLOG: the entry
"Some of the UI's calls into a session type on the server's tmux socket, not the session's"
removed. CHANGELOG `## 0.53.0 (unreleased)` / `### Fixed`: a session started on another
tmux socket than the UI server's is reached by the UI's composer, its answers and the
agent's terminal. A fix and an internal seam: a patch on its own; the epic's 0.53.0 is a
minor already.

## Risks / Trade-offs

- A caller missed: the grep test catches an import, not a call made through a module that
  re-exports `tmux` under another name; D5's re-exports are the only ones, and review reads
  `execution.py`'s exports.
- `fake_tmux` patches functions by attribute; a verb that bound a local reference at import
  would bypass it. The local backend calls `tmux.<fn>` at call time (a test replaces one and
  sees the verb call it).
- `close_viewers(None)` now asks several sockets: one `list-sessions` per distinct recorded
  socket at the server's start and the uninstall (usually one).
- The popup's refusal path has no user today; it is unit-tested with a backend without
  popups.
