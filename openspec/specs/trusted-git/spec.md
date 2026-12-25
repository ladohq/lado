# trusted-git Specification

## Purpose
How LADO's own git runs in a session's repository and its agents' worktrees, folders agents write to: no program named by the repository's settings, hooks or attributes runs, content commands read only settings that name no program, ordinary settings keep their effect, and a filter only the repository names is reported (`lado/trusted_git.py`).

## Requirements

### Requirement: LADO's own git runs no program an agent left in a repository

No git command LADO runs in a session's repository, an agent's worktree or a run's worktree SHALL run a program named by that repository's settings, its includes, a worktree's own config, a submodule's config, its hooks folder or its attributes files: `core.fsmonitor`, `core.hooksPath` and hooks, filter, diff and merge drivers, `diff.external`, `gpg.program`, `core.pager`, editors, `core.sshCommand`, `core.askPass`, `credential.helper`, `protocol.ext`.

#### Scenario: core.fsmonitor in the common config
- **WHEN** an agent sets `core.fsmonitor` to a script in its worktree, which writes the
  repository's common config, and the human opens its work in the UI, then the worker is
  finished
- **THEN** the work state, the finish preview and the finish all run, and the script
  never runs

#### Scenario: A hook in the common hooks folder
- **WHEN** an agent puts a `post-checkout` and a `reference-transaction` hook in the
  repository's common hooks folder, and a supervisor then spawns another worker and
  finishes the first
- **THEN** the new worker's worktree is made, the first worker's worktree and branch are
  removed, and neither hook runs

#### Scenario: A filter named by an attributes line
- **WHEN** an agent sets `filter.x.clean`, `filter.x.smudge` or `filter.x.process` in the
  common config and writes `* filter=x` into the common `info/attributes`, then edits a
  tracked file
- **THEN** the work state lists the changed file, a new worker's worktree is checked out,
  a flow run closes, and the filter never runs

#### Scenario: A filter switched on and off
- **WHEN** an agent rewrites the common config many times a second, a filter driver in it
  and out of it, while LADO reads the work state 200 times
- **THEN** the filter runs not once

#### Scenario: A setting from an include or a worktree's own config
- **WHEN** the common config has `include.path` or `includeIf "onbranch:<branch>".path`
  pointing at a file in the agent's worktree that sets `core.fsmonitor` or a filter, or
  `extensions.worktreeConfig` is on and the worktree's `config.worktree` sets them
- **THEN** LADO's git runs neither

#### Scenario: A submodule's own config
- **WHEN** a worktree holds a checked-out submodule whose own config sets `core.fsmonitor`
  or a filter named by its `info/attributes`
- **THEN** the work state and the finish preview run, and neither program runs

#### Scenario: A hook named by git's config
- **WHEN** an agent sets `hook.<name>.event` and `hook.<name>.command` (git 2.54 and newer)
  in the common config or, with `extensions.worktreeConfig` on, in a worktree's own config
- **THEN** a new worker's worktree is made, a worker's branch is deleted, and the command
  never runs

#### Scenario: A partial clone's fetch
- **WHEN** an agent makes the repository a partial clone whose promisor remote names an
  `uploadpack` program, and points its branch at an object that is not there
- **THEN** the UI's look at its work runs, and the program never runs

#### Scenario: A signed commit with gpg.program
- **WHEN** an agent sets `gpg.program` and `log.showSignature=true` and its branch's last
  commit carries a signature
- **THEN** the work state shows that commit, and the program never runs

### Requirement: LADO's content commands read only settings that name no program

LADO SHALL run `git status`, a worktree's add, checkout and removal and a branch's change in a session's repository with git's common folder replaced by one LADO makes for the call: the repository's objects, refs and other entries linked, its `info/exclude` linked, no hooks and no `info/attributes`, and a config holding only the keys of a fixed list that name no program or file to run, read without includes from the repository's config and the worktree's own `config.worktree`.

#### Scenario: A key of the list keeps its effect
- **WHEN** the repository's config has `core.ignorecase=true` and `core.autocrlf=input`
- **THEN** `git status` in LADO's work state gives the same result as with the
  repository's own config

