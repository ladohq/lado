## ADDED Requirements

### Requirement: A processed event's id and answer are kept for 24 hours

The server SHALL keep each hook event id it processed, under its launch, with the answer it
gave, for 24 h after it was processed, and SHALL then forget it; an id it no longer keeps
SHALL be processed as a new event.

#### Scenario: A repeat within the day
- **WHEN** a turn-end event's id comes again an hour after the server answered it
- **THEN** the server gives the stored answer and applies nothing

#### Scenario: An id after a day
- **WHEN** an id the server processed more than 24 h ago comes again
- **THEN** the server has no stored answer for it and processes it as a new event

### Requirement: An event's effects and its id are committed together

The server SHALL commit a hook event's effects on LADO's state and its id with the stored
answer in one transaction, so that neither is kept without the other: a server that dies
before the commit SHALL keep no effect and no id of the event, and its id sent again SHALL
be processed anew.

#### Scenario: A death before the commit
- **WHEN** the server dies while it processes a turn-end event, after it took the agent's
  queue and before its transaction committed
- **THEN** neither the event's effects nor its id are kept: the agent's status and queue
  are as before the event, and the same id sent again is processed anew

#### Scenario: A crash after the commit
- **WHEN** the server dies after a turn-end event's transaction committed and before its
  answer was written, and the restarted server gets the same id
- **THEN** it answers with the stored answer and hands nothing over again

### Requirement: A hook's request without a valid Lado-Wait is refused

The server SHALL refuse a request of `/hook/event` or `/hook/done` whose `Lado-Wait` is
missing or not a number of seconds with 400 naming `Lado-Wait`, before it reads or writes
any state.

#### Scenario: No Lado-Wait
- **WHEN** a hook event's request has no `Lado-Wait`
- **THEN** it is answered 400 naming `Lado-Wait`, and nothing changes

#### Scenario: A malformed Lado-Wait
- **WHEN** a hook event's request says `Lado-Wait: soon`
- **THEN** it is answered 400 naming `Lado-Wait`, and nothing changes
