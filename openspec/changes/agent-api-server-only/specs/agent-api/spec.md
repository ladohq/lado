## RENAMED Requirements

- FROM: `### Requirement: A database of another schema is told through the server as in one process`
- TO: `### Requirement: A database of another schema is told through the server`

- FROM: `### Requirement: The simple tools run in the server in server mode`
- TO: `### Requirement: The simple tools run in the server`

## ADDED Requirements

### Requirement: Only one process runs a session's passes at a time

The server SHALL take the session's lock (`LADO_HOME/loop/<session>.lock`) before its
first pass and hold it until its thread ends; while another process holds it the server
SHALL run none of the session's passes and SHALL try again within a second after it is free.

#### Scenario: Another process holds the lock
- **WHEN** a process of an earlier LADO holds the lock of a running session's passes and
  the server starts
- **THEN** the server runs none of its passes while that lock is held, and takes them
  within a second after it is free


### Requirement: An agent launched without the server's address fails cleanly

A hook whose environment has no `LADO_AGENT_API_ADDRESS`, as an agent launched by an older LADO that ran its hooks' server half in their own process has (and no queue folder), SHALL write one line to the `hooks.log` under its environment's `LADO_HOME`, saying the agent was launched by an older LADO and its session must be restarted, and SHALL exit 0, printing nothing, queueing nothing, starting no server and computing no path of LADO and no address.

#### Scenario: A turn's end after an upgrade outside lado update
- **WHEN** an agent launched by LADO 0.51.0, with no `LADO_AGENT_API_ADDRESS` and no
  `LADO_AGENT_API_QUEUE`, ends a turn after LADO was upgraded with `uv tool upgrade` while
  its session ran
- **THEN** its `Stop` hook exits 0 at once and prints nothing, `hooks.log` under its
  `LADO_HOME` has one line saying the agent was launched by an older LADO and its session
  must be restarted, nothing is queued, no `lado server` is started and `lado.db` is as
  before

#### Scenario: A notification of such an agent
- **WHEN** the same agent's `PostToolUse` hook runs
- **THEN** it ends at once with exit 0 and no output, makes no attempt to reach a server,
  and writes the same line

#### Scenario: No LADO_HOME either
- **WHEN** such a hook's environment has no `LADO_HOME`
- **THEN** it exits 0 printing nothing, and writes no file

#### Scenario: After the session's restart
- **WHEN** the session of such an agent is stopped and started again
- **THEN** its agents have `LADO_AGENT_API_ADDRESS` and `LADO_AGENT_API_QUEUE`, and their
  hooks reach the server

### Requirement: A front without the server's address answers with the restart notice

A `lado mcp` whose environment has no `LADO_AGENT_API_ADDRESS` SHALL write the notice of an older LADO's launch once to `hooks.log` under its environment's `LADO_HOME`, answer `initialize` with instructions carrying its sentence, the lists of tools, prompts and resources with empty lists, each `tools/call` with an error result carrying it, `ping` with an empty result, and any other request with a JSON-RPC error carrying it; it SHALL never crash nor load the MCP SDK.

#### Scenario: A front started after an upgrade outside lado update
- **WHEN** the CLI of an agent launched by LADO 0.51.0, with no `LADO_AGENT_API_ADDRESS`,
  starts `lado mcp` anew after LADO was upgraded with `uv tool upgrade`, and sends
  `initialize` and `tools/list`
- **THEN** `initialize` is answered with instructions saying the agent was launched by an
  older LADO and its session must be restarted, `tools/list` gets an empty list,
  `hooks.log` under its `LADO_HOME` has that line once, and no module of the MCP SDK is
  loaded

#### Scenario: A tool call
- **WHEN** such a front gets a `tools/call` of `send_message`
- **THEN** it answers with an error result carrying the same sentence, sends nothing to any
  server, and keeps running

#### Scenario: Another request
- **WHEN** such a front gets `resources/read` or `prompts/get`
- **THEN** it answers with a JSON-RPC error carrying the same sentence, and keeps running

#### Scenario: The lists
- **WHEN** such a front gets `prompts/list` and `resources/list`
- **THEN** each is answered with an empty list

#### Scenario: The input ends
- **WHEN** the CLI closes such a front's input
- **THEN** it ends with code 0, `hooks.log` still having one line from it

### Requirement: A session of an earlier Agent API record resumes in the one way left

A session whose record names an Agent API mode, as an earlier LADO wrote it, or names none SHALL resume after `lado update` and at `lado start` or `lado attach` as any session, its passes in the server, and LADO SHALL print nothing about an Agent API mode: not in the update's plan, a resume command, `lado doctor` or the UI. An update to an earlier release SHALL run that release's `lado start` with the updater's environment.

#### Scenario: A session an earlier LADO recorded the old way
- **WHEN** session `s` runs, recorded by LADO 0.52.0 with the mode that ran the server half
  in the agent's process, and the human runs `lado update`
- **THEN** `s` resumes after the server is back, its passes run in the server, and neither
  the update's plan nor its output names a mode

#### Scenario: A session that recorded no mode
- **WHEN** a stopped session whose record names no mode is resumed by `lado start` or from
  the UI
- **THEN** its passes run in the server, and nothing is printed about a mode

#### Scenario: A resume command
- **WHEN** a session fails to resume during an update
- **THEN** the line that tells how to resume it names no Agent API variable

#### Scenario: Back to a release before 0.52.0rc1
- **WHEN** the human runs `lado update 0.51.0` while sessions run
- **THEN** each session is resumed by 0.51.0's own `lado start` with the updater's
  environment, and the UI server comes back after the sessions

#### Scenario: Back to a release of 0.52
- **WHEN** the human runs `lado update 0.52.0` while sessions run
- **THEN** the UI server comes back first, then each session is resumed by 0.52.0's own
  `lado start` with the updater's environment

### Requirement: The variable of the removed mode changes nothing and prints nothing

LADO SHALL ignore the variable that once chose the Agent API's mode (named in CHANGELOG's 0.53.0 Upgrade section) in its own environment, whatever its value, and print no warning for it; every launch SHALL give the agent `LADO_AGENT_API_ADDRESS` and `LADO_AGENT_API_QUEUE` and not that variable, and a client SHALL never read it.

#### Scenario: The old way back asked for
- **WHEN** the human runs `lado start` with the variable set to the value that once ran the
  server half in the agent's process
- **THEN** the session starts as without it, its agents' hooks reach the server, and no
  line names the variable

#### Scenario: A value once refused
- **WHEN** an agent is launched with the variable set to `remote`
- **THEN** the launch is not refused, and sets no such variable in the agent's environment

#### Scenario: Set in an agent's environment
- **WHEN** a hook runs with the variable in its environment beside
  `LADO_AGENT_API_ADDRESS`
- **THEN** it reaches the server at that address as without it

### Requirement: A refused launch fails later messages and says why

A message sent to a launch marked refused SHALL fail at once with the reason
and the way out in the send's result, the agent SHALL show `waiting` with that reason until
its next launch, and the error journal SHALL get one line per launch and reason, however
many of its requests are refused.

