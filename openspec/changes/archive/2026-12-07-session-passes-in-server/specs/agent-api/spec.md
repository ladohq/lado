## ADDED Requirements

### Requirement: A server-mode session's passes run in the server

The passes of a session started in `server` mode SHALL run in `lado server`, in a thread of
that session, and LADO SHALL start no `lado loop` process for it: not at its start or
resume, nor from an agent's `start_session` tool, nor at `lado attach`, nor at the
container's resume. A session started in the default mode SHALL keep its `lado loop`.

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
- **WHEN** a session is started in the default mode
- **THEN** its `lado loop` runs as before, and the server runs none of its passes

### Requirement: A session's mode is the one of its last start

`lado start` and its resume SHALL record the Agent API's mode of the starting process in
the session's record, beside its tmux socket; the server SHALL run the passes only of
running sessions recorded in `server` mode with a recorded socket, whatever the server's
own mode.

#### Scenario: A session started before the record
- **WHEN** a session started by an earlier LADO, with no recorded mode, runs its
  `lado loop`, and the server starts
- **THEN** the server does not take its passes, and `lado attach` keeps starting its
  `lado loop` until the session is started again

#### Scenario: Back to the default mode
- **WHEN** a `server`-mode session is stopped and started again in the default mode
- **THEN** its passes run in a `lado loop` process, and the server's thread of it has ended

### Requirement: One session's passes never run twice at once

The server SHALL take the session's lock (`LADO_HOME/loop/<session>.lock`) before its
first pass and hold it until its thread ends; while another process holds it the server
SHALL run none of the session's passes and SHALL try again within a second after it is free.

#### Scenario: A lado loop runs first
- **WHEN** a `lado loop` of a `server`-mode session holds its lock and the server starts
- **THEN** the server runs none of its passes while the `lado loop` runs, and takes them
  within a second after it ends

#### Scenario: A lado loop started under the server
- **WHEN** `lado loop <session>` is started while the server runs that session's passes
- **THEN** it exits without a pass, and the server's thread goes on

### Requirement: A session's pass never holds up another session

Each session's passes SHALL run in its own thread on its own interval; a pass SHALL hold no
write transaction of `lado.db` across a tmux call or a wait, so that a hung pass of one
session delays neither another session's passes nor its hooks.

#### Scenario: A hung pass
- **WHEN** the pass of session A hangs (its tmux call does not return) while session B runs
- **THEN** each pass of B starts within its interval plus 1 s, and B's hooks are answered
  within the hook threshold of the server's isolation test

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
- **WHEN** two `server`-mode sessions of one `LADO_HOME` run on different tmux sockets
- **THEN** each session's pass sees its own windows, and neither ends as "its tmux session
  is gone"

### Requirement: The passes go on after a restart of the server

A server SHALL take the passes of every running `server`-mode session at its start; a
session whose server is down SHALL get its passes back when the server is started again
on demand, and no message SHALL be typed twice for the restart.

#### Scenario: The server killed and started by a hook
- **WHEN** the server is killed while a `server`-mode session runs, and an agent's hook
  starts it again
- **THEN** the session's passes run again within a second of the server's start, and a
  message typed before the kill is typed at most once more, after the start hold

#### Scenario: lado ls while the server is down
- **WHEN** `lado ls` runs while the server of a running `server`-mode session is down
- **THEN** the session's line says the LADO server does not run its passes, that
  unconfirmed messages are not retried, and `lado attach <session>` to start it

#### Scenario: lado attach while the server is down
- **WHEN** `lado attach <session>` runs on a `server`-mode session while the server is down
- **THEN** it starts the server and no `lado loop`, and the session's passes resume
