## MODIFIED Requirements

### Requirement: A hook tells its age, never its clock

A hook event and a tool call SHALL carry how many seconds ago the hook or the call began
(its age, by the client's monotonic clock), never a time of day; the server SHALL date a
live event as its own clock less the age. A queued entry SHALL keep the client's time it
was written and its age then, never compared with the server's clock: they order a launch's
entries, measure how long its hooks tried, and date a batch as its read time less each entry's hook start's
distance from the newest write.

#### Scenario: A container's clock is off
- **WHEN** the agent's container clock is 40 s behind the host's and a hook of age 0.2 s
  arrives
- **THEN** the event is recorded 0.2 s before the server's own time

#### Scenario: Queued entries in order
- **WHEN** the server reads two queued entries of one launch
- **THEN** it applies them in the order of their written times, and compares neither with
  its own clock

#### Scenario: An outage on a clock that is off
- **WHEN** a container's clock is 40 s behind the host's, and its agent's queue holds a
  turn end whose hook began 10 s before it was written and a notification written 20 s
  after that turn end
- **THEN** its hooks are taken as trying for 30 s, and both events are recorded at the time of the
  read, in that order

#### Scenario: A batch dated by its read
- **WHEN** the server reads at 100.0 on its clock a launch's two entries, a prompt-submit
  whose hook began 25 s before the newest write and a turn end whose hook began 3 s before it
- **THEN** their hooks are dated as begun at 75.0 and 97.0, whatever the client's time of
  day, and no entry is dated after the read

#### Scenario: A queued turn end from before the next turn
- **WHEN** a Kilo agent's `session.idle` hook gives up after 10 s and queues its turn's end,
  while a prompt typed 1 s before reached the restarted server live, and the server reads
  the entry 2 s later
- **THEN** the turn's end is dated before that prompt's start and taken as late: the agent
  stays busy, and `hooks.log` says the turn's end was ignored

### Requirement: The on-disk queue lives where the launch says and holds only what may wait

In `server` mode each launch SHALL get the path of its own queue folder in
`LADO_AGENT_API_QUEUE`, on the host under the agent's state folder, and the client SHALL
find it from that variable alone, without `LADO_HOME`. The queue SHALL hold only an event's
facts, the confirmation of a print and the client's error reports, never an answer to print.
Each entry SHALL be one file, written whole and then renamed, within caps of entries and
bytes per launch.

#### Scenario: A client in a container
- **WHEN** an agent in a container, without `LADO_HOME`, queues an event
- **THEN** the entry is in the folder its launch's variable names, which the server can read

#### Scenario: No answer in the queue
- **WHEN** a turn-end hook queues its event
- **THEN** the entry holds the turn's end and what was received, and no messages to hand
  over

#### Scenario: The queue is full
- **WHEN** an entry would go over the launch's cap
- **THEN** it is not written, the count of dropped entries is kept beside the queue, and the
  server tells the error journal and the session's feed how many were lost when it reads the
  queue

#### Scenario: The caps
- **WHEN** a client would write an entry larger than 1 MiB, or a launch's queue already
  holds 1000 entries or 16 MiB
- **THEN** the entry is not written and is counted as dropped

#### Scenario: A turn's end with a long last answer
- **WHEN** a Claude Code agent's `Stop` hook queues a payload of 200 KiB
- **THEN** the entry is written whole

#### Scenario: The folder of the launch
- **WHEN** an agent is launched in `server` mode
- **THEN** its folder `agent-api-queue/<launch>` under the agent's state folder exists with
  mode 700, `LADO_AGENT_API_QUEUE` names it, and the folders of the agent's earlier launches
  are gone

#### Scenario: The default mode
- **WHEN** an agent is launched with `LADO_AGENT_API` unset
- **THEN** it gets no `LADO_AGENT_API_QUEUE` and no queue folder

#### Scenario: A launch from before the queue
- **WHEN** a hook in `server` mode has no `LADO_AGENT_API_QUEUE` and its server stays
  unreachable
- **THEN** it follows its class's rule, writes nothing to disk but `hooks.log`, and its line
  says "not queued: no queue folder"

#### Scenario: What is queued
- **WHEN** the server stays unreachable for a hook's event, its `/hook/done` or a client's
  `/errors`, or a request of either went out and got no answer within the budget
- **THEN** the event, the print's confirmation or the error report is queued, each as one
  entry with the event's id

### Requirement: The server reads a queue strictly and never lets it override a live event

The server SHALL read each launch's queue at its start, before it serves the launch's next
request and every 2 s, and SHALL refuse an entry that is over the cap, not valid JSON, has a
field or type it does not know, has a token the live request would be refused for, or names
another session, agent or launch than its folder's: moved aside, journaled, never applied.
It SHALL apply a launch's entries oldest first, each once, before that launch's live request.

#### Scenario: A malformed entry
- **WHEN** a queue holds a file that is not a JSON object
- **THEN** it is moved aside, `errors.jsonl` names it, and the other entries are applied

#### Scenario: An entry of another agent
- **WHEN** w1's queue folder holds an entry that names w2
- **THEN** it is refused and nothing of w2 changes

#### Scenario: A queued turn end before a live start
- **WHEN** w1's live prompt-submit reaches the restarted server while w1's queue holds a turn
  end written before it
- **THEN** the turn end is applied first, its received messages confirmed, then the
  prompt-submit, and w1 is busy

#### Scenario: An outage without a restart
- **WHEN** the server's socket was removed by a cleaner of temporary files, w1's turn end was
  queued, and the server's chores make the socket again and read the queue
- **THEN** w1 is idle and gets its waiting messages, though no live event of it came since

#### Scenario: A queued turn end is applied without an answer
- **WHEN** the server applies a queued turn end of a Claude Code agent with messages waiting
- **THEN** the agent is idle, the messages are typed into its window, and none goes into a
  hook's output

#### Scenario: An event both sent and queued
- **WHEN** a turn-end request reached the server and its answer was lost, and the client
  queued the same event's id
- **THEN** reading the entry applies nothing and removes it

#### Scenario: A token the server refuses
- **WHEN** an entry's token is not signed by LADO's key
- **THEN** it is moved aside, `hooks.log` and `errors.jsonl` say why, and the agent's
  state does not change

#### Scenario: An entry that cannot be applied now
- **WHEN** applying an entry fails because the database is busy
- **THEN** the entry stays and is tried at the next reads, and after the third failed read
  it is moved aside and journaled

#### Scenario: An earlier launch's folder
- **WHEN** the server finds a queue folder of a launch that is not the agent's current one
- **THEN** it removes it without applying it, and `hooks.log` names it

### Requirement: Receiving a message is confirmed apart from the hook's answer

The facts that confirm the receipt of typed messages, and the print of a hook's output,
SHALL travel apart from the hook's answer: a client that cannot reach the server SHALL
queue them, and the server SHALL apply them when it reads the queue, so that "the hook did
not arrive" is never taken for "the text was lost". A message SHALL be confirmed by its id,
and a confirmed message SHALL never be typed again.

#### Scenario: Typed during an outage
- **WHEN** a message is typed into a supervisor's window while the server is down, and its
  prompt-submit hook queues the receipt
- **THEN** after the server is back the message is confirmed from the queue and is not typed
  again

#### Scenario: Confirmed twice
- **WHEN** a receipt comes from the queue for a message already confirmed live
- **THEN** nothing changes

#### Scenario: A print confirmed from the queue
- **WHEN** a Codex agent's turn-end hook printed messages #7 and #8 and its `/hook/done`
  found the server down, and the server is back within 75 s
- **THEN** #7 and #8 are marked printed from the queue, and the sweep does not type them in

#### Scenario: Only the messages the answer carried
- **WHEN** a print is confirmed for a turn end whose answer carried message #7, and message #9
  was handed over by the agent's output later
- **THEN** only #7 is marked printed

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

### Requirement: The client's mode is chosen at the launch and never falls back

A launch SHALL take `LADO_AGENT_API` from LADO's own environment: unset or `inprocess`
runs the server half in the client's process, `server` sends every call of the hook and of
`lado mcp`'s front to the Agent API's socket; the launch SHALL give the agent that value
and, in `server` mode, `LADO_AGENT_API_ADDRESS` and `LADO_AGENT_API_QUEUE`. Another value
SHALL refuse the launch, naming the variable and both values. A client in `server` mode
SHALL never call the server half in its own process.

#### Scenario: The default
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its hooks and its `lado mcp` call the server half in their own process, and no
  request reaches the socket

#### Scenario: Server mode
- **WHEN** an agent is launched with `LADO_AGENT_API=server`
- **THEN** its environment has `LADO_AGENT_API=server`, `LADO_AGENT_API_ADDRESS` naming the
  socket and `LADO_AGENT_API_QUEUE` naming its queue folder, and its hook's event reaches
  `lado server` through that socket

#### Scenario: An unknown value
- **WHEN** an agent is launched with `LADO_AGENT_API=remote`
- **THEN** the launch is refused with an error naming `LADO_AGENT_API`, `inprocess` and
  `server`, and no agent window is opened

#### Scenario: No fallback
- **WHEN** a hook in `server` mode finds no server and no address
- **THEN** it follows its class's rule for an unreachable server, and `lado.db` is neither
  read nor written by the hook's process

## ADDED Requirements

### Requirement: A failure outside an event's handling is answered 503 and keeps nothing

In `server` mode, when the server cannot process a hook event for a reason outside the
event's own handling (its transaction cannot begin or commit, or the waits before it fail),
it SHALL keep neither the event's effects nor its id, journal the failure and answer 503
`event not processed`, so that the client tries again within its budget and then queues
the event. An error inside the event's handling SHALL keep its id with no answer, as before.

#### Scenario: The database stays busy
- **WHEN** a turn-end event's transaction cannot begin because another writer holds
  `lado.db` past SQLite's busy wait
- **THEN** the client gets 503 `event not processed`, tries again, and the event is applied
  once when the database is free, live or from the queue

#### Scenario: The commit fails
- **WHEN** a turn-end event's commit fails
- **THEN** the agent's status and queue are as before the event, no id is kept, and the
  answer is 503 `event not processed`

#### Scenario: An error in the event's handling
- **WHEN** the handling of a turn-end event raises an error of LADO's own
- **THEN** the answer is 200 with no answer, the id is kept, and the event is not tried again
