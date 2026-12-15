## ADDED Requirements

### Requirement: The uninstall leaves no socket and no queue of its home

After `lado uninstall`, no socket SHALL be left at its home's Agent API path, also when its
server was killed before, and no queue folder of its agents SHALL be left anywhere. The
uninstall SHALL keep the server down before it stops the sessions, as before.

#### Scenario: A server killed before the uninstall
- **WHEN** a server-mode session runs, its server is killed with `kill -9`, and the human
  runs `lado uninstall --yes` in a trial `LADO_HOME`
- **THEN** `/tmp/lado-<uid>/api-<h>.sock` of that home does not exist, nor that home

#### Scenario: Agents that end after the server's stop
- **WHEN** a server-mode session's agents run hooks while the uninstall stops them
- **THEN** each hook ends within 1 s, and no `agent-api-queue` folder and no `update.lock`
  of that home exist afterwards
