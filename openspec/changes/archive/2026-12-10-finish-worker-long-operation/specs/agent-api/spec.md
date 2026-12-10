## MODIFIED Requirements

### Requirement: A long operation has an id, a deadline and a result to poll

A tool that may run long (`finish_worker`, `spawn_worker`, `start_session`) SHALL answer with
its result when done within 2 s, else with an operation id, which the front SHALL poll until
the result or the tool's deadline. An operation id SHALL be random and kept under its launch
(another launch's is unknown, 404); a result SHALL be kept 10 minutes. An unknown id after a
restart, and the deadline passed, SHALL end the call with an error to check before calling
it again.

#### Scenario: A quick spawn
- **WHEN** `spawn_worker` is done in 0.3 s
- **THEN** the agent gets the worker's row in the call's answer, with no operation id

#### Scenario: The server restarts during a spawn
- **WHEN** the server restarts while the front polls a `spawn_worker` operation
- **THEN** the call ends with "LADO server restarted during spawn_worker; check list_agents
  before calling it again"

#### Scenario: Past the deadline
- **WHEN** an operation is still running at its tool's deadline
- **THEN** the call ends with an error naming the operation as still running and saying to
  check before calling it again, and the operation is not stopped

#### Scenario: Another launch's operation
- **WHEN** a front polls an operation id another launch started
- **THEN** it is answered 404, as an unknown id, and nothing of that operation is shown

#### Scenario: A quick finish
- **WHEN** `finish_worker` is done in 0.3 s in `server` mode
- **THEN** the agent gets its result in the call's one request, with no operation id and no
  poll

#### Scenario: A slow finish
- **WHEN** a worker's git hook holds `finish_worker` for 70 s in `server` mode
- **THEN** the server answers the call within 2 s with an operation id, the front polls it,
  and the agent gets the finish's result, never "did not answer within 50 s"

#### Scenario: A finish past its deadline
- **WHEN** `finish_worker` still runs 120 s after the call
- **THEN** the call ends with "LADO server is still running finish_worker after 120 s; check
  list_agents before calling it again", and the server finishes the worker all the same

#### Scenario: The server restarts during a finish
- **WHEN** the server dies while the front polls a `finish_worker` operation, and a new
  server answers the poll
- **THEN** the call ends with "LADO server restarted during finish_worker; check list_agents
  before calling it again", and no git and no tmux command runs for it again

#### Scenario: A result after 10 minutes
- **WHEN** an operation's id is polled 11 minutes after the operation ended
- **THEN** it is answered 404, as an unknown id

## ADDED Requirements

### Requirement: A worker is finished by one call at a time

The server SHALL refuse a `finish_worker` of a worker whose finish still runs, naming the
worker, and change nothing for it.

#### Scenario: Finish called again while it runs
- **WHEN** a supervisor's `finish_worker` call ended past its deadline and the supervisor
  calls `finish_worker` of the same worker while the first still runs
- **THEN** the second call ends with "finish_worker of <worker> is still running; check
  list_agents", and the first finishes the worker once

### Requirement: No agent CLI gives up on a call LADO still polls

In `server` mode LADO SHALL write, in the config it makes for each agent, a tool timeout of
its own MCP server above the longest deadline of a long tool, for every provider; the
default mode's config SHALL stay as it is.

#### Scenario: A slow finish under Codex
- **WHEN** a Codex supervisor's `finish_worker` takes 90 s in `server` mode
- **THEN** Codex waits for the call's answer and the agent gets the finish's result, not
  Codex's own timeout

#### Scenario: The default mode
- **WHEN** an agent is launched in the default mode
- **THEN** its CLI's config carries no tool timeout for LADO's server
