## MODIFIED Requirements

### Requirement: The MCP front talks to its backend through one interface

The front SHALL pass the client's lines to an MCP backend, opened with the agent's token
and launch, and take the backend's lines back through one interface; the only backend
SHALL be the MCP SDK in a thread of the same process, and what it answers, the cache and
`mcp_ready` SHALL be as the mcp-server-start capability says. In `server` mode the
backend SHALL never be opened: the front relays each request to the server (a nameless
`tools/call` gets its own error), a notification nowhere.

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

#### Scenario: A session start in server mode
- **WHEN** a `server`-mode supervisor calls `start_session`
- **THEN** the call goes to the server as one request and the backend is neither loaded
  nor given the line
