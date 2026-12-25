Task: LAD-440

## Why

LADO's own git in a session's repository, its workers' worktrees and its runs' worktrees
is built by `lado/trusted_git.py` (so it runs no program an agent planted), but it is
called from wherever it is needed: `runtime._run_git`, `runtime.git`, `worktree_git`,
`add_worktree`, `branch`, `remote`, `repo_root`, `has_branch`, `gone`, `tip`, `work_of`,
`remove_work`, `session_worktrees`, `exclude_worktrees`, `include_worktrees`,
`repository_filters`, `_checked_out`, `_clear_leftover` and `check_repo` in `runtime.py`,
used by `runs.py`, `uninstall.py`, `cli.py`, `server/launch.py`, `commit_authors.py`,
`clone.py`, `scratch.py` and `projects.py`; `projects._git` and `providers/gitpaths.py`
call `trusted_git` themselves. Each caller passes raw git arguments and parses git's text,
and some open paths git printed (`--git-common-dir`'s `info/exclude`, a leftover worktree
listed by `worktree list`).

A later way to run sessions (a container, an OS user of its own) must run this git where
the repository lives, and the rule "LADO's trusted side opens no folder an agent wrote by a
path git told it" must hold in one place. Today there is no interface to implement and no
test that keeps new git calls behind one.

Root cause: the core's git is a library of string-argument helpers spread over the core,
not an interface of operations; what a call means (which repository, which environment,
what its result is) is decided at each call site.

Options weighed (`design.md` D1):

- A: keep the helpers, add only a grep-style test that `trusted_git` is imported by
  `runtime.py`, `projects.py` and `providers/gitpaths.py` alone. Cheap, but callers still
  build git argument lists and open paths git printed; a second backend would have to
  accept any git command line.
- B (taken): one interface, `GitWorkspace`, in a new module `lado/git_workspace.py`, with
  the operations the core does today, typed results, and its local implementation
  `LocalGitWorkspace` on `trusted_git`; every caller goes through it, a grep-style test
  holds the rule. Long-term cost: one module (~450 lines, most moved from `runtime.py`);
  a new git operation is added there once, for every backend.
- C: a generic `run(args)` behind an interface. Small, but types nothing, keeps git's text
  parsing at the call sites and makes a remote backend a git command proxy.

## What Changes

- **One interface for the core's git.** `lado/git_workspace.py` defines `GitWorkspace`
  (an abstract base class) with the operations of today's code (`design.md` D3): the
  current branch and HEAD's name, the origin's URL, the repository's root and whether it
  has a commit, a branch's presence, the branches of a prefix, commits a branch has that
  HEAD lacks, add a worktree, remove a worktree, prune worktrees, delete a branch, the
  worktrees git lists, what is gone of a worker's or run's worktree and branch, the tip of
  that work, the work state, whether a commit is merged into HEAD, whether a worktree has
  changes, remove a work's worktree and branch, a leftover branch's state and removal, a
  run's worktree restored, exclude and include the worktrees folder, the filters the
  repository's own config names, the config values and remote URLs a folder's git reads,
  the projects' unpushed scan reads, and the providers' path look-ups. `LocalGitWorkspace`
  is today's code moved, on `trusted_git` unchanged.
- **Results are reported data.** Each operation returns parsed values (frozen dataclasses,
  numbers, booleans, names); a path git printed is typed `ReportedPath` and is shown or
  compared by the core, never opened. What must open such a path (the common folder's
  `info/exclude`, the worktree lock's name, a leftover worktree's status and removal) is
  done inside the local implementation.
- **Every caller goes through it.** `runtime.py`, `runs.py`, `uninstall.py`, `cli.py`,
  `server/launch.py`, `commit_authors.py`, `projects.py`, `providers/gitpaths.py`, and the
  calls `clone.py` and `scratch.py` make into `runtime`'s git helpers. No module but
  `git_workspace.py` imports `trusted_git`; no module but `git_workspace.py` and
  `trusted_git.py` starts a git process, except an allow-list with each entry's reason
  (`gitcache.py`, `clone.py`, `setup.py`, `scratch.py`, `fingerprint.py`) and
  `git --version`. A grep-style test holds the rule.
- **The UI's git reads go through it** with the same git commands as before: the work
  view's request and the finish preview run no extra git process and keep running on the
  server's own environment (`design.md` D9).
- **Nested submodules measured.** The work state's walk into nested submodules has no
  depth limit; its cost grows with the number of submodules, not their depth (`design.md`
  D11). No bound is added.
- **The missing-git requirement names the interface.** `session-folder`'s "LADO's git
  calls never crash for a missing git" named `runtime.git`, which is gone; it now names
  `lado.git_workspace`'s operations, the same rule.
- **Docs.** `docs/design/agents.md`'s "LADO's own git" gains the interface;
  `docs/design/modules.md` the new module and the changed entries; AGENTS.md's layout
  names `git_workspace.py` and `errors.py` (within its 200 lines).

## Scope

In: every git command the core runs in a session's repository, a worker's or run's
worktree, a folder checked to hold a session, a project's repositories and the providers'
look-ups (the list per module in `design.md`, Context); `LadoError`, `Hint` and
`FolderProblem` moved to a leaf module so the interface can raise them; the grep-style
test; the docs above.

## Out of scope

- The read-only fingerprint (`fingerprint.py`): it runs on the agent's side, in the
  agent's own process; a later stage (agents as their own OS user) moves it.
- The git of kits and packs (`gitcache.py`): no session's agent writes those folders.
- The git processes of `clone.py`, `setup.py`, `scratch.py`: they run before any session
  or agent exists in that folder. Only their calls into `runtime`'s git helpers move.
- Paths as handles of a place: the interface takes today's absolute paths; a later change.
- A second implementation of `GitWorkspace` (a container's): a later change implements
  the same interface.
- The providers' use of the paths they look up (a trust entry, a sandbox's writable
  folder): unchanged, typed `ReportedPath`; it belongs with paths as handles.
- Any change to `trusted_git`'s rule, its fixed overrides, its allowed keys or its tests.
- A bound on the submodule walk's depth: depth is not what costs (`design.md` D11).
- Any schema change, CLI or MCP change, or UI change.

## Impact

- Code: a new `src/lado/git_workspace.py` (~450 lines, about 300 of them moved from
  `runtime.py`, `projects.py` and `providers/gitpaths.py`) and `src/lado/errors.py` (~60
  lines moved from `runtime.py`); the callers change their calls, mostly one for one.
  Size is counted as decided with the human (`design.md` D13).
- Behaviour: none. The same git commands, in the same order, on the same environments.
- Tests: no test changes behaviour; tests that call or replace `runtime.git`,
  `runtime._run_git`, `runtime.exclude_worktrees`, `runtime._worktree_lock` and the other
  moved names reach them in `git_workspace` (listed in the build report, `design.md` D12).
  `tests/test_trusted_git.py` and `tests/integration/test_git_vectors.py` stay unchanged
  and green.
- Speed: the work view's request on a fresh worker of a 3000-file repository and the
  finish preview, branch against `main`, on Linux and the Mac (threshold +20 %); the
  longest integration shard against `main`'s 518 s (threshold +5 %).
- Release: an internal seam, no user-visible change, no CHANGELOG line; shipped in 0.53.0
  with the epic. By itself it would be a patch.
