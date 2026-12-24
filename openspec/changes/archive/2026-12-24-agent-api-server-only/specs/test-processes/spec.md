## RENAMED Requirements

- FROM: `### Requirement: In server mode each integration test has a server of its own`
- TO: `### Requirement: Each integration test has a server of its own`

- FROM: `### Requirement: A real-CLI test in server mode keeps its server down to its sweep`
- TO: `### Requirement: A real-CLI test keeps its server down to its sweep`

## MODIFIED Requirements

### Requirement: Each integration test has a server of its own

The integration `isolated` fixture SHALL start a real `lado server` on the
test's own `LADO_HOME` before the test, unless the test is marked `own_server`, and SHALL
stop it after killing the test's tmux server and before the leftover check; no server,
port or socket path SHALL be shared between tests.

#### Scenario: A fake agent's hooks reach the test's server
- **WHEN** a test starts a session of the fake agent
- **THEN** its hooks reach the server started for that test, which records them as rows of
  kind `hook` in `agent_requests`, and the server has ended when the test's teardown ends

#### Scenario: A test of the server process itself
- **WHEN** a test marked `own_server` runs
- **THEN** the fixture starts no server for it and the test starts and stops its own

#### Scenario: Two tests in parallel
- **WHEN** two integration tests run at once on two pytest-xdist workers
- **THEN** each has its own server on its own `LADO_HOME`, socket and port

### Requirement: A test keeps a server down by holding its lock

An integration test that needs the server down while agents run SHALL
hold the server's lock for that time (a fixture), never rely on nobody starting it; a test
of the start on demand SHALL hold nothing. The teardown SHALL stop any server of the test's
home, one started on demand included.

#### Scenario: A queue tested with the server down
- **WHEN** a test stops the server and holds its lock while a worker's turn ends
- **THEN** the turn-end hook starts no server and queues its event, and the server started
  after the lock's release applies it once

#### Scenario: A server started by a hook in a test
- **WHEN** a test's agent hook starts the server
- **THEN** that server has ended when the test's teardown ends

### Requirement: A real-CLI test keeps its server down to its sweep

A smoke or live test SHALL get its `lado server` from one shared fixture
which, at its teardown, stops the server and holds its lock until the test's tmux server is
killed and its leftover sweep has ended, so no agent's hook starts a server meanwhile.

#### Scenario: A late hook after the session's stop
- **WHEN** a hook of the test's agent that needs an answer runs after the fixture stopped
  the server and before the sweep ends
- **THEN** it starts no server and queues its event, and the sweep finds no `lado server`

#### Scenario: A server a hook started before the lock was taken
- **WHEN** a hook started a server of the test's home between the session's stop and the
  fixture's teardown
- **THEN** the teardown stops that server too, and the test passes

## REMOVED Requirements

### Requirement: The integration tests run in either Agent API mode

**Reason**: LADO has one Agent API way left; the option `--agent-api` and the variable it set
are gone.
**Migration**: Every integration test runs against a server of its own ("Each
integration test has a server of its own").

### Requirement: A test pinned to one Agent API mode says why

**Reason**: With one Agent API way there is no other mode to skip a test in; the marker
`agent_api` is gone.
**Migration**: A test marked so loses the marker and runs in every run.
