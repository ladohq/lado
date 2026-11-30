# mcp-front-halves Specification

## Purpose
How `lado mcp` divides its work between a front on the agent's side, which holds the
client's stdin and stdout and the answer cache, and the server half and MCP backend that
own LADO's state, and where the agent token is checked.

## Requirements

### Requirement: The MCP front reaches LADO's state only through the server half

`lado mcp`'s front SHALL read the agent's tool set and record the launch's `mcp_ready` only
through `agent_client`, served by the server half `agent_api` in the same process, the same
for every agent, role, kit and provider; the import of `lado.mcp_stdio` SHALL load none of
`lado.state`, `lado.runtime` and `lado.tmux`.

#### Scenario: The front loads no state
- **WHEN** a fresh Python process imports `lado.mcp_stdio`
- **THEN** `lado.state`, `lado.runtime` and `lado.tmux` are not among its loaded modules

#### Scenario: The tool set from the server half
- **WHEN** a worker's `lado mcp` starts
- **THEN** its front keys the answer cache by the tool set the server half gave for the
  worker's row, and answers its `initialize` and `tools/list` from that entry as before

#### Scenario: One process
- **WHEN** any agent's `lado mcp` runs
- **THEN** the server half and the MCP SDK run in that process, and no socket or other
  process is used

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

### Requirement: The MCP front talks to its backend through one interface

The front SHALL pass the client's lines to an MCP backend, opened with the agent's token
and launch, and take the backend's lines back through one interface; the only backend
SHALL be the MCP SDK in a thread of the same process, and what it answers, the cache and
`mcp_ready` SHALL be as the mcp-server-start capability says.

#### Scenario: A tool call through the backend
- **WHEN** an agent calls a LADO tool after its tools came from the cache
- **THEN** the call reaches the SDK through the backend and the agent gets the same result
  as before

#### Scenario: The backend fails
- **WHEN** the SDK fails to load or to serve
- **THEN** `lado mcp` exits with the error and its traceback on stderr, as before

### Requirement: An agent configured by the previous release keeps its LADO tools

The argv and environment with which a provider's config starts `lado mcp` SHALL stay as
the previous release writes them, and an agent of such a config SHALL list and call LADO's
tools through this version's `lado mcp`, with a token or without one.

#### Scenario: An agent launched before the update
- **WHEN** LADO is updated under a running session and an agent's CLI starts `lado mcp` by
  the config the previous release wrote
- **THEN** the agent lists LADO's tools and its tool calls work

#### Scenario: An agent launched before tokens
- **WHEN** such an agent's environment has no agent token
- **THEN** its `lado mcp` serves it, and `hooks.log` has one `no agent token` line for its
  launch
