## 1. Red first

- [x] 1.1 Reproduce the flake locally: a one-off, uncommitted patch of the test that sleeps
  1.5 s right after `server_run.stop()` returns (standing in for a slow stop), then
  `uv run pytest -m ui -n0 "tests/ui/test_connection.py::test_the_mark_says_it_after_2_s_and_goes_when_the_server_is_back"`.
  Check: red at `expect(lost_mark(page)).to_have_count(0)`, as in CI run 50834973797;
  command and output in the build report.

## 2. Count from the drop

- [x] 2.1 In that test: `start = time.monotonic()`, then `server_run.stop()` in a
  thread whose error (if any) is kept (a one-worker `ThreadPoolExecutor`, whose future
  keeps it); `page.wait_for_timeout` for `max(0, 1000 - elapsed ms)`; check no mark and
  the status "live"; wait for the stop (timeout `server_run.STOP_TIMEOUT + 5`), fail when
  it has not returned, re-raise its error;
  the rest unchanged. A short comment says why: the server ends the event stream at the
  stop's start, and the stop may take over a second. Check: the same slow-stop patch as
  1.1 on the new code is green (AC-3), then removed.

## 3. The regression run

- [x] 3.1 `make lint`; `uv run pytest -m ui -n0` on the test's node id; the whole file
  `uv run pytest -m ui -n auto tests/ui/test_connection.py`; 10 runs of the test in a row
  under load, e.g. a shell loop of the node id while `make test` runs (one heavy run per
  machine: `make test` holds the lock, the loop does not take it) (AC-4);
  `openspec validate connection-mark-test-timing --strict` and the trial archive with
  `--skip-specs`. Check: the numbers in the build report.
