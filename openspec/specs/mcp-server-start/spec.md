# mcp-server-start Specification

## Purpose
How the LADO MCP server of an agent's launch starts: its front relays the handshake and
the lists of tools, prompts and resources to `lado server`, whose SDK answers them, and
records once per launch that the agent listed LADO's tools.

## Requirements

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
