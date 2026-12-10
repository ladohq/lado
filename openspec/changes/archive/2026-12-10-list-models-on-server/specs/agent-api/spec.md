## MODIFIED Requirements

### Requirement: A session records the environment its tools act in

LADO SHALL record with each session, at every start and resume, the environment its server-side work needs: the tmux socket its windows run on, `LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS` and the variables a login shell starts from, never a value of a secret layer; it SHALL keep one such record per session that later needs extend. A session started before the record existed SHALL get it at its next start.

#### Scenario: A start records the socket
- **WHEN** `lado start` starts a session with `LADO_TMUX_SOCKET=other`
- **THEN** the session's record names the socket `other`

#### Scenario: A resume on another socket
- **WHEN** a stopped session is resumed by a `lado start` with another `LADO_TMUX_SOCKET`
- **THEN** the session's record names the new socket

#### Scenario: A start records where the agents' environment comes from
- **WHEN** `lado start` runs with `LADO_ENV_DIR=/srv/vars`, `LADO_REPOS` unset and
  `LADO_AGENT_ENV` unset, from a shell whose `SHELL` is `/bin/zsh`
- **THEN** the session's record names the folder `/srv/vars`, the source `shell` and the
  shell `/bin/zsh`, has no `LADO_REPOS`, and holds no value of a file of `/srv/vars`, of
  LADO's secrets or of the project's secrets

#### Scenario: The way back
- **WHEN** `lado update` goes back to a release of the schema before the record
- **THEN** it restores the migration's copy of `lado.db`, as for any schema step

### Requirement: A server-mode front loads no MCP SDK for the protocol's housekeeping

In `server` mode `lado mcp` SHALL not import the MCP SDK while it only relays the
protocol's housekeeping and the calls of the tools the server runs; it SHALL load the SDK
in its own process on the first request it does not relay, replay a handshake client's
`initialize` to it first without passing on the SDK's answer to it, and SHALL pass that
and every later such request to the SDK as before. It SHALL neither read nor write
`LADO_HOME/mcp-cache/`.

#### Scenario: Started and listed
- **WHEN** a `server`-mode agent's CLI has its handshake and tool list answered
- **THEN** no module of the MCP SDK is loaded in its `lado mcp`, and `LADO_HOME` has no
  `mcp-cache` folder

#### Scenario: The first tool call
- **WHEN** that agent then calls `list_agents`
- **THEN** the server answers it, the call gets the same result as in the default mode,
  and no module of the MCP SDK is loaded in its `lado mcp`

#### Scenario: A tool the server does not run yet
- **WHEN** a supervisor's `lado mcp` gets a `finish_worker` call
- **THEN** the SDK loads in its process, the call gets the same result as in the default
  mode, and the client gets exactly one answer to its `initialize`

#### Scenario: The default mode
- **WHEN** an agent is launched while `LADO_AGENT_API` is unset
- **THEN** its `lado mcp` answers from its cache and its SDK as before, and the routes of
  the server's answers and calls get no request

## ADDED Requirements

### Requirement: list_models runs in the server on the session's environment

In `server` mode a call of `list_models` SHALL run in `lado server`, one request per call as the simple tools, with the agents' environment resolved from the session's record and the secret layers read at the call, never from `lado server`'s own environment; `lado mcp` SHALL neither load the MCP SDK nor open a file of `LADO_HOME` for it, and its result SHALL be the default mode's.

#### Scenario: A server started elsewhere
- **WHEN** a `server`-mode session is started with `LADO_ENV_DIR` naming a folder with a
  variable file, `lado server` was started from a shell with another `LADO_ENV_DIR` and
  another `PATH`, and the supervisor calls `list_models`
- **THEN** the CLIs' list commands run with the session's folder's variable and the
  session's `PATH`, and with nothing of the server's own folder or `PATH`

#### Scenario: No SDK in the front
- **WHEN** a `server`-mode supervisor calls `list_models`
- **THEN** its `lado mcp` has loaded no module of the MCP SDK and opened no `lado.db`

#### Scenario: A session that inherits its environment
- **WHEN** a `server`-mode session was started with `LADO_AGENT_ENV=inherit`, and its
  supervisor calls `list_models`
- **THEN** the CLIs are looked for and listed with the environment of the supervisor's
  `lado mcp`, as in the default mode, and that environment is written to no row, log or
  journal

#### Scenario: A list held up
- **WHEN** session A's `list_models` waits on a login shell that does not finish
- **THEN** a tool call and a hook event of session B are answered within their usual
  bounds meanwhile

### Requirement: A session without the record is refused by a tool that needs its environment

In `server` mode a tool that resolves the agents' environment SHALL refuse a session whose record lacks it, saying the session was started by an earlier LADO and naming `lado stop <session>` then `lado start`; it SHALL never use `lado server`'s own environment instead. The default mode SHALL not refuse.

#### Scenario: A session from before the upgrade
- **WHEN** a `server`-mode session started by an earlier LADO calls `list_models`
- **THEN** the call's error is `session "<name>" was started by an earlier LADO and has no
  recorded environment for list_models; restart it: lado stop <name>, then lado start`,
  and no CLI's list command runs

#### Scenario: After a restart
- **WHEN** that session is stopped and started again, and its supervisor calls
  `list_models`
- **THEN** the call gets the default mode's result

### Requirement: A tmux check of a session without a recorded socket fails loudly

A check whether a session, its windows or its panes are there, made for a session bound to no recorded tmux socket, SHALL fail with the error that names `lado stop` then `lado start`, never answer that the session is gone.

#### Scenario: A pass's check
- **WHEN** the server checks whether a session with no recorded socket still has its tmux
  session
- **THEN** the check fails with the error naming `lado stop <session>`, then `lado
  start`, and the session is not taken as gone
