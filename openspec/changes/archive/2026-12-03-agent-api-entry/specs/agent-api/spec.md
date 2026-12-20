## ADDED Requirements

### Requirement: The Agent API's socket has one fixed path per LADO_HOME under /tmp

The server SHALL listen for the Agent API on `/tmp/lado-<uid>/api-<h>.sock`, `<h>` the first 12 hex digits of the SHA-256 of the resolved `LADO_HOME`, the parent always `/tmp` whoever starts it and whatever its `TMPDIR`, the socket 600 in the folder `lado-<uid>` 700. It SHALL write the path, as computed and never resolved, to `server.json` as `agent_api`, and remove the socket when it stops.

#### Scenario: A long LADO_HOME and a long TMPDIR
- **WHEN** the path is computed for a `LADO_HOME` of 200 characters with a `TMPDIR` of 200
  characters
- **THEN** it is the same as with a short `TMPDIR`, starts with `/tmp/lado-<uid>/` and is
  at most 42 bytes long, far below the 104 bytes macOS allows

#### Scenario: The socket of a running server
- **WHEN** `lado server` has started
- **THEN** `server.json`'s `agent_api` names the socket, the socket's mode is 600 and its
  folder's 700

#### Scenario: Two homes of one user
- **WHEN** two servers of two `LADO_HOME`s of one user run at once
- **THEN** each listens on a socket of its own in the same folder

#### Scenario: macOS's /tmp
- **WHEN** the server runs on macOS, where `/tmp` is a link to `/private/tmp`
- **THEN** `server.json` names the path under `/tmp`, and a client connects by it

#### Scenario: The server stops
- **WHEN** `lado server stop` ends the server
- **THEN** its socket file is gone, and the folder stays

### Requirement: The server refuses to start on a socket folder that is not the user's own

The server SHALL check `/tmp/lado-<uid>` before it listens on any port: a link, anything but a folder, or a folder of another owner SHALL stop it with an error naming the path, why, and the way out, and it SHALL never change, remove or use that path. The check SHALL be the same one the agents' temporary folders get.

#### Scenario: A link
- **WHEN** `/tmp/lado-<uid>` is a link to a folder of the user's own and `lado server` starts
- **THEN** it exits non-zero with `/tmp/lado-<uid> is a link` and the way out, the UI's port
  is not taken, no `server.json` is written, and the link and its target are unchanged

#### Scenario: A file
- **WHEN** `/tmp/lado-<uid>` is a file
- **THEN** the server refuses with `/tmp/lado-<uid> is not a folder` and the way out, and the
  file is unchanged

#### Scenario: Another user's folder
- **WHEN** `/tmp/lado-<uid>` belongs to another user
- **THEN** the server refuses with `/tmp/lado-<uid> belongs to uid <owner>` and the way out,
  and nothing is created in the folder

#### Scenario: Started by lado ui
- **WHEN** `lado ui` starts a server that refuses so
- **THEN** `lado ui` exits non-zero with the server's line, which names the path

### Requirement: A removed socket is made again while the server runs

While it runs, the server SHALL check every 2 s that its socket is still the file it made, and SHALL make it again at the same path when it is gone or another file. When the folder fails the check, the UI SHALL keep serving, the server SHALL write one line to `server.log` and the error journal for each change of that failure, and try again.

#### Scenario: A cleaner removed the socket
- **WHEN** the socket file of a running server is removed
- **THEN** within 5 s a request on the same path is answered, and the UI's port answered
  throughout

#### Scenario: The folder replaced by a link
- **WHEN** the folder is removed and a link put in its place while the server runs
- **THEN** the UI keeps answering, `server.log` and `errors.jsonl` have one line naming the
  path whatever the number of checks, and once the link is removed the socket is made again

### Requirement: A connection to the Agent API never holds up another

The server SHALL serve each connection of the Agent API in a thread of its own and SHALL hold no lock, thread or pool shared by all connections while a request is read or a call waits, so that a slow or stuck connection of one session never delays another's request.

#### Scenario: A request sent halfway
- **WHEN** one connection has sent half of its headers and stays open
- **THEN** a request on a second connection is answered in its usual time

