## ADDED Requirements

### Requirement: A hook has a client half and a server half

A hook SHALL run as a client half (stdin, a read-only agent's fingerprint, the print) and a
server half, `agent_api` (token, launch, event, state, the answer), for every agent and
provider. The client SHALL reach the server only through `agent_client`, which SHALL load
none of `lado.state`, `lado.runtime` and `lado.tmux`. The server half SHALL run in `lado
server`, reached through the Agent API's socket.

#### Scenario: The client loads no state
- **WHEN** a fresh Python process imports `lado.agent_client`
- **THEN** `lado.state`, `lado.runtime` and `lado.tmux` are not among its loaded modules

#### Scenario: The server half in the server
- **WHEN** a CLI runs a hook for any event
- **THEN** the server half runs in `lado server`, never in the hook's process

#### Scenario: Through the server
- **WHEN** a CLI runs a hook
- **THEN** the hook's process sends the event and its confirmation to `lado server` over the
  socket, prints the server's answer, and loads none of `lado.state`, `lado.runtime` and
  `lado.tmux`

## MODIFIED Requirements

### Requirement: The server half checks the token before it reads any state

The server half SHALL check the agent token of the hook's environment against the session,
agent and launch of the hook's arguments before it reads the agent's row or any other
state, and SHALL do nothing more for a refused token, an earlier launch of the agent or a
missing `lado.db`; the hook SHALL then print nothing and exit 0. A hook without a token (an
agent launched by an earlier LADO) SHALL end as the agent-token capability says.

#### Scenario: A wrong token
- **WHEN** a hook runs with a token of another launch
- **THEN** the server half reads no agent row, changes nothing, the hook prints nothing and
  exits 0, and the refusal is logged as before

#### Scenario: An earlier launch
- **WHEN** a hook of an agent's earlier launch runs, its own token valid, after the agent
  was launched again
- **THEN** nothing is changed and the hook exits 0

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
- **WHEN** the hook's time is measured, median of 20 runs, through `lado.hook_entry` and
  through `lado.cli`
- **THEN** it is not slower through `lado.hook_entry`

### Requirement: A hook event's effects are committed in one transaction

The server half SHALL apply each hook event's effects on `lado.db` in one transaction, and
SHALL run its effects outside `lado.db` (typing into the agent's window,
writing or removing the agent's files) only after that transaction committed. A process
that dies before the commit SHALL leave `lado.db` as it was before the event; an error the
server half catches SHALL keep what the event did before it, logged and journaled.

#### Scenario: The process dies in the middle
- **WHEN** the process running a turn-end hook's server half dies after it set the agent
  idle and took its queue, before the end of the event
- **THEN** the agent's status and queue are as before the hook, and nothing was typed into
  its window

#### Scenario: An error in the middle
- **WHEN** a turn-end hook's server half raises an error after it handed the queue over and
  before the end of the event
- **THEN** the agent is idle, the messages handed over are typed in by the sweep, and
  `hooks.log` and the error journal have the error

#### Scenario: Typing after the commit
- **WHEN** a turn-end hook hands an agent's queue over by typing it in
- **THEN** the text is typed after the transaction that took the queue committed

## REMOVED Requirements

### Requirement: The hook has a client half and a server half

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "A hook has a client half and a server half", the same rule with its scenarios named without a mode.
