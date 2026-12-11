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
- **WHEN** a supervisor's `lado mcp` gets a `start_session` call
- **THEN** the SDK loads in its process, the call gets the same result as in the default
  mode, and the client gets exactly one answer to its `initialize`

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

### Requirement: A worker is finished by one call at a time

LADO SHALL refuse a finish of a worker whose finish still runs, from whichever process it comes (an agent's `finish_worker` in either mode, the UI's Finish button, `lado finish`), naming the worker, and change nothing for it.

#### Scenario: Finish called again while it runs
- **WHEN** a supervisor's `finish_worker` call ended past its deadline and the supervisor
  calls `finish_worker` of the same worker while the first still runs
- **THEN** the second call ends with "finish_worker of <worker> is still running; check
  list_agents", and the first finishes the worker once

#### Scenario: The human finishes while the supervisor does
- **WHEN** a default-mode supervisor's `finish_worker` of `developer` is held in a git hook
  and the human presses Finish on `developer` in the UI, or runs `lado finish <session>
  developer`
- **THEN** the human's finish is refused with "finish_worker of developer is still running;
  check list_agents", and the supervisor's finishes the worker once

#### Scenario: A finish that died
- **WHEN** the process of a finish is killed in the middle of it, and a finish of the same
  worker is asked for again
- **THEN** it is not refused as still running

## ADDED Requirements

### Requirement: flow_start runs in the server on the session's environment

In `server` mode a call of `flow_start` SHALL run in `lado server` as a long operation, the agents' environment resolved from the session's record once per call and every git of the call on it, never `lado server`'s own; `lado mcp` SHALL neither load the MCP SDK nor run git for it, and the run, its result and its notices SHALL be the default mode's.

#### Scenario: A run started
- **WHEN** a `server`-mode supervisor calls `flow_start` with a flow and a task
- **THEN** the run's worktree and branch are made, its first step is delivered or its
  notice returned as in the default mode, and the supervisor's `lado mcp` has loaded no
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
  default mode, and that environment is written to no row, log or journal

#### Scenario: A slow run start of one session
- **WHEN** session A's `flow_start` is held in a git hook of its `git worktree add`
- **THEN** a hook event, a simple tool call and a `flow_cancel` of session B are answered
  within twice their usual time and under 1 s meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor launched while `LADO_AGENT_API` is unset calls `flow_start`
- **THEN** its `lado mcp` starts the run in its own process, on its own environment, as
  before

### Requirement: flow_cancel runs in the server

In `server` mode a call of `flow_cancel` SHALL run in `lado server` as a long operation, its workers' windows closed on the session's recorded tmux socket; `lado mcp` SHALL not load the MCP SDK for it, and the run, the result and the refusals SHALL be the default mode's.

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
- **WHEN** a supervisor launched while `LADO_AGENT_API` is unset calls `flow_cancel`
- **THEN** its `lado mcp` cancels the run in its own process, as before

### Requirement: A run is started or cancelled by one call at a time

LADO SHALL refuse a `flow_start` that names a run whose start still runs, and a `flow_cancel` of a run whose cancel still runs, naming the run, and change nothing; a `flow_start` without a name SHALL never take the name of a run whose start still runs.

#### Scenario: The same name while it starts
- **WHEN** a supervisor's `flow_start` of the run `task/x` is held in its git hook and the
  supervisor calls `flow_start` with the same flow and the name `x` again
- **THEN** the second call ends with "flow_start of task/x is still running; check
  flow_status", and one run `task/x` starts

#### Scenario: Two starts of one task without a name
- **WHEN** a supervisor calls `flow_start` twice at once without a name, with the same flow
  and task
- **THEN** two runs start, the second named with `-2` after the first's name

#### Scenario: A cancel while one runs
- **WHEN** a supervisor's `flow_cancel` of a run is still closing its workers and the
  supervisor calls `flow_cancel` of the same run
- **THEN** the second call ends with "flow_cancel of <run> is still running; check
  flow_status", and each worker is closed once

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
- **WHEN** a default-mode supervisor's `lado mcp` was killed during a `flow_start` after its
  `git worktree add`, and the supervisor calls the same `flow_start` again
- **THEN** the empty leftover is removed and the run starts, as in `server` mode

### Requirement: A repeated flow_cancel closes what a cut cancel left

A `flow_cancel` of a run that is cancelled already SHALL close the windows of the run's workers still there and name them in its result; with none left it SHALL be refused as before, saying the run is cancelled already.

#### Scenario: A cancel cut after the run was marked
- **WHEN** the server died during a `flow_cancel` after the run was marked cancelled and
  before its worker's window was closed, and the supervisor calls `flow_cancel` of the run
  again
- **THEN** the worker's window is closed, the result names it under `finished_workers`, and
  the run's cancel is recorded once

#### Scenario: Nothing left
- **WHEN** the supervisor calls `flow_cancel` of a run that is cancelled with no worker left
- **THEN** the call is refused with `run "<run>" is cancelled already`, and nothing changes

### Requirement: A run's end runs its git on the session's environment

When `lado server` ends a run (a `flow_advance` in `server` mode, the human's answer to a gate in the UI) and removes its worktree and branch, every git command of that end SHALL run on the agents' environment resolved from the session's record, resolved before the run's move is stored, and its workers' windows SHALL close on the session's recorded socket; a session whose record lacks it SHALL be refused before the move is stored.

#### Scenario: The last step reported
- **WHEN** `lado server` was started from a shell with another `PATH`, another `HOME` and a
  variable `SERVER_ONLY`, and a `server`-mode agent's `flow_advance` ends a run whose
  branch is merged
- **THEN** the run's worktree and branch are removed by git commands that run with the
  session's mark, `PATH` and `HOME` and none with `SERVER_ONLY`, and its workers' windows
  are closed on the session's socket

#### Scenario: A move that does not end the run
- **WHEN** a `server`-mode agent's `flow_advance` moves its run to a next step
- **THEN** no login shell starts and no agents' environment is resolved for the call

#### Scenario: Outside the server
- **WHEN** the human answers a gate with `lado answer` in a terminal and the run ends
- **THEN** its git runs on that process's environment, as before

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
- **WHEN** a session started while `LADO_AGENT_API` is unset has a merged worker and the
  human presses Finish in the UI
- **THEN** its git runs with the session's mark, `PATH` and `HOME`, as in `server` mode

#### Scenario: A session from before the upgrade
- **WHEN** the human presses Finish in the UI on a worker of a session started by an earlier
  LADO
- **THEN** the UI shows the refusal naming `lado stop <name>` and `lado start`, and the
  worker's window, worktree, branch and row are all still there
