## MODIFIED Requirements

### Requirement: A turn's end from before the latest turn's start changes nothing

LADO SHALL record when an agent's latest turn began, by its turn-start hook's own time: the
server's clock less the hook's age in `server` mode (or its queued batch's date), the hook's
clock in one process. A turn's end whose hook began before that time, dated the same way,
SHALL change nothing but one line in `hooks.log`: the agent's status, its queue, its planned resumes and the lead's messages
stay as they are, and its hook prints nothing. A turn's end with no turn start recorded
before it SHALL be handled as usual.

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
