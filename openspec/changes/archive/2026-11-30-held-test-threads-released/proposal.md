Task: LAD-335

## Why

Symptom: `make test` (`-n auto`) failed once on an unrelated test,
`tests/test_server.py::test_serve_closes_lados_folder_and_makes_its_files_600`, with
`AssertionError: never let go`; rerun alone with `-n0` it passed (2026-11-30, found in the review
of LAD-334).

Cause: a test that leaves a thread behind, not a defect of LADO.
`tests/test_mcp_stdio.py::test_a_failure_of_the_front_s_threads_is_journaled_and_ends_the_process`
starts `front.run` in a bare `threading.Thread` with `load=_Loader(False)` and never sets the
loader's `go`. Its own assertions pass at once (the reader thread fails and the front calls
`die`), but `front.run` still sits in `_Loader.__call__`, `assert self.go.wait(10), "never let go"`.
Ten seconds later that assertion is raised in a thread nobody catches, and pytest's
thread-exception hook reports it inside whatever test the same xdist worker runs then. Shown by
hand: that test followed in one process by a test that sleeps 11 s gives
`PytestUnhandledThreadExceptionWarning ... AssertionError: never let go` on the sleeping test, and
with `-W error::pytest.PytestUnhandledThreadExceptionWarning` the sleeping test fails
(`1 failed, 1 passed`). Every `make test` run starts this leak; it shows only when a test of the
same worker is running 10 s later and the warning is turned into an error there.

The other held objects of the brief leak no error into another test today, but hold a thread
past their test when the test fails before its `go.set()`:

- `_Loader` under `_Client` in `tests/test_mcp_stdio.py` and `_Backend` under `_Client` in
  `tests/test_mcp_halves.py`: `_Client._run` catches the error into `client.code`, so it never
  reaches another test; but the held front then goes on for up to 10 s (and, once `go` is set
  late, past it) while the next test runs, with its threads able to journal into the next test's
  `LADO_HOME`.
- `_Backend._run` waits up to 10 s for the front to end its input; it runs inside `front.run`,
  under `_Client._run`, so its error is caught the same way.

Searched the rest of `tests/` for a `threading.Event` with a `wait(`: `tests/test_provider_check.py`
(`reads`) and `tests/test_server_guide.py` (`check`) already release their gates in the fixture's
teardown; the fake servers (`fake_git_api.py`, `fake_model_server.py`, `test_check_telemetry.py`)
and the others wait on their own server's closing or within their test. None is in scope.

Options weighed:

- A (taken): each held object is released when its test ends. `_Loader` and `_Backend` register
  themselves, an autouse fixture of their file releases every one at teardown, and a released
  object ends its wait with a `_Released` error instead of going on as if let go, so the front
  stops at once and nothing of it runs into the next test. The bare-thread test runs `front.run`
  as `_Client._run` does (its outcome into a queue) and checks at its end that the run ended with
  `_Released`, so an error of that thread fails that test. Long-term cost: about 15 lines per file,
  the same shape as the fixtures of `test_provider_check.py` and `test_server_guide.py`.
- B: only set `go` at the end of the bare-thread test. Closes the one leak seen, but a release
  by `go` lets the front go on into the real SDK on a broken input after the test, and the
  objects held by a test that fails midway still outlive it. Long-term cost: the next leak of
  the same shape.
- C: make every unhandled thread exception an error suite-wide
  (`filterwarnings = ["error::pytest.PytestUnhandledThreadExceptionWarning"]`). It turns such a
  leak into a red, but still in the wrong test, and can surface leaks of other files, beyond this
  task. Long-term cost: a suite-wide change without an audit; left out (below).

## What Changes

- `tests/test_mcp_stdio.py`: `_Loader` is released at each test's end by an autouse fixture; a
  released loader raises `_Released`; the test of the front's threads' failure runs `front.run`
  with its outcome caught and checks it ends with `_Released` once released.
- `tests/test_mcp_halves.py`: `_Backend` the same way (its `load` and its `_run` end with
  `_Released` once released).
- Neither a minor nor a patch of its own: tests only, users see nothing, so no CHANGELOG.md line,
  and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/test_mcp_stdio.py`, `tests/test_mcp_halves.py`. Nothing in `src/` or `web/`.

## Out of scope

- `src/lado/mcp_stdio.py`: the front behaves as its contract says; the leak is the test's.
- Option C, unhandled thread exceptions as errors for the whole suite: it widens the task to
  every test file; a candidate for BACKLOG.md under "Found on the way" if the review finds it worth it.
- Why the warning was an error in `test_serve_closes_lados_folder_and_makes_its_files_600`: no
  filter in the project's configuration makes it one, and the cause does not depend on it; not
  chased further.
- `tests/test_provider_check.py`, `tests/test_server_guide.py` and the fake servers: they already
  release their waits at their test's end.
- A permanent regression test that sleeps past 10 s: it would cost every run 11 s; the leak is
  shown by hand (AC-1) and the teardown check of the bare-thread test (AC-3) keeps it closed.

## Acceptance criteria

- AC-1: before the fix, the leak is shown red by hand: the bare-thread test followed in one
  process (`-n0 -p no:randomly`) by a temporary test that sleeps 11 s, run with
  `-W error::pytest.PytestUnhandledThreadExceptionWarning`, fails the sleeping test with
  `AssertionError: never let go`. After the fix the same command passes, without the warning.
  The temporary test is not committed; the build report quotes both runs.
- AC-2: every `_Loader` of `tests/test_mcp_stdio.py` and every `_Backend` of
  `tests/test_mcp_halves.py` is released when its test ends, passed or failed; a released one
  ends its wait at once with `_Released` and does not go on as if let go.
- AC-3: the test of the front's threads' failure catches the outcome of `front.run`, releases its
  loader at its end and asserts the run ended with `_Released` within 10 s; an error of that
  thread fails that test.
- AC-4: `tests/test_mcp_stdio.py` and `tests/test_mcp_halves.py` pass; their assertions are
  otherwise unchanged.
- AC-5: `make lint` passes, `make test` passes three runs in a row (each exit status read), and
  CI's `ci-ok` is green. The diff is tests only, about 40 lines (over 80, or any line of `src/`:
  stop and ask the human).

## Impact

- `tests/test_mcp_stdio.py`, `tests/test_mcp_halves.py` only.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.

## Decisions for the record

- Scale hotfix: a defect of the test suite with a clear symptom and a cause shown by hand;
  review by precision.
- A released object raises `_Released` rather than returning: returning would let the front load
  the real SDK and serve a test that has ended.
- Registration in a module-level list emptied by an autouse fixture, not a fixture argument in
  every test: no call site changes, and a new test that builds a `_Loader` or `_Backend` is covered
  without remembering to ask for it.
- Each file keeps its own helper, as each already keeps its own `_Client`: the two objects differ
  (`__call__` against `load`/`_run`), and a shared helper in `agent_helpers.py` would serve two
  files only.
- No join of the `_Client` threads at teardown: after the release the front ends by itself, and
  a join would add a second error to a test that already failed.
- Test layer: unit, the files themselves; nothing crosses a process.
