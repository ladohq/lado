## ADDED Requirements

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

## MODIFIED Requirements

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
