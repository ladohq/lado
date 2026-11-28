## ADDED Requirements

### Requirement: The smoke proves each CLI's hooks and LADO's tools

For each provider's real CLI the smoke MUST fail when the CLI's hooks do not reach LADO, or when a LADO tool the CLI calls through `lado mcp` is not offered, not called, answers with an error, or does not change LADO's state. A CLI's smoke SHALL call `list_agents` and check that its answer names the supervisor, then `send_message` to the human and check the message in LADO's database.

#### Scenario: A CLI's tool turn
- **WHEN** a provider's smoke runs its scripted turn on its fake model server
- **THEN** the CLI ran the shell tool, `list_agents` answered with no error and named the
  supervisor, and LADO holds a message from the supervisor to the human with the scripted
  summary

#### Scenario: LADO's tool answers with an error
- **WHEN** `lado mcp` answers the CLI's call of `list_agents` with an error
- **THEN** that provider's smoke fails

#### Scenario: The write does not land
- **WHEN** the CLI's call of `send_message` leaves no message from the supervisor in LADO's
  database
- **THEN** that provider's smoke fails

#### Scenario: A CLI's hook does not reach LADO
- **WHEN** the CLI's session-start, prompt-submit or turn-end hook (or plugin event) records
  nothing in LADO
- **THEN** that provider's smoke fails, never skips

### Requirement: A smoke cell's log shows each test's own time

A smoke cell (`scripts/smoke_ci.py run <provider> <out>`) SHALL run its tests with pytest's `--durations=0`, so the cell's log names how long each test took on its own.

#### Scenario: A cell's log
- **WHEN** a smoke cell's tests have run
- **THEN** its log `<out>/smoke-<provider>.log` holds pytest's table of slowest durations
  with every test of the cell
