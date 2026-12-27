## ADDED Requirements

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
