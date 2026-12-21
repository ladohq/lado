## ADDED Requirements

### Requirement: A starting server is not turned away by a check of its lock

A starting `lado server` SHALL try to take the server's lock for up to 2 s, every 10 ms,
before it takes the lock as held by another server, so that a check of the lock by a
waiting command (`lado ui`, `lado start`, `lado attach`), an agent's hook, `lado mcp` or
`lado server stop`, which holds it for milliseconds even on a busy machine, never makes it
refuse to start or exit. A lock held past that wait SHALL keep its effect: refused by hand,
a quiet exit 0 when started in the background.

#### Scenario: A check holds the lock as the server starts
- **WHEN** another process holds the server's lock for 0.3 s just as `lado server` starts,
  and no server runs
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
