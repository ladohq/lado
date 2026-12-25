# The core's git behind one interface: implementation plan

**Goal:** every git operation LADO's core runs in a session's repository, its workers'
and runs' worktrees, a folder checked to hold a session, a project's repositories and the
providers' look-ups goes through `GitWorkspace` in `lado/git_workspace.py`, whose only
implementation is today's code on `trusted_git`; a grep-style test holds the rule; nothing
a user sees changes.

**Architecture:**
- `src/lado/errors.py` (new): `LadoError`, `Hint`, `FolderProblemKind`, `FolderProblem`
  moved from `runtime.py`, re-exported there (D5).
- `src/lado/git_workspace.py` (new): `GitWorkspace` (ABC), `LocalGitWorkspace`,
  `ReportedPath`, `WorkState`, `Commit`, `WorktreeEntry`, `Leftover`, `Top`, `GIT_ENV`,
  `for_session`, `local`, the worktree lock (D1-D4, D9).
- Callers (D8): `runtime.py`, `runs.py`, `uninstall.py`, `cli.py`, `server/launch.py`,
  `mcp_server.py`, `commit_authors.py`, `projects.py`, `providers/gitpaths.py`,
  `clone.py`, `scratch.py`.
- Docs (D14): `docs/design/agents.md`, `docs/design/modules.md`, AGENTS.md, BACKLOG.md.

**Tech stack:** Python 3.10+ standard library; pytest (unit, integration with the fake
agent, UI with Chromium).

**Spec:** `openspec/changes/git-workspace/` (proposal, design.md D1-D14, the delta
`git-workspace`) and `docs/superpowers/specs/2026-12-25-git-workspace-design.md`.

## Global Constraints

- The same git commands, in the same order, on the same environments as today: a move,
  not a rewrite. `trusted_git.py` is not edited.
- `tests/test_trusted_git.py` and `tests/integration/test_git_vectors.py` are not edited.
- No assertion of any test changes; only the names D12 lists, each line in the build report.
- No schema, CLI, MCP or UI change; no CHANGELOG line; no step numbers or links to
  `docs/epics/` in code, docs or specs.
- `git_workspace.py` imports at its top only the standard library, `lado.errors` and
  `lado.trusted_git` (D5).
- Size: the net non-test growth decides (past ~600 net: ask the human); the build report
  gives added, removed and net.

## Review Focus

- The environment of each moved call: the finish and a run's close on the session's
  agents' environment, the work view and the finish preview on the server's own (D9);
  `commit_authors` and `projects` with the environments they pass today.
- The worktree lock: still one per common folder, held by add, remove and prune, across
  threads and processes (`_worktree_lock`'s digest unchanged).
- `_clear_leftover`'s refusal texts and its order (check before any change) kept while its
  git moves into `leftover`/`remove_leftover`.
- `check_repo`'s kinds (`not_repo` by git's English words, `git_refused`, `no_commits`)
  unchanged through `top()` and `has_commit()`.
- No core module opens a `ReportedPath` (grep the callers for `Path(` over a result).
- `providers/` import no core module through `git_workspace` (`test_lazy_imports.py`).

### Task 0: Baseline

- [ ] Note `main`'s three CI runs of the day: the longest `integration` shard each (run
  ids, seconds) for the build report (518 s on 2026-12-25).
- [ ] Count the git commands of one work state read on `main` (a worker with a commit, a
  change and no submodule) by replacing `trusted_git._git` with a recorder: the list D9
  names. Keep it as the expected list of Task 2's test.

### Task 1: The leaf errors module

**Files:** Create `src/lado/errors.py`; modify `src/lado/runtime.py`.

- [ ] Move `LadoError`, `Hint`, `FolderProblemKind`, `FolderProblem` to `errors.py`;
  `runtime` imports them by name (`from lado.errors import ...`), so
  `runtime.LadoError is errors.LadoError`.
- [ ] Run `make test`: green with no test touched.
- [ ] Commit: `Move LadoError and FolderProblem to a leaf module (LAD-440)`.

### Task 2: The interface and its local implementation

**Files:** Create `src/lado/git_workspace.py`, `tests/test_git_workspace.py`; modify
`src/lado/runtime.py`.

- [ ] Write `tests/test_git_workspace.py` first: an incomplete subclass refused naming
  the operation; `local(folder).top()` gives a `ReportedPath`, "not a repository" outside
  git, git's line on a refusal; `worktrees()` entries; `local()`'s environment order
  (given, else `GIT_ENV`, else the process's); `for_session` runs no git (recorder empty);
  a work state read runs exactly Task 0's list. Run: red (module missing).
- [ ] Write `GitWorkspace` with the operations of D3 (one-line docstring each) and
  `LocalGitWorkspace`, moving the bodies of `runtime`'s helpers (`_run_git`, `_git_call`,
  `_git_result`, `git`, `_worktree_lock`, `_worktrees_locked`, `worktree_git`,
  `add_worktree`, `branch`, `remote`, `repo_root`'s git, `has_branch`, `gone`, `tip`,
  `named`, `remove_work`, `work_of`, `_checked_out`, `_clear_leftover`'s git,
  `session_worktrees`' parsing, `exclude_worktrees`, `include_worktrees`,
  `repository_filters`' git, `check_repo`'s two reads) unchanged in their git arguments.
  `GIT_ENV` moves from `providers/gitpaths.py`. `WorkState`, `Commit`, `WORKTREE`,
  `BRANCH` move; `runtime` re-exports what `server/models.py` and the tests name.
- [ ] Run `uv run pytest -n0 tests/test_git_workspace.py`: green.
- [ ] Commit: `Add GitWorkspace, the one interface of the core's git (LAD-440)`.

