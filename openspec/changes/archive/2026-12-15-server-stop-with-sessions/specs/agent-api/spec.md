## ADDED Requirements

### Requirement: A client gives up at once while LADO keeps the server down

A client that finds nothing listening SHALL tell LADO's own hold from a server starting:
when the server's lock and the update's lock (`LADO_HOME/update.lock`) are both held, it
SHALL start no server and try no more, a hook queuing its event and the front of `lado mcp`
failing its call at once, and `hooks.log` SHALL say LADO keeps the server down. It SHALL
never make the update's lock file. With the server's lock alone held, it SHALL retry as
for a server starting.

#### Scenario: A notification during an uninstall
- **WHEN** `lado uninstall` has stopped the server and an agent being stopped runs a hook
- **THEN** the hook ends within 1 s, `hooks.log` says LADO keeps the server down, and no
  `update.lock` is made after the home is deleted

#### Scenario: lado ui's restart
- **WHEN** `lado ui --host 0.0.0.0` holds the server's lock to restart it and a hook that
  needs an answer finds nothing listening
- **THEN** the hook retries and gets its answer from the restarted server

### Requirement: A dead server's socket goes with it

Whoever holds the server's lock with no server running (a command looking for the server,
a server starting, `lado uninstall`) SHALL remove a socket left at the home's Agent API
path, and anything there that is not a socket SHALL be left alone.

#### Scenario: A server killed with kill -9
- **WHEN** the server is killed with `kill -9` and the human runs `lado server stop`
- **THEN** the socket at `/tmp/lado-<uid>/api-<h>.sock` is gone, and `server.json` with it

#### Scenario: Not a socket
- **WHEN** a regular file lies at the home's socket path and no server runs
- **THEN** `lado server stop` says the server is not running and leaves the file

## MODIFIED Requirements

### Requirement: A hook that needs an answer retries within the CLI's deadline, then ends empty

For an event of the class "needs an answer", the client SHALL retry an unreachable server
with the same id until its budget is spent (the CLI's limit for the hook from its age, less
LADO's reserves, capped at 10 s), or not at all while LADO keeps the server down; then
print nothing, exit 0 and queue the event's facts. A request the server took SHALL be
waited for up to its `Lado-Wait`, never past the CLI's limit.

#### Scenario: Claude Code's turn end with the server down
- **WHEN** a Claude Code agent's `Stop` hook cannot reach the server
- **THEN** it retries for at most 10 s, prints nothing, exits 0, and the turn's end is in
  the agent's queue

#### Scenario: A CLI without a limit
- **WHEN** a Kilo agent's `session.idle` hook cannot reach the server
- **THEN** it ends within 10 s, whether or not the CLI waits for the plugin

#### Scenario: The server back within the budget
- **WHEN** the server comes back 3 s into such a hook's retries
- **THEN** the hook gets its answer and prints it as usual, and nothing is queued

#### Scenario: Claude Code's turn end during an update
- **WHEN** `lado update` holds the update's lock and the server's lock with no server
  running, and a Claude Code agent's `Stop` hook finds nothing listening
- **THEN** it ends within 1 s, starts no server, and the turn's end is in the agent's
  queue

### Requirement: lado server stop stops a server still starting

`lado server stop` (with `--force` while sessions of `server` mode run) SHALL stop a server that holds the server's lock and has not written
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
