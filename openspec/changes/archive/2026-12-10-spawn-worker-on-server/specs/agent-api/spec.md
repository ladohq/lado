## MODIFIED Requirements

### Requirement: A long operation has an id, a deadline and a result to poll

A tool that may run long (`finish_worker`, `spawn_worker`, `start_session`) SHALL answer with
its result when done within 2 s, else with an operation id, which the front SHALL poll until
the result or the tool's deadline. An operation id SHALL be random and kept under its launch
(another launch's is unknown, 404); a result SHALL be kept 10 minutes. An unknown id after a
restart, and the deadline passed, SHALL end the call with an error to check before calling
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
- **WHEN** a supervisor's `lado mcp` gets a `flow_start` call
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

## ADDED Requirements

### Requirement: spawn_worker runs in the server on the session's environment

In `server` mode a call of `spawn_worker`, with or without `run`, SHALL run in `lado server` as a long operation, the worker's layers resolved from the session's record once per call, every git of the call on them, the launch's own variables (`LADO_AGENT_API`, `LADO_ENV_DIR`, `LADO_REPOS`) from the record and its window on the session's recorded socket, never `lado server`'s own; `lado mcp` SHALL start no login shell, read no secret layer and run no git for it.

#### Scenario: A worker started
- **WHEN** a `server`-mode supervisor calls `spawn_worker` with a task
- **THEN** the worker's window opens in its worktree on the session's socket, the result
  and warnings are the default mode's, and the supervisor's `lado mcp` has loaded no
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
  worker starts in it as in the default mode

#### Scenario: A session that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `spawn_worker`
- **THEN** the worker starts from the environment of the supervisor's `lado mcp`, as in the
  default mode, and that environment is written to no row, log or journal

#### Scenario: A slow start of one session
- **WHEN** session A's `spawn_worker` is held in a git hook of its `git worktree add`
- **THEN** a tool call, a poll and a hook event of session B are answered within twice
  their usual time and under 1 s meanwhile

#### Scenario: The default mode
- **WHEN** a supervisor launched while `LADO_AGENT_API` is unset calls `spawn_worker`
- **THEN** its `lado mcp` starts the worker in its own process, on its own environment, as
  before

### Requirement: A worker is started by one call at a time

LADO SHALL refuse a `spawn_worker` that names a worker whose start still runs, naming the worker, and change nothing; a `spawn_worker` without a name SHALL never take a name whose start still runs.

#### Scenario: The same name while it starts
- **WHEN** a supervisor's `spawn_worker` of `developer` is held in its git hook and the
  supervisor calls `spawn_worker` with the name `developer` again
- **THEN** the second call ends with "spawn_worker of developer is still running; check
  list_agents", and one worker `developer` starts

#### Scenario: Two starts without a name
- **WHEN** a supervisor calls `spawn_worker` twice at once without a name, for the role
  `developer`
- **THEN** the workers `developer` and `developer-2` start

### Requirement: A retry clears the empty leftover of a cut start

When `spawn_worker` is given the name of a worker that has no row and no start running, but whose branch `lado/<session>/<name>` is left by a start cut before the worker was recorded, LADO SHALL remove that branch and its worktree and start the worker when they hold no work, saying so in the call's warnings, and SHALL refuse, naming the branch and its worktree, when they hold work.

#### Scenario: An empty leftover
- **WHEN** the server died during a start of `developer` after its `git worktree add`,
  leaving its branch and worktree with no commit of their own and no file but the branch's
  (an ignored one counted too), and
  the supervisor calls `spawn_worker` with the name `developer`
- **THEN** the leftover is removed, the worker `developer` starts, and the call's warnings
  say the empty worktree and branch of an earlier start were removed

#### Scenario: A leftover with work
- **WHEN** the branch `lado/<session>/developer` with no row holds a commit the session
  repository's `HEAD` lacks, and the supervisor calls `spawn_worker` with the name
  `developer`
- **THEN** the call is refused naming the branch, its worktree and the git commands that
  remove them, and the branch, its commit and its worktree are all still there

#### Scenario: A start without a name
- **WHEN** such a leftover of `developer` is there and the supervisor calls `spawn_worker`
  without a name for the role `developer`
- **THEN** the worker `developer-2` starts and the leftover is left as it is
