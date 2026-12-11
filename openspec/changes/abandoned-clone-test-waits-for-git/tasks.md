## 1. The test

- [ ] 1.1 By hand, before the fix: in `test_a_window_that_went_away` set `clones.SWEEP` to
  0.001 (a temporary edit) and run
  `uv run pytest -n0 "tests/test_server_clones.py::test_a_window_that_went_away"`: it fails
  with "timed out" at the first `_until` (`fake_git_calls`) after 10 s (AC-2). Quote the failure
  in the build report.
- [ ] 1.2 `tests/test_server_clones.py`, `test_a_window_that_went_away`: move
  `monkeypatch.setattr(clone, "ABANDONED", 0.5)` after `_until(lambda: fake_git_calls(slow_git))`,
  with a comment that the sweeper must not cancel the job before git runs (AC-1). With the probe
  of 1.1 the test passes 20 times in a row alone (the command of 1.1, each run's exit status
  read); remove the probe (AC-2).
- [ ] 1.3 `uv run pytest -n auto tests/test_server_clones.py` 3 times in a row, each run's exit
  status read (not piped); all pass (AC-3). The build report gives the counts.

## 2. The backlog

- [ ] 2.1 `BACKLOG.md`, a commit of its own: an entry (P3, `Size:`, `Why here:`, Found:
  2026-12-11, the branch) for the race of `test_a_finished_job_is_kept_a_while`: `clone.KEPT`
  0.3 s with `clones.SWEEP` 0.1 s lets the sweeper drop a finished job before the test's next
  look reads `done`, and the look then fails on a 404 without `state` (AC-4).

## 3. Checks

- [ ] 3.1 `make lint` and `make test` pass (AC-5).
- [ ] 3.2 `openspec validate abandoned-clone-test-waits-for-git --strict` passes, and the trial
  archive of `.lado/sdlc.md`, Checks, with `--skip-specs`.
- [ ] 3.3 The pull request's description explains the cause as in proposal.md, Why (AC-5).
