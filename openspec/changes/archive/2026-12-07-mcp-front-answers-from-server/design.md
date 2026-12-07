## Context

The code at `0f8611e1` (main after the sessions' passes moved into the server):

- `lado mcp` is `mcp_stdio.main`: it asks `agent_client.mcp_refusal` before it answers
  anything (in `server` mode `GET /mcp/tools`, retried for `MCP_RETRY_FOR` = 10 s, the
  server of its `LADO_HOME` started once when none answers; then "lado mcp: LADO server is
  unreachable" on stderr), then runs `Front` over the client's stdin and stdout in both
  modes.
- `Front` loads the backend (`InThreadBackend`: `lado.mcp_server`, the SDK, about 0.35 s of
  imports) at once, and until it is up answers `initialize` and the four lists from
  `LADO_HOME/mcp-cache/<key>.json`, only for a client whose first message is
  `initialize`. Everything else, and everything once the SDK is up, goes to the SDK, the
  client's `initialize` replayed to it and the SDK's answers to what the front answered
  dropped (and compared with the cache, `mcp:cache`).
- The SDK (`mcp` 2.3.0) serves the handshake versions 2024-11-05 to 2025-11-25 and the
  modern 2026-07-28, whose requests carry their version in `_meta`
  (`io.modelcontextprotocol/protocolVersion`), whose results carry `resultType` and a
  server stamp in `_meta`, and which opens with `server/discover` and holds
  `subscriptions/listen` open after its acknowledgment
  (`notifications/subscriptions/acknowledged`). Claude Code 2.1.332 speaks it; Codex, Kilo
  and OpenCode at their pins use `initialize`.
- `agent_api.mcp_tool_set` imports `lado.mcp_stdio` for `tool_set`; `mcp_server` imports
  it for `instructions`.
- `Front._read`, at the input's end, takes `_out_lock` and `_cache_lock` and then `die(0)`;
  `_wire` holds `_out_lock` across a blocking `write`/`flush` to the client.
- The Agent API's routes (`server/agent_socket._ROUTES`): `POST /hook/event`,
  `POST /hook/done`, `GET /mcp/tools`, `POST /mcp/ready`, `POST /errors`; each body checked
  strictly against its route's fields.

## Goals / Non-Goals

Goals: in `server` mode the protocol's housekeeping is answered with what the server's SDK
makes, for both protocol eras, without the SDK in the front and without a cache on disk;
the server half no longer loads the front; the front's exit not held by a client that does
not read. Non-goals: tool calls on the server, removing the cache and the in-process path,
LAD-318 in the default mode.

## Decisions

### D1. The server's SDK makes each housekeeping answer (option A)

A new route `POST /mcp/answer` takes `{"request": <the client's JSON-RPC request>,
"initialize": <the params of the client's initialize, or null>}` and answers
`{"messages": [...]}`: the JSON-RPC messages LADO's SDK sends for that request, in order
(a result or an error with the request's id; for `subscriptions/listen` its acknowledgment
and no result). The server runs the request through an SDK server built for the token's
agent (`mcp_server.build`, its tool set from the agent's row) in a session of its own: a
handshake request after the given `initialize` and `notifications/initialized`, a
2026-07-28 request as it is. Methods outside the housekeeping list (`HOUSEKEEPING`:
`initialize`, `server/discover`, `ping`, `tools/list`, `prompts/list`, `resources/list`,
`resources/templates/list`, `subscriptions/listen`) are 400.

Rejected: B, the front writes the protocol itself (a second implementation of each
protocol version beside the SDK; 2026-07-28 is the case that broke the cache); C, a book
of answers by version handed to the front (a version not in it falls back to the slow
start). A keeps one source of truth for the protocol's shapes, and the same route kind
carries tool calls next.

### D2. The server keeps the built SDK servers in memory, by tool set

Building `mcp_server.build` for every request would cost the start; the server keeps one
built SDK server per (session, agent, tool set) for the process's life, dropped when the
agent's launch changes (a new instance) and bounded to the agents of running sessions, so
answers after the first are a dispatch (milliseconds). No answer is written to disk. The
instructions come from the build, so they name the requesting agent.

### D3. The front relays the housekeeping in `server` mode, in order

In `server` mode the front (`Front` with a server-answers source, chosen by
`agent_client.mode()`) handles each client line in order: a request of `HOUSEKEEPING` is
sent to `/mcp/answer` (`agent_client.mcp_answer`, the same retry rule as the front's other
calls: 10 s while unreachable) and its messages written to the client; a notification
(`notifications/initialized`, `notifications/cancelled`, …) is not sent anywhere while the
SDK is not loaded, and is passed to the SDK once it is. The front keeps the client's
`initialize` params, sent with each later request of a handshake client. A refused token
(401) or an unreachable server ends that request with a JSON-RPC error carrying the
reason ("LADO server is unreachable", the refusal's text); `lado mcp` keeps running. The
open `subscriptions/listen` gets nothing more: LADO's tool list never changes within a
launch (`listChanged` false).

### D4. The SDK in the front loads on the first request it does not relay

Tool calls still run in the front's SDK (`InThreadBackend`) until they move to the server.
In `server` mode `Front.run` does not load the backend at once: the handling thread loads
and opens it on the first request outside `HOUSEKEEPING` (in practice the first
`tools/call`), replays a handshake client's `initialize` and `notifications/initialized`
to it, drops the SDK's answer to that `initialize`, then passes this and every later
non-housekeeping line. The backend is opened with `record_ready` False: the front records
`mcp_ready`. Cost: the agent's first LADO tool call in `server` mode waits for the SDK's
load (about 0.35 s on LADO's container) once per launch, until tool calls move to the
server. A background load after the handshake was rejected: the check that the
housekeeping needs no SDK would then race with it.

### D5. `mcp_ready` from the front, after the first `tools/list` it relayed

As with the cache: the front calls `agent_client.mcp_ready` once, when it has the first
successful `tools/list` answer, just before it writes it to the client (so the event is
there once the CLI has the tools); a call that fails (the server unreachable) is tried again
at the next listing; `/mcp/answer` records nothing, so a memoized answer and a second listing
record no event.

### D6. No cache in `server` mode

The server-mode front never calls `cache_key`, `read_cache` or `write_cache`, and never
compares answers (`mcp:cache`). The default mode's `Front` keeps all of it unchanged.

### D7. `tool_set` moves into the server half

`tool_set(me)` moves from `mcp_stdio` to `agent_api` (with the supervisor's name);
`agent_api` no longer imports `mcp_stdio`. `instructions` stays in `mcp_stdio`, used by the
default mode's cache answers and by `mcp_server`. A unit test: a fresh process importing
`lado.agent_api` does not load `lado.mcp_stdio`.

### D8. The line being written at the input's end gets at most 1 s (F7), both modes

At the input's end `_read` takes `_out_lock` with a 1 s timeout and then the cache's lock
as before, and calls `die(0)` either way: a write a client never reads is cut, a line that
ends within the second is finished. In both modes, since the code and the hang are the
same (the human's choice at design).

### D9. Agent API version stays 1

The route is additive. A front of this release against a server of the previous one (a
server left running across an update) gets 404 on `/mcp/answer`: the request gets the
error answer "LADO server failed: 404 …" and the error is journaled (`mcp:stdio`), never
silently dropped; `lado update` restarts the server and the sessions, so it lasts only
until then.

### D10. Smoke: each real CLI lists and calls LADO's tools in `server` mode

The brief named `tests/smoke/probe_mcp.py`, which is the probe of a kit's MCP server, not
LADO's list. The smoke's `test_a_cli_on_a_server_calls_lado_s_tools` (each CLI lists LADO's
tools and calls `list_agents` and `send_message` through `lado mcp`) gets a `server`-mode
case: the session started with `LADO_AGENT_API=server` and a `lado server` of the smoke's
home; it also checks that no `mcp-cache` folder exists. Every CI cell (Linux and macOS,
four CLIs) runs it, and Claude Code at its pin speaks the protocol it speaks (2026-07-28
when its pin does).

### D11. The start measured, not tested for time

The first `tools/list`'s time from the process's start (median of 20, each mode, `main`
and the branch, the same machine) is measured by a script outside the tree and reported in
the build report and the pull request; the brief's threshold applies (server mode slower
than `main` → stop and ask). A unit test checks only the order: answers before any SDK.

## Risks / Trade-offs

- [The SDK's per-request session may not keep every method's shape of a long-lived
  stdio session] → the integration test compares the server's answers with the in-process
  SDK's for both eras and every housekeeping method.
- [A memoized SDK server holds memory per agent] → bounded to running sessions' agents,
  dropped on a new launch.
- [The first tool call in server mode is 0.35 s slower] → once per launch, until tool calls
  move to the server.

## Migration Plan

None: opt-in mode, no schema change. Rollback: revert the commit; the cache comes back for
the default mode only, as now.
