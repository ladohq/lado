Task: LAD-426

## Why

`tests/ui/test_connection.py::test_the_mark_says_it_after_2_s_and_goes_when_the_server_is_back[chromium]`
failed once in CI (PR #470, run 50834973797, ui 4) at its line 88: the "reconnecting…"
mark was already there when the test checked, 1 s after `server_run.stop()` returned, for
"a shorter drop shows nothing"; a rerun passed.

Cause, confirmed against the code: the test counts its 1 s from the end of the stop, the
browser from the drop, and the drop comes at the stop's start.

- `server_run.stop()` sends SIGTERM and then polls until the server's process has ended,
  up to `STOP_TIMEOUT`; the server's shutdown waits for its jobs, threads and the Agent
  API's socket (`SHUTDOWN_GRACE`, `KEEP_EVERY`, `KEEP_JOIN`, `clones.CLOSE_WAIT`), so on a
  loaded runner the call can take more than a second.
- The server's `Server.shutdown` (`src/lado/server/app.py`) ends the event streams first
  (`app.state.hub.close()`), before anything else waits: the browser's `EventSource` errors
  right after the SIGTERM.
- The UI starts one timer at that error (`web/src/live.ts`, `dropped`) and shows the mark
  after `LOST_AFTER_MS` (2000 ms). When the stop took over 1 s, the test's check fell past
  2 s after the drop and the mark was there, as it should be.

The UI is not at fault: its 2 s run from the drop, as `connection-loss` requires. The
other tests of the file only wait for the mark (no upper bound), so only this one is
exposed.

### Options weighed

- A (taken): the test starts `server_run.stop()` in a thread and counts from the moment
  just before it (`time.monotonic()`), which is no later than the drop. It waits until 1 s
  from that moment, checks there is no mark and the status still says "live", then joins
  the thread and goes on as before. The drop cannot come before the SIGTERM, so at that
  check the drop is under 1 s old however slow the stop is: the check of a short drop stays
  and cannot fail falsely. Long-term cost: a few lines in one test; same stop, no second
  signal, no product change.
- B: Playwright's fake clock (`page.clock`), paused around the drop, advanced by 1999 ms
  and 1 ms. Exact to the millisecond, but a paused clock also stops the app's other timers
  (the feed's retries, the API's looks) and the test cannot tell when the browser has taken
  the error, so it adds an ordering question of its own. Long-term cost: a fragile setup
  that hides real timing.
- C: measure how long the stop took and skip the "nothing yet" check when it took over
  ~1.5 s. Rejected: on exactly the slow runners the check silently goes away (no silent
  drops).

## What Changes

- In `test_the_mark_says_it_after_2_s_and_goes_when_the_server_is_back`, `server_run.stop()`
  runs in a thread started right after `start = time.monotonic()`; the test waits
  `page.wait_for_timeout` for what is left of 1 s from `start`, then checks no mark and the
  status "live" (as now), with a comment that the stream ends at the stop's start, not its
  end; then it joins the thread (bounded, `server_run.STOP_TIMEOUT` plus a margin) and the
  rest of the test stays as it is: the mark appears, its colours, the phone width, the
  server back.
- The thread's stop raising (`LadoError` on a server that did not end) still fails the
  test: the error is kept and raised after the join.
- Patch-level only, and not a release item: a test only, users see nothing, so no
  CHANGELOG.md line, no API, schema, MCP, CLI or UI change.

## Scope

- `tests/ui/test_connection.py`, that one test; `BACKLOG.md` for findings on the way.

## Out of scope

- Any change in `web/` or `src/`: the UI's 2 s from the drop is right (`connection-loss`),
  and the server ending its streams first is by design. If the build finds the mark coming
  less than 2 s after the drop, it stops and says so: that is a product defect and a task
  of its own.
- Options B and C: see Why.
- The other tests of `tests/ui/test_connection.py`: they call `server_run.stop()` and then
  only wait for the mark or the waiting buttons, with no "not yet" check, so a slow stop
  cannot fail them.
- Retries inside pytest, wider timeouts, a slower `LOST_AFTER_MS`.

## Acceptance criteria

- AC-1: the "a shorter drop shows nothing" check is made 1 s (not later) after a moment no
  later than the SIGTERM, whatever the stop's length, and still asserts no mark and the
  status "live".
- AC-2: the rest of the test is unchanged in what it checks: the mark appears (within the
  default expect timeout), its colours, the phone layout and the server back.
- AC-3: with the stop made artificially slow (a one-off local patch that sleeps 1.5 s after
  the process ended, not committed), the old test fails at the "nothing yet" check and the
  new one passes.
- AC-4: the test passes 10 runs in a row under load (`make test`'s parallel workers or
  `-n auto` with the UI suite alongside), and once alone with `-n0`.

## Impact

- Version: none of its own (a test only; the release's patch/minor is set by other changes).
- Providers: none; the test runs no agent.
- Live tests: not needed.
- Specs: no delta; archived with `--skip-specs`.
