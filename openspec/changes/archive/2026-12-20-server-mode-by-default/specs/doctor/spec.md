## MODIFIED Requirements

### Requirement: lado doctor shows the LADO server

`lado doctor` SHALL have a check `LADO server` after `LADO's folder`: whether the server of
its `LADO_HOME` runs, and whether its Agent API answers a request on its socket within 2 s.
In `server` mode, the default, it SHALL be `ok` when both hold, `FAIL` when the server runs
but its Agent API does not answer or when it does not run while sessions started in
`server` mode run, and `info` when it does not run and no such session runs; in `inprocess`
mode `info`. doctor SHALL start no server.

#### Scenario: Server mode, all well
- **WHEN** `LADO_AGENT_API` is unset and the server runs with its socket answering
- **THEN** doctor prints `[ok  ] LADO server: running at <url> (pid <n>), its Agent API
  answers`

#### Scenario: Server mode, no server
- **WHEN** `LADO_AGENT_API` is unset, a session started in `server` mode runs, and no server
  runs
- **THEN** doctor prints `[FAIL] LADO server: not running; agents in server mode need it`
  with the hint `an agent's hook or lado start starts it; by hand: lado ui`, exits 1, and
  no server runs afterwards

#### Scenario: Server mode, no server and no session
- **WHEN** `LADO_AGENT_API` is unset, no session runs, and no server runs
- **THEN** doctor prints `[info] LADO server: not running (a session's start starts it)`,
  its exit status is that of the other checks, and no server runs afterwards

#### Scenario: Server mode, the socket does not answer
- **WHEN** `LADO_AGENT_API=server`, the server runs, and nothing answers at its socket
- **THEN** doctor prints `[FAIL] LADO server: running (pid <n>), but its Agent API does not
  answer at <path>: <why>`

#### Scenario: The default mode
- **WHEN** `LADO_AGENT_API=inprocess`
- **THEN** doctor prints `[info] LADO server: running at <url> (pid <n>), its Agent API
  answers` or `[info] LADO server: not running (lado ui starts it)`, and its exit status is
  that of the other checks
