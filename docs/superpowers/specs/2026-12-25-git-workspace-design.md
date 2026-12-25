# The core's git behind one interface: design

Task: LAD-440. Change: `openspec/changes/git-workspace/`.

## What the user sees

Nothing. Spawning a worker, its work view, the finish preview, finishing merged or
discarded, a flow run's close, stop and resume, `lado uninstall`, the projects page's
unpushed scan and the providers' trust look-ups behave as before and are no slower. The
protection of LAD-437 (LADO's git runs no program an agent planted in a repository) holds
as before.

Out: a second place for the core's git (a container), paths as handles of a place, the
fingerprint, the kits' git cache, a clone's or a new folder's own git, any schema, CLI, MCP
or UI change.

## Root cause

The core's git is a set of string-argument helpers (`runtime.git`, `_run_git`,
`worktree_git`, ...) called from eleven modules, plus two modules that call `trusted_git`
themselves. Which repository, which environment and what the result means are decided at
each call site, some of which open paths git printed. There is no interface a second place
could implement and no test that keeps a new call behind one.

## Options

| | What | Long-term cost |
|---|---|---|
| A | A test that only `runtime`, `projects` and `gitpaths` import `trusted_git` | Cheap now; argument lists and git's text parsing stay at every call site; a second place would need to run any git command line |
| B (taken) | `GitWorkspace` (ABC) in `lado/git_workspace.py` with the core's operations and typed results; `LocalGitWorkspace` on `trusted_git`; every caller through it; a grep-style test | One module (~450 lines, ~300 moved); a new git operation is added there once |
| C | A generic `run(args)` behind an interface | Types nothing; a later place becomes a git command proxy that cannot hold the rule |

B against ROADMAP.md: the coming stages (a container or an OS user per session) run the
core's git where the repository lives; B is the seam they implement, as `ExecutionBackend`
was for agents' processes. Against AGENTS.md: neutral core (no provider involved; the
providers' look-ups go through the same interface, the same for Claude Code and Codex);
one source of truth (one module builds and runs the core's git; `trusted_git` stays the
one place of the rule); no silent drops (an implementation missing an operation cannot be
made; a stale allow-list entry fails the test); only what is used (each operation replaces
a call site of today, none is added for a later backend).

## Design

- **Interface** (D1, D3): `GitWorkspace` with the operations of today's call sites:
  branch and HEAD names, origin, root and first commit, branches and their presence,
  worktrees (add, remove, prune, list), branch deletion, the work state with what is gone
  and its tip, the merge check, changes in a worktree, a work's removal, a leftover's
  check and removal, exclude/include of the worktrees folder, the repository's own
  filters, a folder's config values and remote URLs, the projects' unpushed reads, and the
  providers' path look-ups.
- **Getting one** (D2): `for_session(sess)` for a session's repository, `local(folder,
  env, timeout)` for a folder of no session; the environment is the given one, else the
  bound `GIT_ENV`, else the process's, read at each operation; making one runs no git.
- **Results** (D4): parsed values and frozen records; a path git printed is a
  `ReportedPath`, shown or compared, never opened by the core; the files that must be
  opened by such a path are opened inside the implementation.
- **Errors** (D5): `LadoError`, `Hint`, `FolderProblem` move to `lado/errors.py`,
  re-exported by `runtime`, so the interface raises the same classes from below the core.
- **trusted_git** (D6): unchanged, imported only by `git_workspace.py`; its tests and the
  git-vector integration tests stay unchanged.
- **Test** (D7): `tests/test_git_workspace_imports.py`: only `git_workspace.py` imports
  `trusted_git`; only it and `trusted_git.py` start git, but `git --version` and the
  allow-list with reasons (`gitcache.py`, `clone.py`, `setup.py`, `scratch.py`,
  `fingerprint.py`); no stale entry.
- **The UI's reads** (D9): the work view and the finish preview run the same git
  commands as before, on the server's own environment; the finish on the session's
  agents'. A unit test counts the commands.
- **Nested submodules** (D11): measured on Linux; the cost grows with the number of
  submodules (~3.5 ms each), not their depth; no bound, which would hide deep changes from
  the finish; the Mac measured in the manual check; a BACKLOG entry for many submodules.

## Checks

Unit tests for the interface and the grep-style rule; the whole suite and CI's
integration, UI and smoke runs unchanged; the work view and the finish preview timed
against `main` on Linux and the Mac (≤ +20 %); the longest integration shard ≤ `main` +
5 % (518 s); the manual check on `lado-check`, then the human's Mac, with the plant test
of LAD-437 once more.

## Leftovers named now

- The providers write the paths they look up (the main work tree, git's folders) into
  their CLI's trust entry or sandbox list: typed `ReportedPath`, used as before; they go
  with paths as handles of a place.
- The fingerprint, the kits' cache, a clone's, a folder's setup's and a new folder's own
  git stay outside the interface, allow-listed with their reasons.
- The work state's cost with many submodules (BACKLOG).
