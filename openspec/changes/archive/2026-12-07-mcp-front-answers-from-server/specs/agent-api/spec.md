## MODIFIED Requirements

### Requirement: The server owns the tool set and the tool list

The server SHALL give a front its agent's tool set and its answers to the MCP protocol's
housekeeping (`initialize`, `server/discover`, `ping`, the lists, `subscriptions/listen`),
one request each, made with the server's MCP SDK for that tool set and the client's protocol
version; the front SHALL keep no cache of them on disk. A front that cannot reach the
server at its start SHALL retry within 10 s and then exit with the error on stderr, before
it answers `initialize`.

#### Scenario: The list comes from the server
- **WHEN** a worker's `lado mcp` starts and the CLI asks `tools/list`
- **THEN** the front answers with the list the server gave for the worker's tool set, and
  nothing is written to a cache folder

#### Scenario: No server at the start
- **WHEN** a `lado mcp` starts while the server stays unreachable
- **THEN** it exits within about 10 s with "LADO server is unreachable" on stderr, and the
  agent's session-start hook ends as with no MCP ready

#### Scenario: A client of the 2026-07-28 protocol
- **WHEN** a CLI opens with `server/discover` carrying version 2026-07-28, then
  `subscriptions/listen` and `tools/list`
- **THEN** the front answers each with the server's answer for that version, the listen
  request gets its acknowledgment and stays open, and `mcp_ready` is recorded once, without
  the MCP SDK loaded in the front

#### Scenario: A handshake client
- **WHEN** a CLI opens with `initialize` of version 2025-06-18, then `tools/list`
- **THEN** both answers are the server's for that version, the instructions naming the
  agent, and they equal what the in-process SDK answers to the same requests

#### Scenario: The server goes away later
- **WHEN** the server is unreachable for over 10 s when the CLI asks `tools/list` again
- **THEN** that request gets an error answer "LADO server is unreachable", and `lado mcp`
  keeps running and serves the next request once the server is back

## ADDED Requirements

### Requirement: A server-mode front loads no MCP SDK for the protocol's housekeeping

In `server` mode `lado mcp` SHALL not import the MCP SDK while it only relays the
protocol's housekeeping; it SHALL load the SDK in its own process on the first request it
does not relay, replay a handshake client's `initialize` to it first without passing on the
SDK's answer to it, and SHALL pass that and every later such request to the SDK as before.
It SHALL neither read nor write `LADO_HOME/mcp-cache/`.

#### Scenario: Started and listed
- **WHEN** a `server`-mode agent's CLI has its handshake and tool list answered
- **THEN** no module of the MCP SDK is loaded in its `lado mcp`, and `LADO_HOME` has no
  `mcp-cache` folder

#### Scenario: The first tool call
- **WHEN** that agent then calls `list_agents`
- **THEN** the SDK loads, the call gets the same result as in the default mode, and the
  client gets exactly one answer to its `initialize`

#### Scenario: The default mode
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its `lado mcp` answers from its cache and its SDK as before, and the route of the
  server's answers gets no request
