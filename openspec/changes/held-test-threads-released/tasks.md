## 1. The leak shown

- [ ] 1.1 By hand, before the fix: add a temporary `tests/test_zz_later.py` with one test that
  sleeps 11 s and run
  `uv run pytest -n0 -p no:randomly -W error::pytest.PytestUnhandledThreadExceptionWarning "tests/test_mcp_stdio.py::test_a_failure_of_the_front_s_threads_is_journaled_and_ends_the_process" tests/test_zz_later.py`:
  `1 failed, 1 passed`, the sleeping test failed with `AssertionError: never let go` (AC-1).
  Quote it in the build report; keep the file uncommitted until 2.3.

## 2. The release

- [ ] 2.1 `tests/test_mcp_stdio.py`: a `_Released` error; `_Loader` adds itself to a module list
  and gets `release()` (sets a released flag, then `go`); `__call__` raises `_Released` when
  released; an autouse fixture releases every listed loader at teardown and empties the list
  (AC-2). The test of the front's threads' failure runs `front.run` with its outcome put into a
  queue (as `_Client._run` does), and at its end releases the loader and asserts the outcome is a
  `_Released` within 10 s (AC-3). `uv run pytest -n0 tests/test_mcp_stdio.py` passes (AC-4).
- [ ] 2.2 `tests/test_mcp_halves.py`: `_Backend` the same way; `release()` also sets `_ended`;
  `load` and `_run` raise `_Released` when released (AC-2). `uv run pytest -n0 tests/test_mcp_halves.py`
  passes (AC-4).
- [ ] 2.3 The command of 1.1 passes with no `PytestUnhandledThreadExceptionWarning` (AC-1); delete
  the temporary file; quote the run in the build report.

## 3. Checks

- [ ] 3.1 `make lint`; `make test` three runs in a row, each exit status read (not piped), counts in
  the build report; the diff is tests only and within 80 lines (AC-5).
- [ ] 3.2 `openspec validate held-test-threads-released --strict` passes.
- [ ] 3.3 The pull request's description explains the cause as in Why and carries the check
  instruction: branch, folder, the commands of 1.1 and of three `make test` runs, the expected
  results, `env | grep -E 'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'` and `unset` of what is left
  from earlier checks; CI's `ci-ok` green (AC-5).
