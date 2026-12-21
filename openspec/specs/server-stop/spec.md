# server-stop Specification

## Purpose
How the UI server (`lado server`, `lado ui`) stops: `lado server stop` returns only once the
server's process has ended, and the server's own exit writes nothing to LADO_HOME, so an
uninstall that stopped it leaves no LADO_HOME behind.

## Requirements

### Requirement: A stop returns once the server's process has ended

`server_run.stop` SHALL return only when the UI server's process has ended, not when its
lock is free: after SIGTERM it SHALL wait, within `STOP_TIMEOUT` (the server's
`SHUTDOWN_LIMIT` plus 4 s), until the process is gone or a zombie not reaped yet, reaping
its own child, and SHALL raise when it still runs then. Every caller (`lado server stop`,
`lado update`, `lado uninstall`, the tests' fixtures) SHALL get that wait.

#### Scenario: The server is gone when stop returns
- **WHEN** a UI server started with `lado ui` is stopped with `server_run.stop()`
- **THEN** right after it returns, signal 0 to the server's pid fails with "no such
  process", or the pid is a zombie, or `ps` no longer lists it (reaped between the two)

#### Scenario: A server of the caller's own
- **WHEN** the caller started the server as its own child process and stops it
- **THEN** `stop()` reaps it and returns, and no zombie of it is left

#### Scenario: A server its parent has not reaped yet
- **WHEN** the server has ended and its parent, another process, reaps it only later
- **THEN** `stop()` returns without waiting for the reaping

#### Scenario: A process that outlives its lock
- **WHEN** the server's lock is free but its process does not end within `STOP_TIMEOUT`
- **THEN** `stop()` raises `the LADO server (pid <pid>) did not end in <n>s`

### Requirement: A server's exit writes nothing under LADO_HOME

The command `lado server` SHALL NOT start the statistics sender (`telemetry.kick`) when
it ends: the running server kicks it every `KICK_EVERY`. So a server that ends after
`lado uninstall` deleted `LADO_HOME` SHALL NOT make it again.

#### Scenario: The server ends after an uninstall
- **WHEN** `lado server` ends, its `LADO_HOME` having been deleted meanwhile
- **THEN** `LADO_HOME` does not exist after its process has ended

### Requirement: lado server stop refuses while sessions need the server

Without `--force`, `lado server stop` SHALL stop nothing and exit 1 while a session of its
`LADO_HOME` that is not stopped was started in `server` mode (its passes run in the server),
naming those sessions as started in server mode, `lado stop --all` and
`lado server stop --force`. Sessions of `inprocess` mode, stopped sessions and a `lado.db`
it cannot read SHALL NOT refuse it.

#### Scenario: A server-mode session runs
- **WHEN** session `s` runs, started without `LADO_AGENT_API`, and the human runs
  `lado server stop`
- **THEN** it exits 1 naming `s` as started in server mode, `lado stop --all` and
  `lado server stop --force`, names no `LADO_AGENT_API=server`, and the server still runs
  with the same pid

#### Scenario: Only default-mode sessions run
- **WHEN** session `s` runs in `inprocess` mode and the human runs `lado server stop`
- **THEN** the server is stopped as before, exit 0, and `s` still runs

#### Scenario: After lado stop --all
- **WHEN** the human runs `lado stop --all`, then `lado server stop`
- **THEN** the server is stopped, exit 0

#### Scenario: A server still starting
- **WHEN** a server-mode session runs and its agent's hook has started the server, which
  has not written `server.json` yet, and the human runs `lado server stop`
- **THEN** it is refused as with a running server, and nothing is stopped

### Requirement: lado server stop --force stops the server anyway

`lado server stop --force` SHALL stop the server as `lado server stop` does without
sessions, and when sessions of `server` mode run it SHALL name them and say that their
agents start the server again at their next step.

#### Scenario: Forced with a server-mode session
- **WHEN** server-mode session `s` runs and the human runs `lado server stop --force`
- **THEN** the server's process has ended when the command returns, exit 0, the output
  names `s` as starting it again, and `s`'s agent's next hook starts a server

### Requirement: A stop does not wait for the Agent API's requests under way

A server's stop SHALL wait for open UI requests up to 1 s, then for the sessions' passes and the socket's watcher together up to 4 s (`SHUTDOWN_WAITS`, 5 s in all), and SHALL NOT wait for an Agent API request it took before: that request's client retries it under the same id, and the next server processes it once.

#### Scenario: A hook's call cut by the stop
- **WHEN** a hook's request runs git inside the server and the server is stopped with
  `lado server stop --force`
- **THEN** the command returns within the waits above, and the hook's event is processed
  once, by the next server

#### Scenario: An open event stream
- **WHEN** the UI holds an event stream open and the server is stopped
- **THEN** the stream ends, as a response's end and not a cut, within
  `SHUTDOWN_GRACE * 0.8` of the stop's start

### Requirement: lado ui moves a running server to the address it is given

Outside a container, `lado ui --host <h>` or `--port <p>` while the server runs on another
host or port SHALL restart it on that address (the running server's port when only a host
is given, its host when only a port), say both addresses on stderr, and SHALL let no hook
or `lado mcp` start a server between the stop and its own start. In a container it SHALL
refuse as before.

#### Scenario: Open to the network
- **WHEN** the server runs on 127.0.0.1:8000 and the human runs `lado ui --host 0.0.0.0`
- **THEN** the server runs on 0.0.0.0:8000, stderr says `lado: restarted the LADO server on
  0.0.0.0:8000 (it ran on 127.0.0.1:8000)`, and the link is printed

#### Scenario: A server-mode session meanwhile
- **WHEN** a server-mode session's agent ends its turn while `lado ui --host 0.0.0.0`
  restarts the server
- **THEN** the server that runs afterwards listens on 0.0.0.0, and the turn's end is
  processed once

#### Scenario: Another port
- **WHEN** the server runs on port 8000 and the human runs `lado ui --port 8010`
- **THEN** the server runs on port 8010 on the same host

#### Scenario: In a container
- **WHEN** LADO runs in a container and the human runs `lado ui --host 127.0.0.1` against a
  server on 0.0.0.0
- **THEN** it is refused as before, and the server runs on

### Requirement: lado server over a running server says what works

`lado server` SHALL exit 1 while a server of its `LADO_HOME` runs, with a line naming its URL. For the address it was asked for, the line SHALL name `lado ui`, or the `lado ui --host <h> --port <p>` that moves the server there (in a container, that its .env sets the address). To stop it, it SHALL name `lado server stop`, or, while sessions started in `server` mode run, those sessions and `lado server stop --force`.

#### Scenario: The same address
- **WHEN** the server runs on 127.0.0.1:8000, no session runs, and the human runs
  `lado server`
- **THEN** it exits 1 with `lado: a LADO server already runs at http://127.0.0.1:8000; open
  it with lado ui; to stop it: lado server stop`, and the server still runs with the same pid

#### Scenario: Another address
- **WHEN** the server runs on 127.0.0.1:8000 and the human runs
  `lado server --host 0.0.0.0 --port 8000`
- **THEN** the line says `to move it to 0.0.0.0:8000 run lado ui --host 0.0.0.0 --port 8000`

#### Scenario: Another address in a container
- **WHEN** in LADO's container the server runs on 0.0.0.0:8000 and the human runs
  `lado server`
- **THEN** the line says `in a container its address is set by the container's .env` and
  names no `lado ui --host`

#### Scenario: Server-mode sessions run
- **WHEN** sessions `s1` and `s2`, started with `LADO_AGENT_API=server`, run and the human
  runs `lado server`
- **THEN** the line ends `it serves the running sessions s1, s2: to stop it anyway: lado
  server stop --force (their agents start it again at their next step)`, and never names
  `lado server stop` without `--force`

#### Scenario: A server still starting
- **WHEN** a hook has started the server, which holds its lock but has not written
  `server.json` yet, and the human runs `lado server`
- **THEN** it exits 1 saying a LADO server already runs, with the stop part as above, and
  starts nothing

### Requirement: A server's start line comes before its warnings

A server SHALL write its start line (version, URL, address, pid and who started it) before any warning or note of its start: the address open to other machines, the container's note, `LADO_PUBLIC_HOST` refused, the web UI's bundle missing. In `server.log` each such line SHALL follow the start line of the server it is about.

#### Scenario: Open to other machines
- **WHEN** a server runs on 127.0.0.1 and `lado ui --host 0.0.0.0` restarts it
- **THEN** in `server.log` the new server's start line comes before its `listens on
  0.0.0.0:<port>, open to other machines` warning, and after the old server's lines

### Requirement: A server's stop has a deadline of its own

A UI server SHALL end its process within `SHUTDOWN_LIMIT` (8 s) of its first stop signal (SIGTERM or SIGINT): past it, it SHALL write one line naming the limit and the stacks of all its threads to its stderr (`server.log` for a server in the background), record `server:stop` in the error journal while `LADO_HOME` exists, and end at once with exit status 1. `SHUTDOWN_LIMIT` SHALL be its planned waits (`SHUTDOWN_WAITS`) plus at least 3 s.

#### Scenario: A stop that hangs
- **WHEN** a server's stop hangs after its planned waits (a thread that never ends) and
  `server_run.stop()` stops it
- **THEN** `stop()` returns without raising, the server's process ended within
  `SHUTDOWN_LIMIT` plus 2 s of the SIGTERM, `server.log` holds the line
  `lado: the LADO server did not finish its stop in 8s; ending it now` followed by the
  threads' stacks, the error journal holds `server:stop`, and the next start brings up a
  server

#### Scenario: An ordinary stop
- **WHEN** a server with no hang is stopped
- **THEN** it ends as before, with exit status 0 and no such line in `server.log`

#### Scenario: The limit and the waits
- **WHEN** the constants of `server/run.py` are read
- **THEN** `SHUTDOWN_LIMIT` is at least `SHUTDOWN_WAITS + 3` and `STOP_TIMEOUT` at least
  `SHUTDOWN_LIMIT + 4`

### Requirement: LADO's own server start is not stopped by a check of the server's lock

A server start forced by LADO's own command (`lado ui`, including its move of a running
server, `lado start`, `lado attach`) SHALL wait up to 2 s, as the server it starts waits
for its own lock, for the server's lock to be free before it takes the lock as held by a
server starting, so that a check of the lock, which holds it for a moment, never makes it
start nothing. A client's start (a hook, `lado mcp`) SHALL keep its one try.

#### Scenario: A hook checks the lock as lado ui starts the moved server
- **WHEN** `lado ui --host 0.0.0.0` has stopped the server and lets its lock go, and an
  agent's hook holds the lock for a moment to check it just as `lado ui` starts the new
  server
- **THEN** `lado ui` starts the server on 0.0.0.0, and no hook starts one on 127.0.0.1

#### Scenario: A check that a server would wait out
- **WHEN** a forced start finds the lock held for 0.8 s by a check on a loaded machine
- **THEN** it starts the server once the lock is free

#### Scenario: A server really starting
- **WHEN** a forced start finds the lock held for longer than 2 s
- **THEN** it starts nothing and waits for that server, as before

#### Scenario: A hook's start
- **WHEN** a hook asks for a server and the lock is held
- **THEN** it starts nothing at once, without waiting

### Requirement: A starting server is not turned away by a check of its lock

A starting `lado server` SHALL try to take the server's lock for up to 2 s, every 10 ms,
before it takes the lock as held by another server, so that a check of the lock by a
waiting command (`lado ui`, `lado start`, `lado attach`), an agent's hook, `lado mcp` or
`lado server stop`, which holds it for milliseconds even on a busy machine, never makes it
refuse to start or exit. A lock held past that wait SHALL keep its effect: refused by hand,
a quiet exit 0 when started in the background.

#### Scenario: A check holds the lock as the server starts
- **WHEN** another process holds the server's lock for a while under 2 s just as
  `lado server` tries it, and no server runs
- **THEN** the server takes the lock once it is free and comes up

#### Scenario: A second server by hand
- **WHEN** `lado server` is run while a server of its `LADO_HOME` runs
- **THEN** it is refused with `a LADO server already runs at <url>`, exit 1, within 2 s and
  a moment

#### Scenario: A background start that lost to another
- **WHEN** a server started in the background finds the lock held by a server for longer
  than 2 s
- **THEN** it exits 0 without writing to `server.log`, and whoever started it waits for the
  other server
