## MODIFIED Requirements

### Requirement: The SDK serves every other request as before

In the default mode `lado mcp` SHALL pass every message it does not answer from the cache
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
