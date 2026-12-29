## ADDED Requirements

### Requirement: The client reaches a TCP address as well as a socket's path

The client SHALL connect over TCP when `LADO_AGENT_API_ADDRESS` is `tcp://<host>:<port>`, and to the Unix socket at that path otherwise, with the same requests, token, deadlines and retries either way.

#### Scenario: A TCP address
- **WHEN** an agent's `LADO_AGENT_API_ADDRESS` is `tcp://127.0.0.1:<port>` of a listener of
  the server and it runs a hook
- **THEN** the hook's event reaches the server over TCP and is answered as over the socket

#### Scenario: Nothing listens at the TCP address
- **WHEN** nothing listens at the agent's TCP address and it runs a hook
- **THEN** the hook fails as for an unreachable server, saying nothing listens at the
  address, and follows the rule of its event's class

### Requirement: The Agent API listens on TCP only when a caller opens it, and never on a reachable address

`lado server` SHALL open no TCP listener for the Agent API by itself, by any option or variable of LADO; a TCP listener SHALL be opened only by a caller in the server's process, beside the Unix socket, on an IP literal that is a loopback or private address, and SHALL be refused for a host name or an unspecified, global or multicast address before anything listens.

#### Scenario: A server started as usual
- **WHEN** `lado server` runs, started by `lado start`, the UI or on demand
- **THEN** it listens on no TCP port but the UI's

#### Scenario: A wildcard or outside address asked for
- **WHEN** a TCP listener is asked for on `0.0.0.0`, `::`, a global address or a host name
- **THEN** it is refused naming the address, and nothing listens

#### Scenario: Loopback asked for
- **WHEN** a TCP listener is asked for on `127.0.0.1`
- **THEN** it listens on a free port there and gives its address as `tcp://127.0.0.1:<port>`

### Requirement: A call over TCP without a valid token is refused

Every request to the Agent API's TCP listener SHALL be refused with 401, before any read of `lado.db`, unless it carries a valid token of the launch it names, on every route, as on the socket.

#### Scenario: No token over TCP
- **WHEN** a request of any route comes to the TCP listener without `Authorization`
- **THEN** it is answered 401 and nothing is read or changed

#### Scenario: A wrong token over TCP
- **WHEN** a request comes to the TCP listener with a token LADO's key did not make
- **THEN** it is answered 401 with the reason "bad signature"

### Requirement: The TCP listener stops with the server's socket

The Agent API's TCP listener SHALL answer 503 from the start of the server's shutdown, as the socket does, and SHALL be closed with the socket at its end.

#### Scenario: The server stops
- **WHEN** the server that opened a TCP listener stops
- **THEN** a request to it during the shutdown is answered 503, and after the stop nothing
  listens on its port
