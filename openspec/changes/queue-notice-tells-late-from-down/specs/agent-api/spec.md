## ADDED Requirements

### Requirement: A queued entry says why it waits

A client SHALL write into every entry it queues why the server did not take it: `late`
when the server took the connection and gave no answer in time or answered 503 that it is
busy, `starting` when nothing listened while a server was starting, and `unreachable`
otherwise. The server SHALL read an entry without this field as `unreachable`.

#### Scenario: A busy database
- **WHEN** a notification's request reaches the server while its database is locked for
  3 s, and its 2 s attempt ends without an answer
- **THEN** the event is queued with the cause `late`

#### Scenario: A busy server's refusal
- **WHEN** a hook's request is answered 503 `event not processed` until its budget is spent
- **THEN** the event is queued with the cause `late`

#### Scenario: Nothing listening
- **WHEN** a hook finds no socket, or nothing listening at it, and no server is starting
- **THEN** the event is queued with the cause `unreachable`

#### Scenario: A server starting
- **WHEN** a hook finds nothing listening while it started the server itself and that
  server's process runs, or while the server's lock is held and LADO does not keep the
  server down
- **THEN** an event it cannot hand over is queued with the cause `starting`

#### Scenario: LADO keeps the server down
- **WHEN** a hook finds nothing listening while `lado update` or `lado uninstall` holds the
  server's lock and the update's
- **THEN** the event is queued with the cause `unreachable`

#### Scenario: The connection ends before the answer
- **WHEN** a hook's request went out whole and the connection ended before the answer
  (the server died)
- **THEN** the event is queued with the cause `unreachable`

#### Scenario: An entry from an earlier LADO
- **WHEN** the server reads an entry without the cause
- **THEN** it applies it as before and counts it as `unreachable`

### Requirement: A hook that finds the server starting waits for it within its budget

A hook that finds nothing listening while a server is starting (it started the server
itself and that server's process runs, or the server's lock is held and LADO does not keep
the server down) SHALL try again within its own budget, a notification's one attempt of
2 s included, and SHALL queue its event only when that budget is spent. Its budget SHALL
not grow.

#### Scenario: A notification starts the server
- **WHEN** a Claude Code agent's `PostToolUseFailure` hook finds no server, starts it, and
  the server listens 0.7 s later
- **THEN** the hook's event is answered live within its 2 s, nothing is queued, and the
  feed has no notice

#### Scenario: Another process of the agent starts the server
- **WHEN** a Kilo agent's `lado mcp` started the server and the agent's `tui.ready` hook
  finds nothing listening while the server's lock is held
- **THEN** the hook tries again within its 2 s and is answered live when the server
  listens in time; otherwise its event is queued with the cause `starting`

#### Scenario: A cold start longer than the budget
- **WHEN** a notification hook starts the server and the server listens only 3.5 s later
- **THEN** the hook ends within its 2 s, its event is queued with the cause `starting`, and
  the feed has no notice for it

#### Scenario: A started server that dies before it listens
- **WHEN** a hook started the server and that server's process ended before it listened
- **THEN** the hook starts no second one in that process, and its event is queued with the
  cause `unreachable`

### Requirement: Only an outage counts for the feed's notice

An applied entry SHALL tell of an outage when its cause is `unreachable`, or when its
cause is `late` or `starting` and it waited over 60 s from its write to the server's read.
Dropped entries SHALL tell of one too. A batch of no such entry SHALL add no notice and
SHALL not count as an outage already noticed.

#### Scenario: A short load
- **WHEN** the server applies entries of the cause `late` written 30 s and 0 s before its
  read
- **THEN** the feed has no notice, and a later batch of the cause `unreachable` gets one

#### Scenario: A server that never came up
- **WHEN** the server applies an entry of the cause `starting` written 61 s before its read
- **THEN** the feed has the notice with its unchanged text, counting that entry

## MODIFIED Requirements

### Requirement: A notification never waits for the server

For an event of the class "notification", the hook of an async row included, the client
SHALL make one attempt within 2 s, or the CLI's limit from its age less LADO's reserves
where shorter, and never retry inside the hook but while a server is starting. An
unreachable server SHALL get the event queued; an answer that refuses it (400, 401, 409,
413) SHALL be logged, never queued. The deadline of an async hook SHALL be this one, not
the limit the CLI gives a hook it waits for.

#### Scenario: A tool's end while the server is down
- **WHEN** Claude Code's async `PostToolUse` hook cannot reach the server
- **THEN** it ends within 2 s and the event is in the queue

#### Scenario: A wait for permission
- **WHEN** a Codex agent's `PermissionRequest` hook finds the server down
- **THEN** the hook ends at once, and the wait is recorded when the queue is read

#### Scenario: A short limit after a fingerprint
- **WHEN** a read-only Codex agent's `Interrupt` hook (limit 3 s) took 0.5 s for its git
  fingerprint and the server does not answer
- **THEN** the attempt ends 1 s later, at the limit less the reserves (0.5 s and 1 s), and
  the event is in the queue

