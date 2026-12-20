## MODIFIED Requirements

### Requirement: The LADO MCP server answers its handshake and lists from a cache

In `inprocess` mode, until the MCP SDK is loaded, `lado mcp` SHALL answer `initialize` and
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
  the same tool set started in `inprocess` mode
- **THEN** its `lado mcp` reads no cache file and writes none

### Requirement: The SDK serves every other request as before

In `inprocess` mode `lado mcp` SHALL pass every message it does not answer from the cache
to the MCP SDK in the order the client sent it, after replaying the client's `initialize`,
and SHALL drop the SDK's answer to a request it already answered; tools, their results and
errors SHALL be the SDK's as before. In `server` mode the server's SDK makes the answers
and the results of the tools it runs (agent-api).

#### Scenario: A tool call right after the list
- **WHEN** a client calls a tool before the SDK has loaded
- **THEN** the call waits for the SDK and gets the same result as without the cache, and the client gets exactly one answer to `initialize`

#### Scenario: The SDK cannot load
- **WHEN** the SDK's import fails after the front answered from the cache
- **THEN** `lado mcp` exits with an error and the traceback on stderr, as without the cache
