## MODIFIED Requirements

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
- **WHEN** an agent is launched with `LADO_AGENT_API=inprocess`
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

### Requirement: The server holds back retyping after its own start

LADO SHALL not type a message again into, nor fail it for, an agent's `server`-mode launch
while no server runs, nor after the server's start while the agent's last contact was
before that start, until the agent made a request or 60 s passed since the start; the
usual retry delays SHALL then count from that moment. An `inprocess`-mode launch is not held.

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
- **WHEN** an `inprocess`-mode agent leaves a typed message unconfirmed while no server runs
- **THEN** it is typed again after 15 s as before

### Requirement: The client's mode is chosen at the launch and never falls back

A launch SHALL take `LADO_AGENT_API` from LADO's own environment: unset or `server` sends every call of the hook and `lado mcp` to the Agent API's socket, `inprocess` runs the server half in the client's process. The launch SHALL give the agent its mode, `inprocess` too, and in `server` mode `LADO_AGENT_API_ADDRESS` and `LADO_AGENT_API_QUEUE`. Another value SHALL refuse the launch, naming the variable and both values. A client SHALL run `inprocess` only when its environment says so or lacks it.

#### Scenario: The default
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its environment has `LADO_AGENT_API=server`, `LADO_AGENT_API_ADDRESS` and
  `LADO_AGENT_API_QUEUE`, and its hook's event reaches `lado server` through the socket

#### Scenario: Server mode
- **WHEN** an agent is launched with `LADO_AGENT_API=server`
- **THEN** its environment has `LADO_AGENT_API=server`, `LADO_AGENT_API_ADDRESS` naming the
  socket and `LADO_AGENT_API_QUEUE` naming its queue folder, and its hook's event reaches
  `lado server` through that socket

#### Scenario: The inprocess mode
- **WHEN** an agent is launched with `LADO_AGENT_API=inprocess`
- **THEN** its environment has `LADO_AGENT_API=inprocess`, its hooks and its `lado mcp`
  call the server half in their own process, and no request reaches the socket

#### Scenario: An agent launched before the default
- **WHEN** a hook runs in an agent whose environment has no `LADO_AGENT_API`
- **THEN** it calls the server half in its own process, as that agent was launched

#### Scenario: An unknown value
- **WHEN** an agent is launched with `LADO_AGENT_API=remote`
- **THEN** the launch is refused with an error naming `LADO_AGENT_API`, `inprocess` and
  `server`, and no agent window is opened

#### Scenario: No fallback
- **WHEN** a hook in `server` mode finds no server and no address
- **THEN** it follows its class's rule for an unreachable server, and `lado.db` is neither
  read nor written by the hook's process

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

### Requirement: A refused launch refuses later messages and says why

In both modes, a message sent to a launch marked refused SHALL fail at once with the reason
and the way out in the send's result, the agent SHALL show `waiting` with that reason until
its next launch, and the error journal SHALL get one line per launch and reason, however
many of its requests are refused.

#### Scenario: Both modes
- **WHEN** the key file is removed under a running worker, in `inprocess` mode and in
  `server` mode
- **THEN** in each, its next hook marks the launch, the worker shows `waiting` with the
  reason and `lado stop`, then `lado start`, and the error journal has one line for it

#### Scenario: A message after the mark
- **WHEN** the supervisor sends w1 a message after w1's launch was marked
- **THEN** `send_message` answers that it was not delivered, with the reason and `lado
  stop`, then `lado start`, and nothing is typed into w1's window

### Requirement: lado start brings up the server in server mode

In `server` mode, the default, `lado start`, every form, SHALL make sure the server of its `LADO_HOME`
runs and answers before it launches an agent, starting it and waiting up to 15 s when it
does not, and SHALL say when it started one; a server that does not come up SHALL refuse
the start with its reason and `server.log`, nothing made. `lado attach` SHALL start a
server that is down without waiting. `inprocess` mode SHALL start none.

