## MODIFIED Requirements

### Requirement: A message to an agent whose window is closed is refused naming the agent

When typing a message fails because the recipient's window is closed while its session runs,
or another process typed it and the recipient has not confirmed it and its window is closed,
LADO SHALL refuse it with "<agent>'s window is closed, so the message did not reach it. LADO
will mark <agent> stopped shortly and tell you the message was not delivered.", for the human and
for an agent's `send_message`; the message SHALL be left to the session loop's window check.

#### Scenario: The human writes to an agent whose window was closed
- **WHEN** an agent's window is killed in a running session and the human sends it a message
  from the UI before the window check stops it
- **THEN** `POST /api/sessions/{name}/messages` answers 400 with that sentence naming the
  agent, `errors.jsonl` has no new line, and once the window check stops the agent the human
  is told the message was not delivered

#### Scenario: An agent writes to an agent whose window was closed
- **WHEN** an agent's `send_message` goes to an agent whose window was killed in a running
  session
- **THEN** the tool's error is that sentence, in either Agent API mode

#### Scenario: Another tmux failure in a running session
- **WHEN** typing fails while the session runs and the recipient's window is there
- **THEN** the error is not turned into the refusal

#### Scenario: The session's pass took the message first
- **WHEN** an agent's `send_message` goes to an idle agent whose window was killed, and the
  session's pass takes the queue between the queueing and the sender's own hand-over
- **THEN** the tool's error is that sentence, not `sent`, in either Agent API mode, and the
  message is left to the window check

#### Scenario: Taken by another with the window there
- **WHEN** a hook or the pass hands the message over before the sender does and the
  recipient's window is listed, or the windows cannot be listed
- **THEN** the answer is `sent`, as before

#### Scenario: Taken by another and confirmed
- **WHEN** the recipient confirmed the message handed over by another before the sender
  looks at it
- **THEN** the answer is `sent` and tmux is not asked for the windows