#### Scenario: A key off the list is not seen
- **WHEN** the repository's config sets `filter.x.clean`, `core.fsmonitor` or
  `core.attributesFile`
- **THEN** LADO's `git status` runs without them

#### Scenario: The replaced folder is gone after the call
- **WHEN** LADO's work state of a worker has been read
- **THEN** no folder LADO made for that call is left

#### Scenario: A sparse checkout stays sparse
- **WHEN** the repository's checkout is sparse (its keys in `config.worktree`) and a
  supervisor spawns a worker
- **THEN** the worker's new worktree holds the same files as git's own `worktree add`
  gives, and no other key of `config.worktree` is read

#### Scenario: A new worktree is checked out without the repository's filters
- **WHEN** a supervisor spawns a worker in a repository whose config names a filter for
  `*`
- **THEN** the worker's worktree holds every file of the branch as git stores it, and its
  `git status` is clean

#### Scenario: A worktree with changes is still refused
- **WHEN** LADO removes a worktree that holds a modified file, without being told to
  discard it
- **THEN** git refuses as before, and the worktree stays

### Requirement: Changes inside a submodule still count as work

LADO's `git status` of a worktree SHALL report a checked-out submodule with uncommitted changes or untracked files as ` M <path>`, as git's own `git status --porcelain` does, by asking the submodule itself with its own folder replaced, never through git's recursion into it.

#### Scenario: A submodule with a modified file
- **WHEN** a worker's worktree has a submodule `sub` with a modified tracked file and
  nothing else changed
- **THEN** the work state lists ` M sub`, and finishing the worker without discarding is
  refused as for any uncommitted change

#### Scenario: A clean submodule
- **WHEN** a worker's worktree has a submodule with no changes
- **THEN** the work state lists no line for it

### Requirement: Ordinary git settings keep their effect on LADO's git

LADO's own git SHALL give the same results as before for a repository without planted settings: the user's global settings (an alias, `core.autocrlf`, a filter of the global config such as git-lfs's) and the repository's keys of the allowed list keep their effect, and the commit author LADO reads from the repository's config is unchanged.

#### Scenario: A global filter still runs
- **WHEN** the user's global git config defines a filter `lfs` and the repository's
  attributes name it, and a supervisor spawns a worker
- **THEN** the filter runs for the worker's checkout, and the work state is the same as
  before

#### Scenario: The same work state
- **WHEN** a repository has a user's alias, `core.autocrlf=input` and a local author, and
  a worker has a commit, a modified file and an untracked file
- **THEN** the work state, the finish preview and the merge check give exactly what they
  gave before the change

#### Scenario: The repository's author
- **WHEN** the repository's own config sets `user.name` and `user.email`
- **THEN** LADO reads that author for its commits as before

### Requirement: A filter only the repository's own config names is reported at start

When a session starts, new or resumed, LADO SHALL add a warning among the start's warnings for each filter driver that the repository's own git config (its local or worktree scope, includes followed) names and the user's global or system config does not, saying that LADO's git does not run it, that a worker's new worktree gets those files as git stores them, and how to set it in the global git config.

#### Scenario: git-crypt unlocked in the repository
- **WHEN** the human starts a session in a repository whose `.git/config` has
  `filter.git-crypt.smudge` and `filter.git-crypt.clean`, and their global config has no
  `filter.git-crypt`
- **THEN** the start shows a warning naming `git-crypt`, what happens to a worker's
  files, and the global setting that keeps it working, and the session starts

#### Scenario: A filter of the global config
- **WHEN** the filter `lfs` is defined in the user's global git config only
- **THEN** the start shows no warning about it

### Requirement: LADO's git in a session's repository goes through one place

Every git command LADO runs in a session's repository, an agent's worktree or a run's worktree SHALL be built by `lado/trusted_git.py`; no other module of the core starts git there by itself.

#### Scenario: A new call of git
- **WHEN** a module other than `trusted_git.py`, `gitcache.py`, `clone.py`, `setup.py`,
  `scratch.py` and `fingerprint.py` starts a git process other than `git --version`
- **THEN** the unit tests fail and name that line
