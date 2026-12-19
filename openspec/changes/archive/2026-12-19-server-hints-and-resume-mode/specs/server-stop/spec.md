## ADDED Requirements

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