#### Scenario: No server yet
- **WHEN** `LADO_AGENT_API` is unset, no server runs, and the human runs `lado start`
- **THEN** it prints `lado: started the LADO server for the agents: <url> (pid <n>)`, the
  server runs, and the supervisor's session-start hook is answered live

#### Scenario: A server that runs
- **WHEN** the server runs and the human runs `lado start` in `server` mode
- **THEN** no second server is started and no line is printed about it

#### Scenario: A server that cannot come up
- **WHEN** in `server` mode `/tmp/lado-<uid>` is a link and the human runs `lado start`
- **THEN** the start is refused with the server's reason and the path of `server.log`, exit
  1, and no session is made

#### Scenario: The default mode
- **WHEN** `LADO_AGENT_API=inprocess`, no server runs, and the human runs `lado start`
- **THEN** no server is started

### Requirement: A server-mode session's passes run in the server

The passes of a session started in `server` mode SHALL run in `lado server`, in a thread of
that session, and LADO SHALL start no `lado loop` process for it: not at its start or
resume, nor from an agent's `start_session` tool, nor at `lado attach`, nor at the
container's resume. A session started in `inprocess` mode SHALL keep its `lado loop`.

#### Scenario: A message in server mode
- **WHEN** a session is started in `server` mode and a message to an idle agent is not
  confirmed
- **THEN** no `lado loop` process of the session exists, and the server's pass types the
  message again after its retry delay

#### Scenario: A window closed in server mode
- **WHEN** an agent's window of a `server`-mode session closes without a hook
- **THEN** the server's pass marks the agent gone and its lead is told, as `lado loop` does

#### Scenario: A session started by the supervisor
- **WHEN** a `server`-mode supervisor starts a session with its `start_session` tool
- **THEN** no process of the supervisor's tree starts a `lado loop`, and the new session's
  passes run in the server within a second of its start

#### Scenario: The default mode
- **WHEN** a session is started in `inprocess` mode
- **THEN** its `lado loop` runs as before, and the server runs none of its passes

### Requirement: A session's mode is the one of its last start

`lado start` and its resume SHALL record the Agent API's mode of the starting process in
the session's record, `server` when the process leaves `LADO_AGENT_API` unset, beside its tmux socket; the server SHALL run the passes only of
running sessions recorded in `server` mode with a recorded socket, whatever the server's
own mode.

#### Scenario: A session started before the record
- **WHEN** a session started by an earlier LADO, with no recorded mode, runs its
  `lado loop`, and the server starts
- **THEN** the server does not take its passes, and `lado attach` keeps starting its
  `lado loop` until the session is started again

#### Scenario: Back to the default mode
- **WHEN** a `server`-mode session is stopped and started again in `inprocess` mode
- **THEN** its passes run in a `lado loop` process, and the server's thread of it has ended

#### Scenario: A session recorded inprocess, resumed
- **WHEN** a session recorded `inprocess` by an earlier LADO is stopped and resumed from the
  UI, or by `lado start` from a shell without the variable
- **THEN** it records `server`, the server takes its passes, and no `lado loop` runs for it

#### Scenario: The update from a release before the default
- **WHEN** sessions run on 0.51.0, started without the variable, and the human updates to
  this release with `lado update` from a shell without it, the UI server on another
  address than the default
- **THEN** each session resumes recorded `server` with no `lado loop`, and the UI server
  runs again on its address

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
- **THEN** the server answers it, the call gets the same result as in `inprocess` mode,
  and no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A tool the server does not run yet
- **WHEN** a supervisor's `lado mcp` gets a `start_session` call, the last tool once made
  in the front
- **THEN** the server makes it, the call gets the same result as in `inprocess` mode, and
  no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A request outside the housekeeping
- **WHEN** a `server`-mode agent's CLI sends `resources/read`, or calls a tool no agent has
- **THEN** each gets the same answer as in `inprocess` mode, made by the server's SDK, and
  no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: The default mode
