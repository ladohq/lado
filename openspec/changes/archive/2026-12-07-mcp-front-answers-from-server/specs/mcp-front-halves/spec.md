## MODIFIED Requirements

### Requirement: The MCP front ends when its client's input ends

When its client's input ends, `lado mcp` SHALL end its process with code 0 at once, in every
state of the front and its backend: it SHALL not wait for the backend's load or open, for a
read or write of LADO's state, or for a tool call in progress. Only a line it is writing to
the client, for at most 1 s, or a cache file it is writing, SHALL be completed first.

#### Scenario: The agent exits while the SDK loads
- **WHEN** the CLI closes the input of its `lado mcp` after the handshake was answered from
  the cache and before the SDK has loaded
- **THEN** the process ends at once with code 0, and the SDK is not opened

#### Scenario: The agent exits during a tool call
- **WHEN** the CLI closes the input while a LADO tool call is still running
- **THEN** the process ends at once with code 0, and the call gets no answer

#### Scenario: A read of state waits
- **WHEN** the input ends while the front waits for its tool set from the server half
- **THEN** the process ends at once with code 0

#### Scenario: A client that keeps its input open
- **WHEN** a client sends requests and keeps its input open
- **THEN** it gets every answer as before, from the cache or the SDK

#### Scenario: A client that stopped reading
- **WHEN** a client keeps the front's output unread until a write to it blocks, then
  closes the front's input
- **THEN** the process ends with code 0 within 2 s, in either mode
