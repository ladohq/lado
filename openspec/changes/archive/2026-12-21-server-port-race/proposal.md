Task: LAD-420

## Why

Two LADO servers that start at the same moment (two `LADO_HOME`s on one machine: parallel
tests in CI, rarely a user) can pick the same UI port, and the one that loses ends at its
start with `OSError: [Errno 98] Address already in use` instead of taking the next port.
A session whose start brought that server up fails with `the LADO server ended as it
started`.

Symptom: CI smoke, ubuntu, codex, run 50752514283 attempt 1,
`tests/smoke/test_smoke.py::test_the_session_s_model_reaches_the_cli[codex]`:
`LadoError: the LADO server ended as it started: OSError: [Errno 98] Address already in use`
(`runtime.start_session` → `server_run.ensure` → `wait_ready`); green on rerun.

Cause, confirmed: `server_run.bind` walks the ports from 8000 to 8020 and takes a port as
busy only when `bind` itself fails with EADDRINUSE (`_bound`). Its socket sets
`SO_REUSEADDR`, and on Linux two such sockets that are bound but not listening yet may
both bind one port; the busy port then shows only at `sock.listen(128)`, whose
EADDRINUSE nobody catches, and the server dies. Reproduced on Linux with two plain
sockets: both bind 127.0.0.1:8123 with `SO_REUSEADDR`, the first listens, the second's
`listen` raises `[Errno 98] Address already in use` (the one that listens first wins;
the loser is the one whose `listen` comes second). On macOS the second `bind` already
fails, which `bind` handles.

Options weighed:

- A (taken): EADDRINUSE from `listen` counts as a busy port, as from `bind`: the socket is
  closed and the next port is tried; an exact `--port` says `port N is busy; leave out
  --port to take a free one`, as it does today for a busy `bind`. Long-term cost: a few
  lines in one function, no new state; the rule "a busy port moves on" holds wherever the
  kernel reports it.
- B: drop `SO_REUSEADDR`. Rejected: a server restarted right after a stop could not take
  its own port back while the old connections sit in TIME_WAIT, a regression users meet
  far more often than this race.
- C: a machine-wide lock around the port pick (a lock file shared by every `LADO_HOME`).
  Rejected: a new shared path outside `LADO_HOME`, against the tests' isolation, to solve
  what the kernel already tells us.

## What Changes

- `server_run.bind`: a `listen` that fails with EADDRINUSE closes the socket and moves on
  to the next port; with an exact port it raises the same `port N is busy` error as a busy
  `bind`. Other errors of `listen` stay as they are.
- Tests: a unit test, red on Linux first: "another server" binds the first port with
  `SO_REUSEADDR` and listens on it between `bind`'s own bind and its `listen`; `bind`
  takes a later port, and `bind` on that exact port says it is busy.
- Docs: `docs/design/ui.md` (the port line: a port busy at bind or at listen), CHANGELOG.md
  (Fixed).

What the user sees: two LADO servers started at the same moment both start, on different
ports; no session fails because its server ended at its start.

## Scope

- `src/lado/server/run.py` (`bind`).
- Tests: `tests/test_server.py`.
- Docs: `docs/design/ui.md`, CHANGELOG.md.

## Out of scope

- Option C, a lock across `LADO_HOME`s: not needed once the kernel's answer is read.
- The other flaky tests of the smoke suite: their own tasks.
- The installer's free port (`docker-installer`): another code path, not affected.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change).
- Providers: none; the port pick is provider-neutral.
- Live tests: not needed.
- Specs: a new capability `ui-server-port`. At archive, replace the generated `Purpose`
  line with: "How the UI server (`lado server`, `lado ui`) picks its port: 8000 or the
  next free one up to 8020, or exactly `--port`, and what counts as a busy port."
