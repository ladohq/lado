## MODIFIED Requirements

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
- **WHEN** a supervisor's `lado mcp` gets a `spawn_worker` call
- **THEN** the SDK loads in its process, the call gets the same result as in the default
  mode, and the client gets exactly one answer to its `initialize`

#### Scenario: The default mode
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its `lado mcp` answers from its cache and its SDK as before, and the routes of
  the server's answers and calls get no request

### Requirement: A tool call cut by a restart of the server is never made twice

The server SHALL record the id of a tool call that changes LADO's state under its launch
as started, durably, before the call has any effect, and its answer once done. A call that
comes again with an id started and never answered SHALL end with "LADO server restarted
during <tool>; check <where its effect shows> before calling it again" and SHALL not run
again. A call that changes nothing, or keeps its effect and answer in one transaction,
SHALL run again.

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

#### Scenario: A finish cut by a crash
- **WHEN** the server dies after `finish_worker` removed the worker's worktree and before
  it answered, and the front sends the same id to the restarted server
- **THEN** the call ends with "LADO server restarted during finish_worker; check
  list_agents before calling it again", and no git command and no tmux command runs for it

### Requirement: A session without the record is refused by a tool that needs its environment

In `server` mode a tool that resolves the agents' environment SHALL refuse a session whose record lacks it, saying the session was started by an earlier LADO and naming `lado stop <session>` then `lado start`, before it changes anything; it SHALL never use `lado server`'s own environment instead. The default mode SHALL not refuse.

#### Scenario: A session from before the upgrade
- **WHEN** a `server`-mode session started by an earlier LADO calls `list_models`
- **THEN** the call's error is `session "<name>" was started by an earlier LADO and has no
  recorded environment for list_models; restart it: lado stop <name>, then lado start`,
  and no CLI's list command runs

#### Scenario: After a restart
- **WHEN** that session is stopped and started again, and its supervisor calls
  `list_models`
- **THEN** the call gets the default mode's result

#### Scenario: A finish in a session from before the upgrade
- **WHEN** the supervisor of a `server`-mode session started by an earlier LADO calls
  `finish_worker`
- **THEN** the call's error names `finish_worker`, `lado stop <name>` and `lado start`, and
  the worker's window, worktree, branch and row are all still there

## ADDED Requirements

### Requirement: A started call that fails in the server keeps its failure for a repeat

A call of a tool that changes LADO's state, recorded as started, that fails in the server with LADO's own error SHALL keep that failure as the answer of its id, saying where its effect shows; the agent's error SHALL say to check there before calling it again, and a repeat of the id SHALL get the kept failure and run nothing.

#### Scenario: A call that failed in the server
- **WHEN** a `finish_worker` call fails in the server with an error of LADO's own
- **THEN** the route answers 500 and journals it, and the agent's error says the server
  failed and to check `list_agents` before calling it again

#### Scenario: A failed call sent again
- **WHEN** that 500 answer is lost on the way, and the front sends the same id again
- **THEN** the repeat gets the kept failure, saying to check `list_agents` before calling
  it again, not "restarted during", and nothing of the call runs again

### Requirement: finish_worker runs in the server on the session's environment

In `server` mode a call of `finish_worker`, with or without `discard`, SHALL run in `lado server`, one request per call as the simple tools, its git on the agents' environment resolved from the session's record and its tmux on the session's recorded socket, never on `lado server`'s own environment or socket; `lado mcp` SHALL neither load the MCP SDK nor open a file of `LADO_HOME` for it, and its result and refusals SHALL be the default mode's.

#### Scenario: A merged worker finished
- **WHEN** a `server`-mode supervisor calls `finish_worker` for a worker whose branch is
  merged
- **THEN** the worker's window is closed, its worktree and branch are removed, its row is
  gone, the result is the default mode's, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Work thrown away
- **WHEN** a `server`-mode supervisor calls `finish_worker` with `discard` for a worker
  with commits not merged and uncommitted changes
- **THEN** the worker's window, worktree and branch are gone and the result says
  `discarded`, as in the default mode

#### Scenario: A server started elsewhere
- **WHEN** a `server`-mode session is started from a shell whose `PATH` holds a `git` of its
  own, `lado server` was started from a shell with another `PATH` and another `HOME`, and
  the supervisor calls `finish_worker`
- **THEN** every git command of the call runs with the session's `PATH` and `HOME`, and
  none with the server's

#### Scenario: A session on its own tmux socket
- **WHEN** a `server`-mode session runs on tmux socket `other` while `lado server` was
  started on the default socket, and its supervisor calls `finish_worker`
- **THEN** the worker's window is closed on the socket `other`, and no tmux command runs on
  the default socket

#### Scenario: A session that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `finish_worker`
- **THEN** its git runs with the environment of the supervisor's `lado mcp`, as in the
  default mode, and that environment is written to no row, log or journal

#### Scenario: A finish held up by git
- **WHEN** session A's `finish_worker` waits on a git hook that sleeps
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor calls `finish_worker` while `LADO_AGENT_API` is unset
- **THEN** the call runs in its own `lado mcp` on that process's environment, as before,
  and starts no login shell