#### Scenario: A key removed under a running worker
- **WHEN** the key file is removed under a running worker
- **THEN** its next hook marks the launch, the worker shows `waiting` with the
  reason and `lado stop`, then `lado start`, and the error journal has one line for it

#### Scenario: A message after the mark
- **WHEN** the supervisor sends w1 a message after w1's launch was marked
- **THEN** `send_message` answers that it was not delivered, with the reason and `lado
  stop`, then `lado start`, and nothing is typed into w1's window

### Requirement: A session's passes run in the server

The passes of every running session SHALL run in `lado server`, in a thread of that
session, whatever Agent API mode an earlier LADO recorded for it, and LADO SHALL start no
process of its own for them: not at its start or resume, nor from an agent's
`start_session` tool, nor at `lado attach`, nor at the container's resume. LADO SHALL have
no command that runs a session's passes.

#### Scenario: A message not confirmed
- **WHEN** a session is started and a message to an idle agent is not confirmed
- **THEN** no process but the server runs the session's passes, and the server's pass types
  the message again after its retry delay

#### Scenario: A window closed without a hook
- **WHEN** an agent's window of a session closes without a hook
- **THEN** the server's pass marks the agent gone and its lead is told

#### Scenario: A session started by the supervisor
- **WHEN** a supervisor starts a session with its `start_session` tool
- **THEN** no process of the supervisor's tree runs the new session's passes, and its
  passes run in the server within a second of its start

#### Scenario: A session an earlier LADO recorded
- **WHEN** a session an earlier LADO recorded in the mode that ran its passes in a process of
  their own is resumed
- **THEN** its passes run in the server, and no other process runs them

### Requirement: The on-disk queue lives where the launch says and holds only what can wait

Each launch SHALL get the path of its own queue folder in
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
- **WHEN** an agent is launched
- **THEN** its folder `agent-api-queue/<launch>` under the agent's state folder exists with
  mode 700, `LADO_AGENT_API_QUEUE` names it, and the folders of the agent's earlier launches
  are gone

#### Scenario: A session an earlier LADO recorded
- **WHEN** an agent of a session an earlier LADO recorded in another Agent API mode is launched
  again
- **THEN** it gets `LADO_AGENT_API_QUEUE` and its queue folder, as any launch

#### Scenario: A launch from before the queue
- **WHEN** a hook has `LADO_AGENT_API_ADDRESS` but no `LADO_AGENT_API_QUEUE`, and its
  server stays unreachable
- **THEN** it follows its class's rule, writes nothing to disk but `hooks.log`, and its line
  says "not queued: no queue folder"

#### Scenario: What is queued
- **WHEN** the server stays unreachable for a hook's event, its `/hook/done` or a client's
  `/errors`, or a request of either went out and got no answer within the budget
- **THEN** the event, the print's confirmation or the error report is queued, each as one
  entry with the event's id

### Requirement: The server holds back its retyping after its own start

LADO SHALL not type a message again into, nor fail it for, an agent's launch
while no server runs, nor after the server's start while the agent's last contact was
before that start, until the agent made a request or 60 s passed since the start; the
usual retry delays SHALL then count from that moment.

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
- **WHEN** a message reaches an agent through `lado mcp` while the server is
  down, the agent takes it, and the server is back 20 s later
- **THEN** it is typed once, its receipt is applied from the queue, and so is the answer to
  it

#### Scenario: A message left after the server's start
- **WHEN** an agent whose last contact came after the server's start leaves a typed message
  unconfirmed
- **THEN** it is typed again after 15 s as before

### Requirement: The server half acts on the agent's launch, not on the server's environment

The server half SHALL take what a hook event needs of the agent's launch from what LADO recorded for it, never from `lado server`'s own environment: the model server the agent runs on from the launch's files, the keys to scrub from LADO's kept keys, and the tmux socket to type into from the session's record. A client SHALL never send a key.

#### Scenario: A session on its own tmux socket
- **WHEN** a session started with `LADO_TMUX_SOCKET=other` runs while
  `lado server` runs on the default socket, and a message to its idle agent is handed over
  at a hook
- **THEN** the message is typed into the agent's window on the socket `other`, and nothing
  is typed on the default socket

#### Scenario: A session without a recorded socket
- **WHEN** a hook of a session whose record names no tmux socket would
  type a message
- **THEN** nothing is typed by that hook, `hooks.log` gets one line naming the session and
  `lado stop` then `lado start`, the error journal gets none, and the message stays to be
  typed by the session loop

#### Scenario: An environment other than the launch's record
- **WHEN** a hook runs in an agent whose environment names another model server or tmux socket
  than its launch's record
- **THEN** the server half acts on the record, never on the agent's environment

### Requirement: lado start brings up the server

`lado start`, every form, SHALL make sure the server of its `LADO_HOME`
runs and answers before it launches an agent, starting it and waiting up to 15 s when it
does not, and SHALL say when it started one; a server that does not come up SHALL refuse
the start with its reason and `server.log`, nothing made. `lado attach` SHALL start a
server that is down without waiting.

#### Scenario: No server yet
- **WHEN** no server runs, and the human runs `lado start`
- **THEN** it prints `lado: started the LADO server for the agents: <url> (pid <n>)`, the
  server runs, and the supervisor's session-start hook is answered live

#### Scenario: A server that runs
- **WHEN** the server runs and the human runs `lado start`
- **THEN** no second server is started and no line is printed about it

#### Scenario: A server that cannot come up
- **WHEN** `/tmp/lado-<uid>` is a link and the human runs `lado start`
- **THEN** the start is refused with the server's reason and the path of `server.log`, exit
  1, and no session is made

#### Scenario: A session an earlier LADO recorded
- **WHEN** no server runs, and the human resumes a session an earlier LADO recorded in another
  Agent API mode
- **THEN** `lado start` starts the server before it launches an agent, as for any session

### Requirement: lado start and lado attach restart a server of another LADO

When the server of its `LADO_HOME` answers but its `server.json` names another LADO version,
`lado start` (before any launch) and `lado attach` SHALL stop it, start their own on the
same address, wait for it and say so, keeping the old one down until then. One that does not
stop SHALL refuse the start, naming both versions and `lado server stop --force`, and only
warn at an attach. No agent's hook and no `lado mcp` SHALL stop a server.

#### Scenario: An upgrade outside lado update
- **WHEN** an earlier LADO's server still runs after `uv tool install` of this one, and the
  human runs `lado stop s`, then `lado start` of `s`
- **THEN** it prints `lado: restarted the LADO server for the agents: <old> -> <new>, <url>
  (pid <n>)`, the server that runs is this LADO's on the same address, and it runs `s`'s
  passes

#### Scenario: lado attach
- **WHEN** an earlier LADO's server runs and the human runs `lado attach s` of a running
  session
- **THEN** it prints `lado: restarted the LADO server: <old> -> <new>` on stderr and attaches

