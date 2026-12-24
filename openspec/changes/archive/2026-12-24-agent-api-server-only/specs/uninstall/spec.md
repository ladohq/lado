## ADDED Requirements

### Requirement: The uninstall starts no server while it runs

After it stopped the UI server, `lado uninstall` SHALL hold the server's lock to its end, so
a hook of an agent being stopped starts no server of the home it deletes.

#### Scenario: A session-end hook during the uninstall
- **WHEN** agents run their session-end hook as the uninstall stops their
  session
- **THEN** no `lado server` of this `LADO_HOME` runs after the uninstall, and `LADO_HOME`
  does not exist

## MODIFIED Requirements

### Requirement: The uninstall leaves no socket and no queue of its home

After `lado uninstall`, no socket SHALL be left at its home's Agent API path, also when its
server was killed before, and no queue folder of its agents SHALL be left anywhere. The
uninstall SHALL keep the server down before it stops the sessions, as before.

#### Scenario: A server killed before the uninstall
- **WHEN** a session runs, its server is killed with `kill -9`, and the human
  runs `lado uninstall --yes` in a trial `LADO_HOME`
- **THEN** `/tmp/lado-<uid>/api-<h>.sock` of that home does not exist, nor that home

#### Scenario: Agents that end after the server's stop
- **WHEN** a session's agents run hooks while the uninstall stops them
- **THEN** each hook ends within 1 s, and no `agent-api-queue` folder and no `update.lock`
  of that home exist afterwards

## REMOVED Requirements

### Requirement: No server starts while the uninstall runs

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The uninstall starts no server while it runs", the same rule with its scenarios named without a mode.
