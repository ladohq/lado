## 0. Baseline

- [ ] 0.1 `main`'s three integration runs of the day noted (the longest shard each), and
  the launch and work-view timings of `main` on both machines taken with the branch's,
  sides alternated. Check: the run ids and numbers in the build report.
  Open: `main`'s three runs are taken with the pull request's (6.3); the timings are part
  of the manual check on `lado-check` and the Mac (6.2), which the developer cannot run.

## 1. The handle (D1, D2)

- [x] 1.1 `src/lado/places.py`: `Place`, `LOCAL`, `Handle` (`/`, `local_path()`),
  `ForeignPlace`, `of`, `repo`, `worktree`, `run_worktree`, `agent_folder`, `local`.
  Check: `tests/test_places.py` (D10).

## 2. The seams (D3, D4, D5, D6, D9)

- [x] 2.1 `execution.py`: `place`; `start_host` and `launch` take a handle; `TypeError`
  and `ForeignPlace` refusals. Check: `tests/test_execution.py`'s new cases; the existing
  ones with handles, no assertion changed.
- [x] 2.2 `git_workspace.py`: `root` a handle, `place`, the folder verbs take handles,
  `handle(reported)`, `at`; `for_session` and `local` on them. `gitpaths.rev_parse` typed
  `ReportedPath | None`. Check: `tests/test_git_workspace.py`'s new cases; the existing
  ones with handles.
- [x] 2.3 `providers/base.py`: `render`'s folder and `materialize`'s folder and cwd
  handles; `prepare` passes `places.agent_folder`, refuses a non-rendering provider at
  another place; `ClaudeProvider.render` and the fakes' `render` write
  `str((folder / name).path)`. Check: `tests/test_launch_bundle.py` (the record equal
  byte for byte, the refusals).

## 3. The core's callers (D7)

- [x] 3.1 `runtime.py`: `spawn_worker`, `_start_session`, `_before_window`, finish, its
  preview, `work_state`, `session_worktrees`, `_repo_tool`, the GitHub CLI config's
  origin. Check: `make test`; `uv run pytest -m integration -n auto
  tests/integration/test_agents.py tests/integration/test_worker_model.py`.
- [x] 3.2 `runs.py`: start, `_restore_worktree` (through `gone`), `_close`,
  `_unfinished`. Check: `make test`; `uv run pytest -m integration -n auto
  tests/integration/test_flow_runs.py`.
- [x] 3.3 `uninstall.py`, `projects.py`: `workspace.handle(...)` or `workspace.root /
  ...` where they call a folder verb. Check: `make test` (their unit tests unchanged).

## 4. The check (D8)

- [x] 4.1 `tests/test_place_handles.py`: the four rules and the allow-list of
  `places.local`, its docstring naming what it cannot catch. Check: red once on purpose
  (a `work_state(worker.cwd, ...)` left in a scratch copy), then green.

## 5. Tests' call shapes (D10)

- [x] 5.1 The tests that call a seam's verb or `render` with a plain path pass a handle.
  Check: `git diff origin/main -- tests/` shows call shapes only outside the new tests;
  each file in the build report; a live or smoke helper changed is "written, not run"
  locally.

## 6. Docs, measurements, manual check (D11, D12)

- [x] 6.1 `docs/design/modules.md`, `AGENTS.md`'s layout line, `docs/design/agents.md`.
  Check: `uv run pytest tests/test_agents_md.py`; no step numbers or `docs/epics/` links
  (grep).
- [ ] 6.2 The pull request's manual check for `lado-check` (Kilo) and the Mac (real
  Claude Code), by the step's rules: a session end to end (spawn a worker, its work view,
  the finish preview, finish merged and discarded, a flow run's close, stop and resume),
  then the timings; the Markdown report path. Check: the Linux run's report, the
  checklist fixed from it, then the Mac run's report.
  Open: the checklist is in the pull request; the Linux run (a checker agent on
  `lado-check`) and the Mac run (the human's Claude Code) are not the developer's to run.
- [ ] 6.3 The integration shard (median of three against `main`'s), the launch and the
  work view's request on both machines, the size (added, removed, net), `SCHEMA_VERSION`
  unchanged. Check: the numbers in the build report against +5 %, +20 % and ~600.
  Done in part: the size (src +350/-130, net +220) and `SCHEMA_VERSION` unchanged; the
  shard: the pull request's first run 494 s (52146181191) against `main`'s 508 s the same
  day (52096748985, its only run that day; 500 s and 498 s the day before); the median of
  three waits for two more runs of the pull request, the timings for 6.2.
- [x] 6.4 CI green on the pull request, smoke and UI included. Check: the run id.
  Run 52146181191: 33 jobs green, `ci-ok` green, all 8 smoke cells.
