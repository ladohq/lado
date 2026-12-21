## 1. Red first

- [x] 1.1 Unit tests in `tests/test_server_run.py` with real `flock` (no mock of the lock):
  another descriptor of `LADO_HOME/server.lock` holds it exclusive and a timer thread lets
  it go after 0.3 s; `server_run.take_lock(server_start.LOCK_WAIT)` returns a lock. Check:
  red on `main`'s code (None after 0.1 s); command and output in the build report.
- [x] 1.2 In the same file, the same 0.3 s hold with `serve("127.0.0.1", 0, False)` by hand
  and with `started_by="hook:s/w1"`, `_serve` replaced by a recorder: both reach `_serve`,
  no "already runs", nothing journaled. Check: red on `main`'s code.
- [x] 1.3 Integration test in `tests/integration/test_server_process.py`: a helper process
  (`python -c`, real `flock` on the test home's `server.lock`) holds the lock and signals
  that it holds it; then `lado server --port 0` starts in the foreground (output to a
  file), and it comes up: `server.json` with its pid, answering. The hold lasts 1.5 s from
  the server's spawn, past its imports (0.7-1 s), so that it meets the server's first try
  (a 0.3 s hold ended before it and was green on `main`). The test fails at once when the
  server's process ends first (its output in the message), not after 15 s. Check: red on
  `main`'s code (exit 1, "a LADO server already runs"), run with `-m integration`.
- [x] 1.4 (the human's comment at design_ok) In `tests/test_server_start.py`, a forced
  start whose lock a check holds for 0.8 s (past the old `FORCED_WAIT`, 0.5 s) starts the
  server. Check: red on `main`'s code.

## 2. A starting server outlasts a check of its lock

- [x] 2.1 `server_start.py`: `LOCK_WAIT = 2.0` beside the existing `LOCK_POLL = 0.01`, one
  wait for both starts; `FORCED_WAIT` goes and a forced start waits `LOCK_WAIT`.
  `server/run.py`: its own `LOCK_WAIT` goes, `serve` takes the lock with
  `server_start.LOCK_WAIT`, `take_lock(wait)` sleeps `server_start.LOCK_POLL` between tries
  (callers with `wait=0` still try once). The constant's comment and `serve`'s docstring: a
  check holds the lock for milliseconds, a server for its life. Check: 1.1-1.4 green.
- [x] 2.2 The tests that hold the lock throughout patch `LOCK_WAIT` short (0.05) and keep
  their asserts: in `tests/test_server_run.py` an autouse fixture,
  `test_a_held_lock_starts_nothing` (`tests/test_server_start.py`) and
  `test_a_second_server_names_the_running_one` (`tests/test_server.py`); the tests that
  bounded a single try by `FORCED_WAIT / 2` bound it by `LOCK_WAIT / 2`. One unit test
  asserts `LOCK_WAIT == 2.0` and `LOCK_POLL == 0.01` unpatched. Check: green;
  `tests/integration/test_server_process.py::test_a_second_server_refuses_and_names_the_first`
  green (refused after the 2 s wait).

## 3. Docs, BACKLOG and the regression run

- [x] 3.1 `docs/design/modules.md` (`server/run.py`: a start tries for its lock 2 s, a
  moment's check is no server; `server_start.py`: a forced start waits the same),
  `docs/design/agent-api.md` (The start on demand: one wait for the server's own lock and
  the forced start), `docs/cli.md` (`lado server` while one runs: refused within 2 s);
  CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: on a busy machine `lado ui`,
  `lado start` and agents no longer fail now and then to start the server ("the LADO
  server ended as it started"). Check: read against the code.
- [x] 3.2 BACKLOG.md: remove the entry "Flaky integration tests in server mode: the
  test's `lado server` does not come up in 15 s (P2)" (taken over by LAD-425, see the
  proposal). Check: `grep -n "does not come up in 15 s" BACKLOG.md` finds nothing.
- [x] 3.3 The regression run: `make lint`, `make test`, `uv run pytest -m integration -n
  auto tests/integration/test_server_process.py tests/integration/test_server_on_demand.py
  tests/integration/test_server_stop_sessions.py`, `openspec validate
  server-lock-wait-outlasts-check --strict` and the trial archive. Check: the numbers in
  the build report.
