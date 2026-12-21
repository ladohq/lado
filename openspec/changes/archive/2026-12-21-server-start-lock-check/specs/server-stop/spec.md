## ADDED Requirements

### Requirement: LADO's own server start is not stopped by a check of the server's lock

A server start forced by LADO's own command (`lado ui`, including its move of a running
server, `lado start`, `lado attach`) SHALL wait up to 0.5 s for the server's lock to be free
before it takes the lock as held by a server starting, so that a check of the lock by an
agent's hook, `lado mcp` or another command, which holds it for a moment, never makes it
start nothing. A client's start (a hook, `lado mcp`) SHALL keep its one try.

#### Scenario: A hook checks the lock as lado ui starts the moved server
- **WHEN** `lado ui --host 0.0.0.0` has stopped the server and lets its lock go, and an
  agent's hook holds the lock for a moment to check it just as `lado ui` starts the new
  server
- **THEN** `lado ui` starts the server on 0.0.0.0, and no hook starts one on 127.0.0.1

#### Scenario: A server really starting
- **WHEN** a forced start finds the lock held for longer than 0.5 s
- **THEN** it starts nothing and waits for that server, as before

#### Scenario: A hook's start
- **WHEN** a hook asks for a server and the lock is held
- **THEN** it starts nothing at once, without waiting
