## 1. The test

- [x] 1.1 By hand, before the fix: in a copy of the test (not committed), start the second
  window with `["sh", "-c", "sleep 0.3; exec sleep 60"]` and run it alone,
  `uv run pytest -n0 "tests/test_tmux.py::test_pane_pids_are_the_processes_of_every_window_and_none_for_a_gone_session"`:
  the one-shot `ps` fails with `sh` in place of `sleep` (AC-2). Quote the failure in the build
  report.
- [x] 1.2 `tests/test_tmux.py`: a helper beside `_screen` that polls `ps -o comm= -p <pids>`
  every 0.05 s for up to 5 s until its names equal the wanted list, returns them, and otherwise
  raises an `AssertionError` with what `ps` last showed; the test calls it with the pids
  `tmux.pane_pids` gave and `["sleep", "sleep"]`, keeping `len(pids) == 2` and the check after
  `kill_session` (AC-1). With the probe of 1.1 it passes; remove the probe.
- [x] 1.3 The test alone 50 times in a row (a shell loop of the command of 1.1, stopping at the
  first failure), and `uv run pytest -n auto tests/test_tmux.py` 3 times, each exit status read
  (not piped); all pass (AC-3). The build report gives the counts.

## 2. Checks

- [x] 2.1 `make lint` and `make test` pass (AC-4).
- [x] 2.2 `openspec validate pane-pids-test-waits-for-exec --strict` passes, and the trial archive
  with `--skip-specs`.
- [ ] 2.3 Before the pull request: `git fetch origin` and check the branch against `origin/main`
  for conflicts (the parallel run LAD-337 changes `tests/test_server_model_settings.py`); the
  pull request's description explains the cause; CI green (AC-4).