#### Scenario: The old server does not stop
- **WHEN** the other version's server does not end within its stop's limit
- **THEN** `lado start` exits 1 naming both versions and `lado server stop --force`, and no
  session is made

#### Scenario: A hook meets the other version
- **WHEN** an agent's hook runs while an earlier LADO's server runs
- **THEN** that server is not stopped

### Requirement: The front loads no MCP SDK

`lado mcp` SHALL never import the MCP SDK: it SHALL send every request of
the client to the server, a `tools/call` as a tool call and any other request with an id
as housekeeping, both answered by the server's SDK for the agent's tool set, and SHALL send
a notification nowhere; a `tools/call` without a tool's name SHALL get the front's own
invalid-params error. It SHALL neither read nor write `LADO_HOME/mcp-cache/`.

#### Scenario: Started and listed
- **WHEN** an agent's CLI has its handshake and tool list answered
- **THEN** no module of the MCP SDK is loaded in its `lado mcp`, and `LADO_HOME` has no
  `mcp-cache` folder

#### Scenario: The first tool call
- **WHEN** that agent then calls `list_agents`
- **THEN** the server answers it with the agents of the session, and no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A tool the server does not run yet
- **WHEN** a supervisor's `lado mcp` gets a `start_session` call, the last tool once made
  in the front
- **THEN** the server makes it and returns its result, and no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A request outside the housekeeping
- **WHEN** an agent's CLI sends `resources/read`, or calls a tool no agent has
- **THEN** each gets the answer of the server's SDK, and
  no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A session an earlier LADO recorded
- **WHEN** an agent of a session an earlier LADO recorded in another Agent API mode is launched
  again
- **THEN** its `lado mcp` sends every request to the server and loads no module of the MCP SDK

### Requirement: finish_worker runs in the server on its session's environment

A call of `finish_worker`, with or without `discard`, SHALL run in `lado server`, one request per call as the simple tools, its git on the agents' environment resolved from the session's record and its tmux on the session's recorded socket, never on `lado server`'s own environment or socket; `lado mcp` SHALL neither load the MCP SDK nor open a file of `LADO_HOME` for it.

#### Scenario: A merged worker finished
- **WHEN** a supervisor calls `finish_worker` for a worker whose branch is merged
- **THEN** the worker's window is closed, its worktree and branch are removed, its row is
  gone, the result says so, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Work thrown away
- **WHEN** a supervisor calls `finish_worker` with `discard` for a worker
  with commits not merged and uncommitted changes
- **THEN** the worker's window, worktree and branch are gone and the result says
  `discarded`

#### Scenario: A server started elsewhere
- **WHEN** a session is started from a shell whose `PATH` holds a `git` of its
  own, `lado server` was started from a shell with another `PATH` and another `HOME`, and
  the supervisor calls `finish_worker`
- **THEN** every git command of the call runs with the session's `PATH` and `HOME`, and
  none with the server's

#### Scenario: A session on its own tmux socket
- **WHEN** a session runs on tmux socket `other` while `lado server` was
  started on the default socket, and its supervisor calls `finish_worker`
- **THEN** the worker's window is closed on the socket `other`, and no tmux command runs on
  the default socket

#### Scenario: A session that inherits its environment
- **WHEN** a session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `finish_worker`
- **THEN** its git runs with the environment of the supervisor's `lado mcp`, and that environment is written to no row, log or journal

#### Scenario: A finish held up by git
- **WHEN** session A's `finish_worker` waits on a git hook that sleeps
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

#### Scenario: A supervisor's finish_worker
- **WHEN** a supervisor calls `finish_worker`
- **THEN** the call runs in the server, and the supervisor's `lado mcp` starts no login shell and
  runs no git

### Requirement: No agent CLI gives up on a call that LADO still polls

LADO SHALL write, in the config it makes for each agent, a tool timeout of its own MCP
server above the longest deadline of a long tool, for every provider.

#### Scenario: A slow finish under Codex
- **WHEN** a Codex supervisor's `finish_worker` takes 90 s
- **THEN** Codex waits for the call's answer and the agent gets the finish's result, not
  Codex's own timeout

#### Scenario: Any provider's launch
- **WHEN** an agent of any provider is launched
- **THEN** its CLI's config carries a tool timeout for LADO's server above the longest deadline of
  a long tool

### Requirement: spawn_worker runs in the server on its session's environment

A call of `spawn_worker`, with or without `run`, SHALL run in `lado server` as a long operation, the worker's layers resolved from the session's record once per call, every git of the call on them, the launch's own variables (`LADO_ENV_DIR`, `LADO_REPOS`) from the record and its window on the session's recorded socket, never `lado server`'s own; `lado mcp` SHALL start no login shell, read no secret layer and run no git for it.

#### Scenario: A worker started
- **WHEN** a supervisor calls `spawn_worker` with a task
- **THEN** the worker's window opens in its worktree on the session's socket, the result
  gives its row, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a supervisor calls `spawn_worker`
- **THEN** no login shell, no read of a secret layer and no `git worktree add` of the call
  runs in a process whose ancestor is the supervisor's `lado mcp`

#### Scenario: A server started elsewhere
- **WHEN** a session is started with `LADO_ENV_DIR` naming a folder with a variable
  `MARK`, `lado server` was started from a shell with another `LADO_ENV_DIR`, another
  `PATH`, another `HOME` and a variable `SERVER_ONLY`, and the supervisor calls
  `spawn_worker`
- **THEN** the worker has `MARK`, the session's `PATH` and `HOME` and the session's
  `LADO_ENV_DIR`, has no `SERVER_ONLY`, and every git command of the call
  runs with the session's `PATH` and `HOME`

#### Scenario: A worker of a run
- **WHEN** a supervisor calls `spawn_worker` with `run` for a run whose
  worktree was removed by hand
- **THEN** the run's worktree is made again with the session's git environment, and the
  worker starts in it

#### Scenario: A session that inherits its environment
- **WHEN** a session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `spawn_worker`
- **THEN** the worker starts from the environment of the supervisor's `lado mcp`, and that environment is written to no row, log or journal

#### Scenario: A slow start of one session
- **WHEN** session A's `spawn_worker` is held in a git hook of its `git worktree add`
- **THEN** a tool call, a poll and a hook event of session B are answered within twice
  their usual time and under 1 s meanwhile

#### Scenario: A supervisor's spawn_worker
- **WHEN** a supervisor calls `spawn_worker`
- **THEN** the server starts the worker, and the supervisor's `lado mcp` starts nothing in its own
  process

### Requirement: flow_start runs in the server on its session's environment

A call of `flow_start` SHALL run in `lado server` as a long operation, the agents' environment resolved from the session's record once per call and every git of the call on it, never `lado server`'s own; `lado mcp` SHALL neither load the MCP SDK nor run git for it.

#### Scenario: A run started
- **WHEN** a supervisor calls `flow_start` with a flow and a task
- **THEN** the run's worktree and branch are made, its first step is delivered or its
  notice returned, and the supervisor's `lado mcp` has loaded no
  module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a supervisor calls `flow_start`
