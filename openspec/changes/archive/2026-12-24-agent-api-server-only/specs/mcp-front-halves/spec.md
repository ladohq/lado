## ADDED Requirements

### Requirement: The MCP front reaches LADO's state only through the server

`lado mcp`'s front SHALL read the agent's tool set and record the launch's `mcp_ready` only
through `agent_client`, served by `lado server`, the same for every agent, role, kit and
provider; the import of `lado.mcp_stdio` SHALL load none of `lado.state`,
`lado.runtime` and `lado.tmux`.

#### Scenario: The front loads no state
- **WHEN** a fresh Python process imports `lado.mcp_stdio`
- **THEN** `lado.state`, `lado.runtime` and `lado.tmux` are not among its loaded modules

#### Scenario: The tool set from the server half
- **WHEN** a worker's `lado mcp` starts
- **THEN** its front answers its `initialize` and `tools/list` with the server's answers for
  the tool set of the worker's row

#### Scenario: The server half in the server
- **WHEN** any agent's `lado mcp` runs
- **THEN** the server half and the MCP SDK run in `lado server`, and the front's process loads
  neither

## MODIFIED Requirements

### Requirement: An agent configured by the previous release keeps its LADO tools

The argv and environment with which a provider's config starts `lado mcp` SHALL stay as
the previous release writes them, and an agent of such a config launched with the Agent
API's address SHALL list and call LADO's tools through this version's `lado mcp`.

#### Scenario: An agent launched before the update
- **WHEN** LADO is updated under a running session and an agent's CLI, launched with
  `LADO_AGENT_API_ADDRESS`, starts `lado mcp` by the config the previous release wrote
- **THEN** the agent lists LADO's tools and its tool calls work

#### Scenario: An agent launched before tokens
- **WHEN** such an agent's environment has no agent token, nor the Agent API's address
- **THEN** its `lado mcp` answers with the restart notice of an older LADO's launch and serves no
  tool

### Requirement: The MCP front ends when its client's input ends

When its client's input ends, `lado mcp` SHALL end its process with code 0 at once, in every
state of the front: it SHALL not wait for a request to the server, a read or write of
LADO's state, or a tool call in progress. Only a line it is writing to the client, for at
most 1 s, SHALL be completed first.

#### Scenario: The agent exits while the SDK loads
- **WHEN** the CLI closes the input of its `lado mcp` after the handshake was answered and while
  the front waits for the server's answer to `tools/list`
- **THEN** the process ends at once with code 0

#### Scenario: The agent exits during a tool call
- **WHEN** the CLI closes the input while a LADO tool call is still running
- **THEN** the process ends at once with code 0, and the call gets no answer

#### Scenario: A read of state waits
- **WHEN** the input ends while the front waits for its tool set from the server half
- **THEN** the process ends at once with code 0

#### Scenario: A client that keeps its input open
- **WHEN** a client sends requests and keeps its input open
- **THEN** it gets every answer as before, from the server

#### Scenario: A client that stopped reading
- **WHEN** a client keeps the front's output unread until a write to it blocks, then
  closes the front's input
- **THEN** the process ends with code 0 within 2 s

## REMOVED Requirements

### Requirement: The MCP front talks to its backend through one interface

**Reason**: The MCP backend in the front's own process (the MCP SDK in a thread) is gone
with the mode that used it; the front opens no backend.
**Migration**: agent-api's "The front loads no MCP SDK": the front relays each
request to the server, a notification nowhere.

### Requirement: The MCP front reaches LADO's state only through the server half

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The MCP front reaches LADO's state only through the server", the same rule with its scenarios named without a mode.
