# mcp-front-halves Specification

## Purpose
How `lado mcp` divides its work between a front on the agent's side, which holds the
client's stdin and stdout, and the server half that owns LADO's state, and where the agent
token is checked. The server half and LADO's MCP SDK run in `lado server`, which owns the
tool list; the front keeps no cache and never loads the SDK.

## Requirements

### Requirement: The MCP server half checks the token before it reads any state

Every call of the server half for `lado mcp` SHALL check the agent token against the
session, agent and launch it names before it reads or writes any state; a refused token
SHALL be logged to `hooks.log` and the error journal (`mcp:token`) without its text, and
the call SHALL read and change nothing. At its start `lado mcp` SHALL ask the server half
before it answers anything, and on a refusal SHALL exit as the agent-token capability says.

#### Scenario: A wrong token at the start
- **WHEN** `lado mcp` starts with a token of another launch
- **THEN** it exits with `lado mcp: the agent's token is refused: another launch` before it
  answers `initialize`, and `hooks.log` and the error journal have the refusal

#### Scenario: A wrong token reads no row
- **WHEN** the server half is asked for a tool set or `mcp_ready` with a token of another
  launch
- **THEN** it reads no agent row, records no event, and logs the refusal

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
