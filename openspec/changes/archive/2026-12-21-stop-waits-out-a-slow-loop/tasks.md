## 1. Red first

- [x] 1.1 Integration test in `tests/integration/test_session_loop.py` (both agent API
  modes): a running session, its loop found with `agent_helpers.loops`; the loop's process
  is frozen with SIGSTOP (in `server` mode the server's pid, as `loops` gives it) and a
  timer thread sends SIGCONT after `4 * loop.INTERVAL + 0.5` s; `runtime.stop_session`
  returns without an error, after which `loop.running(session)` is False and `loop.log`
  ends the loop with `loop ended: the session is stopped` (or `its tmux session is gone`).
  The SIGCONT is sent in a `finally` too, so a failing test leaves no stopped process.
  Check: red on `main`'s code (the LadoError "its loop did not end"); command and output
  in the build report.
- [x] 1.2 Unit test in `tests/test_loop.py` with real `flock`: `loop.INTERVAL` 0.05, a lock
  of `s` taken with `loop.take_lock` and closed by a timer after 0.5 s (past three
  intervals, well within the ceiling): `loop.wait_stopped("s")` returns True. Check: red on
  `main`'s code.

## 2. The wait's ceiling

- [x] 2.1 `state.BUSY_TIMEOUT = 10` (seconds a connection waits on a locked `lado.db`),
  used by every `sqlite3.connect` of `state` in place of the literal 10. Check: `grep -n
  "timeout=10" src/lado/state.py` finds none of the connections; `make test` green.
- [x] 2.2 `loop.wait_stopped`: the default ceiling `3 * INTERVAL + state.BUSY_TIMEOUT`, the
  docstring saying why (the loop ends at its next pass, after its current pass, whose
  database calls may wait on the lock, and one interval's sleep; a busy machine delays
  both); `runtime._wait_for_loop`'s docstring follows. Update
  `test_wait_stopped_waits_three_intervals_by_default` into a test of the new default (with
  `state.BUSY_TIMEOUT` made small: a lock held throughout fails within the ceiling). Check:
  1.1 and 1.2 green.
- [x] 2.3 `runtime.stop_all`: one deadline (`time.monotonic()` + the default ceiling) taken
  before its waits; each `loop.wait_stopped(name, timeout=...)` gets what is left of it
  (not below 0). Unit test in `tests/test_runtime.py`: the timeouts passed to a recording
  `wait_stopped` for three sessions are each at most the one before and the first at most
  the ceiling. Check: the test, and the existing stop_all tests, green.

## 3. The flaky test of BACKLOG

- [x] 3.1 `tests/integration/test_session_loop.py::test_a_home_deleted_right_after_lado_stop_stays_deleted`:
  after `lado stop` assert `not loop.running(session)` at once (the product's promise),
  then `wait_for(lambda: not loops(session), ...)` for the process to be gone; remove the
  BACKLOG.md entry "Flaky integration test: a loop process still listed right after `lado
  stop`". Check: the test green in both modes.

## 4. Docs and the regression run

- [x] 4.1 `docs/cli.md` (`lado stop`: "three intervals (about 6 s)" becomes three intervals
  plus the database's lock wait, about 16 s, returning as soon as the loop ends),
  `docs/design/agents.md` (the session loop's two mentions of `loop.wait_stopped`'s three
  intervals), `docs/design/modules.md` if it names the ceiling; CHANGELOG.md under `##
  0.52.0 (unreleased)`, Fixed: a stop on a busy machine no longer fails with "its loop did
  not end" while the loop is about to end. Check: read against the code.
- [x] 4.2 BACKLOG.md, in a commit of its own: the stop right after a start that returns
  before the start's `lado loop` process has taken its lock (proposal, Out of scope), by
  the file's template. Check: the entry is there.
- [x] 4.3 The regression run: `make lint`, `make test`, `uv run pytest -m integration -n
  auto tests/integration/test_session_loop.py tests/integration/test_provider_logins.py
  tests/integration/test_server_stop_sessions.py`, each with `--agent-api inprocess` and
  `--agent-api server`; the new integration test and the task's test 20 times each under
  `-n auto` with another integration file beside them, no failure; `openspec validate
  stop-waits-out-a-slow-loop --strict` and the trial archive. Check: the numbers in the
  build report.
