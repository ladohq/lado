## ADDED Requirements

### Requirement: A refused launch refuses later messages and says why

In both modes, a message sent to a launch marked refused SHALL fail at once with the reason
and the way out in the send's result, the agent SHALL show `waiting` with that reason until
its next launch, and the error journal SHALL get one line per launch and reason, however
many of its requests are refused.

#### Scenario: Both modes
- **WHEN** the key file is removed under a running worker, in the default mode and in
  `server` mode
- **THEN** in each, its next hook marks the launch, the worker shows `waiting` with the
  reason and `lado stop`, then `lado start`, and the error journal has one line for it

#### Scenario: A message after the mark
- **WHEN** the supervisor sends w1 a message after w1's launch was marked
- **THEN** `send_message` answers that it was not delivered, with the reason and `lado
  stop`, then `lado start`, and nothing is typed into w1's window

### Requirement: A launch's key is gone only by the key id recorded at its launch

Each launch SHALL record the id of the key its token was made with, and a refusal SHALL take
the key as gone only when the token's key id is that recorded id and the key cannot be
read; a queued entry of the current launch refused so SHALL mark the launch as a live hook
does.

#### Scenario: A queued entry
- **WHEN** the server reads w1's current launch's queue after the key file was removed
- **THEN** the entry is moved aside as now and the launch is marked

#### Scenario: A launch from before the record
- **WHEN** a launch made before this record is refused for its key
- **THEN** it is not marked, and its refusal is logged and journaled as before

### Requirement: An agent's error report stays out of the usage statistics

The server SHALL keep a client's report of `POST /errors` in its error journal only and
SHALL queue nothing of it for the usage statistics: its fields come from the agent's
process, which may send any word of a type name's shape.

#### Scenario: Not in the statistics
- **WHEN** a client's error report reaches the server while sending statistics is on
- **THEN** `errors.jsonl` gets its line and nothing of it is queued for the usage
  statistics

## MODIFIED Requirements

### Requirement: The server holds back retyping after its own start

LADO SHALL not type a message again into, nor fail it for, an agent's `server`-mode launch
while no server runs, nor after the server's start while the agent's last contact was
before that start, until the agent made a request or 60 s passed since the start; the
usual retry delays SHALL then count from that moment. A default-mode launch is not held.

#### Scenario: The prototype's duplicate
- **WHEN** a message was typed before the server stopped, the agent took it while the server
  was down, and the server is back 8 s later
- **THEN** the message is not typed again 15 s after it was typed, and the agent gets it
  once

#### Scenario: The agent never got it
- **WHEN** no receipt for a message arrives within 60 s after the server's start and the
  agent is busy with no hook since
- **THEN** the usual retyping goes on from then

#### Scenario: Sent while the server is down
- **WHEN** a message reaches a `server`-mode agent through `lado mcp` while the server is
  down, the agent takes it, and the server is back 20 s later
- **THEN** it is typed once, its receipt is applied from the queue, and so is the answer to
  it

#### Scenario: The default mode
- **WHEN** a default-mode agent leaves a typed message unconfirmed while no server runs
- **THEN** it is typed again after 15 s as before

### Requirement: An agent whose hooks are refused gets no message typed again

When a hook names an agent's current launch and LADO's key is gone or unreadable on the
server, or its version is refused with that launch's token valid, the server SHALL mark the
launch refused: its messages SHALL fail at once, their senders told, never typed again, and
the feed SHALL get one notice per launch naming the agent, the reason and the way out (`lado
stop`, then `lado start`). A token the server's key does not verify, and a refusal of an
earlier launch, SHALL mark nothing.

#### Scenario: The key is gone
- **WHEN** a worker's prompt-submit hook is refused because its token's key file is gone,
  and the supervisor sends it a message
- **THEN** the message fails at once, the supervisor is told, the feed has one notice with
  the way out, and the message is typed no more

#### Scenario: A forged token
- **WHEN** a request names w1's current launch with a token of an invented key id, while
  LADO's key is in place on the server
- **THEN** it is answered 401, w1's launch is not marked, and its messages are delivered as
  usual

#### Scenario: An earlier launch
- **WHEN** a hook of w1's earlier launch is refused after w1 was launched again
- **THEN** w1's messages are delivered to its current launch as usual and the feed has no
  notice

#### Scenario: Messages already typed
- **WHEN** w1's launch is marked while a message typed into it is unconfirmed and another
  waits in its queue
- **THEN** both fail at once, each sender is told once, and neither is typed again

#### Scenario: A version not served
- **WHEN** in `server` mode a hook of w1's current launch with a valid token is refused 409
  for its API version
- **THEN** the launch is marked with that reason
