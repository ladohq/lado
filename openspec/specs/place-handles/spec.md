# place-handles Specification

## Purpose
Where the core's paths of agents and runs are: a handle names a place and a path in it at every seam the core crosses (ExecutionBackend, GitWorkspace, the launch bundle); the only place today is this machine, where a handle is the absolute path used before, and a plain path or a handle of another place is refused.

## Requirements

### Requirement: The seams take handles of a place

The working folder of `ExecutionBackend.start_host` and `launch`, the root of a `GitWorkspace` and every folder its verbs name, and the folders `Provider.render` and `materialize` take SHALL be handles, a place and an absolute path in it (`lado/places.py`); the local implementations SHALL refuse anything else with a `TypeError` naming the verb.

#### Scenario: A plain path given to a seam
- **WHEN** `LocalBackend.launch`, `LocalGitWorkspace.add_worktree` or `Provider.materialize` is called with a string or a `Path` for a folder
- **THEN** it raises a `TypeError` naming the verb, and starts, runs or writes nothing

#### Scenario: A worker spawned
- **WHEN** a worker is spawned in a session
- **THEN** its worktree is made, its window opened and its launch materialized from handles the core made from the session's records

### Requirement: The local place gives today's paths

A handle of the local place SHALL resolve to the same absolute path the core used before handles, so that the files written, the command lines, the git commands, the tmux calls and the rows stored are the same as before.

#### Scenario: A worker's window opened
- **WHEN** a worker's window is opened through the local backend with its worktree's handle
- **THEN** tmux is called with the same working folder text as before

#### Scenario: The launch record
- **WHEN** each case of the launch record of Claude Code and the fake provider is rendered and materialized with handles of the local place
- **THEN** the files, links, command line and variables equal the record byte for byte

#### Scenario: A worker's row
- **WHEN** a worker or a run is started
- **THEN** its stored worktree is the same text as before

### Requirement: Every session's place is the local one, not stored

The place of every session SHALL be the local one, decided in one function of `lado/places.py` from the session's record, with no column or other value stored for it.

#### Scenario: A session's place
- **WHEN** the place of any session is asked
- **THEN** it is the local place, and the database's schema version is the one before this change

### Requirement: A handle of another place is refused here

A seam's local implementation given a handle of a place other than the local one SHALL refuse it with an error naming the verb and the place, before it starts, runs or writes anything; a provider that does not render its launch SHALL be refused by name when its agent's folder is of another place.

#### Scenario: A handle of a test place
- **WHEN** `LocalBackend.launch`, a `LocalGitWorkspace` verb or `materialize` is given a handle of a test place
- **THEN** it raises the error naming the verb and the place, and nothing is started, run or written

#### Scenario: Codex at another place
- **WHEN** the launch of an OpenCode or Kilo agent is prepared with its folder at a test place
- **THEN** it is refused with an error naming the provider, and its launch_command is not called

#### Scenario: A Codex bundle at another place
- **WHEN** a Codex agent's rendered bundle is materialized with its folder or its working folder at a test place
- **THEN** materialize raises the error naming the verb and the place, and neither Codex nor any file write is started

### Requirement: A path git reported becomes a handle only through its workspace

A path git printed (`ReportedPath`) SHALL become a handle only through the `GitWorkspace` that reported it, which gives it the workspace's own place; the core SHALL not make a handle of such a path otherwise.

#### Scenario: A listed worktree handed back
- **WHEN** the core hands a worktree listed by a workspace back to that workspace's `work_state` or `gone`
- **THEN** it passes the handle the workspace made of the listed path, of the workspace's place

### Requirement: Handles are made and resolved only where allowed

A test SHALL fail when a module of `src/lado/` makes a handle outside `lado/places.py`, resolves one to a path of this machine outside the local implementations, calls `places.local` outside its allow-list, or passes a stored path or a `str(...)`/`Path(...)` call to a seam's verb.

#### Scenario: A stored path passed to a seam
- **WHEN** a module calls `work_state` with a worker's stored `cwd` instead of its handle
- **THEN** the grep-style test fails, naming the module and the line
