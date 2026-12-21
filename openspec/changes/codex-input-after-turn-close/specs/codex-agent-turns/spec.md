## ADDED Requirements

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
  event in the part read
- **THEN** messages are typed in as before

#### Scenario: A message pending at the turn's end
- **WHEN** a Codex agent's Stop hook runs with a message pending
- **THEN** the message goes in the hook's output as before, not held by the open turn

#### Scenario: Another provider
- **WHEN** a message is sent to an idle Claude Code, Kilo or OpenCode agent
- **THEN** it is typed in at once, as before