#### Scenario: A refused notification
- **WHEN** a notification's request is answered 401
- **THEN** the hook logs the refusal and exits 0, and nothing is queued

#### Scenario: A notification while the server starts
- **WHEN** a notification hook finds nothing listening while a server is starting
- **THEN** it tries again within the same 2 s, and ends within them whether or not the
  server answered

### Requirement: The feed says when the server was unreachable

When the server reads a launch's queue after it could not be reached, the feed SHALL get one
notice per agent and outage, an event of the agent: "LADO server could not be reached from
<agent>: its hooks tried for <n> s, <k> of its events waited in its queue", `n` on the
client's clock from the first entry's hook start to the newest entry's write (not the
outage's length), and the messages SHALL be delivered late, never lost and never twice.
Only entries telling of an outage SHALL count.

#### Scenario: A restart under a running session
- **WHEN** the server is stopped for 8 s while a supervisor and a worker are busy, and
  started again
- **THEN** the feed has at most one such notice for each of them, and every message sent
  meanwhile reaches its agent once

#### Scenario: Nothing missed
- **WHEN** the server restarts while no hook of an agent ran
- **THEN** the feed has no notice for that agent

#### Scenario: One outage read in two batches
- **WHEN** the server reads a launch's queue, and 2 s later finds one more entry whose hook
  began within 10 s of the newest entry of the first batch
- **THEN** it adds no second notice

#### Scenario: Entries lost to the cap
- **WHEN** the server reads a queue whose `dropped` file counts 3 entries
- **THEN** the notice ends with "; 3 were lost (its queue was full)", the error journal gets
  one line with the count, and the count is reset

#### Scenario: What the notice measures
- **WHEN** the server was down for 60 s, and a turn-end hook of w1 tried for 10 s and queued
  its event
- **THEN** the notice says "its hooks tried for 10 s, 1 of its events waited in its queue",
  never that the server was down for 10 s

#### Scenario: A session started with a running server
- **WHEN** a session of a Kilo, OpenCode, Claude Code or Codex supervisor starts in `server`
  mode while the server runs and answers, on a cold first start of the server too
- **THEN** each of the agent's start hooks is answered within its attempt, nothing goes to
  its queue, and the feed has no such notice for it

#### Scenario: A server that answered late
- **WHEN** the server holds its database's lock for 3 s while a Kilo agent's `tui.silent`
  hook makes its 2 s attempt, and the server applies the queued event afterwards
- **THEN** the event is applied once, `hooks.log` has the hook's "no answer within the
  hook's budget; queued" line, and the feed and `lado log` have no `server_unreachable`
  event for the agent

#### Scenario: A server starting
- **WHEN** the server applies entries of the cause `starting` only
- **THEN** the feed has no notice for the agent

#### Scenario: Late and unreachable in one batch
- **WHEN** a batch holds one entry of the cause `late` and two of the cause `unreachable`
- **THEN** all three are applied, and the notice says "2 of its events waited in its
  queue", its `n` measured over those two

### Requirement: The client reaches the server by the socket's path and starts it only with its own home

The client SHALL take the Agent API's address from `LADO_AGENT_API_ADDRESS`, a variable of
its launch, and never compute it. A client with `LADO_HOME` that finds no server SHALL
start the server of that home at most once per process (an attempt that starts nothing,
as the lock is held or a start that has not come up was tried in the last 10 s, does not
count), never waiting past its budget; a client
without `LADO_HOME` SHALL start nothing, and its call SHALL fail as an unreachable
server's.

#### Scenario: An agent in a container
- **WHEN** an agent without `LADO_HOME` runs a hook and no server answers
- **THEN** no server is started, and the hook follows the rule of its event's class

#### Scenario: A host agent and a stopped server
- **WHEN** a host agent's hook finds no server
- **THEN** the hook starts the server of its own `LADO_HOME`, and goes on within its budget

#### Scenario: No address
- **WHEN** a client in `server` mode has no `LADO_AGENT_API_ADDRESS`
- **THEN** its call fails as an unreachable server's, and `hooks.log` names the missing
  variable

#### Scenario: A turn's end with the server stopped
- **WHEN** a `server`-mode agent's turn-end hook finds no socket at its address and the
  server's lock is free
- **THEN** it starts `lado server` of its `LADO_HOME` once, gets its answer within its 10 s,
  and the event is processed once

#### Scenario: A notification with the server stopped
- **WHEN** a notification hook finds nothing listening at its address
- **THEN** it starts the server and tries again within its 2 s; an event the server did not
  take by then is queued with the cause `starting`, and the started server applies it once
  from the queue without a notice

#### Scenario: The front of lado mcp
- **WHEN** an agent's `lado mcp` starts in `server` mode and finds no server
- **THEN** it starts the server of its `LADO_HOME` once and lists LADO's tools within its
  10 s

#### Scenario: A server that is stopping
- **WHEN** a hook's request is answered 503 `server stopping`
- **THEN** the hook starts nothing and retries as for an unreachable server

#### Scenario: A home that is gone
- **WHEN** a hook's `LADO_HOME` names a folder that does not exist
- **THEN** it starts nothing and does not make the folder
