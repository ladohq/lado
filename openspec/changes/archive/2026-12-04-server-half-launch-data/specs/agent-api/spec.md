## MODIFIED Requirements

### Requirement: Every request carries the agent token and is refused without it before any read

Every request SHALL carry the launch's agent token as `Authorization: Bearer <token>` and
name the session, agent and launch it acts for. The server SHALL refuse, with 401 and a
fixed reason and never the token, a missing token or one LADO's key did not make before it
reads `lado.db`, and a token of another session, agent or launch than the request names or
than the agent's current launch before any other read or write, on every route.

#### Scenario: No token
- **WHEN** a request of any route and of a version the server serves comes without
  `Authorization`
- **THEN** it is answered 401 before any read of `lado.db`, and the refusal is logged
  without a token's text

#### Scenario: A token of another launch
- **WHEN** a hook event comes with the token of the agent's earlier launch
- **THEN** it is answered 401 with the reason "another launch", and the agent's status and
  messages are as before

#### Scenario: Not an agent of an earlier LADO
- **WHEN** a request without a token names an agent launched before tokens existed
- **THEN** it is refused as any request without a token

#### Scenario: A forged token
- **WHEN** a request carries a token whose signature LADO's key does not verify
- **THEN** it is answered 401 with the reason "bad signature" before any read of `lado.db`

#### Scenario: A token of another agent
- **WHEN** a request of any route names agent w2 and carries w1's valid token of w1's
  current launch
- **THEN** it is answered 401 with the reason "another launch", nothing of w1 or w2
  changes, and `hooks.log` and the error journal each get one line naming the request's
  session and agent

#### Scenario: A request that names no agent
- **WHEN** a request of any route carries a valid token and does not name its session,
  agent or launch
- **THEN** it is answered 400 naming what is missing, before any read of `lado.db`

## ADDED Requirements

### Requirement: The server half acts on the agent's launch, never on the server's environment

In `server` mode the server half SHALL take what a hook event needs of the agent's launch from what LADO recorded for it, never from `lado server`'s own environment: the model server the agent runs on from the launch's files, the keys to scrub from LADO's kept keys, and the tmux socket to type into from the session's record. A client SHALL never send a key.

#### Scenario: A session on its own tmux socket
- **WHEN** in `server` mode a session started with `LADO_TMUX_SOCKET=other` runs while
  `lado server` runs on the default socket, and a message to its idle agent is handed over
  at a hook
- **THEN** the message is typed into the agent's window on the socket `other`, and nothing
  is typed on the default socket

#### Scenario: A session without a recorded socket
- **WHEN** in `server` mode a hook of a session whose record names no tmux socket would
  type a message
- **THEN** nothing is typed by that hook, `hooks.log` gets one line naming the session and
  `lado stop` then `lado start`, the error journal gets none, and the message stays to be
  typed by the session loop

#### Scenario: The default mode
- **WHEN** a hook runs in `inprocess` mode
- **THEN** it reads the model server, the keys and the tmux socket from the agent's
  environment, as before

### Requirement: A session records the environment its tools act in

LADO SHALL record with each session, at every start and resume, the environment its server-side work needs, today the tmux socket its windows run on, and SHALL keep one such record per session that later needs extend. A session started before the record existed SHALL get it at its next start.

#### Scenario: A start records the socket
- **WHEN** `lado start` starts a session with `LADO_TMUX_SOCKET=other`
- **THEN** the session's record names the socket `other`

#### Scenario: A resume on another socket
- **WHEN** a stopped session is resumed by a `lado start` with another `LADO_TMUX_SOCKET`
- **THEN** the session's record names the new socket

#### Scenario: The way back
- **WHEN** `lado update` goes back to a release of the schema before the record
- **THEN** it restores the migration's copy of `lado.db`, as for any schema step

### Requirement: A database of another schema is told through the server as in one process

When a hook's request reaches `lado server` and `lado.db` is of another schema than the server's, the server SHALL answer as the server half answers in one process: the hook prints nothing and exits 0, `hooks.log` gets the line that says LADO was upgraded under a running session, nothing is written to the error journal, and `lado.db` is not changed.

#### Scenario: LADO upgraded under a running session
- **WHEN** in `server` mode `lado.db` is left at the schema before the server's and an
  agent's hook runs
- **THEN** the hook exits 0 printing nothing, `hooks.log` says LADO was upgraded under a
  running session and not "500 internal error", and `lado.db` is as before
