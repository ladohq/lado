# core-refusals Specification

## Purpose
What LADO tells the human and the agents when its core refuses a request: one list of the
core's refusals and one text for them, shared by the UI server, the MCP tools and the CLI, and
kept out of the error journal.

## Requirements

### Requirement: One rule names the core's refusals and their reason

LADO SHALL keep one list of the exceptions that are the core's refusals (`LadoError` with its
subclasses, `ArtifactError`, `KitError`, a missing tmux) and one text for a refusal: its message,
then each of its notes on a line of its own. The UI server, the MCP tools and the CLI SHALL
take their refusals from that list.

#### Scenario: A refusal with notes
- **WHEN** a start fails because tmux is missing and undoing it fails too, which notes the
  error
- **THEN** the refusal's text is the error's message followed by each note on its own line

#### Scenario: An exception outside the list
- **WHEN** the core raises a `KeyError`, or a tmux failure other than a missing tmux
- **THEN** the rule does not call it a refusal

### Requirement: The UI server answers a refusal of the core with its reason

The UI server SHALL answer a request the core refuses with 400 and the refusal's text, never
500, and SHALL write no line to `errors.jsonl` for it; a refusal with an answer of its own
(an unknown session or project 404, a taken name 409, a kit's refusal, a model's refusal 409)
keeps that answer. Any other exception SHALL stay 500 with its line in the journal.

#### Scenario: A start with no tmux
- **WHEN** the human starts a session from the UI and tmux is not on the server's `PATH`
- **THEN** `POST /api/sessions` answers 400 whose detail says tmux is not installed or not on
  `PATH`, and `errors.jsonl` has no new line, also from the change feed of a browser open
  while the session is inserted and undone

#### Scenario: A resume with no tmux
- **WHEN** the human resumes a stopped session from the UI and tmux is not on the server's
  `PATH`
- **THEN** `POST /api/sessions/{name}/resume` answers 400 with that reason, and
  `errors.jsonl` has no new line

#### Scenario: A failed undo of a start
- **WHEN** a start from the UI is refused and undoing it fails, which notes the error
- **THEN** the 400's detail holds the reason and each note

#### Scenario: A defect stays a defect
- **WHEN** a request of the UI raises an exception outside the core's refusals
- **THEN** the answer is 500 and `errors.jsonl` has a line for it

#### Scenario: The change feed meets a missing tmux
- **WHEN** a pass of the UI server's change feed fails because tmux is missing
- **THEN** the server's log has it and `errors.jsonl` has no line for it; a pass that fails
  with any other exception, another refusal of the core among them, still journals it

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