- **THEN** no git command of the call runs in a process whose ancestor is the supervisor's
  `lado mcp`

#### Scenario: A server started elsewhere
- **WHEN** a session is started with `LADO_ENV_DIR` naming a folder with a
  variable `MARK`, `lado server` was started from a shell with another `PATH`, another
  `HOME` and a variable `SERVER_ONLY`, and the supervisor calls `flow_start`
- **THEN** every git command of the call runs with `MARK` and the session's `PATH` and
  `HOME`, and none with `SERVER_ONLY`

#### Scenario: A session that inherits its environment
- **WHEN** a session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `flow_start`
- **THEN** its git runs with the environment of the supervisor's `lado mcp`, and that environment is written to no row, log or journal

#### Scenario: A slow run start of one session
- **WHEN** session A's `flow_start` is held in a git hook of its `git worktree add`
- **THEN** a hook event, a simple tool call and a `flow_cancel` of session B are answered
  within twice their usual time and under 1 s meanwhile

#### Scenario: A supervisor's flow_start
- **WHEN** a supervisor calls `flow_start`
- **THEN** the server starts the run, and the supervisor's `lado mcp` starts nothing in its own
  process

### Requirement: flow_cancel runs in the LADO server

A call of `flow_cancel` SHALL run in `lado server` as a long operation, its workers' windows closed on the session's recorded tmux socket; `lado mcp` SHALL not load the MCP SDK for it.

