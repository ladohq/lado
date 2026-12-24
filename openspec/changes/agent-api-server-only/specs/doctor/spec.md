## ADDED Requirements

### Requirement: lado doctor checks the LADO server

`lado doctor` SHALL have a check `LADO server` after `LADO's folder`: whether the server of
its `LADO_HOME` runs, and whether its Agent API answers a request on its socket within 2 s.
It SHALL be `ok` when both hold (`WARN` for a server of another LADO version), `FAIL` when the server runs but its Agent API does not
answer or when it does not run while sessions run, and `info` when it does not run and no
session runs. doctor SHALL start no server and name no Agent API mode.

#### Scenario: All well
- **WHEN** the server runs with its socket answering
- **THEN** doctor prints `[ok  ] LADO server: running at <url> (pid <n>), its Agent API
  answers`

#### Scenario: A server of another version
- **WHEN** the server runs with its socket answering, and its `server.json` names another
  version than doctor's
- **THEN** doctor prints `[warn] LADO server: running at <url> (pid <n>), its Agent API
  answers, but it is version <old>, not this LADO's <new>` with the hint `lado start or lado
  attach restarts it; by hand: lado server stop --force`

#### Scenario: No server
- **WHEN** a session runs, and no server runs
- **THEN** doctor prints `[FAIL] LADO server: not running; the running sessions' agents need it`
  with the hint `an agent's hook or lado start starts it; by hand: lado ui`, exits 1, and
  no server runs afterwards

#### Scenario: No server and no session
- **WHEN** no session runs, and no server runs
- **THEN** doctor prints `[info] LADO server: not running (a session's start starts it)`,
  its exit status is that of the other checks, and no server runs afterwards

#### Scenario: The socket does not answer
- **WHEN** the server runs, and nothing answers at its socket
- **THEN** doctor prints `[FAIL] LADO server: running (pid <n>), but its Agent API does not
  answer at <path>: <why>`

#### Scenario: A session an earlier LADO recorded
- **WHEN** a session an earlier LADO recorded in another Agent API mode runs, and the server runs
  with its socket answering
- **THEN** doctor prints the `ok` line above, and names no Agent API mode

## REMOVED Requirements

### Requirement: lado doctor shows the LADO server

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "lado doctor checks the LADO server", the same rule with its scenarios named without a mode.
