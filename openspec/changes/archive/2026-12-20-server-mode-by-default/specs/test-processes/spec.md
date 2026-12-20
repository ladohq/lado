## MODIFIED Requirements

### Requirement: The integration tests run in either Agent API mode

The integration tests SHALL take a pytest option `--agent-api` of `server` (the default,
as LADO's own) or `inprocess` and SHALL run every test with `LADO_AGENT_API` set to that
mode for the test and every process it starts, `inprocess` written out too.

#### Scenario: The default mode starts no server
- **WHEN** the integration tests run with `--agent-api inprocess`
- **THEN** the fixture starts no server, every test has `LADO_AGENT_API=inprocess`, and the
  hooks run their server half in their own process, as before

#### Scenario: Without the option
- **WHEN** the integration tests run without `--agent-api`
- **THEN** they run in `server` mode, each test with a server of its own
