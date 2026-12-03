# agent-hook-halves Specification

## Purpose
How `lado hook` divides its work between a client half on the agent's side (the CLI's
event, a read-only agent's fingerprint, the print) and a server half that owns LADO's
state, and which hook arguments carry what the client needs.

## Requirements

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

### Requirement: The server half checks the token before it reads any state

The server half SHALL check the agent token of the hook's environment against the session,
agent and launch of the hook's arguments before it reads the agent's row or any other
state, and SHALL do nothing more for a refused token, an earlier launch of the agent or a
missing `lado.db`; the hook SHALL then print nothing and exit 0. A hook without a token (an
agent launched by an earlier LADO) SHALL go on as the agent-token capability says.

#### Scenario: A wrong token
- **WHEN** a hook runs with a token of another launch
- **THEN** the server half reads no agent row, changes nothing, the hook prints nothing and
  exits 0, and the refusal is logged as before

#### Scenario: An earlier launch
- **WHEN** a hook of an agent's earlier launch runs, its own token valid, after the agent
  was launched again
- **THEN** nothing is changed and the hook exits 0

### Requirement: A printed answer is confirmed after the print

The server half SHALL mark the messages an answer handed over as printed only after the
client half printed it and said so. A failure of the client half SHALL be logged to
`hooks.log` and the error journal as a hook's error, and the messages the hook handed over
SHALL wait to be typed in.

#### Scenario: Marked after the print
- **WHEN** a turn-end hook's answer hands over a message and is printed
- **THEN** the message is marked printed after the print, never before it

#### Scenario: A print that fails
- **WHEN** printing the answer fails
- **THEN** the failure is in `hooks.log` and the error journal, the hook exits 0, and the
  messages it handed over wait to be typed in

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

### Requirement: The client takes the read-only fingerprint before it calls the server

A hook with `--read-only` SHALL take the git fingerprint of its arguments' folder and
repository in the client half, before it calls the server half, within the time the CLI
gives the hook (`--limit` from the hook's start, less LADO's reserves), and SHALL hand the
fingerprint, or why it failed, to the server half, which SHALL take none of its own. A
failure SHALL be told as a failed repository check in the same words as before.

#### Scenario: The fingerprint from the client
- **WHEN** a read-only agent's turn ends and its hook has `--read-only`
- **THEN** the fingerprint is taken once, by the client half, before the server half runs,
  and a commit made in the turn reaches the agent's lead as before

#### Scenario: A fingerprint that fails in the client
- **WHEN** git fails or runs out of time in the client half's fingerprint
- **THEN** the server half tells the repository check failed with that reason, once per
  launch, and the hook goes on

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

### Requirement: A hook event's effects are committed in one transaction

The server half SHALL apply each hook event's effects on `lado.db` in one transaction, in
both modes, and SHALL run its effects outside `lado.db` (typing into the agent's window,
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

### Requirement: A hook event's waits run outside its transaction

A wait a hook event needs (LADO's MCP tools at a session's start, a read-only agent's
fingerprint the server half takes itself) SHALL run before the event's transaction opens,
never inside it, so that no wait holds `lado.db`'s write lock.

#### Scenario: Another session during a session's start
- **WHEN** a Claude Code agent's session-start hook waits for its `lado mcp`, and a hook of
  another session's agent runs meanwhile
- **THEN** the other hook is not held by the first one's wait
