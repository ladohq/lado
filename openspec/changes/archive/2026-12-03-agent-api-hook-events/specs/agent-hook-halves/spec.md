## ADDED Requirements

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
