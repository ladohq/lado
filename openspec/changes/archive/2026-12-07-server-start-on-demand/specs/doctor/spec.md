## ADDED Requirements

### Requirement: lado doctor shows the LADO server

`lado doctor` SHALL have a check `LADO server` after `LADO's folder`: whether the server of
its `LADO_HOME` runs, and whether its Agent API answers a request on its socket within 2 s.
In `server` mode it SHALL be `ok` when both hold and `FAIL` otherwise; in the default mode
`info`. doctor SHALL start no server.

#### Scenario: Server mode, all well
- **WHEN** `LADO_AGENT_API=server` and the server runs with its socket answering
- **THEN** doctor prints `[ok  ] LADO server: running at <url> (pid <n>), its Agent API
  answers`

#### Scenario: Server mode, no server
- **WHEN** `LADO_AGENT_API=server` and no server runs
- **THEN** doctor prints `[FAIL] LADO server: not running; agents in server mode
  (LADO_AGENT_API=server) need it` with the hint `an agent's hook or lado start starts it;
  by hand: lado ui`, exits 1, and no server runs afterwards

#### Scenario: Server mode, the socket does not answer
- **WHEN** `LADO_AGENT_API=server`, the server runs, and nothing answers at its socket
- **THEN** doctor prints `[FAIL] LADO server: running (pid <n>), but its Agent API does not
  answer at <path>: <why>`

#### Scenario: The default mode
- **WHEN** `LADO_AGENT_API` is unset
- **THEN** doctor prints `[info] LADO server: running at <url> (pid <n>), its Agent API
  answers` or `[info] LADO server: not running (lado ui starts it)`, and its exit status is
  that of the other checks
