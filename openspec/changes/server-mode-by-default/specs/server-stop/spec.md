## MODIFIED Requirements

### Requirement: lado server stop refuses while sessions need the server

Without `--force`, `lado server stop` SHALL stop nothing and exit 1 while a session of its
`LADO_HOME` that is not stopped was started in `server` mode (its passes run in the server),
naming those sessions as started in server mode, `lado stop --all` and
`lado server stop --force`. Sessions of `inprocess` mode, stopped sessions and a `lado.db`
it cannot read SHALL NOT refuse it.

#### Scenario: A server-mode session runs
- **WHEN** session `s` runs, started without `LADO_AGENT_API`, and the human runs
  `lado server stop`
- **THEN** it exits 1 naming `s` as started in server mode, `lado stop --all` and
  `lado server stop --force`, names no `LADO_AGENT_API=server`, and the server still runs
  with the same pid

#### Scenario: Only default-mode sessions run
- **WHEN** session `s` runs in `inprocess` mode and the human runs `lado server stop`
- **THEN** the server is stopped as before, exit 0, and `s` still runs

#### Scenario: After lado stop --all
- **WHEN** the human runs `lado stop --all`, then `lado server stop`
- **THEN** the server is stopped, exit 0

#### Scenario: A server still starting
- **WHEN** a server-mode session runs and its agent's hook has started the server, which
  has not written `server.json` yet, and the human runs `lado server stop`
- **THEN** it is refused as with a running server, and nothing is stopped
