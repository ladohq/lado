# execution-backend Specification

## Purpose
Where LADO's actions on agents' processes go: one interface, `ExecutionBackend` (`lado/execution.py`), for starting, checking, killing, typing into, showing and attaching to agents, its local implementation tmux; a session's backend acts on the tmux socket the session recorded, whoever calls; an optional verb a backend lacks is told, never skipped.

## Requirements

### Requirement: Every action on an agent's process goes through one interface

Every start of a session's host, launch of an agent's window, check whether a session or an agent's window is there, kill of a window or a session, text typed into an agent, terminal of the UI, close of viewers, popup and `lado attach` command SHALL go through `ExecutionBackend` in `lado/execution.py`; no module of the core but `execution.py`, `tmux.py` and `gui_session.py` SHALL import `lado.tmux`, except names allow-listed per module with their reason.

#### Scenario: A module calls tmux itself
- **WHEN** a module of `src/lado/` other than `execution.py`, `tmux.py` and `gui_session.py`
  imports `lado.tmux`, or uses a name of it its allow-list entry does not name
- **THEN** the grep-style test fails, naming the module and the name

#### Scenario: The doctor's tmux check
- **WHEN** `doctor.py` reads tmux's version and the versions popups and their border need
- **THEN** it may import those names of `lado.tmux`, as its allow-list entry says, and no
  other

#### Scenario: The tests' fake tmux
- **WHEN** a test replaces a function of `lado.tmux` (the fixture `fake_tmux`)
- **THEN** the local backend's verb calls the replacement, with the same arguments as
  before

### Requirement: A session's backend acts on the place the session recorded

A backend got for a session SHALL act on the tmux socket recorded with that session, whatever socket the calling process's environment names and in whichever thread it is used, unless the context already acts for a session on a bound socket; a session that recorded no socket SHALL be acted on as before: on the socket bound for the context, else the process's own.

#### Scenario: The UI's composer
- **WHEN** session `pay` runs on tmux socket `lado-a`, `lado server` runs on `lado-b`, and
  the human writes to `pay`'s supervisor in the UI
- **THEN** the message is typed into the supervisor's window on `lado-a` and the supervisor
  receives it

#### Scenario: An answer to a question
- **WHEN** the supervisor of the same `pay` asks the human a question and the human answers
  it in the UI
- **THEN** the answer is typed into the supervisor's window on `lado-a` and reaches it

#### Scenario: The agent's terminal
- **WHEN** the human opens the supervisor's terminal of the same `pay` in the UI, and later
  closes it
- **THEN** the terminal shows the supervisor's window from `lado-a`, follows its size, and
  its viewer is removed from `lado-a` when it closes

#### Scenario: Viewers closed where they are
- **WHEN** the same `pay` is stopped while its terminal is open in the UI
- **THEN** the viewer on `lado-a` is removed, and no viewer of `pay` is left on `lado-a` or
  `lado-b`

#### Scenario: The server's own socket
- **WHEN** a session runs on the same socket as `lado server`
- **THEN** the composer, the answers and the terminal act as before

#### Scenario: A hook handled in the agent's own process
- **WHEN** a hook of `pay`'s supervisor is handled in the agent's own process, whose
  environment names tmux socket `lado-c`
- **THEN** what the event types goes to `lado-c`, as before

#### Scenario: A session from before the record
- **WHEN** a session's record names no tmux socket
- **THEN** its backend acts on the socket bound for the context, else on the process's
  own, as before, and inside a hook's server half such a session is still refused as
  having no recorded socket

### Requirement: An optional verb a backend lacks is told, never skipped silently

A backend that has no popup SHALL refuse the popup with an error that names the verb and the backend; LADO SHALL then keep the gate open in the UI and in `lado ls`, and write one line to its error journal.

#### Scenario: A backend without popups
- **WHEN** a gate opens in a session whose backend has no popup
- **THEN** the gate is open in the UI and in `lado ls`, and LADO's error journal has a line
  that names the popup and the backend

#### Scenario: The local backend
- **WHEN** a gate opens in a session of the local backend with a client attached
- **THEN** the popup opens on that client, as before

### Requirement: No module reaches tmux through the execution module

No module of the core but `execution.py`, `tmux.py` and `gui_session.py` SHALL use the attribute `tmux` of `lado.execution`, under any alias of that module.

#### Scenario: A module reaches tmux through the execution module
- **WHEN** a module of `src/lado/` other than `execution.py`, `tmux.py` and `gui_session.py`
  uses `execution.tmux.<name>`, under any alias of `lado.execution`
- **THEN** the grep-style test fails, naming the module

### Requirement: A backend's errors share one neutral base

An action of any `ExecutionBackend` that fails SHALL raise `ExecutionError` of `lado/errors.py` or a subclass of it, and one whose program cannot run at all SHALL raise its subclass `ProgramMissing`; the local backend's tmux errors SHALL be subclasses of them, so that the core catches every backend's failures by the neutral classes alone.

#### Scenario: The local backend's tmux fails
- **WHEN** a tmux command of the local backend fails, or tmux is not installed
- **THEN** the error is an `ExecutionError`, and for the missing program also a
  `ProgramMissing`, and the core handles it as before

#### Scenario: Another backend fails
- **WHEN** the tests' container backend cannot run `docker`, or a `docker` command fails
- **THEN** it raises `ProgramMissing` or `ExecutionError` with docker's message, never an
  error of tmux
