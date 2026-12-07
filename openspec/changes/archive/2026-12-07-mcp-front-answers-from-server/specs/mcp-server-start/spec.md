## MODIFIED Requirements

### Requirement: The LADO MCP server answers its handshake and lists from a cache

In the default mode, until the MCP SDK is loaded, `lado mcp` SHALL answer `initialize` and
the lists of tools, prompts and resources without a cursor from a cache in `LADO_HOME` of
the SDK's own answers, keyed by the server's code, the installed SDK and pydantic, the
agent's tool set and the requested protocol version, else let the SDK answer. In `server`
mode it SHALL keep no cache (agent-api).

#### Scenario: A warm start
- **WHEN** an agent of a tool set starts after another of the same tool set on the same LADO, SDK and protocol version
- **THEN** its `lado mcp` answers `initialize` and `tools/list` before it loads the SDK, with the same content the SDK gave, the instructions naming this agent

#### Scenario: A cold start writes the cache
- **WHEN** the cache has no entry for the key (the first start after an upgrade, or of a new tool set)
- **THEN** the SDK answers as before and the cache holds its answers afterwards

#### Scenario: Another tool set
- **WHEN** a worker starts after only the supervisor has started
- **THEN** the worker's `tools/list` is not answered from the supervisor's entry

#### Scenario: A client without the handshake
- **WHEN** a client's first request is not `initialize`
- **THEN** the SDK answers it and every later request, and nothing is answered from the cache

#### Scenario: Server mode
- **WHEN** an agent launched with `LADO_AGENT_API=server` starts, after another agent of
  the same tool set started in the default mode
- **THEN** its `lado mcp` reads no cache file and writes none

### Requirement: mcp_ready is recorded once per launch

`lado mcp` SHALL record the launch's `mcp_ready` event once, when it answers the first
`tools/list` from the cache or, in `server` mode, with the server's answer, or, without
either, when the SDK lists the tools.

#### Scenario: The first turn waits for the cached list
- **WHEN** an agent with a `hold_first_turn` provider starts and its tools come from the cache
- **THEN** `mcp_ready` with the launch's instance is recorded before its first turn and only once

#### Scenario: The first turn waits for the server's list
- **WHEN** a `server`-mode agent with a `hold_first_turn` provider starts and lists its
  tools twice
- **THEN** `mcp_ready` with the launch's instance is recorded before its first turn and
  only once
