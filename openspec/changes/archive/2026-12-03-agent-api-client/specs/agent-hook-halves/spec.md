## ADDED Requirements

### Requirement: The hook starts through a light entry

LADO SHALL write every hook argv to run `lado.hook_entry` with LADO's Python
(`interpreter.run_module`), never `lado.cli`; the entry SHALL import `lado.agent_client` and
the standard library only, and a fresh process that imports it SHALL have none of the MCP
SDK, `lado.cli`, `lado.state`, `lado.runtime` and `lado.tmux` loaded. Each hook argv SHALL
carry the event's class (`--class`) and, when the CLI limits the hook
(`Provider.hook_limit`), its limit (`--limit <seconds>`).

#### Scenario: The entry's imports
- **WHEN** a fresh Python process imports `lado.hook_entry`
- **THEN** none of the MCP SDK, `lado.cli`, `lado.state`, `lado.runtime` and `lado.tmux` is
  among its loaded modules

#### Scenario: A normal agent's hook
- **WHEN** a normal agent is launched on Codex
- **THEN** its `Stop` hook command runs `lado.hook_entry Stop --session <s> --agent <a>
  --instance <i> --class needs_answer --limit 60`

#### Scenario: A CLI without a limit
- **WHEN** an agent is launched on Kilo or OpenCode
- **THEN** its hooks' argv has `--class` and no `--limit`, and the plugin runs it as given

#### Scenario: Faster than through the CLI
- **WHEN** the hook's time is measured in `inprocess` mode, median of 20 runs, before and
  after the change
- **THEN** it is not slower than through `lado.cli`

## MODIFIED Requirements

### Requirement: The hook has a client half and a server half

A hook SHALL run as a client half (stdin, a read-only agent's fingerprint, the print) and a
server half, `agent_api` (token, launch, event, state, the answer), for every agent and
provider. The client SHALL reach the server only through `agent_client`, which SHALL load
none of `lado.state`, `lado.runtime` and `lado.tmux`. Both halves SHALL run in the hook's
process in `inprocess` mode; in `server` mode the server half SHALL run in `lado server`,
reached through the Agent API's socket.

#### Scenario: The client loads no state
- **WHEN** a fresh Python process imports `lado.agent_client`
- **THEN** `lado.state`, `lado.runtime` and `lado.tmux` are not among its loaded modules

#### Scenario: One process
- **WHEN** a CLI runs a hook for any event in `inprocess` mode
- **THEN** the server half runs in that process, and no socket or other process is used

#### Scenario: Through the server
- **WHEN** a CLI runs a hook in `server` mode
- **THEN** the hook's process sends the event and its confirmation to `lado server` over the
  socket, prints the server's answer, and loads none of `lado.state`, `lado.runtime` and
  `lado.tmux`

### Requirement: A read-only agent's turn hooks carry what its fingerprint needs

For a read-only agent, LADO SHALL write into the hook argv of each native event whose
neutral event is the turn's start (`PROMPT_SUBMIT`) or end (`TURN_END`) the argument
`--read-only <cwd> <repo>`, with the agent's working folder and the session's repository.
No other hook argv SHALL carry it. The arguments SHALL reach the hook unchanged on every
provider, through its hook config or its plugin's options.

#### Scenario: A read-only agent's turn start
- **WHEN** a read-only agent is launched on Claude Code
- **THEN** its `UserPromptSubmit` hook command has `--limit <the hook's limit>` and ends
  with `--read-only <its cwd> <the session's repo>`

#### Scenario: A CLI without a limit
- **WHEN** a read-only agent is launched on Kilo or OpenCode
- **THEN** the argv of its `chat.message` and `session.idle` hooks has `--read-only` and no
  `--limit`

#### Scenario: Other hooks unchanged
- **WHEN** a normal agent is launched on any provider, or a read-only agent's hook of
  another event is written
- **THEN** its hook argv has no `--read-only`

### Requirement: A hook of the previous argv keeps working

A hook whose argv has no `--read-only` SHALL work as before the split: for a read-only
agent the server half SHALL take the fingerprint itself, from the agent's row, within the
provider's limit for the hook. A hook argv of the previous shape, `lado.cli hook <event>`
without `--class`, SHALL run the same client through `lado.cli`. An agent launched before
the update SHALL keep working until its next launch, which writes the new argv.

#### Scenario: An agent launched by the previous version
- **WHEN** a read-only agent's hooks have no `--read-only` and its turn makes a commit
- **THEN** the server half takes the fingerprints, and the commit reaches its lead

#### Scenario: The restart writes the new argv
- **WHEN** a session of agents launched by the previous version is stopped and started
- **THEN** each agent's hooks run `lado.hook_entry` with `--class`, and each read-only
  agent's turn hooks carry `--read-only`

#### Scenario: The argv through lado.cli
- **WHEN** an agent launched before the update runs `lado.cli hook Stop --session <s>
  --agent <a> --instance <i>`
- **THEN** its turn's end is handled and its queue handed over as before, and the hook exits
  0
