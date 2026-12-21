# kit-mcp-tools Specification

## Purpose
The MCP servers a kit gives an agent reach its model as tools it can call from the first turn, whatever the agent CLI's own way of loading MCP tools.

## Requirements

### Requirement: A Claude Code agent is offered its kit's MCP tools from the first turn

LADO SHALL mark every MCP server it gives a Claude Code agent, a kit's as its own, to have
its tools loaded up front (`alwaysLoad`), so that a Claude Code that defers MCP tools
behind its tool search still offers the kit's tools to the model from the first turn. The
repository's own `.mcp.json` and the other providers' configs SHALL stay as they are.

#### Scenario: A kit's server on Claude Code 2.1.346 or later
- **WHEN** an agent of Claude Code 2.1.346 or later has a kit's MCP server whose tool is
  `ask`, connected before its first turn
- **THEN** the model's first request offers `mcp__<server>__ask` itself, not only its name
  behind the tool search

#### Scenario: A kit's server that connects late
- **WHEN** a kit's MCP server connects after the agent's first turn has started
- **THEN** its tools stay named in the agent's list of deferred tools and the agent loads
  them through the tool search; LADO does not wait for that server

#### Scenario: The repository's own servers
- **WHEN** the repository has a `.mcp.json` with a server of its own
- **THEN** LADO writes nothing to that file, and Claude Code loads that server as it
  decides

#### Scenario: Another provider
- **WHEN** an agent of Codex, Kilo or OpenCode has a kit's MCP server
- **THEN** its config is the same as before
