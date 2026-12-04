## ADDED Requirements

### Requirement: A test keeps a server down by holding its lock

An integration test that needs the server down while agents run in `server` mode SHALL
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
