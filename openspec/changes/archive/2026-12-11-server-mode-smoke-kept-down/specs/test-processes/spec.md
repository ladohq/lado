## ADDED Requirements

### Requirement: A real-CLI test in server mode keeps its server down to its sweep

A smoke or live test in `server` mode SHALL get its `lado server` from one shared fixture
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

### Requirement: A real-CLI test that leaves processes keeps its evidence

A smoke or live test whose teardown sweep kills a process SHALL keep its evidence, the
session's `lado log`, `hooks.log` and `server.log` included, in a folder under the
evidence folder, and SHALL name that folder in its failure; a teardown that kills nothing
SHALL keep nothing.

#### Scenario: A server left after a smoke test
- **WHEN** the sweep of a smoke test kills a `lado server` a hook started
- **THEN** the test fails naming the server and the evidence folder, which holds
  `hooks.log` and `server.log`

#### Scenario: A clean teardown
- **WHEN** every process of a passing smoke test ends within the sweep's wait
- **THEN** no evidence folder is made for it