#### Scenario: A call that waits
- **WHEN** one connection's hook event waits inside the server half
- **THEN** a request on a second connection is answered in its usual time

## MODIFIED Requirements

### Requirement: The Agent API is HTTP and JSON on an entry of its own

The server half SHALL serve the Agent API as HTTP/1.1 with JSON bodies on an entry of its
own, a Unix socket (`docs/design/agent-api.md`, decision 3), or TCP with the same token
where a socket cannot reach the agent. No route of the UI SHALL be reachable on it, nor an
Agent API route on the UI's port. The client SHALL use the standard library only and import
no MCP SDK and none of LADO's state.

#### Scenario: A UI route on the Agent API's entry
- **WHEN** a request for a route of the UI's server reaches the Agent API's socket
- **THEN** it is answered 404 and nothing of the UI runs

#### Scenario: An Agent API route on the UI's port
- **WHEN** a request for `/hook/event` reaches the UI's port
- **THEN** it is answered as any unknown path of the UI, and nothing of the Agent API runs

#### Scenario: The client's imports
- **WHEN** a fresh Python process imports the client of the Agent API
- **THEN** neither the MCP SDK nor `lado.state`, `lado.runtime` or `lado.tmux` is among its
  loaded modules

#### Scenario: The same protocol over TCP
- **WHEN** an agent reaches the server over TCP instead of the socket
- **THEN** every route, header, refusal and answer is as over the socket

### Requirement: Client and server agree on the protocol's version first

Every request SHALL carry `Lado-Api-Version`, an integer, and every answer the server's own.
The server SHALL serve its version and the one before it, when there is one, and SHALL
refuse any other with 409, its supported versions named, whatever the token. Such a request
SHALL change nothing but, after its token checked as any request's, mark its launch refused
(refused hooks). A client refused so SHALL not retry: a hook ends empty and logs it, a tool
call fails with that error.

#### Scenario: A client of the previous version
- **WHEN** an agent's `lado mcp`, started before LADO was updated in place, calls a tool
  with the previous version
- **THEN** the server serves it as that version, and the agent keeps its tools

#### Scenario: A client newer than the server
- **WHEN** a client of version 3 calls a server that serves 1 and 2
- **THEN** the answer is 409 naming 1 and 2, the client does not retry, and the hook's log
  line names both versions

#### Scenario: No version
- **WHEN** a request has no `Lado-Api-Version`
- **THEN** it is refused 409 like an unknown version

#### Scenario: An unknown version without a valid token
- **WHEN** a request with an unknown version and no token, or a token of another launch,
  names w1's current launch
- **THEN** it is answered 409, no state is read, and w1's messages are delivered as usual

#### Scenario: The first version
- **WHEN** a server of version 1, which has no version before it, gets a request of version
  0, 2 or `1.0`
- **THEN** each is answered 409 naming only 1

### Requirement: Every request carries the agent token and is refused without it before any read

Every request SHALL carry the launch's agent token as `Authorization: Bearer <token>`. The
server SHALL refuse a missing token, and one LADO's key did not make, before it reads
`lado.db`, and one whose launch is not the agent's current launch before it reads or writes
anything else, on every route; it SHALL answer each with 401 and a fixed reason, never the
token. Through the Agent API no request SHALL go on without a token.

#### Scenario: No token
- **WHEN** a request of any route and of a version the server serves comes without
  `Authorization`
- **THEN** it is answered 401 before any read of `lado.db`, and the refusal is logged
  without a token's text

#### Scenario: A token of another launch
- **WHEN** a hook event comes with the token of the agent's earlier launch
- **THEN** it is answered 401 with the reason "another launch", and the agent's status and
  messages are as before

#### Scenario: Not an agent of an earlier LADO
- **WHEN** a request without a token names an agent launched before tokens existed
- **THEN** it is refused as any request without a token

#### Scenario: A forged token
- **WHEN** a request carries a token whose signature LADO's key does not verify
- **THEN** it is answered 401 with the reason "bad signature" before any read of `lado.db`
