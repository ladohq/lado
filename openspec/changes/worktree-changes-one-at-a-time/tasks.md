## 1. Red first

- [ ] 1.1 Unit test in `tests/test_runtime.py`: two threads each start a worker without a
  name (`spawn_worker("s", "task")`); a patched `runtime._run_git` holds the first
  `worktree add` that enters it and records each `worktree add` that enters; while it is
  held (wait 0.3 s), only one `worktree add` has entered git; once let go, both workers
  start (`worker`, `worker-2`). Check: red on `main`'s code (two entered); command and
  output in the build report.
- [ ] 1.2 Unit test: another descriptor of the repository's worktree lock file holds it
  (`flock`, as another process would), `WORKTREE_WAIT` patched to 0.2 s:
  `spawn_worker("s", "task", name="w1")` fails with "another change of the worktrees of
  <repo> still runs; try again", and leaves no row, worktree or branch of `w1`; with the
  lock let go after 0.1 s (timer thread) it starts. Check: red on `main`'s code.
- [ ] 1.3 Unit test: the lock of a linked worktree of the repository is the repository's
  own (one lock file for `repo` and for a worktree made from it). Check: green after 2.1.

## 2. One worktree change at a time

- [ ] 2.1 `runtime`: `WORKTREE_WAIT = 60`; `worktree_git(repo, *args)` takes an exclusive
  `flock` of `LADO_HOME/locks/worktrees/<quoted realpath of git rev-parse
  --git-common-dir>` (folder made, file kept), polling up to `WORKTREE_WAIT`, then runs
  `git(repo, "worktree", *args)` and lets go; past the wait a `LadoError` with the text of
  1.2. Docstring as `_finishing`'s. Check: 1.1, 1.2, 1.3 green.
- [ ] 2.2 Every `git worktree` call of `src/lado/runtime.py`, `src/lado/runs.py` and
  `src/lado/uninstall.py` goes through `worktree_git` (grep `"worktree",` finds none
  left outside it). Check: `make test` green.
- [ ] 2.3 `test_a_spawn_without_a_name_never_takes_one_being_started`: the `held_add`
  fixture holds each start before the worktree lock (e.g. at `exclude_worktrees`), so both
  starts are in flight together as before; its assertion names any error a start ended
  with instead of reading `.name` of it. Check: green; the test parametrized 400 times
  locally under `pytest -n 64`, run three times, no failure (numbers in the build report;
  the parametrization not committed).

## 3. Docs and the regression run

- [ ] 3.1 `docs/design/agent-api.md` (by spawn_worker's "one call at a time" and
  flow_start's): `git worktree` commands of one repository run one at a time under
  `LADO_HOME/locks/worktrees/`, a wait over 60 s fails naming the repository;
  `docs/design/modules.md`, `runtime.py`: the same in a line; CHANGELOG.md under
  `## 0.52.0 (unreleased)`, Fixed: starting several workers or runs at once no longer
  refuses one with "failed to read .git/worktrees/…/commondir". Check: read against the
  code.
- [ ] 3.2 The regression run: `make lint`, `make test`, `uv run pytest -m integration -n
  auto tests/integration/test_flow_runs.py tests/integration/test_agents.py`,
  `openspec validate worktree-changes-one-at-a-time --strict` and the trial archive.
  Check: the numbers in the build report.
