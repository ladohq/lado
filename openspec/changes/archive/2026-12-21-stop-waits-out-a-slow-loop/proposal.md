Task: LAD-429

## Why

A stop can fail with `session "<s>" is stopped, but its loop did not end
(LADO_HOME/loop/<s>.lock is held)` although the loop is about to end by itself.

Symptom: CI on main, run 50771282306, integration (3.10, inprocess, 3),
`tests/integration/test_provider_logins.py::test_a_lado_secret_saved_meanwhile_reaches_the_waiting_agent`:
the test's last `runtime.stop_session` raised that error; green on rerun.

Cause, confirmed: `runtime.stop_session` marks the session stopped, kills its tmux session,
then waits for the loop (`loop.wait_stopped`) at most three loop intervals by the stopping
process's clock: 6 s in the product, 0.75 s in the integration tests
(`LADO_LOOP_INTERVAL=0.25`). The loop is another process (or a thread of `lado server`) that
ends at its next pass, after it finishes the current one and sleeps one interval. Nothing
bounds that by three intervals: on a busy machine the loop's process is not scheduled for
seconds, and each of its database calls may legitimately wait up to 10 s on a locked
`lado.db` (`sqlite3.connect(..., timeout=10)` in `state`). The bound tracks the interval
only, so it is tightest exactly where the interval is short (the tests), and a busy machine
crosses it.

Reproduced (Linux, 16 CPUs): the test copied 48 times, `-n 24 --agent-api inprocess`, 16
busy loops on the side, with the loop's passes and the wait timed in `loop.log`. One run
failed with the CI message. In it every pass took 4-16 ms, but the loop's
`time.sleep(0.25)` before its next pass lasted about 5 s; the wait gave up 0.76 s after it
began, and the loop logged `loop ended: the session is stopped` 3.7 s after that. Nothing
of the session was stuck: the stop's deadline was shorter than the machine's scheduling
delay.

Options weighed:

- A (taken, the human's choice at the design): the wait's ceiling becomes three intervals
  plus the database's lock wait (`state.BUSY_TIMEOUT`, 10 s): what the loop may legitimately
  spend before its next check, with room for a busy machine. The wait still returns as soon
  as the lock is free, so a normal stop is as fast as now; only a loop that really does not
  end is reported later (about 16 s instead of 6 s in the product). Long-term cost: one
  named constant shared with `state`'s connections; nothing new on disk.
- B: the loop marks each pass (a counter in its lock file); the wait fails as soon as the
  loop has made a pass after the stop and still holds its lock. Rejected: a loop that gets
  no CPU makes no pass, so B needs A's ceiling all the same, plus a write per pass and a
  second notion of "running" beside the lock.
- C: a longer stop wait only in the tests (a variable of their own). Rejected: a blind
  longer wait; the product keeps the same gap at 6 s on a busy machine.

## What Changes

- `state`: the busy timeout of its connections becomes one named constant,
  `BUSY_TIMEOUT = 10` (seconds), used by every `sqlite3.connect` of the module.
- `loop.wait_stopped`: its default ceiling is `3 * INTERVAL + state.BUSY_TIMEOUT`; it still
  polls every 50 ms and returns at once when the lock is free. Its docstring says why.
- `runtime.stop_all`: one deadline for all its waits (each wait gets what is left of it),
  so several loops that do not end cost one ceiling, not one each.
- `runtime._wait_for_loop`'s docstring, `docs/cli.md` (`lado stop`), `docs/design/agents.md`
  (the session loop) and `docs/design/modules.md` say the new ceiling.
- Tests, red first: an integration test freezes the session's loop (SIGSTOP of its process,
  `agent_helpers.loops`) for longer than three intervals during `runtime.stop_session` and
  lets it go on (SIGCONT): the stop returns without an error and the loop has ended. Unit
  tests in `tests/test_loop.py` with real `flock`: a lock let go after three intervals
  plus a moment is waited out; a lock held past the ceiling (the ceiling made small in the
  test) still fails.
- `tests/integration/test_session_loop.py::test_a_home_deleted_right_after_lado_stop_stays_deleted`
  (the BACKLOG entry "a loop process still listed right after `lado stop`", named in the
  task): it checks at once that the lock is free, as the product promises, and then waits
  for the loop's process to be gone instead of asserting it at once; the BACKLOG entry is
  removed.
- CHANGELOG.md, Fixed: `lado stop` (and the UI's Stop, `lado stop --all`) no longer fails
  with "its loop did not end" on a busy machine while the loop is about to end.

What the user sees: on a busy machine a stop no longer fails with "its loop did not end"
when the loop ends a few seconds late; a loop that really does not end is reported after
about 16 s instead of about 6 s.

## Scope

- `src/lado/state.py` (`BUSY_TIMEOUT`), `src/lado/loop.py` (`wait_stopped`),
  `src/lado/runtime.py` (`_wait_for_loop`'s docstring, `stop_all`'s shared deadline).
- Tests: `tests/test_loop.py`, `tests/test_runtime.py` (stop_all's shared deadline), a new
  integration test beside the stop's in `tests/integration/test_session_loop.py`, and the
  fix of `test_a_home_deleted_right_after_lado_stop_stays_deleted` there.
- Docs: `docs/cli.md`, `docs/design/agents.md`, `docs/design/modules.md`, CHANGELOG.md,
  BACKLOG.md (the entry removed, one added; see Out of scope).

## Out of scope

- A stop right after a start can return before the start's `lado loop` process has taken
  its lock (seen in the reproduction: the wait found no lock, the late loop exited a moment
  later at its lock try); such a loop may write a `loop.log` line after the stop returned.
  Another cause than the task's failure and harmless in it (it never makes a deleted home
  again, `loop.home_gone`): the developer adds it to BACKLOG.md.
- `lado update`'s and `lado uninstall`'s own waits: they call `loop.wait_stopped` and get
  the new ceiling with it; they stop at the first loop that does not end, so they need no
  shared deadline. Unchanged otherwise.
- Options B and C: see Why.
- The loop's interval, its passes and the tests' `LADO_LOOP_INTERVAL`: unchanged; they are
  right, only the stop's ceiling was wrong.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change).
- Providers: none; the loop and the stop are provider-neutral (both `lado loop` processes in
  `inprocess` mode and the server's threads in `server` mode wait the same way).
- Live tests: not needed.
- Specs: `session-stop`, the requirement on a stop returning after the loop has ended: the
  ceiling, and a scenario for a loop slowed down by a busy machine.
