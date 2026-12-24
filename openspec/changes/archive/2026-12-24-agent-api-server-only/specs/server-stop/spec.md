## ADDED Requirements

### Requirement: lado server stop refuses while sessions run

Without `--force`, `lado server stop` SHALL stop nothing and exit 1 while a session of its
`LADO_HOME` is not stopped (its passes run in the server), naming those sessions, `lado stop
--all` and `lado server stop --force`, and no Agent API mode. Stopped sessions and a
`lado.db` it cannot read SHALL NOT refuse it.

#### Scenario: A session runs
- **WHEN** session `s` runs, and the human runs `lado server stop`
- **THEN** it exits 1 naming `s`, `lado stop --all` and `lado server stop --force`, names no
  mode, and the server still runs with the same pid

#### Scenario: A session an earlier LADO recorded runs
- **WHEN** a session runs whose record an earlier LADO wrote in another Agent API mode, and the
  human runs `lado server stop`
- **THEN** it is refused as for any running session, and names no mode

#### Scenario: After lado stop --all
- **WHEN** the human runs `lado stop --all`, then `lado server stop`
- **THEN** the server is stopped, exit 0

#### Scenario: A server still starting
- **WHEN** a session runs and its agent's hook has started the server, which
  has not written `server.json` yet, and the human runs `lado server stop`
- **THEN** it is refused as with a running server, and nothing is stopped

### Requirement: lado server stop --force stops the server while sessions run

`lado server stop --force` SHALL stop the server as `lado server stop` does without
sessions, and when sessions run it SHALL name them and say that their
agents start the server again at their next step.

#### Scenario: Forced with a session running
- **WHEN** session `s` runs and the human runs `lado server stop --force`
- **THEN** the server's process has ended when the command returns, exit 0, the output
  names `s` as starting it again, and `s`'s agent's next hook starts a server

### Requirement: lado ui moves a running server to a given address

Outside a container, `lado ui --host <h>` or `--port <p>` while the server runs on another
host or port SHALL restart it on that address (the running server's port when only a host
is given, its host when only a port), say both addresses on stderr, and SHALL let no hook
or `lado mcp` start a server between the stop and its own start. In a container it SHALL
refuse as before.

#### Scenario: Open to the network
- **WHEN** the server runs on 127.0.0.1:8000 and the human runs `lado ui --host 0.0.0.0`
- **THEN** the server runs on 0.0.0.0:8000, stderr says `lado: restarted the LADO server on
  0.0.0.0:8000 (it ran on 127.0.0.1:8000)`, and the link is printed

#### Scenario: A session's turn ends meanwhile
- **WHEN** a session's agent ends its turn while `lado ui --host 0.0.0.0`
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

### Requirement: lado server says what works when a server runs

`lado server` SHALL exit 1 while a server of its `LADO_HOME` runs, with a line naming its URL. For the address it was asked for, the line SHALL name `lado ui`, or the `lado ui --host <h> --port <p>` that moves the server there (in a container, that its .env sets the address). To stop it, it SHALL name `lado server stop`, or, while sessions run, those sessions and `lado server stop --force`.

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

#### Scenario: Sessions run
- **WHEN** sessions `s1` and `s2` run and the human
  runs `lado server`
- **THEN** the line ends `it serves the running sessions s1, s2: to stop it anyway: lado
  server stop --force (their agents start it again at their next step)`, and never names
  `lado server stop` without `--force`

#### Scenario: A server still starting
- **WHEN** a hook has started the server, which holds its lock but has not written
  `server.json` yet, and the human runs `lado server`
- **THEN** it exits 1 saying a LADO server already runs, with the stop part as above, and
  starts nothing

## REMOVED Requirements

### Requirement: lado server stop refuses while sessions need the server

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "lado server stop refuses while sessions run", the same rule with its scenarios named without a mode.

### Requirement: lado server stop --force stops the server anyway

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "lado server stop --force stops the server while sessions run", the same rule with its scenarios named without a mode.

### Requirement: lado ui moves a running server to the address it is given

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "lado ui moves a running server to a given address", the same rule with its scenarios named without a mode.

### Requirement: lado server over a running server says what works

**Reason**: Its scenarios were named after the removed Agent API mode; a MODIFIED block cannot rename a scenario.
**Migration**: "lado server says what works when a server runs", the same rule with its scenarios named without a mode.
