## Context

A start records `LADO_TMUX_SOCKET` (`tmux.socket()`) in `state.Session.environment`
(`runtime.recorded_environment`). `runtime.on_its_socket(sess)` binds a block's tmux calls
to that socket (`tmux.using`), or leaves the environment's when none is recorded;
`runtime.session_status`, `lado ls` and `lado stop` use it, and `runtime.foreign_socket`
names a recorded socket that is not the shell's. `lado update` (`self_update._Update`)
stops the sessions, installs, and resumes each with the installed binary's `lado start
<repo> --name <name> --no-attach [--wait-for-login]` through `self_update.command`, which
passes the updater's own environment. `cli.cmd_attach` checks `tmux.has_session` and
`cli._attach` execs `tmux.attach_argv(name)` (`tmux -L <tmux.socket()> attach-session`).
`runtime.start_session` refuses a resume of a live session after a bare
`tmux.has_session(session)`, else marks it stopped as gone. `loop.start` spawns `lado loop
<session>` with `tmux.clean_env()`, the caller's environment; `loop.passes` binds nothing.

## Decisions

### D1. The update's resume takes the session's socket through the environment

`self_update.command(argv, say, env=None)` takes an environment; `_run` passes it on.
`_Update._resume` runs each session's `lado start` with `{**os.environ,
"LADO_TMUX_SOCKET": <recorded>}` when the session recorded a socket, else with
`os.environ` as now. The rollback resumes through the same `_resume`, and its stop of what
the new version resumed is `lado stop <name>`, which already acts on the recorded socket.
Every LADO version reads `LADO_TMUX_SOCKET`, so an update to an older version and the
rollback need nothing of the installed version. The sessions are the `state.Session` rows
the plan read before the stop, so their record is the one of the run that is resumed.

### D2. One helper for a printed resume command

`runtime.resume_command(sess) -> str`: `lado start <repo> --name <name>`, prefixed with
`LADO_TMUX_SOCKET=<sock> ` (the value shell-quoted) when `runtime.foreign_socket(sess)`
names one. `self_update` uses it in every line that tells how to resume a session: the
failed resume, `Plan.by_hand`, the "Not running, its tmux session is gone" line,
`unfinished()` (it reads the session's row by name; a name without a row keeps the
pending repo and no prefix) and `sessions_failed` of the result. The prefix works in bash
and zsh alike. The paths stay as they are quoted today in each line (the change adds the
prefix only).

### D3. `lado attach` on the recorded socket

`cmd_attach` reads the session's row, then runs its `has_session`, `loop.ensure` and
`_attach` inside `runtime.on_its_socket(sess)`; `_attach` keeps its own `has_session`
check, now bound. `os.execvpe` runs inside the block, so `tmux.attach_argv` names the
recorded socket. A name with no row keeps the shell's socket and today's refusal.

### D4. `lado loop` on the recorded socket

`loop.run` wraps its `passes` in `runtime.on_its_socket(sess)` of the session's row read at
its start (no row: unbound, and the loop ends on "the session is gone" as now). The
server's thread of a session already runs in `runtime.session_environment`, so this
touches the default mode only. `loop.start` stays as it is: the loop finds its socket in
`lado.db`, one source, whoever starts it.

### D5. `lado start`'s refusal on the recorded socket

In `runtime.start_session` the check of a session that is not stopped becomes
`session_status(old) != SessionStatus.TMUX_GONE` (the one place that tells whether a
session runs, D1 of the socket's earlier change), and the refusal's text gains
` (tmux socket <sock>)` after "already running" when `foreign_socket(old)` names one. Its
`loop.ensure` runs as today; with D4 a loop it starts acts on the right socket. The later
`state.stop_session(session, gone=True)` is then reached only for a session gone on its
own socket.

### D6. Tests and the red first

The negative tests run red on `main`'s code first (the command and its red output in the
pull request, or `xfail(strict=True)` committed first):
`tests/integration/test_session_sockets.py` gains, on the existing `elsewhere` fixture,
`lado attach` from another socket (no tty: the exec of `tmux attach` fails on "not a
terminal", but the output has no `No running session`, and a killed `lado loop` comes back
and `pay` stays running) and `lado start` over it (exit 1, the socket named, one tmux
session, not stopped). `tests/integration/test_update_process.py` gains an update and a
rollback of a session on its own socket from a shell on another, in both modes (`make
test-integration` and `AGENT_API=server`); in `server` mode one server pid after the
update and the socket kept in `lado.db`. Unit tests: `tests/test_self_update.py` (the
environment of each resumed start, a session without a socket, the printed commands),
`tests/test_cli.py` (attach binds and execs `-L <recorded>`), `tests/test_runtime.py`
(the refusal on the recorded socket, its text), `tests/test_loop.py` (passes bound to the
recorded socket).

### D7. Live run and timings

The resumed agents get another `LADO_TMUX_SOCKET` in their environment than before when
the updater's shell differs, so `make test-live-local` runs on the four CLIs (Claude Code
when the live token allows, else the reason named), OpenRouter's balance checked first and
the cost reported. No hook, `lado mcp` or Agent API path changes, so no timing of a hook is
due; the update's own time is unchanged (one environment per call). The container's
behaviour does not change (its start's resume runs in one environment), so no
`make test-container` beyond CI.
