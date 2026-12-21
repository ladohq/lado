# turn-end-hand-over Specification

## Purpose
How an agent's queue is handed over at the end of its turn (docs/design/agents.md):
the hook makes the agent idle and takes its queue in one transaction, so the session loop's
sweep never sees the agent idle with that queue and never types the hook's batch in.

## Requirements

### Requirement: A turn's end takes the queue in the transaction that makes the agent idle

At a turn's end, and at every other switch of an agent to idle or background by its hook,
LADO SHALL set the status and take the agent's pending queue in one write transaction,
by the channel the hook delivers through (`hook_output` when the provider can carry the
queue on in the turn-end hook's output and its CLI does not ignore that output, else
`typed`). With an empty queue the transaction
SHALL leave the agent idle or background, with its `status` event, as before.

#### Scenario: A turn's end with nothing queued
- **WHEN** an agent ends its turn with no message pending
- **THEN** it is idle, a `status` event records it, and the hook prints nothing

### Requirement: No other process sees the agent idle with the queue its hook takes

No other process (the session loop's sweep, a sender) SHALL see the agent idle
or background with a queue that this hook is about to take.

#### Scenario: The session loop sweeps during a turn's end
- **WHEN** an agent of a provider that delivers on turn end ends its turn with one
  message pending, and the session loop sweeps the agent at that moment
- **THEN** the message is handed over by the hook's output with channel `hook_output`
  and one attempt, and is never typed into the agent's window

### Requirement: A message is handed over by exactly one of the sender and the hook

A sender SHALL still queue
first and take the queue of an agent that takes input second, so a message queued at
any time is handed over by exactly one of them, the sender or the hook. When the agent's CLI
still holds its turn open after its turn-end hook (a Codex agent, codex-agent-turns), neither
of them types the message in, and the session loop's sweep hands it over exactly once when
the turn has closed.

#### Scenario: A message sent right after the turn's end
- **WHEN** a message is sent to the agent after its turn-end hook's transaction
- **THEN** the sender types it in (the agent is idle) and it is handed over exactly once

#### Scenario: A message sent before Codex closes the turn
- **WHEN** a message is sent to a Codex agent after its turn-end hook's transaction, while
  its journal still shows the turn open
- **THEN** the sender types nothing, and the session loop's sweep types it in once the
  turn has closed; it is handed over exactly once

### Requirement: A turn's end from before the latest turn's start changes nothing

LADO SHALL record when an agent's latest turn began by its turn-start hook's time: the
server's clock less the hook's age in `server` mode (or its queued batch's date), the hook's
clock in one process. A turn's end whose hook began before that time, dated alike, SHALL
change nothing but one line in `hooks.log`: status, queue, planned resumes and the lead's
messages stay, and its hook prints nothing. A turn's end with no turn start recorded before
it SHALL be handled as usual.

#### Scenario: A failed turn's end after the next prompt
- **WHEN** a Claude Code agent's turn ends on an error, the human types the next prompt
  while the `StopFailure` hook still runs, and the prompt's `UserPromptSubmit` reaches LADO
  first
- **THEN** after the `StopFailure` hook the agent is busy, no message is typed into its
  window, no resume is planned, the lead is told nothing, and `hooks.log` says a turn's
  end from before the latest turn's start was ignored

#### Scenario: The plugin's idle after the next turn's start
- **WHEN** a Kilo agent's `session.idle` handler reaches LADO after the next prompt's
  `chat.message` hook, with two messages queued for the agent
- **THEN** the agent stays busy, the hook prints nothing, and both messages stay queued
  until the next turn's end

#### Scenario: In order
- **WHEN** a turn's end reaches LADO after its own turn's start and before the next one
- **THEN** the agent is idle and its queue is handed over as before

#### Scenario: An agent launched before the change
- **WHEN** an agent whose latest turn start was never recorded ends a turn
- **THEN** its turn's end is handled as usual

#### Scenario: A queued turn's end after a live turn start
- **WHEN** an OpenCode agent's `session.idle` hook found the server down and queued its
  turn's end, and the next prompt's `chat.message` reached the server live before the entry
  was read
- **THEN** the turn's end is dated by its batch before that turn's start and changes
  nothing but its line in `hooks.log`
