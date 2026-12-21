# codex-agent-turns Specification

## Purpose
How a Codex agent's turns end: Codex's own subagents, which newer models turn on through
their metadata and which would hold a turn open while the model waits for them, are
switched off in every Codex agent's config, and LADO's first input to a Codex agent asks it
to end its turn instead of waiting.

## Requirements

### Requirement: A Codex agent has none of Codex's own subagents

The config.toml LADO writes for each Codex agent SHALL switch Codex's own subagents off for
every model, both of Codex's versions of them: `features.multi_agent = false`,
`features.multi_agent_v2 = false` and `[agents] enabled = false`. The request Codex sends to
the model SHALL then carry none of its subagent tools (`spawn_agent`, `wait_agent`,
`send_input`, `resume_agent`, `close_agent`, the `collaboration` namespace), whatever the
model's metadata turns on.

#### Scenario: The agent's config
- **WHEN** LADO launches a Codex agent
- **THEN** its config.toml has `multi_agent = false` and `multi_agent_v2 = false` under
  `[features]` and `enabled = false` under `[agents]`

#### Scenario: A model whose metadata turns the subagents on
- **WHEN** a Codex supervisor whose model is one that Codex's metadata gives the
  `collaboration` tools (gpt-6-sol with Codex 0.162.0) sends its first request
- **THEN** the request's tools hold no `collaboration` namespace and no `spawn_agent` or
  `wait_agent`, while a plain `codex exec` with the same model and none of LADO's config,
  only its plugins switched off (`-c features.plugins=false`, so it starts no background
  sync of Codex's plugins catalogue that outlives it), does get them

#### Scenario: The human's first message after the start
- **WHEN** a new Codex session's supervisor on a ChatGPT login has ended its start turn
  and the human writes "hi"
- **THEN** the message is delivered, the supervisor answers the human, and it called no
  subagent tool in either turn

### Requirement: LADO's first input ends the agent's turn

`runtime.FIRST_INPUT`, the line LADO gives as its first input an agent whose CLI starts its
session only on its first input and whose queue is empty
(`Capabilities.session_start_on_first_input`), SHALL ask the agent to end its turn and
SHALL NOT ask it to wait: `session started; nothing to do yet: end this turn, the next
message starts a new one`.

#### Scenario: A new Codex session without a first message
- **WHEN** a session of provider `codex` starts without `prompt`
- **THEN** its supervisor's argv ends with `[from lado] session started; nothing to do yet:
  end this turn, the next message starts a new one`

#### Scenario: Another provider
- **WHEN** a session of provider `claude`, `kilo` or `opencode` starts without `prompt`
- **THEN** LADO queues no `runtime.FIRST_INPUT` for its supervisor

### Requirement: Nothing is typed into a Codex agent whose turn is still open

LADO SHALL type no message into a Codex agent while the agent's newest Codex journal shows
its latest turn started and not yet completed or aborted, even though its turn-end hook has
made it idle; the message SHALL stay queued and be typed in by the session loop once the
journal shows the turn closed. When the journal still shows the turn open longer than the
turn-end hook's limit and 15 s after the agent's latest hook, LADO SHALL type it in anyway
and write one line to `hooks.log`.

#### Scenario: A message arrives while Codex closes its turn
- **WHEN** a Codex agent's Stop hook has made it idle, its journal has the turn's
  `task_started` and no `task_complete` yet, and a message is sent to it
- **THEN** nothing is typed into its window and the message stays queued

#### Scenario: The turn closes
- **WHEN** the journal then gets the turn's `task_complete`
- **THEN** the session loop types the message in within one pass, the agent's prompt hook
  confirms it, and the agent answers it

#### Scenario: A journal that never shows the turn closed
- **WHEN** a Codex agent is idle with a message queued and its journal still shows the
  turn open 75 s after its latest hook
- **THEN** the message is typed in and `hooks.log` has one line saying Codex's journal
  still showed the turn open

#### Scenario: No journal to read
- **WHEN** a Codex agent has no journal yet, or its journal cannot be read or holds no turn
  event
- **THEN** messages are typed in as before

#### Scenario: A message pending at the turn's end
- **WHEN** a Codex agent's Stop hook runs with a message pending
- **THEN** the message goes in the hook's output as before, not held by the open turn

#### Scenario: Another provider
- **WHEN** a message is sent to an idle Claude Code, Kilo or OpenCode agent
- **THEN** it is typed in at once, as before
