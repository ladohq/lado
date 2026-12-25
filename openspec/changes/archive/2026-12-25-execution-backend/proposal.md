Task: LAD-438

## Why

Everything LADO does to an agent's process — start the session's tmux server and the
supervisor's window, open a worker's window, ask whether a session or a window is still
there, close a window or a session, type a message into a window, show the agent's
terminal in the UI, close those terminals' viewers, open a gate's popup, give `lado attach`
its command — is a call of `lado.tmux` made straight from wherever it is needed: 21 modules,
132 uses (`runtime.py`, `cli.py`, `terminal.py`, `runs.py`, `logins.py`, `uninstall.py`,
`loop.py`, `agent_api.py`, `server/`, ...). A second way to run agents (a container, then
an OS user of its own per session) needs one interface that all of them go through; today
there is none to implement.

The same scatter causes the one defect a user can meet. A session records the tmux socket
its windows run on, and most of LADO's calls into it bind that socket for the current
context (`runtime.session_environment`, `acting_for_session`, `on_its_socket`). Three
routes of the UI do not: the composer (`runtime.write_as_human`), the answers to an agent's
questions (`runtime.answer_questions`) and the agent's terminal (`terminal.open`,
`terminal.ended`, and the viewer's later size checks and close, run in another thread
where no binding reaches). For a session started on another `LADO_TMUX_SOCKET` than
`lado server`'s, they look on the server's socket, find no tmux session there, and the
message is not typed, the answer does not arrive, the terminal does not open. The stop
then closes viewers on the session's socket while they were made on the server's, and
`stop_for_container`, the server's start and `lado uninstall` close viewers on the
process's socket only (BACKLOG: "Some of the UI's calls into a session type on the
server's tmux socket, not the session's").

Root cause: which tmux server a call reaches is ambient state (a context variable) that
each caller must remember to bind; a route that forgets, or a thread that does not inherit
it, silently reaches the process's own server.

Options weighed (`design.md` D1, D2):

- A: bind the recorded socket in the three routes (wrap them in `acting_for_session`, bind
  it in the terminal's thread). Small, but the rule stays "every caller remembers", the
  next route can forget again, and there is still no interface for a second backend.
- B (taken): one interface, `ExecutionBackend`, in a new module `lado/execution.py`; a
  backend object is got for a session from its record (`execution.for_session`) and
  carries the place it acts on (the local backend: the recorded tmux socket), so every
  verb of it reaches that session's server whoever calls and in whatever thread. The local
  backend calls today's `tmux.<function>` by module attribute, so the tests' fakes keep
  working. Long-term cost: one module of about 250 lines; every new agent verb is added
  there once, for every backend.
- C: make the socket a required argument of every `tmux` function. Fixes the defect too,
  but spreads the tmux socket, a local backend's detail, through the whole core, the
  opposite of the seam, and changes the signature every test's fake records.

## What Changes

- **One interface for agents' processes.** `lado/execution.py` defines `ExecutionBackend`
  with the verbs: start a session's host (its first window), launch an agent's window, is
  the session alive, the session's agents' windows, kill an agent's window, kill a
  session, type text into an agent, open a terminal (a viewer and its attach command),
  a terminal's size, close a terminal, close viewers, popup (optional), the attach command.
  `LocalBackend(socket)` implements them with today's tmux calls; the operations of the
  host itself (login windows, whether LADO's tmux server runs, ending it, the panes' pids
  for an uninstall) are functions of the same module on this process's socket.
- **Every caller goes through it.** `runtime.py`, `cli.py` (`lado attach`), `terminal.py`,
  `runs.py` (`_popup`), `logins.py`, `uninstall.py`, `loop.py`, `agent_api.py`,
  `agent_env.py`, `providers/base.py`, `self_update.py`, `mcp_server.py`, `server/run.py`,
  `server/feed.py`, `server/app.py`: no module but `execution.py`, `tmux.py` and
  `gui_session.py` imports `lado.tmux`; `doctor.py` keeps the names of its tmux check
  only (allow-listed by name). A grep-style test holds the rule.
- **A session is reached on its own socket from the UI.** The composer, the answers to
  questions and the agent's terminal (open, its size kept, its close) act on the tmux
  socket the session recorded; a stop, `stop_for_container`, the server's start and
  `lado uninstall` close each session's viewers on that session's socket.
- **A missing optional verb is told.** A backend without popups raises a named refusal;
  the gate stays open in the UI and in `lado ls`, and LADO's error journal gets one line.
  The local backend has popups, so nothing changes today.
- **Docs.** `docs/design/agents.md` gains "Where agents run: the execution backend";
  `docs/design/modules.md` the new module and the changed entries of `tmux.py`,
  `terminal.py`, `logins.py`; AGENTS.md's layout names `execution.py` (within its 200
  lines). The BACKLOG entry is removed. CHANGELOG under `## 0.53.0 (unreleased)` /
  `### Fixed`: the other-socket case only.

## Scope

In: every call of `lado.tmux` outside `tmux.py` and `gui_session.py` (the list per module
in `design.md`, Context); the three UI routes and the viewers' close for a session on
another socket; the grep-style test; the integration test of the other-socket case; the
docs above.

## Out of scope

- A second backend: the test-only container backend is a later change and implements the
  same interface; nothing here is built for it beyond the interface.
- Paths as handles of a place (an agent's folder, a worktree as a place and a path in it):
  a later change; `LocalBackend` takes today's absolute paths.
- `GitWorkspace`, the core's git behind an interface: the next change.
- Any schema change: the place of a session is its recorded socket, already in
  `sessions.environment`; no backend column.
- `LADO_TMUX_SOCKET` in an agent's environment: it stays (`providers/base.py` takes it from
  `execution.socket()`); removing it from the agent's side is a later change.
- A neutral base class for the backends' errors: the errors are re-exported under neutral
  names (`execution.ExecutionError` is `tmux.TmuxError`); a base of its own comes with the
  second backend, when one needs it.
- Login windows and the uninstall's teardown as verbs of `ExecutionBackend`: they act on
  the host, never on a session; a container backend has no login windows of its own.
- Sessions recorded before LADO kept their socket: reached on the process's socket, as
  today.

## Impact

- Code: a new `src/lado/execution.py` (~250 lines); the callers above change their calls,
  mostly one for one. Expected under ~600 added non-test lines; past it the human is asked
  whether to split.
- Behaviour: none for a session on the server's own socket (every user's case). A session
  on another socket is now reached by the UI's composer, its answers and the agent's
  terminal, and its viewers are closed where they are.
- Tests: no test changes behaviour; references to `runtime.tmux` / `projects.runtime.tmux`
  in five test files become `tmux` (the module is no longer an attribute of `runtime`).
- Speed: a verb got by session name reads the session's row once; the UI's terminal and a
  delivery are measured against `main` on Linux and the Mac (threshold +20 %), and the
  longest integration shard against `main` (threshold +5 %).
- Release: a fix (patch) and an internal seam, shipped in 0.53.0 with the epic.
