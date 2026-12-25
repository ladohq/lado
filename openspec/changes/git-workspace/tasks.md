## 0. Baseline

- [x] 0.1 `main`'s three integration runs of the day noted (the longest shard each; 518 s
  on 2026-12-25), and the git commands of one work state read on `main` recorded (D9,
  D13). Check: the run ids, times and the command list in the build report.

## 1. The modules (D1-D6)

- [x] 1.1 `src/lado/errors.py`: `LadoError`, `Hint`, `FolderProblemKind`,
  `FolderProblem` moved, re-exported by `runtime` (D5). Check: `make test` green, no test
  touched.
- [x] 1.2 `src/lado/git_workspace.py`: `GitWorkspace`, `LocalGitWorkspace`,
  `ReportedPath`, the result records, `GIT_ENV`, `for_session`, `local`, the worktree
  lock, the operations of D3 with today's git arguments. Check:
  `tests/test_git_workspace.py` (incomplete subclass refused, reported paths, the
  environment order, `for_session` runs no git, the work state's command list).

## 2. The callers (D8, D12)

- [x] 2.1 `runtime.py` through the interface; `keeps_work`, the finish, the refusal
  texts and `git_environment` stay in `runtime`. Check: `make test`.
- [x] 2.2 `runs.py`, `uninstall.py`, `cli.py`, `server/launch.py`, `mcp_server.py`.
  Check: `make test`; `uv run pytest -m integration -n auto
  tests/integration/test_flow_runs.py tests/integration/test_agents.py`.
- [x] 2.3 `commit_authors.py`, `projects.py`, `providers/gitpaths.py`, `clone.py`,
  `scratch.py`. Check: `make test` (`test_providers.py`, `test_lazy_imports.py`,
  `test_projects*.py`, `test_commit_authors.py` green).
- [x] 2.4 The tests' references renamed (D12), nothing else; each line listed in the build
  report. Check: `git diff origin/main -- tests/` shows names only;
  `tests/test_trusted_git.py` and `tests/integration/test_git_vectors.py` untouched.

## 3. The rule (D7)

- [x] 3.1 `tests/test_git_workspace_imports.py`: the import check, the git-process check
  with `ALLOWED` and reasons, the stale-entry check, the detector's self-test. Check:
  red on 1.2's state naming `runtime.py`, `projects.py`, `providers/gitpaths.py`; green
  after 2.3.

## 4. Docs, BACKLOG and measurements (D11, D13, D14)

- [x] 4.1 `docs/design/agents.md`, `docs/design/modules.md`, AGENTS.md (200 lines).
  Check: `uv run pytest -n0 tests/test_agents_md.py`.
- [x] 4.2 BACKLOG.md, in its own commit: the work state's cost with many submodules, the
  Linux numbers of D11 (the Mac's added from its manual check).
- [x] 4.3 The non-test lines counted: added, removed, net; past ~600 net, ask the human.
  Check: the numbers in the build report.

## 5. Checks and the manual check

- [ ] 5.1 `make lint`, `make test`, `uv run pytest -m integration -n auto
  tests/integration/test_git_vectors.py tests/integration/test_agents.py
  tests/integration/test_flow_runs.py tests/integration/test_mcp_tool_calls.py
  tests/integration/test_worker_model.py tests/integration/test_provider_logins.py`,
  `openspec validate git-workspace --strict`, the trial archive in a copy; CI green
  (unit, integration, UI, smoke). Not yet: the local checks are green, CI runs on the
  pull request.
- [ ] 5.2 The longest integration shard of three CI runs of the pull request against
  `main`'s: within +5 %. Check: run ids and seconds in the build report. Not yet: needs
  three CI runs of the pull request.
- [ ] 5.3 The manual check in the pull request's description from the start, Linux first,
  then the Mac (plan Task 6): a real session, the work view, the finish preview, finish
  merged and discarded, a flow run's close, stop and resume, the plant test, the
  submodule script, the timing step (≤ +20 % on each machine). Check: both reports
  handed back; the leftovers named. Not yet: the checklist is in the pull request; the
  runs on Linux and the Mac are the checker's and the human's.
