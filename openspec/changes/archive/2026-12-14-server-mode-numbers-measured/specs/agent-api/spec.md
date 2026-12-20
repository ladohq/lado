## MODIFIED Requirements

### Requirement: The feed says when the server was unreachable

When the server reads a launch's queue after it could not be reached, the feed SHALL get one
notice per agent and outage, an event of the agent: "LADO server could not be reached from
<agent>: its hooks tried for <n> s, <k> of its events waited in its queue", `n` on the
client's clock from the first entry's hook start to the newest entry's write (not the
outage's length), and the messages SHALL be delivered late, never lost and never twice.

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
