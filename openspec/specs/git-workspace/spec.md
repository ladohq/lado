# git-workspace Specification

## Purpose
Where the core's git goes: one interface, `GitWorkspace` (`lado/git_workspace.py`), for every git operation LADO runs in a session's repository, its workers' and runs' worktrees, a folder checked to hold a session, a project's repositories and the providers' look-ups; its local implementation runs on `lado/trusted_git.py`; its results are reported data the core never opens as paths.

## Requirements

### Requirement: The core's git goes through one interface

Every git command the core runs in a session's repository, an agent's or run's worktree, a folder checked to hold a session, a project's repository or a provider's look-up SHALL go through `GitWorkspace` in `lado/git_workspace.py`; no module but `git_workspace.py` SHALL import `lado.trusted_git`, and no module but `git_workspace.py` and `trusted_git.py` SHALL start a git process other than `git --version`, except the modules of an allow-list, each with its reason.

#### Scenario: A module imports trusted_git
- **WHEN** a module of `src/lado/` other than `git_workspace.py` imports `lado.trusted_git`
- **THEN** the grep-style test fails, naming the module

#### Scenario: A module starts git itself
- **WHEN** a module of `src/lado/` other than `git_workspace.py`, `trusted_git.py` and the
  allow-listed `gitcache.py`, `clone.py`, `setup.py`, `scratch.py` and `fingerprint.py`
  starts a git process other than `git --version`
- **THEN** the grep-style test fails, naming the module and the line

#### Scenario: A stale allowance
- **WHEN** an allow-listed module no longer starts a git process
- **THEN** the grep-style test fails, naming the entry to remove

#### Scenario: An implementation missing an operation
- **WHEN** a class derived from `GitWorkspace` leaves out one of its operations
- **THEN** making an instance of it fails at once, naming the operation

### Requirement: The interface's results are reported data

Every result of `GitWorkspace` SHALL be a parsed value (a name, a number, a flag or a frozen record of them); a path git printed SHALL be typed as a reported path, which the core shows or compares and never opens, and every file the operations must open by a path git printed SHALL be opened inside the implementation.

#### Scenario: The worktrees folder kept out of git status
- **WHEN** a session starts or a flow run makes its worktree, and the repository's common
  folder is elsewhere than `.git` (a linked worktree's repository)
- **THEN** the line that keeps `.lado/worktrees/` out of `git status` lands in the common
  folder's `info/exclude`, written by the interface's implementation, as before

#### Scenario: A leftover branch of an earlier start
- **WHEN** a worker's start finds a branch of its name left by an earlier start, checked
  out in a worktree that holds no work
- **THEN** the worktree and branch are removed as before, and no module but the
  implementation opens the worktree's path git listed

### Requirement: The UI's git reads keep their cost

The work view's request for an agent's details and the finish preview SHALL run the same git commands as before this interface, on the same environment (the UI server's own), with no git process added by getting the session's workspace.

#### Scenario: The work view of a worker
- **WHEN** the human opens a worker's work view in the UI
- **THEN** LADO runs the same git commands as before, in the same order, and getting the
  session's workspace runs none

#### Scenario: The finish preview and the finish
- **WHEN** the human opens the finish preview of a worker, then finishes it
- **THEN** the preview's git runs on the UI server's own environment and the finish's on
  the session's agents' environment, as before