### Task 3: The callers

**Files:** modify the modules of D8; tests by name only (D12).

- [ ] `runtime.py`: every git call through `for_session(sess)` or `local(folder)`;
  `keeps_work`, `finish_*`, `close_worker`, the refusal texts and `git_environment` stay.
- [ ] `runs.py`: a run's start, `_restore_worktree`, `_close`, `_unfinished`.
- [ ] `uninstall.py`, `cli.py`, `server/launch.py`, `mcp_server.py`.
- [ ] `commit_authors.py` (`git_workspace.GIT_ENV`, `local(folder, env=_git_env())`),
  `projects.py` (`local(checkout, env=..., timeout=GIT_TIMEOUT)`, `_GitFailed` kept),
  `providers/gitpaths.py` (`local(cwd).rev_parse_path(...)`), `clone.py`, `scratch.py`.
- [ ] Tests: rename the references D12 lists (`runtime.git` → the runner in
  `git_workspace`, the `monkeypatch` targets, `runtime._worktree_lock`), nothing else.
- [ ] Run `make lint`, `make test`, then `uv run pytest -m integration -n auto
  tests/integration/test_git_vectors.py tests/integration/test_agents.py
  tests/integration/test_flow_runs.py tests/integration/test_mcp_tool_calls.py
  tests/integration/test_worker_model.py tests/integration/test_provider_logins.py`.
- [ ] Commit per group of callers: `Move <module>'s git behind GitWorkspace (LAD-440)`.

### Task 4: The grep-style test

**Files:** Create `tests/test_git_workspace_imports.py`.

- [ ] Write the four checks of D7 (import of `trusted_git`, git processes with `ALLOWED`
  and reasons, stale entries, the detector's self-test), reusing `_git_processes` from
  `tests/test_trusted_git.py` by import.
- [ ] Run it on Task 2's state (before Task 3): red, naming `runtime.py`, `projects.py`,
  `providers/gitpaths.py`; on Task 3's: green.
- [ ] Commit: `Test that the core's git goes through GitWorkspace (LAD-440)`.

### Task 5: Docs, BACKLOG, measurements

**Files:** `docs/design/agents.md`, `docs/design/modules.md`, AGENTS.md, BACKLOG.md.

- [ ] Docs as D14; `uv run pytest -n0 tests/test_agents_md.py`.
- [ ] BACKLOG.md (its own commit): the cost of many submodules in the work state, with
  the Linux numbers of D11 and the Mac's from the manual check (P3, `Size:`, `Why here:`,
  Found: 2026-12-25 and the branch).
- [ ] The submodule script for the manual check: a chain of 10 nested submodules and 100
  side by side in a fresh temp folder (a local git author in each repository,
  `protocol.file.allow=always` only for the setup's own `submodule add`), then
  `trusted_git.status` against `git status --porcelain`, median of 5, printed in
  milliseconds.
- [ ] Count the non-test lines: added, removed, net (`git diff --numstat origin/main --
  src/`); past ~600 net, ask the human.

### Task 6: Checks, CI and the manual check

- [ ] `make lint`, `make test`, the integration files above with `-m integration`, `uv
  run pytest -m ui -n auto` only if a UI test file changed (none planned);
  `openspec validate git-workspace --strict`; the trial archive in a copy.
- [ ] CI green; the longest integration shard of three runs against `main`'s (≤ +5 %).
- [ ] The manual check in the pull request's description from the start, for two runners
  (a checker agent on `lado-check`, Linux first; then a fresh Claude Code session on the
  human's Mac), with the earlier steps' checklist traps avoided from the start (the
  brief's list): the branch and folder, `env | grep LADO_` and `unset`, one env file with
  every shell function, a local git author in every test repository. Steps: a real
  session; spawn a worker; its work view; the finish preview; finish merged and finish
  discarded; a flow run's close; stop and resume; the plant test (a worker's worktree
  gets a hook and `core.fsmonitor`, planted by hand; LADO's git runs none; the marker
  names its caller); the submodule script; the timing step (D13: the work view on a fresh
  worker of a 3000-file repository and the finish preview, branch and `main` alternated,
  each side with its own `lado server`, median of 15). The runner writes a Markdown report
  to `"${TMPDIR:-/tmp}/lad-440-report-$(date +%s).md"` and prints its path; cleanup
  removes the sessions' `/tmp/lado-<uid>/<session>` folders, the tmux socket files and
  the Claude Code project entries the check made.
- [ ] Name the leftovers in the build report: what was not checked, what was declined,
  what is out of scope (the providers' use of reported paths, the fingerprint, the
  second implementation).

## Tests per requirement

| Requirement | Tests | Layer |
|---|---|---|
| The core's git goes through one interface | `tests/test_git_workspace_imports.py` (import, process, stale entry, self-test); `tests/test_git_workspace.py` (incomplete subclass refused) | unit |
| The interface's results are reported data | `tests/test_git_workspace.py` (`ReportedPath` from `top`, `worktrees`); the existing `test_runtime.py`/`test_runs.py` tests of exclude and leftovers, unchanged; the reviewer's grep of `Path(` over results | unit |
| The UI's git reads keep their cost | `tests/test_git_workspace.py` (the work state's command list, `for_session` runs none); the existing `test_server_agents.py` and finish tests; the manual check's timing on Linux and the Mac | unit, manual |
| (unchanged behaviour) | the whole unit suite, the integration files above and CI's full integration and UI runs; `test_git_vectors.py` unchanged | unit, integration, UI |

Regression run: `make test`, CI's integration (six shards) and UI (four shards) runs, and
the smoke on Linux and macOS (the pull request touches `src/`, off the skip list).