- **WHEN** an agent is launched with `LADO_AGENT_API=inprocess`
- **THEN** its `lado mcp` answers from its cache and its SDK as before, and the routes of
  the server's answers and calls get no request

### Requirement: The simple tools run in the server in server mode

In `server` mode the calls of `send_message`, `read_messages`, `ask_human`, `recommend`,
`list_agents`, `list_artifacts`, `read_artifact`, `write_artifact`, `flow_status` and
`flow_advance` SHALL run in `lado server`, made by LADO's MCP SDK for the token's agent and
tool set, on the session's recorded tmux socket, with the result `inprocess` mode gives;
`lado mcp` SHALL open no file of `LADO_HOME` for them. The tools, parameters and results
agents see SHALL be the same in both modes.

#### Scenario: A message through the server
- **WHEN** a `server`-mode worker calls `send_message(to="supervisor", ...)`
- **THEN** the supervisor gets the message as in `inprocess` mode, and the worker's
  `lado mcp` has neither opened `lado.db` nor loaded the MCP SDK

#### Scenario: Concurrent calls of one agent
- **WHEN** an agent's CLI sends `list_agents` while its `flow_advance` call still runs
- **THEN** `list_agents` is answered without waiting for `flow_advance`

#### Scenario: A tool outside the agent's set
- **WHEN** a worker's front sends a `recommend` call
- **THEN** the call gets the same error as in `inprocess` mode, and nothing is written

### Requirement: A tool call's refusal reaches the agent as its reason

