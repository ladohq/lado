## ADDED Requirements

### Requirement: The client's mode is chosen at the launch and never falls back

An agent's launch SHALL take `LADO_AGENT_API` from LADO's own environment: unset or
`inprocess` runs the server half in the client's process, `server` sends every call of the
hook and of the front of `lado mcp` to the Agent API's socket, and the launch SHALL give
the agent that value and, in `server` mode, `LADO_AGENT_API_ADDRESS`. Any other value SHALL
refuse the launch, naming the variable and both values. A client in `server` mode SHALL
never call the server half in its own process.

#### Scenario: The default
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its hooks and its `lado mcp` call the server half in their own process, and no
  request reaches the socket

#### Scenario: Server mode
- **WHEN** an agent is launched with `LADO_AGENT_API=server`
- **THEN** its environment has `LADO_AGENT_API=server` and `LADO_AGENT_API_ADDRESS` naming
  the socket, and its hook's event reaches `lado server` through that socket

#### Scenario: An unknown value
- **WHEN** an agent is launched with `LADO_AGENT_API=remote`
- **THEN** the launch is refused with an error naming `LADO_AGENT_API`, `inprocess` and
  `server`, and no agent window is opened

#### Scenario: No fallback
- **WHEN** a hook in `server` mode finds no server and no address
- **THEN** it follows its class's rule for an unreachable server, and `lado.db` is neither
  read nor written by the hook's process

### Requirement: A 5xx answer other than 503 is the server's failure and is never retried

A client answered with a status of 500 to 599 other than 503 SHALL take it as the server's
own failure, which the server journaled: it SHALL log the status and the answer's error to
`hooks.log`, SHALL not retry it and SHALL not queue the event, whatever the event's class;
a hook SHALL print nothing and exit 0, a tool call or a front's call SHALL end with the
error. 503 SHALL stay a sign of an unreachable server.

#### Scenario: A turn end the server failed
- **WHEN** a Claude Code agent's `Stop` hook is answered 500 `internal error`
- **THEN** the hook makes no second attempt, prints nothing, exits 0, `hooks.log` names the
  500, and the messages the server handed over before its error are typed in by the sweep

#### Scenario: A notification the server failed
- **WHEN** a notification's request is answered 502
- **THEN** the hook logs it, exits 0 at once, and nothing is queued

#### Scenario: 503 is not a failure
- **WHEN** a hook that needs an answer is answered 503 and the next attempt 200
- **THEN** it prints the second answer

### Requirement: A stopping server answers 503 until its socket closes

From the start of its shutdown until its Agent API socket is closed, the server SHALL answer
every request on that socket 503 with the error `server stopping`, before any other check
and without reading the body's fields or any state; requests it took before SHALL finish.

#### Scenario: A hook during the stop
- **WHEN** `lado server stop` has begun and a hook's request reaches the socket
- **THEN** it is answered 503 `server stopping`, and a hook that needs an answer retries it
  within its budget

#### Scenario: A call already running
- **WHEN** a session-start hook's request waits inside the server when its shutdown begins
- **THEN** that request is answered as without the stop, or its connection ends with the
  server's exit

### Requirement: The limit LADO knows for a hook is the one the CLI keeps

The limit LADO gives the client for each hook (`Provider.hook_limit`, the hook's
`--limit`) SHALL be the one the CLI keeps for that hook. Where the CLI's own limit is
shorter than a notification's attempt and LADO's reserves, LADO SHALL write the hook a
`timeout` that fits them.

#### Scenario: Claude Code's exit
- **WHEN** a Claude Code agent exits and its `SessionEnd` hook finds the server not
  answering
- **THEN** the hook's config has a `timeout` of 4 s, the attempt ends within 2.5 s of the
  hook's start (the limit less the reserves), and Claude Code has not killed the hook before
  that

## MODIFIED Requirements

### Requirement: A notification never waits for the server

For an event of the class "notification", the hook of an async row included, the client
SHALL make one attempt within 2 s, or the CLI's limit from its age less LADO's reserves
where shorter, and never retry inside the hook. An unreachable server SHALL get the event
queued; an answer that refuses it (400, 401, 409, 413) SHALL be logged, never queued. The
deadline of an async hook SHALL be this one, not the limit the CLI gives a hook it waits
for.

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

### Requirement: The client reaches the server by the socket's path and starts it only with its own home

The client SHALL take the Agent API's address from `LADO_AGENT_API_ADDRESS`, a variable of
its launch, and never compute it. A client with `LADO_HOME` that finds no server SHALL
start the server of that home once per call, never waiting past its budget; a client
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

### Requirement: Every failure tells the agent and the human what they can do

The client SHALL never break the agent: a hook SHALL exit 0 on any failure of the protocol,
print nothing it did not get from the server, and log the failure to `hooks.log`; a tool
call SHALL end with an error the agent can act on. The client SHALL send its own unexpected
errors to the server's error journal through `POST /errors`, `where` and LADO versions of
both sides kept and the session and agent taken from the token, and queue them as
notifications while the server is unreachable.

#### Scenario: A client's error reaches the journal
- **WHEN** the client of an agent without `LADO_HOME` raises an unexpected error in a hook
- **THEN** `errors.jsonl` of the server's `LADO_HOME` gets one line with `where`
  `hook:<event>`, the client's version and the agent, and the hook exits 0

#### Scenario: A refusal the agent sees
- **WHEN** a tool call is refused 401
- **THEN** the agent gets "the agent's token is refused: <reason>; the session needs a
  restart: lado stop, then lado start", never the token

#### Scenario: A malformed error report
- **WHEN** a `POST /errors` body lacks `where` or has a field the route does not know
- **THEN** it is answered 400 naming the field, and `errors.jsonl` is unchanged
