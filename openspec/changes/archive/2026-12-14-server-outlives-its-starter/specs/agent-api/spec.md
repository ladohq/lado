## ADDED Requirements

### Requirement: A server started on demand is no process's child

A `lado server` that LADO starts in the background (for a hook, `lado mcp`, `lado start`, `lado attach` or `lado ui`) SHALL be no descendant of the process that started it: its parent SHALL be the system's (pid 1, launchd, or the nearest process that adopts orphans), in a session and process group of its own, and its starter SHALL know it by its pid. Ending the starter or its whole process tree SHALL leave the server serving.

#### Scenario: A server a hook started
- **WHEN** a `server`-mode agent's hook finds no server and starts one
- **THEN** the server's parent is not the hook nor any process of the agent's tree, its
  process group and session are its own (`ps -o ppid=,pgid=,sess=`), and `hooks.log` names
  the server's own pid

#### Scenario: The starter's process tree ended
- **WHEN** an agent's `lado mcp` started the server, and that `lado mcp` with every
  process below it is killed
- **THEN** the server serves on with the same pid in `server.json`, and another session's
  hook is answered live

#### Scenario: The session whose agent started the server is stopped
- **WHEN** two `server`-mode sessions A and B run, the server was started by an agent of A,
  a long call of B runs, and the human stops A (`lado stop`), with each of Claude Code,
  Codex, Kilo and OpenCode as A's agent
- **THEN** the server keeps its pid, B's call ends with its result, not "restarted during",
  and the error journal has no `server:died`

#### Scenario: A server that ends as it starts
- **WHEN** `lado start` in `server` mode starts the server and it exits before it answers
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
- **WHEN** a `server`-mode server came up, is killed (`kill -9`) 2 s after its start, and
  an agent's turn-end hook then finds nothing listening
- **THEN** the hook starts a server at once, gets its answer within its 10 s with no
  "could not be reached" notice in the feed, and the event is processed once

#### Scenario: A lado mcp started after such a death
- **WHEN** a server that came up is killed within 10 s of its start, and an agent's
  `lado mcp` starts in `server` mode
- **THEN** it starts a server at once and lists LADO's tools within its 10 s

#### Scenario: A server killed before it came up
- **WHEN** a hook started a server, the server is killed before it answers, and another
  hook finds no server within 10 s of that start
- **THEN** the other hook starts none, and follows the rule of its event's class

## MODIFIED Requirements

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
- **WHEN** a client in `server` mode has no `LADO_AGENT_API_ADDRESS`
- **THEN** its call fails as an unreachable server's, and `hooks.log` names the missing
  variable

#### Scenario: A turn's end with the server stopped
- **WHEN** a `server`-mode agent's turn-end hook finds no socket at its address and the
  server's lock is free
- **THEN** it starts `lado server` of its `LADO_HOME` once, gets its answer within its 10 s,
  and the event is processed once

#### Scenario: A notification with the server stopped
- **WHEN** a notification hook finds nothing listening at its address
- **THEN** it starts the server, queues the event without waiting, and the started server
  applies it once from the queue

#### Scenario: The front of lado mcp
- **WHEN** an agent's `lado mcp` starts in `server` mode and finds no server
- **THEN** it starts the server of its `LADO_HOME` once and lists LADO's tools within its
  10 s

#### Scenario: A server that is stopping
- **WHEN** a hook's request is answered 503 `server stopping`
- **THEN** the hook starts nothing and retries as for an unreachable server

#### Scenario: A home that is gone
- **WHEN** a hook's `LADO_HOME` names a folder that does not exist
- **THEN** it starts nothing and does not make the folder

### Requirement: A server is started once however many ask

A client SHALL start no server while the server's lock is held, and at most one per
`LADO_HOME` in 10 s while no server it started has come up. A server started in the
background that finds the lock held SHALL exit 0 without writing to `server.log`; only a
server that holds the lock SHALL rotate it.

#### Scenario: Two hooks at once
- **WHEN** two agents' hooks find no server at the same moment
- **THEN** one `lado server` runs for the home afterwards, and both hooks' events are
  processed once

#### Scenario: A start that keeps failing
- **WHEN** the server cannot start (every UI port busy) and agents' hooks keep finding no
  server
- **THEN** at most one start is tried per 10 s, and `server.log` says why each failed

### Requirement: start_session runs in the server on the calling session's record

In `server` mode a call of `start_session` SHALL run in `lado server` as a long operation, acting for the calling session: the new session SHALL record the caller's tmux socket, Agent API mode, timings and the sources of its agents' environment, its layers resolved once from them, never `lado server`'s own; no login shell, git, tmux or `lado loop` of the call SHALL run in the supervisor's `lado mcp` or below it, whoever started the server.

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
