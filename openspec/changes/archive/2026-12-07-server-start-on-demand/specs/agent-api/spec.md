## MODIFIED Requirements

### Requirement: The client reaches the server by the socket's path and starts it only with its own home

The client SHALL take the Agent API's address from `LADO_AGENT_API_ADDRESS`, a variable of
its launch, and never compute it. A client with `LADO_HOME` that finds no server SHALL
start the server of that home at most once per process (an attempt that starts nothing,
as the lock is held or a start was tried in the last 10 s, does not count), never
waiting past its budget; a client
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

## ADDED Requirements

### Requirement: A server is started once however many ask

A client SHALL start no server while the server's lock is held, and at most one per
`LADO_HOME` in 10 s. A server started in the background that finds the lock held SHALL exit
0 without writing to `server.log`; only a server that holds the lock SHALL rotate it.

#### Scenario: Two hooks at once
- **WHEN** two agents' hooks find no server at the same moment
- **THEN** one `lado server` runs for the home afterwards, and both hooks' events are
  processed once

#### Scenario: A start that keeps failing
- **WHEN** the server cannot start (every UI port busy) and agents' hooks keep finding no
  server
- **THEN** at most one start is tried per 10 s, and `server.log` says why each failed

### Requirement: An agent's stop starts no server

The hook of an agent's stop (its CLI's session end) SHALL start no server: what the server
does not take waits in the launch's queue.

#### Scenario: An agent's stop with the server down
- **WHEN** a `server`-mode session is stopped (`lado stop`) while its server is down
  (killed, or stopped) and its agents' stop hooks find no server
- **THEN** they start none: their events wait in the queue, and no `lado server` of the
  home runs after the stop

### Requirement: lado server stop stops a server still starting

`lado server stop` SHALL stop a server that holds the server's lock and has not written
`server.json` yet (one a hook started a moment ago) once it writes it, and SHALL say that
no server runs only when the lock is free. A lock held without a server for 10 s (`lado
update` or `lado uninstall` keeps it down) SHALL be a refusal that says so.

#### Scenario: A stop during a hook's start
- **WHEN** an agent's hook has started the server and `lado server stop` runs before the
  server wrote its `server.json`
- **THEN** the command waits for it and stops that server, and says it stopped it

#### Scenario: A lock held by an update
- **WHEN** `lado server stop` runs while `lado update` holds the server's lock with no
  server running
- **THEN** after 10 s it fails, saying the lock is held and another LADO command keeps the
  server down

### Requirement: A started server runs with LADO's settings, not the agent's launch

A server started by a client or by LADO's own command SHALL get the caller's environment
without its launch's variables and tmux's, with `LADO_HOME`, `LADO_TMUX_SOCKET`,
`LADO_AGENT_API`, `LADO_REPOS` and `LADO_ENV_DIR` kept, run in `LADO_HOME`, and its
`server.log` line SHALL name who started it.

#### Scenario: A server started by a worker's hook
- **WHEN** worker `w1`'s hook of session `s` starts the server
- **THEN** the server's environment has no `LADO_AGENT_TOKEN`, no `LADO_SESSION`, no
  `CLAUDE_CONFIG_DIR` and not `w1`'s `TMPDIR`, has the session's `LADO_TMUX_SOCKET`, and
  `server.log` says it was started by `hook:s/w1`

#### Scenario: The worker stops
- **WHEN** the server started by `w1`'s hook runs and `w1` is stopped, its folders removed
- **THEN** the server serves on

### Requirement: lado start brings up the server in server mode

In `server` mode `lado start`, every form, SHALL make sure the server of its `LADO_HOME`
runs and answers before it launches an agent, starting it and waiting up to 15 s when it
does not, and SHALL say when it started one; a server that does not come up SHALL refuse
the start with its reason and `server.log`, nothing made. `lado attach` SHALL start a
server that is down without waiting. The default mode SHALL start none.

#### Scenario: No server yet
- **WHEN** `LADO_AGENT_API=server`, no server runs, and the human runs `lado start`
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
- **WHEN** `LADO_AGENT_API` is unset, no server runs, and the human runs `lado start`
- **THEN** no server is started

### Requirement: LADO's own stops keep the server down while they run

`lado update` SHALL hold the server's lock from the server's stop until its resume (from
its own start when no server runs), and `lado uninstall` from the server's stop to its end,
so no hook or command starts a server meanwhile.

#### Scenario: A session-end hook during an update
- **WHEN** `lado update` has stopped the server and an agent being stopped runs its
  session-end hook in `server` mode
- **THEN** the hook starts no server, and the update's resume starts the new one

#### Scenario: An update with no server running
- **WHEN** no server runs and `lado update` stops sessions whose agents are in `server` mode
- **THEN** their session-end hooks start no server, and the resume starts one of the new
  version

### Requirement: A message typed while the server was down is confirmed once

When LADO typed a message into a `server`-mode agent while no server ran, the agent's
prompt-submit hook SHALL start the server, and the message SHALL be confirmed once, never
typed again and never failed.

#### Scenario: The server stopped mid-session
- **WHEN** the server is stopped, a message is sent to idle worker `w1` and typed into its
  window
- **THEN** `w1`'s prompt-submit hook starts the server, the message is delivered once, and
  `w1`'s answer reaches its sender
