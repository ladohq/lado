## RENAMED Requirements

- FROM: `### Requirement: A server-mode front loads no MCP SDK for the protocol's housekeeping`
- TO: `### Requirement: A server-mode front loads no MCP SDK`

## MODIFIED Requirements

### Requirement: A long operation has an id, a deadline and a result to poll

A tool that may run long (`finish_worker`, `spawn_worker`, `flow_start`, `flow_cancel`, `start_session`) SHALL answer with
its result when done within 2 s, else with an operation id, which the front SHALL poll until
the result or the tool's deadline. An operation id SHALL be random and kept under its launch
(another launch's is unknown, 404); a result SHALL be kept 10 minutes. An unknown id after a
restart or the deadline passed SHALL end the call with an error to check before calling
it again.

#### Scenario: A quick spawn
- **WHEN** `spawn_worker` is done in 0.3 s
- **THEN** the agent gets the worker's row in the call's answer, with no operation id

#### Scenario: The server restarts during a spawn
- **WHEN** the server restarts while the front polls a `spawn_worker` operation
- **THEN** the call ends with "LADO server restarted during spawn_worker; check list_agents
  before calling it again", no git and no tmux command runs for it again, and at most one
  worker of that call is listed in `list_agents`

#### Scenario: Past the deadline
- **WHEN** an operation is still running at its tool's deadline
- **THEN** the call ends with an error naming the operation as still running and saying to
  check before calling it again, and the operation is not stopped

#### Scenario: Another launch's operation
- **WHEN** a front polls an operation id another launch started
- **THEN** it is answered 404, as an unknown id, and nothing of that operation is shown

#### Scenario: A quick finish
- **WHEN** `finish_worker` is done in 0.3 s in `server` mode
- **THEN** the agent gets its result in the call's one request, with no operation id and no
  poll

#### Scenario: A slow finish
- **WHEN** a worker's git hook holds `finish_worker` for 70 s in `server` mode
- **THEN** the server answers the call within 2 s with an operation id, the front polls it,
  and the agent gets the finish's result, never "did not answer within 50 s"

#### Scenario: A finish past its deadline
- **WHEN** `finish_worker` still runs 120 s after the call
- **THEN** the call ends with "LADO server is still running finish_worker after 120 s; check
  list_agents before calling it again", and the server finishes the worker all the same

#### Scenario: The server restarts during a finish
- **WHEN** the server dies while the front polls a `finish_worker` operation, and a new
  server answers the poll
- **THEN** the call ends with "LADO server restarted during finish_worker; check list_agents
  before calling it again", and no git and no tmux command runs for it again

#### Scenario: A slow spawn
- **WHEN** a `git worktree add` held 70 s by a git hook makes `spawn_worker` slow in
  `server` mode
- **THEN** the server answers the call within 2 s with an operation id, the front polls it,
  and the agent gets the worker's row, never "did not answer within 50 s"

#### Scenario: A spawn past its deadline
- **WHEN** `spawn_worker` still runs 120 s after the call
- **THEN** the call ends with "LADO server is still running spawn_worker after 120 s; check
  list_agents before calling it again", and the server starts the worker all the same

#### Scenario: A result after 10 minutes
- **WHEN** an operation's id is polled 11 minutes after the operation ended
- **THEN** it is answered 404, as an unknown id

#### Scenario: A slow run start
- **WHEN** a `git worktree add` held 70 s by a git hook makes `flow_start` slow in `server`
  mode
- **THEN** the server answers the call within 2 s with an operation id, the front polls it,
  and the agent gets the run's description with its notices, never "did not answer within
  50 s"

#### Scenario: A run start past its deadline
- **WHEN** `flow_start` still runs 120 s after the call
- **THEN** the call ends with "LADO server is still running flow_start after 120 s; check
  flow_status before calling it again", and the server starts the run all the same

#### Scenario: The server restarts during a run start
- **WHEN** the server dies while the front polls a `flow_start` operation, and a new server
  answers the poll
- **THEN** the call ends with "LADO server restarted during flow_start; check flow_status
  before calling it again", no git runs for it again, and at most one run of that call is
  listed in `flow_status`


#### Scenario: A slow session start
- **WHEN** the calling session's login shell holds `start_session` for 70 s in `server`
  mode
- **THEN** the server answers the call within 2 s with an operation id, the front polls it,
  and the agent gets the new session's result, never "did not answer within 50 s"

#### Scenario: The server restarts during a session start
- **WHEN** the server dies while the front polls a `start_session` operation held in the
  calling session's login shell, and a new server answers the poll
- **THEN** the call ends with "LADO server restarted during start_session; check with the
  human whether the new session runs (lado ls) before calling it again", nothing of the new
  session was made, and the same `start_session` called again starts it once

#### Scenario: A repeat after a start that was made
- **WHEN** the server died after the new session's supervisor started and before the call
  was answered, and the supervisor calls `start_session` with the same name and question
  again
- **THEN** the call is refused as "exists already", and one session of that name runs

### Requirement: A server-mode front loads no MCP SDK

In `server` mode `lado mcp` SHALL never import the MCP SDK: it SHALL send every request of
the client to the server, a `tools/call` as a tool call and any other request with an id
as housekeeping, both answered by the server's SDK for the agent's tool set, and SHALL send
a notification nowhere; a `tools/call` without a tool's name SHALL get the front's own
invalid-params error. It SHALL neither read nor write `LADO_HOME/mcp-cache/`.

#### Scenario: Started and listed
- **WHEN** a `server`-mode agent's CLI has its handshake and tool list answered
- **THEN** no module of the MCP SDK is loaded in its `lado mcp`, and `LADO_HOME` has no
  `mcp-cache` folder

#### Scenario: The first tool call
- **WHEN** that agent then calls `list_agents`
- **THEN** the server answers it, the call gets the same result as in the default mode,
  and no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A tool the server does not run yet
- **WHEN** a supervisor's `lado mcp` gets a `start_session` call, the last tool once made
  in the front
- **THEN** the server makes it, the call gets the same result as in the default mode, and
  no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A request outside the housekeeping
- **WHEN** a `server`-mode agent's CLI sends `resources/read`, or calls a tool no agent has
- **THEN** each gets the same answer as in the default mode, made by the server's SDK, and
  no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: The default mode
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its `lado mcp` answers from its cache and its SDK as before, and the routes of
  the server's answers and calls get no request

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

#### Scenario: A spawn in a session from before the upgrade
- **WHEN** the supervisor of a `server`-mode session started by an earlier LADO calls
  `spawn_worker`
- **THEN** the call's error names `spawn_worker`, `lado stop <name>` and `lado start`, and
  no worktree, branch, row or window of a worker is made

#### Scenario: A run start in a session from before the upgrade
- **WHEN** the supervisor of a `server`-mode session started by an earlier LADO calls
  `flow_start`
- **THEN** the call's error names `flow_start`, `lado stop <name>` and `lado start`, and no
  worktree, branch or row of a run is made

#### Scenario: A run's end in a session from before the upgrade
- **WHEN** an agent of a `server`-mode session started by an earlier LADO calls
  `flow_advance` with an outcome that ends its run
- **THEN** the call's error names `flow_advance`, `lado stop <name>` and `lado start`, the
  run stays in its step, open, and its worktree, branch and workers are all still there

#### Scenario: A cancel in a session from before the upgrade
- **WHEN** the supervisor of a `server`-mode session started by an earlier LADO calls
  `flow_cancel`
- **THEN** the run is cancelled and its workers' windows closed, as in the default mode:
  a cancel runs no git and needs no agents' environment


#### Scenario: A session start from a session before the upgrade
- **WHEN** the supervisor of a `server`-mode session started by an earlier LADO calls
  `start_session` with an approved question
- **THEN** the call's error names `start_session`, `lado stop <name>` and `lado start`, and
  no row, copied artifact, tmux session or window of the new session is made

## ADDED Requirements

### Requirement: start_session runs in the server on the calling session's record

In `server` mode a call of `start_session` SHALL run in `lado server` as a long operation, acting for the calling session: the new session SHALL record the caller's tmux socket, Agent API mode, timings and the sources of its agents' environment, its layers resolved once from them, never `lado server`'s own; the supervisor's `lado mcp` SHALL run none of its login shell, git, tmux or `lado loop`, itself or below it, but through a server it started on demand.

#### Scenario: A session started
- **WHEN** a `server`-mode supervisor calls `start_session` with a question the human
  approved
- **THEN** the new session runs with the brief queued for its supervisor, the result and
  warnings are the default mode's, the new session's passes run in the server, and the
  caller's `lado mcp` has loaded no module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a `server`-mode supervisor calls `start_session`, and its `lado mcp` did not
  start the server
- **THEN** no login shell, no git, no tmux command and no `lado loop` of the call runs in a
  process whose ancestor is the supervisor's `lado mcp`

#### Scenario: A server the supervisor's lado mcp started
- **WHEN** the supervisor's `lado mcp` started the server on demand, and the supervisor
  calls `start_session`
- **THEN** the server makes the start, and the call's login shell, git and tmux have the
  supervisor's `lado mcp` among their ancestors only through that server, its child until
  the server is detached from its starter

#### Scenario: A server started elsewhere
- **WHEN** a `server`-mode session runs on the tmux socket `other`, started with
  `LADO_ENV_DIR` naming a folder with a variable `MARK`, `lado server` was started from a
  shell with the default socket, another `LADO_ENV_DIR`, `PATH` and `HOME` and a variable
  `SERVER_ONLY`, and the supervisor calls `start_session`
- **THEN** the new session's record names the socket `other`, `server` mode and the
  caller's `LADO_ENV_DIR`, its supervisor's window is on `other` and has `MARK`, the
  caller's `PATH` and `HOME` and no `SERVER_ONLY`

#### Scenario: A caller that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `start_session`
- **THEN** the new session records `inherit`, its supervisor starts from the environment of
  the caller's `lado mcp`, as in the default mode, and that environment is written to no
  row, log or journal

#### Scenario: A caller started from the UI
- **WHEN** a session started from LADO's UI in `server` mode calls `start_session`
- **THEN** the new session records the same tmux socket as the caller, and its supervisor's
  window opens there

#### Scenario: A slow start of one session
- **WHEN** session A's `start_session` is held in its login shell
- **THEN** a tool call, a poll and a hook event of session B are answered within twice
  their usual time and under 1 s meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor launched while `LADO_AGENT_API` is unset calls `start_session`
- **THEN** its `lado mcp` starts the session in its own process, on its own environment,
  as before

### Requirement: A session is started by one call at a time

LADO SHALL refuse a start of a session name whose start still runs in the same process, naming the session, and change nothing; a start of a name that exists SHALL be refused as "exists already", whichever process made it.

#### Scenario: The same name while it starts
- **WHEN** a supervisor's `start_session` of `b` is held in its login shell and the
  supervisor calls `start_session` of `b` again
- **THEN** the second call ends with "start_session of b is still running; check with the
  human whether the new session runs (lado ls)", and one session `b` starts

#### Scenario: Two processes at once
- **WHEN** `lado start` by hand and an agent's `start_session` start the same name at once
- **THEN** one of them starts the session, the other is refused as "exists already" and
  changes nothing

### Requirement: Only lado attach starts the server past its throttle

A start of a session that is already running SHALL bring its passes back without forcing a server start past the 10 s throttle: in `lado server`'s own process it SHALL wake the server's keeper and start no process, elsewhere it SHALL ask the starter within its throttle; only `lado attach` SHALL force a start.

#### Scenario: lado start of a live session
- **WHEN** a `server`-mode session runs, its server is down, a server was started less than
  10 s ago, and the human runs `lado start` of the session
- **THEN** the start is refused as "already running", and no server is started for it

#### Scenario: lado attach
- **WHEN** the same session's server is down and the human runs `lado attach` within the
  10 s
- **THEN** a server is started for it, as before

#### Scenario: The UI's start of a live session
- **WHEN** the human starts from the UI a `server`-mode session that is running
- **THEN** the start is refused as "already running", the server's keeper looks at the
  session at once, and no `lado server` process is started
