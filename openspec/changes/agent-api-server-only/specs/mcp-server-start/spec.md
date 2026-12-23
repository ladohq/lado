## MODIFIED Requirements

### Requirement: mcp_ready is recorded once per launch

`lado mcp` SHALL record the launch's `mcp_ready` event once, when it answers the first
`tools/list` with the server's answer.

#### Scenario: The first turn waits for the cached list
- **WHEN** an agent with a `hold_first_turn` provider starts after another of the same tool set
- **THEN** its tools come from the server, no cache file is read or written, and `mcp_ready` with
  the launch's instance is recorded before its first turn and only once

#### Scenario: The first turn waits for the server's list
- **WHEN** an agent with a `hold_first_turn` provider starts and lists its
  tools twice
- **THEN** `mcp_ready` with the launch's instance is recorded before its first turn and
  only once

## REMOVED Requirements

### Requirement: The LADO MCP server answers its handshake and lists from a cache

**Reason**: The answer cache served only the mode that ran the MCP SDK in the front's own
process, which is gone; the server answers the handshake and the lists.
**Migration**: agent-api's "The server owns the tool set and the tool list" and "A
server-mode front loads no MCP SDK".

### Requirement: The SDK serves every other request as before

**Reason**: The front no longer runs the MCP SDK; every request goes to the server.
**Migration**: agent-api's "A server-mode front loads no MCP SDK".

### Requirement: A cached answer the SDK contradicts is journaled

**Reason**: There is no answer cache left to contradict.
**Migration**: None; `LADO_HOME/mcp-cache/` is neither read nor written.
