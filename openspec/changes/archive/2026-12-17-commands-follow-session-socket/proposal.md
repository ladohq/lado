Task: LAD-408

## Why

A session records the tmux socket its windows run on (`LADO_TMUX_SOCKET` at its start,
`state.Session.environment`), and `lado ls`, `lado stop` and the UI already look for it
there. Three commands still look on the socket of the shell that typed them, so from a
shell with another `LADO_TMUX_SOCKET`:

- `lado update` (and its rollback) resumes each session on the updater's socket: the
  session moves to another tmux server, its old socket is left without it.
- `lado attach` says `No running session "<name>"` for a session that runs.
- `lado start` over a running session takes it for one whose tmux is gone: it marks it
  stopped and starts a second copy while the first one's windows still run.

Root causes:

- `self_update._Update._resume` runs `lado start <repo> --name <name> --no-attach` with the
  updater's own environment (`self_update.command` passes none), so the resumed start
  records and uses the updater's socket. The commands LADO prints for a resume by hand
  (`lado start <repo> --name <name>`) name no socket either.
- `cli.cmd_attach` and `cli._attach` call `tmux.has_session` and `tmux.attach_argv` outside
  the session's recorded socket (`runtime.on_its_socket`).
- `runtime.start_session` checks a session that is not stopped with a bare
  `tmux.has_session(session)`, on the caller's socket.
- Found on the way, and needed for `lado attach` to work: the session's `lado loop` (the
  default mode) runs its passes on its own environment's socket. `loop.start` hands it the
  caller's environment, so a loop that `lado attach` or `lado start` brings back from
  another shell looks on the wrong socket, finds no tmux session and ends at once
  ("its tmux session is gone"); the session is left without passes.

Options weighed for the update's resume:

- A (taken): each resumed `lado start` runs with `LADO_TMUX_SOCKET` set to the socket the
  session recorded; a session that recorded none keeps the updater's, as now. Long-term
  cost: none beyond one environment per call; every LADO version reads that variable, so
  the rollback and an update to an older version resume right too.
- B: a new `lado start --tmux-socket` option. Rejected: a new CLI option for LADO's own use,
  and an older LADO that an update goes back to does not have it.
- C: `lado start` of a stopped session always resumes on its recorded socket. Rejected: it
  changes the resume by hand, where the human's shell chooses the socket today, and it is
  a move between sockets nobody asked for.

Options weighed for `lado start` over a session running on another socket (the human
chose A):

- A (taken): refuse, as on the same socket, with the socket named:
  `session "<name>" is already running (tmux socket <sock>); use lado attach <name>`.
  Long-term cost: none; one rule for every socket, and `lado attach` from that shell now
  works.
- B: attach to it. Rejected: `lado start` would refuse on its own socket and attach on
  another, two behaviours of one command; without a terminal it would have to refuse
  anyway.
- C: no change (a second copy). Rejected: two copies of one session's agents work in the
  same worktrees.

## What Changes

- **`lado update` and its rollback resume a session on its recorded tmux socket**: the
  updater's `LADO_TMUX_SOCKET` does not matter; a session started before LADO recorded its
  socket resumes on the updater's, and the update's existing line says so. In `server`
  mode the resumed session keeps its socket in `lado.db`, and no second server starts.
- **`lado attach <name>` attaches to the session on its recorded socket**, and brings back
  its passes there.
- **`lado start` over a session running on another socket refuses** with the socket named,
  as it refuses on its own socket; nothing is marked stopped, nothing is started.
- **A session's `lado loop` runs its passes on the session's recorded socket**; a session
  that recorded none, on its environment's, as now.
- **The resume commands LADO prints** (the update's "resume it with", the commands by
  hand, the note of an unfinished update, a failed resume in the update's result, a
  session whose tmux is gone) start with `LADO_TMUX_SOCKET=<sock> ` when the session
  recorded a socket that is not the printing shell's.
- **Docs**: docs/cli.md (`lado update`, `lado attach`, `lado start`), the docstrings;
  CHANGELOG.md under 0.52.0, Fixed.

## Out of scope

- A resume by hand of a stopped session (`lado start` from another shell) still takes the
  shell's socket: it is the human's choice there, and moving a session between sockets on
  request is a feature of its own.
- The Agent API mode of a resumed session: `lado update` resumes in the updater's mode, as
  now. The mode decides the order of the whole update (the server first in `server`
  mode), not one session's; it belongs with the change that makes `server` the default.
- The UI's terminals and buttons: they already act on the recorded socket.
- The feed's "answered late" against "unreachable" and a hook that started the server and
  queued its event: LAD-398. The server's CPU at rest: LAD-400. `server` as the default
  mode and the small findings of the server-stop change: a later change.
- Unstable tests (LAD-401, LAD-382, LAD-384, LAD-393, LAD-405), LAD-399, LAD-402,
  LAD-407: their own tasks.

## Impact

- Code: `src/lado/self_update.py` (the resume's environment, the printed commands),
  `src/lado/cli.py` (`cmd_attach`, `_attach`), `src/lado/runtime.py` (`start_session`'s
  check, a helper for a resume command), `src/lado/loop.py` (the passes on the recorded
  socket). No provider code; every CLI behaves alike.
- Tests: unit; integration with the fake agent in both modes (`make test-integration` and
  `AGENT_API=server`); live on four CLIs, since resumed agents get another socket in
  their environment; the manual checklist on Linux (Kilo, OpenCode), then macOS (Claude
  Code).
- No schema change, no new option or MCP tool: a fix, the patch rule; the line goes under
  the unreleased 0.52.0.
