## MODIFIED Requirements

### Requirement: The MCP front reaches LADO's state only through the server half

`lado mcp`'s front SHALL read the agent's tool set and record the launch's `mcp_ready` only
through `agent_client`, served by the server half `agent_api` in the same process in
`inprocess` mode and by `lado server` in `server` mode, the same for every agent, role, kit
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
- **WHEN** any agent's `lado mcp` runs in `inprocess` mode
- **THEN** the server half and the MCP SDK run in that process, and no socket or other
  process is used
