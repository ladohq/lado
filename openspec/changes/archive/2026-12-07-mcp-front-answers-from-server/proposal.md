Task: LAD-379

## Why

In `server` mode (`LADO_AGENT_API=server`) an agent's hooks reach LADO through
`lado server`, but its `lado mcp` is still the in-process front of the default mode
(`lado.mcp_stdio.Front`): at its start it loads the MCP SDK (`lado.mcp_server`, about
0.35 s of imports on LADO's container) and answers the CLI's handshake and lists from a
cache of the SDK's own answers in `LADO_HOME/mcp-cache/`. What it costs:

- **The fast start does nothing for the 2026-07-28 protocol.** Claude Code 2.1.332 opens
  with `server/discover`, not `initialize`; the front switches its cache on only for a
  client whose first message is `initialize` ("A client whose first message is not
  `initialize` is the SDK's alone"), so such a client waits for the SDK's load and nothing
  is cached (LAD-318).
- **A second store of what the server knows.** The cache is a copy of the SDK's answers on
  disk, keyed by a hash of `mcp_server.py` and the installed packages, written by every
  agent's process. The Agent API's spec gives the tool set and the list to the server and
  forbids a cache on disk in `server` mode ("The server owns the tool set and the tool
  list").
- **The server half loads the front for one function.** `agent_api.mcp_tool_set` imports
  `lado.mcp_stdio` for `tool_set`, so `lado server` and every in-process hook load the
  front's module.
- **A client that stops reading holds `lado mcp` for ever.** At the end of the input the
  front waits for a line it is writing to the client to be finished (`_read` takes the
  wire's lock); a client that keeps its end open and reads nothing never lets that write
  end, and the process stays.

Root cause: in `server` mode the front still owns the protocol's answers (from its cache,
else from an SDK in its own process), not the server that runs LADO's code.

Options weighed (`design.md` D1):

- A (taken): the server makes every answer of the protocol's housekeeping with its own SDK,
  for the token's agent, one request each; the front relays them with the standard library
  and loads no SDK until a request it does not relay. Long-term cost: one route; a new
  protocol version a CLI speaks is served as soon as the SDK serves it; tool calls take the
  same route kind next.
- B: the front writes the protocol's answers itself, the server giving only the tool list.
  A second implementation of the protocol beside the SDK: every new version (as
  2026-07-28 was) breaks the start until the front learns it.
- C: the server hands the front a book of answers by protocol version, the cache moved
  into the server's memory. A version not in the book falls back to the SDK in the front,
  so the slow start comes back with each new version.

## What Changes

- **In `server` mode `lado mcp` answers the protocol's housekeeping with the server's
  answers.** `initialize`, `server/discover`, `ping`, `tools/list`, `prompts/list`,
  `resources/list`, `resources/templates/list` and `subscriptions/listen` are sent to the
  server one by one (a new Agent API route), which answers each with LADO's MCP SDK for
  the token's agent, its tool set and its protocol version; the front writes the answer
  with the client's id. Both protocol eras are served: the `initialize` handshake and the
  2026-07-28 requests that carry their version.
- **No MCP SDK in the front until it is needed.** In `server` mode the front imports the
  SDK only when the client sends a request it does not relay (a tool call); a handshake
  client's `initialize` is replayed to the SDK first. Tool calls still run in that SDK, as
  before.
- **No answer cache in `server` mode.** `LADO_HOME/mcp-cache/` is neither read nor written.
  The default mode keeps its cache as it is.
- **The server half no longer loads the front.** The tool set of an agent row is the
  server half's own function.
- **`lado mcp` ends at the end of its input within a second even when its client stopped
  reading**, in both modes: the line being written is given at most 1 s.
- Unchanged: the tools agents see, their results, the default mode's start and cache, a
  `lado mcp` that finds no server at its start (it starts the server of its home once, else
  exits with "LADO server is unreachable" after 10 s).

## Scope

In: the route and its server side; the front's relay in `server` mode; the lazy SDK; no
cache in `server` mode; the tool set moved into the server half; the bounded write at the
input's end; the tests at the lowest layers, the server-mode smoke of each CLI listing and
calling LADO's tools, the start's timing before and after; the design documents.

## Out of scope

- **Tool calls on the server** (one request per call, ids recorded, the outage and restart
  rules): the next part of the server mode; until then `tools/call` runs in the front's
  SDK.
- **Removing the cache and the in-process path**: they go together when the default mode
  goes; until then the default mode keeps both.
- **LAD-318 in the default mode**: decided by the human (2026-12-02) not to fix; the
  default mode keeps its slow start with 2026-07-28 until `server` becomes the default.
- **`list_models` and the session's recorded environment**: a later part of the server
  mode.
- **A CHANGELOG line**: no change a user sees (the mode is opt-in and the tools are the
  same).

## Impact

- Code: `src/lado/mcp_stdio.py` (the front's relay, lazy backend, bounded exit),
  `src/lado/agent_client.py` (the route's client), `src/lado/server/agent_socket.py` (the
  route), `src/lado/agent_api.py` (the answers, `tool_set` moved in),
  `src/lado/mcp_server.py` (the SDK's answer to one request).
- Specs: agent-api, mcp-server-start, mcp-front-halves.
- Docs: `docs/design/agent-api.md`, `docs/design/agents.md` (MCP), `docs/design/modules.md`.
- Tests: `tests/test_mcp_stdio.py`, `tests/test_agent_client.py`,
  `tests/test_agent_socket.py`, `tests/integration/test_mcp_start.py` in both modes,
  `tests/smoke/test_smoke.py` (a server-mode case).
- Version: a patch (no MCP tool, CLI or schema change; the route is additive to Agent API
  version 1).
