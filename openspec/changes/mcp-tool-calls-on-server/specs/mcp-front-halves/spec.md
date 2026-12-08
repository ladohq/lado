## MODIFIED Requirements

### Requirement: The MCP front reaches LADO's state only through the server half

`lado mcp`'s front SHALL read the agent's tool set and record the launch's `mcp_ready` only
through `agent_client`, served by the server half `agent_api` in the same process in the
default mode and by `lado server` in `server` mode, the same for every agent, role, kit
and provider; the import of `lado.mcp_stdio` SHALL load none of `lado.state`,
`lado.runtime` and `lado.tmux`.

#### Scenario: The front loads no state
- **WHEN** a fresh Python process imports `lado.mcp_stdio`
- **THEN** `lado.state`, `lado.runtime` and `lado.tmux` are not among its loaded modules

#### Scenario: The tool set from the server half
- **WHEN** a worker's `lado mcp` starts
- **THEN** its front keys the answer cache by the tool set the server half gave for the
  worker's row, and answers its `initialize` and `tools/list` from that entry as before

#### Scenario: One process
- **WHEN** any agent's `lado mcp` runs in the default mode
- **THEN** the server half and the MCP SDK run in that process, and no socket or other
  process is used

### Requirement: The MCP front talks to its backend through one interface

The front SHALL pass the client's lines to an MCP backend, opened with the agent's token
and launch, and take the backend's lines back through one interface; the only backend
SHALL be the MCP SDK in a thread of the same process, and what it answers, the cache and
`mcp_ready` SHALL be as the mcp-server-start capability says. In `server` mode the
backend SHALL get only the lines the front neither relays to the server nor sends to it as
a tool call.

#### Scenario: A tool call through the backend
- **WHEN** an agent calls a LADO tool after its tools came from the cache
- **THEN** the call reaches the SDK through the backend and the agent gets the same result
  as before

#### Scenario: The backend fails
- **WHEN** the SDK fails to load or to serve
- **THEN** `lado mcp` exits with the error and its traceback on stderr, as before

#### Scenario: A simple tool in server mode
- **WHEN** a `server`-mode agent calls `read_artifact`
- **THEN** the call goes to the server as one request and the backend is neither loaded
  nor given the line