#### Scenario: A run cancelled
- **WHEN** a supervisor calls `flow_cancel` for an open run with a worker
- **THEN** the run is cancelled, the worker's window is closed on the session's socket, the
  result names the worker and the kept worktree and branch, and the supervisor's `lado
  mcp` has loaded no module of the MCP SDK

#### Scenario: The server restarts during a cancel
- **WHEN** the server dies while the front polls a `flow_cancel` operation, and a new
  server answers the poll
- **THEN** the call ends with "LADO server restarted during flow_cancel; check flow_status
  before calling it again"

#### Scenario: A supervisor's flow_cancel
- **WHEN** a supervisor calls `flow_cancel`
- **THEN** the server cancels the run, and the supervisor's `lado mcp` closes no window itself

### Requirement: A retry clears the empty leftovers of a cut run start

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

#### Scenario: Its lado mcp killed meanwhile
- **WHEN** the supervisor's `lado mcp` is killed while the server runs its `flow_start`
- **THEN** the server finishes the start, and leaves no branch or worktree of it to clear

### Requirement: The UI runs a session's git on that session's environment

The UI's actions that change a session's git, the Finish button and a gate's answer that ends a run, SHALL run in `lado server` on the agents' environment resolved from the session's record and on its recorded tmux socket, never on `lado server`'s own; for a session whose agents inherit their environment it SHALL be `lado server`'s own with the record's settings over it; a session whose record lacks it SHALL be refused before anything changes.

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

#### Scenario: A session an earlier LADO recorded
- **WHEN** a session an earlier LADO recorded in another Agent API mode has a merged worker and
  the human presses Finish in the UI
- **THEN** its git runs with the session's mark, `PATH` and `HOME`, as for any session

#### Scenario: A session from before the upgrade
- **WHEN** the human presses Finish in the UI on a worker of a session started by an earlier
  LADO
- **THEN** the UI shows the refusal naming `lado stop <name>` and `lado start`, and the
  worker's window, worktree, branch and row are all still there

### Requirement: start_session runs in the server on its caller's session record

A call of `start_session` SHALL run in `lado server` as a long operation, acting for the calling session: the new session SHALL record the caller's tmux socket, timings and the sources of its agents' environment, its layers resolved once from them, never `lado server`'s own; no login shell, git, tmux or session pass of the call SHALL run in the supervisor's `lado mcp` or below it, whoever started the server.

#### Scenario: A session started
- **WHEN** a supervisor calls `start_session` with a question the human approved
- **THEN** the new session runs with the brief queued for its supervisor, the result
  names it, the new session's passes run in the server, and the
  caller's `lado mcp` has loaded no module of the MCP SDK and opened no `lado.db`

#### Scenario: Nothing of the start in the agent's process tree
- **WHEN** a supervisor calls `start_session`, and its `lado mcp` did not start the
  server
- **THEN** no login shell, no git, no tmux command and no session pass of the call runs in a
  process whose ancestor is the supervisor's `lado mcp`

#### Scenario: A server the supervisor's lado mcp started
- **WHEN** the supervisor's `lado mcp` started the server on demand, and the supervisor
  calls `start_session`
- **THEN** the server makes the start, and no login shell, no git, no tmux command and no
  session pass of the call runs in a process whose ancestor is the supervisor's `lado mcp`

#### Scenario: A server started elsewhere
- **WHEN** a session runs on the tmux socket `other`, started with
  `LADO_ENV_DIR` naming a folder with a variable `MARK`, `lado server` was started from a
  shell with the default socket, another `LADO_ENV_DIR`, `PATH` and `HOME` and a variable
  `SERVER_ONLY`, and the supervisor calls `start_session`
- **THEN** the new session's record names the socket `other` and the caller's
  `LADO_ENV_DIR`, its supervisor's window is on `other` and has `MARK`, the
  caller's `PATH` and `HOME` and no `SERVER_ONLY`

#### Scenario: A caller that inherits its environment
- **WHEN** a session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `start_session`
- **THEN** the new session records `inherit`, its supervisor starts from the environment of
  the caller's `lado mcp`, and that environment is written to no
  row, log or journal

#### Scenario: A caller started from the UI
- **WHEN** a session started from LADO's UI calls `start_session`
- **THEN** the new session records the same tmux socket as the caller, and its supervisor's
  window opens there

#### Scenario: A slow start of one session
- **WHEN** session A's `start_session` is held in its login shell
- **THEN** a tool call, a poll and a hook event of session B are answered within twice
  their usual time and under 1 s meanwhile

#### Scenario: A supervisor's start_session
- **WHEN** a supervisor calls `start_session`
- **THEN** the server makes the start, and the supervisor's `lado mcp` starts nothing in its own
  process

## MODIFIED Requirements

### Requirement: The token alone decides what an agent may call

The server SHALL take the session, agent and launch from the token and the tool set from
that agent's row (supervisor, read-only supervisor, worker, read-only, or none without a
row), and SHALL refuse a tool outside it, a supervisor's command tool to a read-only role
included. A request SHALL never name its own role or tool set. The MCP front SHALL
send its launch's token with each request it relays, and each SHALL be checked.

#### Scenario: A worker calls a supervisor's tool
- **WHEN** a worker's front sends a `spawn_worker` call
- **THEN** the server refuses it as a tool the worker does not have, and nothing is started

#### Scenario: A read-only role
- **WHEN** a read-only supervisor calls `finish_worker`
- **THEN** it is refused with "role <role> is read-only"

#### Scenario: The token goes bad in the middle
- **WHEN** a front's tool call comes after its launch's key file was removed
- **THEN** that call is refused 401 although the front's earlier calls were served

### Requirement: The protocol leans on no fact of a CLI nobody checked

The protocol SHALL hold whatever a CLI does past a hook's limit, other than Claude Code's
and Codex's `Stop`, whether Kilo and OpenCode wait for their plugin's handlers, and whether
their `dispose` runs at exit: the client ends before any limit, and an agent's end is known
from its window, not from a `session_end` hook. Each of these SHALL be checked against the
real CLI.

#### Scenario: No session end hook
- **WHEN** a Kilo agent exits and its `dispose` hook never runs
- **THEN** the session's loop finds the agent gone by its window, as it does without the
  Agent API

#### Scenario: The checks before the default
- **WHEN** a CLI's hook events are documented
- **THEN** the hook events table in `docs/design/agents.md` has no "not checked" in the rows
  this requirement names, or says why the row cannot be checked

### Requirement: An agent whose hooks are refused gets no message typed again

When a hook names an agent's current launch and LADO's key is gone or unreadable on the
server, or its version is refused with that launch's token valid, the server SHALL mark the
launch refused: its messages SHALL fail at once, their senders told, never typed again, and
the feed SHALL get one notice per launch naming the agent, the reason and the way out (`lado
stop`, then `lado start`). A token the server's key does not verify, and a refusal of an
earlier launch, SHALL mark nothing.

#### Scenario: The key is gone
- **WHEN** a worker's prompt-submit hook is refused because its token's key file is gone,
  and the supervisor sends it a message
- **THEN** the message fails at once, the supervisor is told, the feed has one notice with
  the way out, and the message is typed no more

#### Scenario: A forged token
- **WHEN** a request names w1's current launch with a token of an invented key id, while
  LADO's key is in place on the server
- **THEN** it is answered 401, w1's launch is not marked, and its messages are delivered as
  usual

#### Scenario: An earlier launch
- **WHEN** a hook of w1's earlier launch is refused after w1 was launched again
- **THEN** w1's messages are delivered to its current launch as usual and the feed has no
  notice

#### Scenario: Messages already typed
- **WHEN** w1's launch is marked while a message typed into it is unconfirmed and another
  waits in its queue
- **THEN** both fail at once, each sender is told once, and neither is typed again

#### Scenario: A version not served
- **WHEN** a hook of w1's current launch with a valid token is refused 409
  for its API version
- **THEN** the launch is marked with that reason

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
- **WHEN** a session of a Kilo, OpenCode, Claude Code or Codex supervisor starts while
  the server runs and answers, on a cold first start of the server too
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

### Requirement: The server owns the tool set and the tool list

The server SHALL give a front its agent's tool set and its answers to the MCP protocol's
housekeeping (`initialize`, `server/discover`, `ping`, the lists, `subscriptions/listen`),
one request each, made with the server's MCP SDK for that tool set and the client's protocol
version; the front SHALL keep no cache of them on disk. A front that cannot reach the
server at its start SHALL retry within 10 s and then exit with the error on stderr, before
it answers `initialize`.

#### Scenario: The list comes from the server
- **WHEN** a worker's `lado mcp` starts and the CLI asks `tools/list`
- **THEN** the front answers with the list the server gave for the worker's tool set, and
  nothing is written to a cache folder

#### Scenario: No server at the start
- **WHEN** a `lado mcp` starts while the server stays unreachable
- **THEN** it exits within about 10 s with "LADO server is unreachable" on stderr, and the
  agent's session-start hook ends as with no MCP ready

#### Scenario: A client of the 2026-07-28 protocol
- **WHEN** a CLI opens with `server/discover` carrying version 2026-07-28, then
  `subscriptions/listen` and `tools/list`
- **THEN** the front answers each with the server's answer for that version, the listen
  request gets its acknowledgment and stays open, and `mcp_ready` is recorded once, without
  the MCP SDK loaded in the front

#### Scenario: A handshake client
- **WHEN** a CLI opens with `initialize` of version 2025-06-18, then `tools/list`
- **THEN** both answers are the server's for that version, the instructions naming the
  agent

#### Scenario: The server goes away later
- **WHEN** the server is unreachable for over 10 s when the CLI asks `tools/list` again
- **THEN** that request gets an error answer "LADO server is unreachable", and `lado mcp`
  keeps running and serves the next request once the server is back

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
- **WHEN** `finish_worker` is done in 0.3 s
- **THEN** the agent gets its result in the call's one request, with no operation id and no
  poll

#### Scenario: A slow finish
- **WHEN** a worker's git hook holds `finish_worker` for 70 s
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
- **WHEN** a `git worktree add` held 70 s by a git hook makes `spawn_worker` slow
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
- **WHEN** a `git worktree add` held 70 s by a git hook makes `flow_start` slow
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
- **WHEN** the calling session's login shell holds `start_session` for 70 s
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
- **WHEN** a client has no `LADO_AGENT_API_ADDRESS`
- **THEN** it starts no server, reads no `lado.db` and ends with the notice of an older
  LADO's launch ("An agent launched without the server's address fails cleanly")

#### Scenario: A turn's end with the server stopped
- **WHEN** an agent's turn-end hook finds no socket at its address and the
  server's lock is free
- **THEN** it starts `lado server` of its `LADO_HOME` once, gets its answer within its 10 s,
  and the event is processed once

#### Scenario: A notification with the server stopped
- **WHEN** a notification hook finds nothing listening at its address
- **THEN** it starts the server and tries again within its 2 s; an event the server did not
  take by then is queued with the cause `starting`, and the started server applies it once
  from the queue without a notice

#### Scenario: The front of lado mcp
- **WHEN** an agent's `lado mcp` starts and finds no server
- **THEN** it starts the server of its `LADO_HOME` once and lists LADO's tools within its
  10 s

#### Scenario: A server that is stopping
- **WHEN** a hook's request is answered 503 `server stopping`
- **THEN** the hook starts nothing and retries as for an unreachable server

#### Scenario: A home that is gone
- **WHEN** a hook's `LADO_HOME` names a folder that does not exist
- **THEN** it starts nothing and does not make the folder

### Requirement: A database of another schema is told through the server

When a hook's request reaches `lado server` and `lado.db` is of another schema than the server's, the server SHALL answer so that the hook prints nothing and exits 0, `hooks.log` gets the line that says LADO was upgraded under a running session, nothing is written to the error journal, and `lado.db` is not changed.

#### Scenario: LADO upgraded under a running session
- **WHEN** `lado.db` is left at the schema before the server's and an
  agent's hook runs
- **THEN** the hook exits 0 printing nothing, `hooks.log` says LADO was upgraded under a
  running session and not "500 internal error", and `lado.db` is as before

### Requirement: A failure outside an event's handling is answered 503 and keeps nothing

When the server cannot process a hook event for a reason outside the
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

### Requirement: An agent's stop starts no server

The hook of an agent's stop (its CLI's session end) SHALL start no server: what the server
does not take waits in the launch's queue.

#### Scenario: An agent's stop with the server down
- **WHEN** a session is stopped (`lado stop`) while its server is down
  (killed, or stopped) and its agents' stop hooks find no server
- **THEN** they start none: their events wait in the queue, and no `lado server` of the
  home runs after the stop

### Requirement: lado server stop stops a server still starting

`lado server stop` (with `--force` while sessions run) SHALL stop a server that holds the server's lock and has not written
`server.json` yet (one a hook started a moment ago) once it writes it, and SHALL say that
no server runs only when the lock is free. A lock held without a server for 10 s (`lado
update` or `lado uninstall` keeps it down) SHALL be a refusal that says so.

#### Scenario: A stop during a hook's start
- **WHEN** an agent's hook has started the server and `lado server stop --force` runs
  before the server wrote its `server.json`
- **THEN** the command waits for it and stops that server, and says it stopped it

#### Scenario: A lock held by an update
- **WHEN** `lado server stop` runs while `lado update` holds the server's lock with no
  server running
- **THEN** after 10 s it fails, saying the lock is held and another LADO command keeps the
  server down

### Requirement: A started server runs with LADO's settings, not the agent's launch

A server started by a client or by LADO's own command SHALL get the caller's environment
without its launch's variables and tmux's, with `LADO_HOME`, `LADO_TMUX_SOCKET`,
`LADO_REPOS` and `LADO_ENV_DIR` kept, run in `LADO_HOME`, and its
`server.log` line SHALL name who started it.

#### Scenario: A server started by a worker's hook
- **WHEN** worker `w1`'s hook of session `s` starts the server
- **THEN** the server's environment has no `LADO_AGENT_TOKEN`, no `LADO_SESSION`, no
  `CLAUDE_CONFIG_DIR` and not `w1`'s `TMPDIR`, has the session's `LADO_TMUX_SOCKET`, and
  `server.log` says it was started by `hook:s/w1`

#### Scenario: The worker stops
- **WHEN** the server started by `w1`'s hook runs and `w1` is stopped, its folders removed
- **THEN** the server serves on

### Requirement: LADO's own stops keep the server down while they run

`lado update` SHALL hold the server's lock from the server's stop until its resume (from
its own start when no server runs), and `lado uninstall` from the server's stop to its end,
so no hook or command starts a server meanwhile.

#### Scenario: A session-end hook during an update
- **WHEN** `lado update` has stopped the server and an agent being stopped runs its
  session-end hook
- **THEN** the hook starts no server, and the update's resume starts the new one

#### Scenario: An update with no server running
- **WHEN** no server runs and `lado update` stops running sessions
- **THEN** their session-end hooks start no server, and the resume starts one of the new
  version

### Requirement: A message typed while the server was down is confirmed once

When LADO typed a message into an agent while no server ran, the agent's
prompt-submit hook SHALL start the server, and the message SHALL be confirmed once, never
typed again and never failed.

#### Scenario: The server stopped mid-session
- **WHEN** the server is stopped, a message is sent to idle worker `w1` and typed into its
  window
- **THEN** `w1`'s prompt-submit hook starts the server, the message is delivered once, and
  `w1`'s answer reaches its sender

### Requirement: A pass in the server acts on the session's record

A pass in the server, and a hook's server half, SHALL use the session's recorded tmux
socket and the timing settings recorded at its start (the loop's interval, the retry,
hook output and resume delays, the start hold), each recorded only when set in the
starting process, LADO's own otherwise; never the server process's environment.

#### Scenario: A server started by a hook
- **WHEN** a session is started with short retry delays and the server is later started
  by an agent's hook, whose environment has none
- **THEN** the server types a message again after the session's short delay

#### Scenario: Two sessions on two sockets
- **WHEN** two sessions of one `LADO_HOME` run on different tmux sockets
- **THEN** each session's pass sees its own windows, and neither ends as "its tmux session
  is gone"

### Requirement: The passes go on after a restart of the server

A server SHALL take the passes of every running session at its start; a
session whose server is down SHALL get its passes back when the server is started again
on demand, and no message SHALL be typed twice for the restart.

#### Scenario: The server killed and started by a hook
- **WHEN** the server is killed while a session runs, and an agent's hook
  starts it again
- **THEN** the session's passes run again within a second of the server's start, and a
  message typed before the kill is typed at most once more, after the start hold

#### Scenario: lado ls while the server is down
- **WHEN** `lado ls` runs while the server of a running session is down
- **THEN** the session's line says the LADO server does not run its passes, that
  unconfirmed messages are not retried, and `lado attach <session>` to start it

#### Scenario: lado attach while the server is down
- **WHEN** `lado attach <session>` runs on a session while the server is down
- **THEN** it starts the server, and the session's passes resume in it

### Requirement: The simple tools run in the server

The calls of `send_message`, `read_messages`, `ask_human`, `recommend`,
`list_agents`, `list_artifacts`, `read_artifact`, `write_artifact`, `flow_status` and
`flow_advance` SHALL run in `lado server`, made by LADO's MCP SDK for the token's agent and
tool set, on the session's recorded tmux socket;
`lado mcp` SHALL open no file of `LADO_HOME` for them.

#### Scenario: A message through the server
- **WHEN** a worker calls `send_message(to="supervisor", ...)`
- **THEN** the supervisor gets the message, and the worker's
  `lado mcp` has neither opened `lado.db` nor loaded the MCP SDK

#### Scenario: Concurrent calls of one agent
- **WHEN** an agent's CLI sends `list_agents` while its `flow_advance` call still runs
- **THEN** `list_agents` is answered without waiting for `flow_advance`

#### Scenario: A tool outside the agent's set
- **WHEN** a worker's front sends a `recommend` call
- **THEN** the call fails as a tool the worker does not have, and nothing is written

### Requirement: A tool call's refusal reaches the agent as its reason

A tool call that LADO refuses (no tmux server, a closed window, a session that is not
running, a run that cannot move, any of LADO's own refusals) SHALL end with the refusal's
text as the tool's error, never with "internal error"; the route SHALL
answer 500 only for a failure of LADO's own, journaled with its trace.

#### Scenario: The recipient's window is closed
- **WHEN** an agent sends a message to an agent whose window was closed
- **THEN** the call's error is LADO's refusal that the recipient's window is closed

#### Scenario: A run that waits for the human
- **WHEN** a worker calls `flow_advance` on a run waiting at a gate
- **THEN** the call's error says the run waits for the human

### Requirement: The messages a tool's result carries are taken with its answer

The agent's waiting messages SHALL be taken for a tool's result in the
transaction that keeps the call's answer, and only while the front still waits for that
answer; a call finished past the front's wait SHALL take none, and they SHALL go as at a
turn's end.

#### Scenario: A message waiting during a call
- **WHEN** a message reaches a busy agent and the agent then calls
  `list_agents`
- **THEN** the call's result carries the message's line, and the message is not typed again at the turn's end

#### Scenario: A call finished too late
- **WHEN** a call is answered after the front stopped waiting for it
- **THEN** no waiting message is taken for it, and they are delivered at the agent's turn
  end

### Requirement: list_models runs in the server on the session's environment

A call of `list_models` SHALL run in `lado server`, one request per call as the simple tools, with the agents' environment resolved from the session's record and the secret layers read at the call, never from `lado server`'s own environment; `lado mcp` SHALL neither load the MCP SDK nor open a file of `LADO_HOME` for it.

#### Scenario: A server started elsewhere
- **WHEN** a session is started with `LADO_ENV_DIR` naming a folder with a
  variable file, `lado server` was started from a shell with another `LADO_ENV_DIR` and
  another `PATH`, and the supervisor calls `list_models`
- **THEN** the CLIs' list commands run with the session's folder's variable and the
  session's `PATH`, and with nothing of the server's own folder or `PATH`

#### Scenario: No SDK in the front
- **WHEN** a supervisor calls `list_models`
- **THEN** its `lado mcp` has loaded no module of the MCP SDK and opened no `lado.db`

#### Scenario: A session that inherits its environment
- **WHEN** a session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `list_models`
- **THEN** the CLIs are looked for and listed with the environment of the supervisor's
  `lado mcp`, and that environment is written to no row, log or
  journal

#### Scenario: A list held up
- **WHEN** session A's `list_models` waits on a login shell that does not finish
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

### Requirement: A session without the record is refused by a tool that needs its environment

A tool that resolves the agents' environment SHALL refuse a session whose record lacks it, saying the session was started by an earlier LADO and naming `lado stop <session>` then `lado start`, before it changes anything; it SHALL never use `lado server`'s own environment instead.

#### Scenario: A session from before the upgrade
- **WHEN** a session started by an earlier LADO calls `list_models`
- **THEN** the call's error is `session "<name>" was started by an earlier LADO and has no
  recorded environment for list_models; restart it: lado stop <name>, then lado start`,
  and no CLI's list command runs

#### Scenario: After a restart
- **WHEN** that session is stopped and started again, and its supervisor calls
  `list_models`
- **THEN** the call lists the models

#### Scenario: A finish in a session from before the upgrade
- **WHEN** the supervisor of a session started by an earlier LADO calls `finish_worker`
- **THEN** the call's error names `finish_worker`, `lado stop <name>` and `lado start`, and
  the worker's window, worktree, branch and row are all still there

#### Scenario: A spawn in a session from before the upgrade
- **WHEN** the supervisor of a session started by an earlier LADO calls `spawn_worker`
- **THEN** the call's error names `spawn_worker`, `lado stop <name>` and `lado start`, and
  no worktree, branch, row or window of a worker is made

#### Scenario: A run start in a session from before the upgrade
- **WHEN** the supervisor of a session started by an earlier LADO calls `flow_start`
- **THEN** the call's error names `flow_start`, `lado stop <name>` and `lado start`, and no
  worktree, branch or row of a run is made

#### Scenario: A run's end in a session from before the upgrade
- **WHEN** an agent of a session started by an earlier LADO calls
  `flow_advance` with an outcome that ends its run
- **THEN** the call's error names `flow_advance`, `lado stop <name>` and `lado start`, the
  run stays in its step, open, and its worktree, branch and workers are all still there

#### Scenario: A cancel in a session from before the upgrade
- **WHEN** the supervisor of a session started by an earlier LADO calls `flow_cancel`
- **THEN** the run is cancelled and its workers' windows closed: a cancel runs no git and needs no agents' environment

#### Scenario: A session start from a session before the upgrade
- **WHEN** the supervisor of a session started by an earlier LADO calls
  `start_session` with an approved question
- **THEN** the call's error names `start_session`, `lado stop <name>` and `lado start`, and
  no row, copied artifact, tmux session or window of the new session is made

### Requirement: A worker is finished by one call at a time

LADO SHALL refuse a finish of a worker whose finish still runs, from whichever process it comes (an agent's `finish_worker`, the UI's Finish button, `lado finish`), naming the worker, and change nothing for it.

#### Scenario: Finish called again while it runs
- **WHEN** a supervisor's `finish_worker` call ended past its deadline and the supervisor
  calls `finish_worker` of the same worker while the first still runs
- **THEN** the second call ends with "finish_worker of <worker> is still running; check
  list_agents", and the first finishes the worker once

#### Scenario: The human finishes while the supervisor does
- **WHEN** a supervisor's `finish_worker` of `developer` is held in a git hook
  and the human presses Finish on `developer` in the UI, or runs `lado finish <session>
  developer`
- **THEN** the human's finish is refused with "finish_worker of developer is still running;
  check list_agents", and the supervisor's finishes the worker once

#### Scenario: A finish that died
- **WHEN** the process of a finish is killed in the middle of it, and a finish of the same
  worker is asked for again
- **THEN** it is not refused as still running

### Requirement: A run's end runs its git on the session's environment

When `lado server` ends a run (a `flow_advance`, the human's answer to a gate in the UI) and removes its worktree and branch, every git command of that end SHALL run on the agents' environment resolved from the session's record, resolved before the run's move is stored, and its workers' windows SHALL close on the session's recorded socket; a session whose record lacks it SHALL be refused before the move is stored.

#### Scenario: The last step reported
- **WHEN** `lado server` was started from a shell with another `PATH`, another `HOME` and a
  variable `SERVER_ONLY`, and an agent's `flow_advance` ends a run whose
  branch is merged
- **THEN** the run's worktree and branch are removed by git commands that run with the
  session's mark, `PATH` and `HOME` and none with `SERVER_ONLY`, and its workers' windows
  are closed on the session's socket

#### Scenario: A move that does not end the run
- **WHEN** an agent's `flow_advance` moves its run to a next step
- **THEN** no login shell starts and no agents' environment is resolved for the call

#### Scenario: Outside the server
- **WHEN** the human answers a gate with `lado answer` in a terminal and the run ends
- **THEN** its git runs on that process's environment, as before

### Requirement: Only lado attach starts the server past its throttle

A start of a session that is already running SHALL bring its passes back without forcing a server start past the 10 s throttle: in `lado server`'s own process it SHALL wake the server's keeper and start no process, elsewhere it SHALL ask the starter within its throttle; only `lado attach` SHALL force a start.

#### Scenario: lado start of a live session
- **WHEN** a session runs, its server is down, a server was started less than
  10 s ago, and the human runs `lado start` of the session
- **THEN** the start is refused as "already running", and no server is started for it

#### Scenario: lado attach
- **WHEN** the same session's server is down and the human runs `lado attach` within the
  10 s
- **THEN** a server is started for it, as before

#### Scenario: The UI's start of a live session
- **WHEN** the human starts from the UI a session that is running
- **THEN** the start is refused as "already running", the server's keeper looks at the
  session at once, and no `lado server` process is started

### Requirement: A server started on demand is no process's child

A `lado server` that LADO starts in the background (for a hook, `lado mcp`, `lado start`, `lado attach` or `lado ui`) SHALL be no descendant of the process that started it: its parent SHALL be the system's (pid 1, launchd, or the nearest process that adopts orphans), in a session and process group of its own, and its starter SHALL know it by its pid. Ending the starter or its whole process tree SHALL leave the server serving.

#### Scenario: A server a hook started
- **WHEN** an agent's hook finds no server and starts one
- **THEN** the server's parent is not the hook nor any process of the agent's tree, its
  process group and session are its own (`ps -o ppid=,pgid=,sess=`), and `hooks.log` names
  the server's own pid

#### Scenario: The starter's process tree ended
- **WHEN** an agent's `lado mcp` started the server, and that `lado mcp` with every
  process below it is killed
- **THEN** the server serves on with the same pid in `server.json`, and another session's
  hook is answered live

#### Scenario: The session whose agent started the server is stopped
- **WHEN** two sessions A and B run, the server was started by an agent of A,
  a long call of B runs, and the human stops A (`lado stop`), with each of Claude Code,
  Codex, Kilo and OpenCode as A's agent
- **THEN** the server keeps its pid, B's call ends with its result, not "restarted during",
  and the error journal has no `server:died`

#### Scenario: A server that ends as it starts
- **WHEN** `lado start` starts the server and it exits before it answers
  (`/tmp/lado-<uid>` is a link)
- **THEN** the start is refused with the last line of `server.log` and its path, exit 1,
  and no session is made

#### Scenario: A server that lost the lock to another
- **WHEN** `lado start` starts a server and that server exits as another server holds the
  lock
- **THEN** `lado start` waits for the other server and goes on when it answers

### Requirement: A server that came up and died is started again at once

A server that has come up (answers on its socket and has written `server.json`) SHALL end the throttle of the start that started it, so that a client that finds it gone afterwards starts another at once; a start whose server has not come up, or ended before it did, SHALL keep holding back other starts for 10 s.

#### Scenario: A server killed seconds after its start
- **WHEN** a server came up, is killed (`kill -9`) 2 s after its start, and
  an agent's turn-end hook then finds nothing listening
- **THEN** the hook starts a server at once, gets its answer within its 10 s with no
  "could not be reached" notice in the feed, and the event is processed once

#### Scenario: A lado mcp started after such a death
- **WHEN** a server that came up is killed within 10 s of its start, and an agent's
  `lado mcp` starts
- **THEN** it starts a server at once and lists LADO's tools within its 10 s

#### Scenario: A server killed before it came up
- **WHEN** a hook started a server, the server is killed before it answers, and another
  hook finds no server within 10 s of that start
- **THEN** the other hook starts none, and follows the rule of its event's class

### Requirement: A session's passes keep one connection to the database

A session's passes SHALL use one connection to `lado.db` for as long as they run in `lado
server`, and the server's keeper SHALL use one for its look; such a
connection SHALL be left between two calls in no transaction and with no read snapshot, and
SHALL be opened anew when `lado.db` is replaced, never writing through a deleted file.

#### Scenario: Passes without events
- **WHEN** a session's passes run 20 times while nothing happens in the session
- **THEN** they open at most one connection to `lado.db`

#### Scenario: Another process writes
- **WHEN** another process writes a message for an idle agent of the session between two
  passes
- **THEN** the next pass sees it and types it in, as before

#### Scenario: A checkpoint between passes
- **WHEN** another connection checkpoints `lado.db`'s write-ahead log between two passes
- **THEN** the checkpoint is not blocked by the passes' connection

#### Scenario: A pass fails inside a transaction
- **WHEN** a pass raises while its connection is in a transaction
- **THEN** the transaction is rolled back before the next call uses the connection

#### Scenario: The database replaced
- **WHEN** `lado.db` is deleted and made again while the passes run
- **THEN** the next call opens a new connection to the new file

#### Scenario: Another schema
- **WHEN** another process migrates `lado.db` to another schema while the passes run
- **THEN** the passes end on it as before, saying why in `loop.log`

## REMOVED Requirements

### Requirement: One session's passes never run twice at once

**Reason**: Its scenarios named the command that ran a session's passes in a process of
their own, which is gone.
**Migration**: "Only one process runs a session's passes at a time", the same rule.
### Requirement: The client's mode is chosen at the launch and never falls back

**Reason**: LADO has one Agent API way left, through `lado server`; the mode, its variable
and the server half in the client's process are gone.
**Migration**: Every launch gets `LADO_AGENT_API_ADDRESS` and `LADO_AGENT_API_QUEUE`
("The variable of the removed mode changes nothing and prints nothing"); a client
without the address ends as "An agent launched without the server's address fails
cleanly" and "A front without the server's address answers with the restart notice" say.

### Requirement: A session's mode is the one of its last start

**Reason**: No mode is recorded any more: every running session's passes run in the server.
**Migration**: "A session's passes run in the server" and "A session of an
earlier Agent API record resumes in the one way left".

### Requirement: lado update resumes each session in the mode it recorded

**Reason**: Sessions resume in the one way left, whatever mode an earlier LADO recorded.
**Migration**: "A session of an earlier Agent API record resumes in the one way left",
which also keeps the update to an earlier release.

### Requirement: A refused launch refuses later messages and says why

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "A refused launch fails later messages and says why", the same rule with its scenarios named without a mode.

### Requirement: A server-mode session's passes run in the server

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "A session's passes run in the server", the same rule with its scenarios named without a mode.

### Requirement: The on-disk queue lives where the launch says and holds only what may wait

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The on-disk queue lives where the launch says and holds only what can wait", the same rule with its scenarios named without a mode.

### Requirement: The server holds back retyping after its own start

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The server holds back its retyping after its own start", the same rule with its scenarios named without a mode.

### Requirement: The server half acts on the agent's launch, never on the server's environment

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The server half acts on the agent's launch, not on the server's environment", the same rule with its scenarios named without a mode.

### Requirement: lado start brings up the server in server mode

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "lado start brings up the server", the same rule with its scenarios named without a mode.

### Requirement: A server-mode front loads no MCP SDK

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The front loads no MCP SDK", the same rule with its scenarios named without a mode.

### Requirement: finish_worker runs in the server on the session's environment

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "finish_worker runs in the server on its session's environment", the same rule with its scenarios named without a mode.

### Requirement: No agent CLI gives up on a call LADO still polls

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "No agent CLI gives up on a call that LADO still polls", the same rule with its scenarios named without a mode.

### Requirement: spawn_worker runs in the server on the session's environment

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "spawn_worker runs in the server on its session's environment", the same rule with its scenarios named without a mode.

### Requirement: flow_start runs in the server on the session's environment

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "flow_start runs in the server on its session's environment", the same rule with its scenarios named without a mode.

### Requirement: flow_cancel runs in the server

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "flow_cancel runs in the LADO server", the same rule with its scenarios named without a mode.

### Requirement: A retry clears the empty leftover of a cut run start

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "A retry clears the empty leftovers of a cut run start", the same rule with its scenarios named without a mode.

### Requirement: The UI runs a session's git on the session's environment

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "The UI runs a session's git on that session's environment", the same rule with its scenarios named without a mode.

### Requirement: start_session runs in the server on the calling session's record

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "start_session runs in the server on its caller's session record", the same rule with its scenarios named without a mode.