A tool call that LADO refuses (no tmux server, a closed window, a session that is not
running, a run that cannot move, any of LADO's own refusals) SHALL end with the refusal's
text as the tool's error, in both modes, never with "internal error"; the route SHALL
answer 500 only for a failure of LADO's own, journaled with its trace.

#### Scenario: The recipient's window is closed
- **WHEN** a `server`-mode agent sends a message to an agent whose window was closed
- **THEN** the call's error is the same reason `inprocess` mode gives

#### Scenario: A run that waits for the human
- **WHEN** a worker calls `flow_advance` on a run waiting at a gate, in `server` mode
- **THEN** the call's error says the run waits for the human, as in `inprocess` mode

### Requirement: The messages a tool's result carries are taken with its answer

In `server` mode the agent's waiting messages SHALL be taken for a tool's result in the
transaction that keeps the call's answer, and only while the front still waits for that
answer; a call finished past the front's wait SHALL take none, and they SHALL go as at a
turn's end.

#### Scenario: A message waiting during a call
- **WHEN** a message reaches a busy `server`-mode agent and the agent then calls
  `list_agents`
- **THEN** the call's result carries the message's line, as in `inprocess` mode, and the
  message is not typed again at the turn's end

#### Scenario: A call finished too late
- **WHEN** a call is answered after the front stopped waiting for it
- **THEN** no waiting message is taken for it, and they are delivered at the agent's turn
  end

### Requirement: list_models runs in the server on the session's environment

In `server` mode a call of `list_models` SHALL run in `lado server`, one request per call as the simple tools, with the agents' environment resolved from the session's record and the secret layers read at the call, never from `lado server`'s own environment; `lado mcp` SHALL neither load the MCP SDK nor open a file of `LADO_HOME` for it, and its result SHALL be `inprocess` mode's.

#### Scenario: A server started elsewhere
- **WHEN** a `server`-mode session is started with `LADO_ENV_DIR` naming a folder with a
  variable file, `lado server` was started from a shell with another `LADO_ENV_DIR` and
  another `PATH`, and the supervisor calls `list_models`
- **THEN** the CLIs' list commands run with the session's folder's variable and the
  session's `PATH`, and with nothing of the server's own folder or `PATH`

#### Scenario: No SDK in the front
- **WHEN** a `server`-mode supervisor calls `list_models`
- **THEN** its `lado mcp` has loaded no module of the MCP SDK and opened no `lado.db`

#### Scenario: A session that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `list_models`
- **THEN** the CLIs are looked for and listed with the environment of the supervisor's
  `lado mcp`, as in `inprocess` mode, and that environment is written to no row, log or
  journal

#### Scenario: A list held up
- **WHEN** session A's `list_models` waits on a login shell that does not finish
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

### Requirement: A session without the record is refused by a tool that needs its environment

In `server` mode a tool that resolves the agents' environment SHALL refuse a session whose record lacks it, saying the session was started by an earlier LADO and naming `lado stop <session>` then `lado start`, before it changes anything; it SHALL never use `lado server`'s own environment instead. `inprocess` mode SHALL not refuse.

#### Scenario: A session from before the upgrade
- **WHEN** a `server`-mode session started by an earlier LADO calls `list_models`
- **THEN** the call's error is `session "<name>" was started by an earlier LADO and has no
  recorded environment for list_models; restart it: lado stop <name>, then lado start`,
  and no CLI's list command runs

#### Scenario: After a restart
- **WHEN** that session is stopped and started again, and its supervisor calls
  `list_models`
- **THEN** the call gets `inprocess` mode's result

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
- **THEN** the run is cancelled and its workers' windows closed, as in `inprocess` mode:
  a cancel runs no git and needs no agents' environment

#### Scenario: A session start from a session before the upgrade
- **WHEN** the supervisor of a `server`-mode session started by an earlier LADO calls
  `start_session` with an approved question
- **THEN** the call's error names `start_session`, `lado stop <name>` and `lado start`, and
  no row, copied artifact, tmux session or window of the new session is made

### Requirement: finish_worker runs in the server on the session's environment

In `server` mode a call of `finish_worker`, with or without `discard`, SHALL run in `lado server`, one request per call as the simple tools, its git on the agents' environment resolved from the session's record and its tmux on the session's recorded socket, never on `lado server`'s own environment or socket; `lado mcp` SHALL neither load the MCP SDK nor open a file of `LADO_HOME` for it, and its result and refusals SHALL be `inprocess` mode's.

#### Scenario: A merged worker finished
- **WHEN** a `server`-mode supervisor calls `finish_worker` for a worker whose branch is
  merged
- **THEN** the worker's window is closed, its worktree and branch are removed, its row is
  gone, the result is `inprocess` mode's, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Work thrown away
- **WHEN** a `server`-mode supervisor calls `finish_worker` with `discard` for a worker
  with commits not merged and uncommitted changes
- **THEN** the worker's window, worktree and branch are gone and the result says
  `discarded`, as in `inprocess` mode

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
  `inprocess` mode, and that environment is written to no row, log or journal

#### Scenario: A finish held up by git
- **WHEN** session A's `finish_worker` waits on a git hook that sleeps
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor calls `finish_worker` with `LADO_AGENT_API=inprocess`
- **THEN** the call runs in its own `lado mcp` on that process's environment, as before,
  and starts no login shell

### Requirement: A worker is finished by one call at a time

LADO SHALL refuse a finish of a worker whose finish still runs, from whichever process it comes (an agent's `finish_worker` in either mode, the UI's Finish button, `lado finish`), naming the worker, and change nothing for it.

#### Scenario: Finish called again while it runs
- **WHEN** a supervisor's `finish_worker` call ended past its deadline and the supervisor
  calls `finish_worker` of the same worker while the first still runs
- **THEN** the second call ends with "finish_worker of <worker> is still running; check
  list_agents", and the first finishes the worker once

#### Scenario: The human finishes while the supervisor does
- **WHEN** an `inprocess`-mode supervisor's `finish_worker` of `developer` is held in a git hook
  and the human presses Finish on `developer` in the UI, or runs `lado finish <session>
  developer`
- **THEN** the human's finish is refused with "finish_worker of developer is still running;
  check list_agents", and the supervisor's finishes the worker once

#### Scenario: A finish that died
- **WHEN** the process of a finish is killed in the middle of it, and a finish of the same
  worker is asked for again
- **THEN** it is not refused as still running

### Requirement: No agent CLI gives up on a call LADO still polls

In `server` mode LADO SHALL write, in the config it makes for each agent, a tool timeout of
its own MCP server above the longest deadline of a long tool, for every provider; the
`inprocess` mode's config SHALL stay as it is.

#### Scenario: A slow finish under Codex
- **WHEN** a Codex supervisor's `finish_worker` takes 90 s in `server` mode
- **THEN** Codex waits for the call's answer and the agent gets the finish's result, not
  Codex's own timeout

#### Scenario: The default mode
- **WHEN** an agent is launched in `inprocess` mode
- **THEN** its CLI's config carries no tool timeout for LADO's server

### Requirement: spawn_worker runs in the server on the session's environment

In `server` mode a call of `spawn_worker`, with or without `run`, SHALL run in `lado server` as a long operation, the worker's layers resolved from the session's record once per call, every git of the call on them, the launch's own variables (`LADO_AGENT_API`, `LADO_ENV_DIR`, `LADO_REPOS`) from the record and its window on the session's recorded socket, never `lado server`'s own; `lado mcp` SHALL start no login shell, read no secret layer and run no git for it.

#### Scenario: A worker started
- **WHEN** a `server`-mode supervisor calls `spawn_worker` with a task
- **THEN** the worker's window opens in its worktree on the session's socket, the result
  and warnings are `inprocess` mode's, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a `server`-mode supervisor calls `spawn_worker`
- **THEN** no login shell, no read of a secret layer and no `git worktree add` of the call
  runs in a process whose ancestor is the supervisor's `lado mcp`

#### Scenario: A server started elsewhere
- **WHEN** a `server`-mode session is started with `LADO_ENV_DIR` naming a folder with a
  variable `MARK`, `lado server` was started from a shell with another `LADO_ENV_DIR`, another
  `PATH`, another `HOME` and a variable `SERVER_ONLY`, and the supervisor calls
  `spawn_worker`
- **THEN** the worker has `MARK`, the session's `PATH` and `HOME`, `LADO_AGENT_API=server`
  and the session's `LADO_ENV_DIR`, has no `SERVER_ONLY`, and every git command of the call
  runs with the session's `PATH` and `HOME`

#### Scenario: A worker of a run
- **WHEN** a `server`-mode supervisor calls `spawn_worker` with `run` for a run whose
  worktree was removed by hand
- **THEN** the run's worktree is made again with the session's git environment, and the
  worker starts in it as in `inprocess` mode

#### Scenario: A session that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `spawn_worker`
- **THEN** the worker starts from the environment of the supervisor's `lado mcp`, as in the
  `inprocess` mode, and that environment is written to no row, log or journal

#### Scenario: A slow start of one session
- **WHEN** session A's `spawn_worker` is held in a git hook of its `git worktree add`
- **THEN** a tool call, a poll and a hook event of session B are answered within twice
  their usual time and under 1 s meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor launched with `LADO_AGENT_API=inprocess` calls `spawn_worker`
- **THEN** its `lado mcp` starts the worker in its own process, on its own environment, as
  before

### Requirement: flow_start runs in the server on the session's environment

In `server` mode a call of `flow_start` SHALL run in `lado server` as a long operation, the agents' environment resolved from the session's record once per call and every git of the call on it, never `lado server`'s own; `lado mcp` SHALL neither load the MCP SDK nor run git for it, and the run, its result and its notices SHALL be `inprocess` mode's.

#### Scenario: A run started
- **WHEN** a `server`-mode supervisor calls `flow_start` with a flow and a task
- **THEN** the run's worktree and branch are made, its first step is delivered or its
  notice returned as in `inprocess` mode, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a `server`-mode supervisor calls `flow_start`
- **THEN** no git command of the call runs in a process whose ancestor is the supervisor's
  `lado mcp`

#### Scenario: A server started elsewhere
- **WHEN** a `server`-mode session is started with `LADO_ENV_DIR` naming a folder with a
  variable `MARK`, `lado server` was started from a shell with another `PATH`, another
  `HOME` and a variable `SERVER_ONLY`, and the supervisor calls `flow_start`
- **THEN** every git command of the call runs with `MARK` and the session's `PATH` and
  `HOME`, and none with `SERVER_ONLY`

#### Scenario: A session that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `flow_start`
- **THEN** its git runs with the environment of the supervisor's `lado mcp`, as in the
  `inprocess` mode, and that environment is written to no row, log or journal

#### Scenario: A slow run start of one session
- **WHEN** session A's `flow_start` is held in a git hook of its `git worktree add`
- **THEN** a hook event, a simple tool call and a `flow_cancel` of session B are answered
  within twice their usual time and under 1 s meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor launched with `LADO_AGENT_API=inprocess` calls `flow_start`
- **THEN** its `lado mcp` starts the run in its own process, on its own environment, as
  before

### Requirement: flow_cancel runs in the server

In `server` mode a call of `flow_cancel` SHALL run in `lado server` as a long operation, its workers' windows closed on the session's recorded tmux socket; `lado mcp` SHALL not load the MCP SDK for it, and the run, the result and the refusals SHALL be `inprocess` mode's.

#### Scenario: A run cancelled
- **WHEN** a `server`-mode supervisor calls `flow_cancel` for an open run with a worker
- **THEN** the run is cancelled, the worker's window is closed on the session's socket, the
  result names the worker and the kept worktree and branch, and the supervisor's `lado
  mcp` has loaded no module of the MCP SDK

#### Scenario: The server restarts during a cancel
- **WHEN** the server dies while the front polls a `flow_cancel` operation, and a new
  server answers the poll
- **THEN** the call ends with "LADO server restarted during flow_cancel; check flow_status
  before calling it again"

#### Scenario: The default mode
- **WHEN** a supervisor launched with `LADO_AGENT_API=inprocess` calls `flow_cancel`
- **THEN** its `lado mcp` cancels the run in its own process, as before

### Requirement: A retry clears the empty leftover of a cut run start

When `flow_start` would make a run whose branch `lado/<session>/<run folder>` is already there with no run or worker of the session having it and no start of that folder running, left by a start cut before its run was recorded, LADO SHALL remove that branch and its worktree and start the run when they hold no work, saying so in the call's notices, and SHALL refuse, naming the branch and its worktree, when they hold work; a branch a run or a worker has SHALL never be removed as a leftover.

#### Scenario: An empty leftover
- **WHEN** the server died during a `flow_start` after its `git worktree add`, leaving the
  run's branch and worktree with no commit of their own and no file but the branch's (an
  ignored one counted too), and the supervisor calls `flow_start` with the same flow and
  task again
- **THEN** the leftover is removed, the run starts under the same name, and the call's
  notices say the empty worktree and branch of an earlier start were removed

#### Scenario: A leftover with work
- **WHEN** such a branch with no run holds a commit the session repository's `HEAD` lacks,
  and the supervisor calls `flow_start` that would make it again
- **THEN** the call is refused naming the branch, its worktree and the git commands that
  remove them, and the branch, its commit and its worktree are all still there

#### Scenario: Another run's branch
- **WHEN** a run `solo/x-one` is open with its worktree and no worker, and the supervisor
  calls `flow_start` of a flow `solo-x` with the name `one`, whose folder is the same
- **THEN** the call is refused with `branch lado/<session>/solo-x-one belongs to run
  solo/x-one; choose another name`, and the first run's worktree and branch are still
  there

#### Scenario: The default mode
- **WHEN** an `inprocess`-mode supervisor's `lado mcp` was killed during a `flow_start` after its
  `git worktree add`, and the supervisor calls the same `flow_start` again
- **THEN** the empty leftover is removed and the run starts, as in `server` mode

### Requirement: The UI runs a session's git on the session's environment

The UI's actions that change a session's git, the Finish button and a gate's answer that ends a run, SHALL run in `lado server` on the agents' environment resolved from the session's record and on its recorded tmux socket, in both modes, never on `lado server`'s own; for a session whose agents inherit their environment it SHALL be `lado server`'s own with the record's settings over it; a session whose record lacks it SHALL be refused before anything changes.

#### Scenario: Finish from the UI
- **WHEN** `lado server` was started from a shell with another `PATH`, another `HOME` and a
  variable `SERVER_ONLY`, and the human presses Finish on a merged worker of a session
  started with `LADO_ENV_DIR` naming a folder with a variable `MARK`
- **THEN** the worker's worktree and branch are removed by git commands that run with
  `MARK` and the session's `PATH` and `HOME`, none with `SERVER_ONLY`, and its window is
  closed on the session's socket

#### Scenario: A gate's answer that ends a run
- **WHEN** the human approves in the UI a gate whose approval ends a run with its branch
  merged
- **THEN** the run's worktree and branch are removed by git commands that run with the
  session's mark, as for Finish

#### Scenario: The default mode
- **WHEN** a session started with `LADO_AGENT_API=inprocess` has a merged worker and the
  human presses Finish in the UI
- **THEN** its git runs with the session's mark, `PATH` and `HOME`, as in `server` mode

#### Scenario: A session from before the upgrade
- **WHEN** the human presses Finish in the UI on a worker of a session started by an earlier
  LADO
- **THEN** the UI shows the refusal naming `lado stop <name>` and `lado start`, and the
  worker's window, worktree, branch and row are all still there

### Requirement: start_session runs in the server on the calling session's record

In `server` mode a call of `start_session` SHALL run in `lado server` as a long operation, acting for the calling session: the new session SHALL record the caller's tmux socket, Agent API mode, timings and the sources of its agents' environment, its layers resolved once from them, never `lado server`'s own; no login shell, git, tmux or `lado loop` of the call SHALL run in the supervisor's `lado mcp` or below it, whoever started the server.

#### Scenario: A session started
- **WHEN** a `server`-mode supervisor calls `start_session` with a question the human
  approved
- **THEN** the new session runs with the brief queued for its supervisor, the result and
  warnings are `inprocess` mode's, the new session's passes run in the server, and the
  caller's `lado mcp` has loaded no module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a `server`-mode supervisor calls `start_session`, and its `lado mcp` did not
  start the server
- **THEN** no login shell, no git, no tmux command and no `lado loop` of the call runs in a
  process whose ancestor is the supervisor's `lado mcp`

#### Scenario: A server the supervisor's lado mcp started
- **WHEN** the supervisor's `lado mcp` started the server on demand, and the supervisor
  calls `start_session`
- **THEN** the server makes the start, and no login shell, no git, no tmux command and no
  `lado loop` of the call runs in a process whose ancestor is the supervisor's `lado mcp`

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
  the caller's `lado mcp`, as in `inprocess` mode, and that environment is written to no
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
- **WHEN** a supervisor launched with `LADO_AGENT_API=inprocess` calls `start_session`
- **THEN** its `lado mcp` starts the session in its own process, on its own environment,
  as before

### Requirement: lado update resumes each session in the mode it recorded

`lado update` SHALL resume each session it stopped in the mode the session recorded (`inprocess` when none), whatever its own mode; to a release before `server` became the default, in the updater's own `LADO_AGENT_API`, else `inprocess`. It SHALL bring the server back first when any session resumes in `server` mode. The command LADO prints to resume a session by hand SHALL name `LADO_AGENT_API=<mode>` when that mode is not the one a start from the printing process would take.

#### Scenario: An update from a shell without the variable
- **WHEN** session `s` runs, started with `LADO_AGENT_API=server`, and the human runs
  `lado update` from a shell where `LADO_AGENT_API` is unset
- **THEN** the server comes back first, `s` resumes in `server` mode, and no `lado loop`
  runs for it

#### Scenario: An update from the UI
- **WHEN** `lado ui` started the server from a shell without the variable, session `s` runs
  in `server` mode, and the human starts the update from the UI
- **THEN** `s` resumes in `server` mode after the server is back

#### Scenario: Sessions of both modes
- **WHEN** session `a` runs in `server` mode, session `b` in `inprocess` mode, and the
  human runs `lado update` with `LADO_AGENT_API=server`
- **THEN** `a` resumes in `server` mode and `b` in `inprocess` mode with its `lado loop`

#### Scenario: A session that did not resume
- **WHEN** a `server`-mode session fails to resume during an update run with
  `LADO_AGENT_API=inprocess`
- **THEN** the line that tells how to resume it starts `LADO_AGENT_API=server lado start`;
  run without the variable, where a start takes `server` mode, the line names no mode

#### Scenario: Back to a release before the default
- **WHEN** session `s` runs recorded `server` and the human runs `lado update 0.51.0` from a
  shell without the variable
- **THEN** `s` resumes on 0.51.0 in `inprocess` mode with its `lado loop`

#### Scenario: Back with server mode asked for
- **WHEN** session `s` runs recorded `server` and the human runs
  `LADO_AGENT_API=server lado update 0.51.0`
- **THEN** `s` resumes on 0.51.0 in `server` mode, after the server

### Requirement: A client gives up at once while LADO keeps the server down

A client that finds nothing listening SHALL tell LADO's own hold from a server starting:
when the server's lock and the update's lock (`LADO_HOME/update.lock`) are both held, it
SHALL start no server and `hooks.log` SHALL say LADO keeps the server down; a hook SHALL
queue its event at once, and the front of `lado mcp` SHALL try again within its 10 s. It
SHALL never make the update's lock file. With the server's lock alone held, it SHALL retry
as for a server starting.

#### Scenario: A notification during an uninstall
- **WHEN** `lado uninstall` has stopped the server and an agent being stopped runs a hook
- **THEN** the hook ends within 1 s, `hooks.log` says LADO keeps the server down, and no
  `update.lock` is made after the home is deleted

#### Scenario: lado ui's restart
- **WHEN** `lado ui --host 0.0.0.0` holds the server's lock to restart it and a hook that
  needs an answer finds nothing listening
- **THEN** the hook retries and gets its answer from the restarted server

#### Scenario: An agent starting while an update moves the server
- **WHEN** an update holds its lock and moves the server with `lado ui --port`, keeping it
  down for 2 s, and an agent's `lado mcp` starts in that time
- **THEN** it lists LADO's tools from the moved server and records the launch ready

#### Scenario: An update longer than the front's wait
- **WHEN** an update keeps the server down past 10 s and an agent's `lado mcp` starts
- **THEN** it ends after trying for its 10 s, saying the LADO server is unreachable

### Requirement: A queued entry says why it waits

A client SHALL write into every entry it queues why the server did not take it: `late`
when the server took the connection and gave no answer in time or answered 503 that it is
busy, `starting` when nothing listened while a server was starting or LADO kept it down,
and `unreachable` otherwise. The server SHALL read an entry without this field as
`unreachable`.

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
- **THEN** the event is queued with the cause `starting`: the server LADO brings back
  applies it with no notice unless it waited over a minute

#### Scenario: The connection ends before the answer
- **WHEN** a hook's request went out whole and the connection ended before the answer
  (the server died)
- **THEN** the event is queued with the cause `unreachable`

#### Scenario: An entry from an earlier LADO
- **WHEN** the server reads an entry without the cause
- **THEN** it applies it as before and counts it as `unreachable`
