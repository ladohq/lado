## 1. The test

- [ ] 1.1 By hand, before the fix (not committed): in the test, pause the deletion so the loop
  runs a pass in a home half deleted (e.g. `os.unlink` wrapped by `monkeypatch` so that it
  sleeps `4 * loop.INTERVAL` before unlinking `lado.db`), and run it alone,
  `uv run pytest -m integration -n0 "tests/integration/test_session_loop.py::test_a_home_deleted_under_a_running_loop_is_not_made_again"`:
  it fails with `Directory not empty` or `FileNotFoundError` (AC-2). Quote the failure in the
  build report, then remove the probe.
- [ ] 1.2 `tests/integration/test_session_loop.py`: replace `shutil.rmtree(lado_home)` with
  `os.rename(lado_home, gone)` (`gone = tmp_path / "lado-home-gone"`, the test takes the
  `tmp_path` fixture), keep `wait_for(... "the loop to end" ...)`, then `shutil.rmtree(gone)`,
  `several_passes()` and `assert not lado_home.exists()`; a short comment names the cause
  (the loop's connections make and remove `lado.db-wal`/`-shm` until `lado.db` is gone; `rmtree`
  is not atomic) (AC-1).
- [ ] 1.3 The test alone 30 times in a row on the project's Python and 30 times on Python 3.10
  (a shell loop stopping at the first failure, `-m integration -n0`, each exit status read, not
  piped), and `uv run pytest -m integration -n auto tests/integration/test_session_loop.py`
  once; all pass (AC-3). The build report gives the counts.

## 2. Checks

- [ ] 2.1 `make lint` passes (AC-4).
- [ ] 2.2 `openspec validate home-deleted-test-moves-it-aside --strict` passes, and the trial
  archive with `--skip-specs`.
- [ ] 2.3 Before the pull request: `git fetch origin` and check the branch against `origin/main`
  for conflicts; the pull request's description explains the cause; CI green (AC-4).
