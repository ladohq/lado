## ADDED Requirements

### Requirement: The integration tests run in either Agent API mode

The integration tests SHALL take a pytest option `--agent-api` of `inprocess` (the
default) or `server` and SHALL run every test with `LADO_AGENT_API` set to that mode for
the test and every process it starts.

#### Scenario: The default mode starts no server
- **WHEN** the integration tests run without `--agent-api`
- **THEN** the fixture starts no server and the hooks run their server half in their own
  process, as before

### Requirement: In server mode each integration test has a server of its own

In `server` mode the integration `isolated` fixture SHALL start a real `lado server` on the
test's own `LADO_HOME` before the test, unless the test is marked `own_server`, and SHALL
stop it after killing the test's tmux server and before the leftover check; no server,
port or socket path SHALL be shared between tests.

#### Scenario: A fake agent's hooks reach the test's server
- **WHEN** a test starts a session of the fake agent in a run with `--agent-api server`
- **THEN** its hooks reach the server started for that test, which records them as rows of
  kind `hook` in `agent_requests`, and the server has ended when the test's teardown ends

#### Scenario: A test of the server process itself
- **WHEN** a test marked `own_server` runs with `--agent-api server`
- **THEN** the fixture starts no server for it and the test starts and stops its own

#### Scenario: Two tests in parallel
- **WHEN** two integration tests run at once on two pytest-xdist workers in `server` mode
- **THEN** each has its own server on its own `LADO_HOME`, socket and port

### Requirement: A test pinned to one Agent API mode says why

A test that only means something in one Agent API mode SHALL be marked with that mode and
a reason; in a run of the other mode it SHALL be reported as skipped with the mode and the
reason, never deselected without a word.

#### Scenario: A server-only test in the default run
- **WHEN** a test marked `agent_api("server", reason="a lost answer asked for again")` is
  collected in a run without `--agent-api`
- **THEN** it is reported as skipped with "agent API server only: a lost answer asked for
  again"

#### Scenario: A pin without a reason
- **WHEN** a test is marked `agent_api("server")` with no reason
- **THEN** the run fails at collection, naming the test
