Task: LAD-424

## Why

`lado ui --host 0.0.0.0` (or `--port`) can fail to move a running server while an agent of
a `server`-mode session ends its turn: it says `the LADO server came back at
http://127.0.0.1:<other port>, listening on 127.0.0.1:<other port>, not on 0.0.0.0:<port>:
another command started it meanwhile`, and the server stays on the old host, on another
port. Without a hook it ends instead with `the LADO server did not come up in 15s`.

Symptom: CI, integration (3.10, server, 6), run 50811451389 attempt 1,
`tests/integration/test_server_stop_sessions.py::test_ui_moves_the_server_while_an_agent_s_turn_ends`:
`lado ui` was to move the server to 0.0.0.0:46719 and found one on 127.0.0.1:36671 (the
tests start every server without `--port` on port 0, so a server nobody gave an address
gets a random port); green on rerun.

Cause, confirmed: `lado ui`'s restart (`server_run.restart`) stops the old server under its
lock (`keep_down`), stamps the start's throttle, lets the lock go and starts the new server
with `server_start.start(force=True, host, port)`. `start` first asks `held(folder)`: one
non-blocking `flock` of `LADO_HOME/server.lock`, and a lock held "means a server is
starting", so it starts nothing and returns None; `restart` then waits (`wait_ready(None)`)
for a server nobody starts. But the lock is also held for a moment by every check of it:
each attempt of an agent's hook that finds no server listening runs `held()` (exclusive)
and `starting()` (shared), `running()` takes it too. A check that falls on `lado ui`'s one
try makes `lado ui` start nothing. The hook keeps retrying for its 10 s; once the throttle
that `restart` stamped has run out, its next attempt starts a server itself, with no
address (127.0.0.1, the default port), and `lado ui` finds that one: the CI message.
Without a hook nothing starts and `lado ui` times out.

Reproduced:

- `held()` returns True while another descriptor holds a shared lock for 50 ms, and False
  after it (a plain script, real `flock`).
- With real processes on Linux: `lado server --port 0`, a process that checks the lock in
  a loop (shared lock for 4 ms, at once again), and `lado ui --no-open --host 0.0.0.0`:
  `lado: the LADO server did not come up in 15s` (the restart started nothing). With a
  1 ms pause between the checks it passed 3 of 3: the race needs a check in the
  microseconds between the lock's release and `start`'s try, which CI met once.

The hypothesis of the task (a hook starts a server at the old address during the move) is
the second half of the chain; the first half is `lado ui` taking a moment's check for a
server that starts.

Options weighed:

- A (taken): a forced start (LADO's own commands: `lado ui`, `lado start`, `lado attach`)
  waits up to `FORCED_WAIT` (0.5 s) for the server's lock to be free before it takes it as
  held; a client's start (a hook, `lado mcp`) keeps its one try. A check holds the lock for
  microseconds, a starting server for its whole life, so the wait tells them apart.
  Long-term cost: one constant and a loop in one function; nothing new on disk; a forced
  start that meets a server really starting waits at most 0.5 s longer before waiting for
  that server, which it does anyway.
- B: a forced start skips the check and always launches; the new server's own `take_lock`
  (0.1 s) decides. Rejected: a needless launcher and server process each time a server is
  starting already, and `wait_ready` then has to tell "lost to another" from "died".
- C: `restart` hands the lock to the new server (starts it while holding the lock, the new
  server waits for it longer). Rejected: a new `lado server` argument and a second lock
  protocol for one call site; `lado start` and `lado attach` have the same one-try
  weakness and would keep it.

## What Changes

- `server_start.start`: with `force`, the lock check waits up to `FORCED_WAIT` (0.5 s),
  polling, for the lock to be free; without `force` it stays one try. Its docstring and
  the module's say so.
- `lado attach` (`loop.ensure` and its own start for a session whose passes are not in the
  server) starts no server while one runs (`server/run.running`), as `server/run.ensure`
  already did: a running server holds its lock for its whole life, and a forced start
  would wait out `FORCED_WAIT` before every attach.
- Tests: unit tests in `tests/test_server_start.py`, red first: a forced start launches
  while another descriptor holds the lock (shared, then exclusive) for 50 ms; an unforced
  start starts nothing at once in the same case; a forced start against a lock held past
  `FORCED_WAIT` starts nothing (the existing test, its lock held throughout). The
  integration test of the task stays as the regression check.
- Docs: `docs/design/agent-api.md` (The start on demand: a forced start waits out a
  moment's check of the lock), `docs/design/modules.md` (`server_start.py`), CHANGELOG.md
  (Fixed).

What the user sees: `lado ui --host 0.0.0.0` (or `--port`) moves the server to the address
given while agents work, instead of failing with "another command started it meanwhile" or
"did not come up in 15s"; `lado start` and `lado attach` no longer skip a needed server
start for the same reason.

## Scope

- `src/lado/server_start.py` (`start`, `held`); `src/lado/loop.py` (`ensure`) and
  `src/lado/cli.py` (`cmd_attach`): no start while a server runs.
- Tests: `tests/test_server_start.py`.
- Docs: `docs/design/agent-api.md`, `docs/design/modules.md`, CHANGELOG.md.

## Out of scope

- The new server's own lock wait (`server_run.LOCK_WAIT`, 0.1 s, polled every 10 ms):
  losing it needs a check that holds the lock for the whole 0.1 s, which no check does
  (they hold it for microseconds); a loss there ends `lado ui` with "ended as it started",
  never with a server on another address. Not changed.
- The hook's starts (not forced): one try stays, as a hook's budget is short and its
  retries try again; the throttle keeps it from racing a forced start.
- Options B and C: see Why.
- `server_run.restart`, `keep_down`, the throttle: unchanged; they are right once the
  forced start does start.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change).
- Providers: none; the start is provider-neutral (the same for Claude Code, Codex, Kilo,
  OpenCode hooks).
- Live tests: not needed.
- Specs: `server-stop` gets a requirement on a forced start and a moment's check of the
  lock.
