# agent-hook-halves Specification

## Purpose
How `lado hook` divides its work between a client half on the agent's side (the CLI's
event, a read-only agent's fingerprint, the print) and a server half that owns LADO's
state, and which hook arguments carry what the client needs.

## Requirements

### Requirement: The hook has a client half and a server half

`lado hook` SHALL run in its one process as a client half (stdin, a read-only agent's
fingerprint, the print) and a server half, `agent_api` (token, launch, event, state, the
answer), the same for every agent, role, kit and provider. The client SHALL reach the
server only through `agent_client`, whose import SHALL load none of `lado.state`,
`lado.runtime` and `lado.tmux`.

#### Scenario: The client loads no state
- **WHEN** a fresh Python process imports `lado.agent_client`
- **THEN** `lado.state`, `lado.runtime` and `lado.tmux` are not among its loaded modules

#### Scenario: One process
- **WHEN** a CLI runs `lado hook` for any event
- **THEN** the server half runs in that process, and no socket or other process is used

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
`--read-only <cwd> <repo>`, with the agent's working folder and the session's repository,
and `--limit <seconds>` when the CLI limits that hook (`Provider.hook_limit`). Every other
hook argv SHALL stay as it was. The arguments SHALL reach the hook unchanged on every
provider, through its hook config or its plugin's options.

#### Scenario: A read-only agent's turn start
- **WHEN** a read-only agent is launched on Claude Code
- **THEN** its `UserPromptSubmit` hook command ends with `--read-only <its cwd> <the
  session's repo> --limit <the hook's limit>`

#### Scenario: A CLI without a limit
- **WHEN** a read-only agent is launched on Kilo or OpenCode
- **THEN** the argv of its `chat.message` and `session.idle` hooks has `--read-only` and no
  `--limit`

#### Scenario: Other hooks unchanged
- **WHEN** a normal agent is launched on any provider, or a read-only agent's hook of
  another event is written
- **THEN** its hook argv is `lado hook <event> --session <s> --agent <a> --instance <i>`
  as before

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
provider's limit for the hook. An agent launched before the update SHALL keep working until
its next launch, which writes the new argv.

#### Scenario: An agent launched by the previous version
- **WHEN** a read-only agent's hooks have no `--read-only` and its turn makes a commit
- **THEN** the server half takes the fingerprints, and the commit reaches its lead

#### Scenario: The restart writes the new argv
- **WHEN** a session of agents launched by the previous version is stopped and started
- **THEN** each read-only agent's turn hooks carry `--read-only`
