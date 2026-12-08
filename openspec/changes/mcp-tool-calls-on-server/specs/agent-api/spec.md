## MODIFIED Requirements

### Requirement: A tool call is one request and outlives a restart of the server

The front of `lado mcp` SHALL answer the CLI's MCP protocol itself and send each tool call
as one request with its own id, holding no connection between calls. While the server is
unreachable it SHALL retry with the same id for at most 10 s and then answer the call with
the error "LADO server is unreachable; the call was not made; it can be repeated", but only
when no attempt's request reached the server whole; when one did and its answer never
came, the error SHALL say the call may have been made and where to check it. The next call
after the server is back SHALL work without a restart of the agent.

#### Scenario: A call during an outage
- **WHEN** an agent calls `send_message` while the server is down for longer than 10 s
- **THEN** the call ends with that error, and `lado mcp` keeps running

#### Scenario: After the restart
- **WHEN** the same agent calls `send_message` after the server is back
- **THEN** the message is sent, with no restart of the agent or its `lado mcp`

#### Scenario: A short restart
- **WHEN** the server is back 4 s into a call's retries
- **THEN** the call is made once and its result returned

#### Scenario: The server goes away after the request
- **WHEN** a `write_artifact` request reached the server, the server died before it
  answered, and it stays down past the 10 s
- **THEN** the call ends with "LADO server went away during write_artifact; check
  list_artifacts before calling it again", never with "the call was not made"

#### Scenario: No answer in time
- **WHEN** the server takes longer than 50 s to answer a `flow_advance` call
- **THEN** the call ends with "LADO server did not answer flow_advance within 50 s; check
  flow_status before calling it again", and the server still finishes the call and keeps
  its answer

### Requirement: A tool call cut by a restart of the server is never made twice

The server SHALL record the id of a tool call that changes LADO's state under its launch
as started, durably, before the call has any effect, and its answer once done. A call that
comes again with an id started and never answered, its server having stopped while it ran,
SHALL end with "LADO server restarted during <tool>; check <where its effect shows> before
calling it again" and SHALL not run again. A call that changes nothing, or whose effect
and answer are kept in one transaction, SHALL keep no started record and SHALL run again.

#### Scenario: A send cut by a crash
- **WHEN** the server dies after `send_message` stored the message and before it answered,
  and the front sends the same id to the restarted server
- **THEN** the call ends with that error, naming `send_message`, and the message is sent
  once

#### Scenario: A call that never started
- **WHEN** the server dies before it recorded a call's id, and the front sends the id again
  to the restarted server
- **THEN** the call is made once and its result returned

#### Scenario: A read cut by a crash
- **WHEN** the server dies during `read_messages` and the front sends the same id to the
  restarted server
- **THEN** the call returns the unread messages, each once, and none is lost

#### Scenario: An answered call sent again
- **WHEN** the front sends again the id of a `send_message` the server answered, its first
  answer lost on the way
- **THEN** the second answer is the first one's and the message is sent once

### Requirement: A server-mode front loads no MCP SDK for the protocol's housekeeping

In `server` mode `lado mcp` SHALL not import the MCP SDK while it only relays the
protocol's housekeeping and the calls of the tools the server runs; it SHALL load the SDK
in its own process on the first request it does not relay, replay a handshake client's
`initialize` to it first without passing on the SDK's answer to it, and SHALL pass that
and every later such request to the SDK as before. It SHALL neither read nor write
`LADO_HOME/mcp-cache/`.

#### Scenario: Started and listed
- **WHEN** a `server`-mode agent's CLI has its handshake and tool list answered
- **THEN** no module of the MCP SDK is loaded in its `lado mcp`, and `LADO_HOME` has no
  `mcp-cache` folder

#### Scenario: The first tool call
- **WHEN** that agent then calls `list_agents`
- **THEN** the server answers it, the call gets the same result as in the default mode,
  and no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A tool the server does not run yet
- **WHEN** a supervisor's `lado mcp` gets a `list_models` call
- **THEN** the SDK loads in its process, the call gets the same result as in the default
  mode, and the client gets exactly one answer to its `initialize`

#### Scenario: The default mode
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its `lado mcp` answers from its cache and its SDK as before, and the routes of
  the server's answers and calls get no request

## ADDED Requirements

### Requirement: The simple tools run in the server in server mode

In `server` mode the calls of `send_message`, `read_messages`, `ask_human`, `recommend`,
`list_agents`, `list_artifacts`, `read_artifact`, `write_artifact`, `flow_status` and
`flow_advance` SHALL run in `lado server`, made by LADO's MCP SDK for the token's agent and
tool set, on the session's recorded tmux socket, with the result the default mode gives;
`lado mcp` SHALL open no file of `LADO_HOME` for them. The tools, parameters and results
agents see SHALL be the same in both modes.

#### Scenario: A message through the server
- **WHEN** a `server`-mode worker calls `send_message(to="supervisor", ...)`
- **THEN** the supervisor gets the message as in the default mode, and the worker's
  `lado mcp` has neither opened `lado.db` nor loaded the MCP SDK

#### Scenario: Concurrent calls of one agent
- **WHEN** an agent's CLI sends `list_agents` while its `flow_advance` call still runs
- **THEN** `list_agents` is answered without waiting for `flow_advance`

#### Scenario: A tool outside the agent's set
- **WHEN** a worker's front sends a `recommend` call
- **THEN** the call gets the same error as in the default mode, and nothing is written

### Requirement: A tool call's refusal reaches the agent as its reason

A tool call that LADO refuses (no tmux server, a closed window, a session that is not
running, a run that cannot move, any of LADO's own refusals) SHALL end with the refusal's
text as the tool's error, in both modes, never with "internal error"; the route SHALL
answer 500 only for a failure of LADO's own, journaled with its trace.

#### Scenario: The recipient's window is closed
- **WHEN** a `server`-mode agent sends a message to an agent whose window was closed
- **THEN** the call's error is the same reason the default mode gives

#### Scenario: A run that waits for the human
- **WHEN** a worker calls `flow_advance` on a run waiting at a gate, in `server` mode
- **THEN** the call's error says the run waits for the human, as in the default mode

### Requirement: A tool call of one session never holds up another session

Each tool call SHALL be served on a thread of its own with its own deadline, holding no
lock another session's calls or hooks need while it runs.

#### Scenario: A call that hangs
- **WHEN** a tool call of session A hangs in the server
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

### Requirement: The messages a tool's result carries are taken with its answer

In `server` mode the agent's waiting messages SHALL be taken for a tool's result in the
transaction that keeps the call's answer, and only while the front still waits for that
answer; a call finished past the front's wait SHALL take none, and they SHALL go as at a
turn's end.

#### Scenario: A message waiting during a call
- **WHEN** a message reaches a busy `server`-mode agent and the agent then calls
  `list_agents`
- **THEN** the call's result carries the message's line, as in the default mode, and the
  message is not typed again at the turn's end

#### Scenario: A call finished too late
- **WHEN** a call is answered after the front stopped waiting for it
- **THEN** no waiting message is taken for it, and they are delivered at the agent's turn
  end

### Requirement: The Agent API answers 400 only for a request it cannot read

The MCP routes SHALL answer 400 only for a request whose fields fail the route's checks or
which the MCP SDK cannot read; any other error of the call SHALL be answered 500, its trace
in `server.log` and the error journal.

#### Scenario: A failure while building the agent's SDK server
- **WHEN** building the agent's SDK server raises a `ValueError` on a `/mcp/answer` request
- **THEN** the answer is 500, and `server.log` and the error journal have the trace
