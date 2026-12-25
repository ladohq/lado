## Context

The code at `71723cba` (main after LAD-438). Every git command of the core in a session's
repository is built by `trusted_git` (`run`, `status`, `add_worktree`, `argv`), reached
through these call sites:

| Module | Calls (line: helper — purpose) |
|---|---|
| `runtime.py` | 624 `_git_env` (= `providers.gitpaths.GIT_ENV`); 692 `_run_git`, 702 `_git_call`, 713 `_git_result`, 719 `git` — the string-argument runners; 725 `_worktree_lock` (opens `--git-common-dir`'s real path for a digest), 743 `_worktrees_locked`, 762 `worktree_git`, 769 `add_worktree`; 781 `branch`, 790 `remote`, 815 `repo_root`; 849 `check_repo` (`--show-toplevel`, `--verify HEAD`, on an English environment, git's stderr read for "not a git repository"); 1027 `repository_filters` (`config --show-scope --get-regexp ^filter\.`); 1781 `_spawn_worker`'s `branch --list lado/<session>/*`; 1836 `add_worktree`; 1868-1870 a spawn's rollback (`worktree remove --force`, `branch -D`); 1884 `has_branch`; 1894 `_clear_leftover` (`rev-list --count HEAD..b`, `status --porcelain --ignored` in the listed worktree, `worktree remove`/`prune`, `branch -D`); 1923 `_checked_out` (`worktree list --porcelain`, path parsed); 2311 `gone`, 2319 `tip`, 2332 `remove_work`; 2468 `_work_state`, 2472 `work_of` (`rev-list --left-right --count`, `log -1`, `status --porcelain`, `rev-parse --abbrev-ref HEAD`); 4182 `session_worktrees`; 4451, 4469 `remote` for the launch; 4663 `exclude_worktrees`, 4676 `include_worktrees` (open `<common dir>/info/exclude`) |
| `runs.py` | 124-129 a run's start (`has_branch`, `_clear_leftover`, `exclude_worktrees`, `add_worktree`); 480 `_restore_worktree` (`branch --list`, `worktree prune`, `add_worktree`); 801 `git_environment`; 978 `_close` (`gone`, `remove_work`); 1016 `_unfinished` (`tip`, `merge-base --is-ancestor`, `rev-parse --abbrev-ref HEAD`, `status --porcelain`) |
| `uninstall.py` | 269 `worktree list --porcelain` (paths parsed), 280 `for-each-ref refs/heads/<prefix>`, 288 `work_of`, 290 `gone`, 552 `worktree prune`, 553 `include_worktrees` |
| `cli.py` | 1128 `session_worktrees` |
| `server/launch.py` | 72, 462 `branch`; 211 `repo_root`; 458 `remote` |
| `mcp_server.py` | 512 `git_environment` |
| `commit_authors.py` | 177 `gitpaths.GIT_ENV`; 194 `_run_git config --get user.name/email`; 240 `_run_git config --get-regexp ^remote\..*\.url$` (in a path's nearest existing folder, maybe no repository) |
| `projects.py` | 551 `_git` (`trusted_git.run`, a 20 s timeout, `NO_PROMPT`); 596 `--show-toplevel`; 620-625 `runtime.remote`, `runtime.branch`; 770 `for-each-ref` (unpushed); 786 `worktree list --porcelain`; 838 `symbolic-ref -q HEAD`; 842 `rev-list --count HEAD --not --branches --remotes`; 850 `stash list`; 870, 878 `status --porcelain` |
| `providers/gitpaths.py` | 18 `GIT_ENV`; 21 `rev_parse` (`subprocess.run(trusted_git.argv(... rev-parse --path-format=absolute ...))`); 41 `git_root`, 47 `main_root` — used by `providers/claude.py` and `providers/codex.py` |
| `clone.py` (out of frame) | 220 `runtime.branch`, 240 `runtime.git rev-parse --show-toplevel`, 245 `runtime.remote` on a fresh clone |
| `scratch.py` (out of frame) | 310 `runtime._run_git rev-parse --show-toplevel` on a new folder |

`hooks.py` and `server/models.py` run no git: the work view (`GET
/api/sessions/{s}/agents/{a}/details` → `models` → `runtime.work_state`) and the finish
preview (`runtime.finish_preview`) reach `_work_state`; `server/git_entries.py` only runs
`git --version` checks. The UI's reads bind no environment: they run on `lado server`'s
own; a finish (`acting_for_session` + `git_environment`) runs on the session's agents'
environment, resolved once per call by a login shell.

Tests reach the moved names: `runtime.git` (73 uses in 13 files, reading a test repository
as LADO does), `runtime.check_repo` (10), `runtime.exclude_worktrees` (6, three replaced by
`monkeypatch`), `runtime.branch` (6), `runtime._run_git` (5, replaced in
`test_runtime.py`, `test_runs.py`, `test_mcp_server.py`), `runtime._worktree_lock` (4),
`runtime.remove_work` (3), `runtime.include_worktrees` (3), `runtime.worktree_git`,
`runtime.session_worktrees` (2 each), `runtime.work_of`, `tip`, `remote`, `has_branch`,
`git_environment` (1 each); `tests/test_providers.py` and `tests/agent_helpers.py` name
`gitpaths`.

## Goals / Non-Goals

Goals: one interface every git operation of the core goes through, its only
implementation today's code on `trusted_git`, enforced by a test; results typed so that
the core opens no path git printed; the same git commands on the same environments; the
whole suite green with no test changed for behaviour; no read visibly slower.

Non-goals: a second implementation; paths as handles of a place; the fingerprint, the
kits' git cache, a clone's, a folder's setup's and a new folder's own git processes; a
change of `trusted_git`; a schema, CLI, MCP or UI change.

## Decisions

### D1. One interface, `GitWorkspace`, and its local implementation

Taken: option B of the proposal. `src/lado/git_workspace.py` holds an abstract base class
`GitWorkspace` (`abc.ABC`, as `ExecutionBackend`: an implementation missing an operation
cannot be made, loudly) and `LocalGitWorkspace`. Not named `Workspace`: that name is the
projects folder's (`server/models.py`, `projects.py`). Option A (a test over today's
helpers) leaves git argument lists and git's text parsing at every call site and no seam;
option C (`run(args)`) makes a later backend a proxy of arbitrary git command lines, which
cannot hold the rule of what LADO runs, and types nothing.

