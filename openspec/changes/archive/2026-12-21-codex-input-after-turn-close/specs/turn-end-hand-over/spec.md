## MODIFIED Requirements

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
