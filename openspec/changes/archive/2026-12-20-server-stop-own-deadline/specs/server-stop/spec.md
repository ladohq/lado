## ADDED Requirements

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

## MODIFIED Requirements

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