### D2. A workspace is got for a folder; it carries its root and environment

- `git_workspace.for_session(sess: state.Session) -> GitWorkspace`: the session
  repository's workspace (today `LocalGitWorkspace(sess.repo)`); the seam where a later
  change picks the place by the session's record.
- `git_workspace.local(folder: str, env=None, timeout=None) -> GitWorkspace`: a folder of
  this machine with no session yet or of none (a folder checked to hold a session, a
  project's repositories, a clone, a new folder, the commit author's look-up, the
  providers' look-ups).
- The environment: `env` when given; else `GIT_ENV`, the context variable that today is
  `providers.gitpaths.GIT_ENV` and moves here unchanged (`runtime.git_environment` still
  binds it); else the process's. Read at each operation, as today, so a workspace made
  outside a binding and used inside one behaves as today's helpers.
- Making a workspace runs no git process and reads nothing (D9).

`runtime` keeps the policy that is not git: `keeps_work`, `finish_worker`, the refusals'
wording, `git_environment`, `acting_for_session`, `git_version`.

### D3. The operations

Each replaces the call sites named in Context; names are the developer's within this
meaning (one line each in the interface's docstrings):

| Operation | Replaces |
|---|---|
| `current_branch() -> str \| None` | `runtime.branch` |
| `head_name() -> str` (`--abbrev-ref HEAD`) | `work_of`, `_unfinished` |
| `origin_url() -> str \| None` | `runtime.remote` |
| `top() -> Top` (the root as a reported path, or "not a repository", or git's refusal line) | `repo_root`, `check_repo`, `projects._own_root`, `clone`, `scratch._repository_of` |
| `has_commit() -> bool \| refusal` | `check_repo`'s `--verify HEAD` |
| `has_branch(name) -> bool` | `has_branch`, `gone`, `_restore_worktree` |
| `branches(prefix) -> list[str]` | `_spawn_worker`, `uninstall` (`for-each-ref`) |
| `ahead_of_head(commit) -> int` | `_clear_leftover` |
| `add_worktree(path, start, new_branch=None)` (under the worktree lock) | `add_worktree` |
| `remove_worktree(path, force=False)`, `prune_worktrees()` (under the lock) | `worktree_git` |
| `delete_branch(name)` (`-D`) | spawn rollback, `_clear_leftover`, `remove_work` |
| `worktrees() -> list[WorktreeEntry]` (reported path, branch or None) | `_checked_out`, `session_worktrees`, `uninstall`, `projects._checkouts` |
| `gone(worktree, branch)`, `tip(...)`, `work_state(worktree, branch) -> WorkState` | `gone`, `tip`, `work_of` |
| `merged(commit) -> bool` | `_unfinished` |
| `has_changes(folder, ignored=False, untracked="all") -> bool` | `_unfinished`, `_clear_leftover`, `projects._checkout_lines` |
| `remove_work(worktree, branch, missing, force=False)` | `remove_work` |
| `leftover(branch) -> Leftover` and `remove_leftover(branch)` (the checked-out worktree found, checked and removed inside) | `_clear_leftover`, `_checked_out` |
| `exclude_worktrees()`, `include_worktrees()` | the same in `runtime` |
| `repository_filters() -> list[tuple[str, str]]` (scope, name) | `repository_filters`' git |
| `config_values(key)`, `remote_urls()` (a folder's git config, maybe no repository) | `commit_authors.git_own`, `_remotes` |
| `unpushed_refs()`, `detached_commits(folder)`, `stash_count()` | `projects._not_pushed`, `_detached`, `_stashes` |
| `rev_parse_path(*args) -> ReportedPath \| None` (never raises) | `providers/gitpaths.rev_parse` |

`WorkState` and `Commit` move to `git_workspace` (runtime re-exports the same classes for
`server/models.py`); `WORKTREE`, `BRANCH` and `named` move with `gone`.

### D4. Results are reported data

Results are parsed values or frozen dataclasses. A path git printed is a `ReportedPath`
(`typing.NewType` over `str`): the core may show it, compare it or pass it back to the
same workspace, never open it, list it or run a program in it. What must open such a path
is inside `LocalGitWorkspace`: the common folder's `info/exclude` (exclude and include),
the worktree lock's digest of the common folder, a leftover worktree's status and removal
(`leftover`, `remove_leftover`), a run's worktree restored. `providers/gitpaths.py`'s
`git_root` and `main_root` keep returning the real path of what git reported, which the
providers write into their CLI's trust entry or sandbox list as today; that use is named
as a leftover (paths as handles, a later change).

### D5. Errors in a leaf module

`git_workspace` must be importable by `providers/` (below the core) and by `runtime`
(which imports it), so it cannot import `runtime`. `LadoError`, `Hint`,
`FolderProblemKind` and `FolderProblem` move to a new leaf module `lado/errors.py`;
`runtime` re-exports the same classes, so every `runtime.LadoError` and `except` stays the
same class. `git_workspace` raises them exactly where today's helpers do: no git on the
PATH a `FolderProblem` `no_git` with its hint, git's failure a `LadoError` with git's
stderr or `git <args> failed`, `projects`' and `scratch`'s own exceptions wrapped at their
call sites as today. At module top `git_workspace` imports only the standard library,
`errors` and `trusted_git` (`state` for its type only, under `TYPE_CHECKING`); what the no-git hint needs of
`gitcache` is imported at call time, so `providers/` pull no core module in
(`tests/test_lazy_imports.py` stays green).

### D6. `trusted_git` behind the interface, unchanged

`trusted_git.py` keeps its rule, constants, functions and docstring; only
`git_workspace.py` imports it. `tests/test_trusted_git.py` (its one-place test with
`OWN_GIT` included) and `tests/integration/test_git_vectors.py` stay byte for byte. The
nested-submodule walk of `trusted_git.status` is unchanged (D11).

### D7. The grep-style test

`tests/test_git_workspace_imports.py`, in the shape of `tests/test_execution_imports.py`:

1. No module of `src/lado/` but `git_workspace.py` imports `lado.trusted_git` (any form:
   `import lado.trusted_git`, `from lado import trusted_git`, `from lado.trusted_git
   import ...`).
2. No module but `git_workspace.py` and `trusted_git.py` starts a git process other than
   `git --version` (the AST detector of `test_trusted_git.py`'s one-place test, reused by
   import, not copied), except `ALLOWED`, each with its reason: `gitcache.py` (the kits'
   and packs' cache, a folder no agent writes), `clone.py` (a clone, before any session
   exists there), `setup.py` and `scratch.py` (a folder made a repository before any
   session), `fingerprint.py` (the agent's side, in the agent's own process).
3. Every `ALLOWED` module still starts a git process (a stale entry fails).
4. A detector self-test on a written module, as `test_the_one_place_test_sees_a_git_process`.

The import check also catches what the AST detector cannot see, a `subprocess.run` of
`trusted_git.argv(...)` (today's `providers/gitpaths.py`).

### D8. The callers

`runtime.py`, `runs.py`, `uninstall.py`, `cli.py`, `server/launch.py`, `mcp_server.py`
(unchanged but for names), `commit_authors.py` (`git_workspace.GIT_ENV`, `local(folder,
env=...)`), `projects.py` (`local(checkout, env={...NO_PROMPT}, timeout=GIT_TIMEOUT)`;
its `_GitFailed` kept, raised from the workspace's error at the one call site),
`providers/gitpaths.py` (its three functions on `local(cwd).rev_parse_path`; `GIT_ENV`
re-exported for its users until they name `git_workspace`), `clone.py` and `scratch.py`
(their calls into `runtime`'s helpers only). A call with a session uses
`for_session(sess)`; one with a bare repository path from a record (a run's
`_session(run.session).repo`, uninstall's repositories) uses `for_session` when it has
the session and `local` otherwise.

### D9. The UI's reads keep their cost and environment

The work view and the finish preview run, through `work_state`, the same git commands as
`work_of` today, in the same order: `rev-parse --verify` (gone), `rev-list --left-right
--count`, `log -1`, `status --porcelain` (with `ls-files` and each submodule's status when
the worktree has a `.gitmodules`), `rev-parse --abbrev-ref HEAD`. `for_session` reads
nothing. They keep running on `lado server`'s own environment (no binding), the finish on
the session's agents' environment (`acting_for_session` + `git_environment`), as decided
with the human: a login shell per work view request would cost hundreds of milliseconds,
and a cached session environment could go stale. The rule is written in the interface's
module docstring and in `docs/design/agents.md`. A unit test counts the git commands of a
work state read through `trusted_git`'s runner against this list.

### D10. Test layers

- The grep-style test (D7), the operation count (D9), an incomplete `GitWorkspace`
  refused (D1), `local()`'s environment order (D2) and `ReportedPath` results of
  `worktrees()` and `top()`: unit, `tests/test_git_workspace.py`.
- Behaviour unchanged: the existing unit, integration (`test_git_vectors.py`,
  `test_agents.py`, `test_flow_runs.py`, `test_mcp_tool_calls.py`, `test_worker_model.py`)
  and UI tests, unchanged but for D12's names. No new behaviour crosses processes, so no
  new integration test; the manual check runs a real session on two machines.

### D11. Nested submodules: measured, not bounded

`trusted_git.status` asks each checked-out submodule itself on its own replaced folder,
recursively, with no depth limit (LAD-437's residual risk). Measured on Linux
(LADO's container on Linux, git 2.39.5; median of 5): a chain of 10 nested
submodules 74 ms against 14 ms for git's own `status --porcelain`; 100 submodules side by
side 378 ms against 111 ms. The cost is ~3.5 ms per submodule whatever its depth; no cycle
is possible (each level is a folder inside the one above). A depth bound would speed up
nothing that matters and would hide changes in deep submodules from the work state, so the
finish could drop uncommitted work: no bound. The Mac's numbers (each replaced folder costs
~12 ms there) are taken in the manual check with the same script (the plan, Task 5); the
cost of many submodules goes to BACKLOG.md with both machines' numbers, as decided with
the human.

### D12. Tests reach the moved names

No assertion changes. The references Context lists move with their names:
`runtime.git(...)` in tests becomes the local implementation's runner in `git_workspace`
(a module-private function the tests name; not part of the interface, so no core module
may call it, which D7's import check does not need to enforce: it lives in the one module
allowed); the `monkeypatch.setattr(runtime, "_run_git" | "exclude_worktrees" | ...)` lines
replace the same function in `git_workspace`; `runtime._worktree_lock` becomes the
workspace's. Every changed test line is listed in the build report with "name only".

### D13. Speed and size

- Baseline before the build: `main`'s three CI runs of the day, the longest `integration`
  shard (518 s on 2026-12-25).
- The work view's request on a fresh worker of a 3000-file repository and the finish
  preview, branch against `main`, alternated (branch, main, branch, main), median of 15,
  on Linux (`lado-check`) and the Mac, in the manual check. Threshold +20 % on each
  machine; past it, the numbers go to the human before the build goes on.
- The longest integration shard of three CI runs of the pull request against `main`'s:
  at most +5 %.
- Size: the non-test lines are counted as decided with the human: the net growth (added
  minus removed) decides, and the build report gives both numbers; past ~600 net the human
  is asked whether to split.

### D14. Docs and release

`docs/design/agents.md`, "LADO's own git": a paragraph on `GitWorkspace` (operations,
`for_session`/`local`, the environment rule of D9, reported paths, the grep-style test);
`docs/design/modules.md`: `git_workspace.py`, `errors.py`, and the entries of
`trusted_git.py`, `runtime.py`, `projects.py`, `providers/gitpaths.py`; AGENTS.md's layout
gains `git_workspace.py` and `errors.py` within 200 lines; the `trusted-git` spec is
unchanged (its one-place rule still holds). No CHANGELOG line (nothing a user sees); no
version bump; it ships in 0.53.0 with the epic.

## Risks / Trade-offs

- A moved helper called with a session where none is bound, or the reverse: the
  environment order of D2 is today's, read at each operation; the finish and the run's
  close keep their bindings in `runtime` and `runs`.
- An import cycle (`providers` → `git_workspace` → core): D5 keeps the module's top
  imports to the standard library, `errors` and `trusted_git`;
  `tests/test_lazy_imports.py` catches a hook process importing more.
- The Mac's timing, +109 % in LAD-437 for a similar move: D9 keeps the commands identical,
  and the manual check measures both machines before the merge.
