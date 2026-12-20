## ADDED Requirements

### Requirement: lado server stop refuses while sessions need the server

Without `--force`, `lado server stop` SHALL stop nothing and exit 1 while a session of its
`LADO_HOME` that is not stopped was started in `server` mode (its passes run in the server),
naming those sessions, `lado stop --all` and `lado server stop --force`. Sessions of the
default mode, stopped sessions and a `lado.db` it cannot read SHALL NOT refuse it.

#### Scenario: A server-mode session runs
- **WHEN** session `s` runs, started with `LADO_AGENT_API=server`, and the human runs
  `lado server stop`
- **THEN** it exits 1 naming `s`, `lado stop --all` and `lado server stop --force`, and the
  server still runs with the same pid

#### Scenario: Only default-mode sessions run
- **WHEN** session `s` runs in the default mode and the human runs `lado server stop`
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

A server's stop SHALL wait for open UI requests up to 1 s, for the sessions' passes up to
4 s and for the socket's watcher up to 2 s, and SHALL NOT wait for an Agent API request it
took before: that request's client retries it under the same id, and the next server
processes it once.

#### Scenario: A hook's call cut by the stop
- **WHEN** a hook's request runs git inside the server and the server is stopped with
  `lado server stop --force`
- **THEN** the command returns within the waits above, and the hook's event is processed
  once, by the next server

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
