# The MCP front answers from the server: design

Task: LAD-379. Change: `openspec/changes/mcp-front-answers-from-server/`.

## What the user sees

Nothing. In `server` mode (`LADO_AGENT_API=server`, opt-in) an agent gets the same LADO
tools as before; its `lado mcp` starts without loading the MCP SDK, for every protocol
version its CLI speaks (2026-07-28 included), and writes no answer cache. In either mode a
`lado mcp` whose CLI stopped reading it no longer stays alive after the CLI closes its
input. The default mode is otherwise unchanged.

## Root cause

In `server` mode the front of `lado mcp` still owns the protocol's answers: from a cache on
disk that only a handshake client switches on, else from an SDK in its own process. The
server, which runs LADO's code, owns neither.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | the server's SDK makes each housekeeping answer, one request each; the front relays | one route; a new protocol version is served when the SDK serves it; tool calls take the same route kind next |
| B | the front writes the protocol itself with the standard library; the server gives only the tool list | a second implementation of every protocol version; each new one breaks the start |
| C | the server hands the front a book of answers by version (the cache in memory) | a version not in the book falls back to the SDK in the front: the slow start again |

Against AGENTS.md: **neutral core**: the front relays whatever protocol era a CLI speaks,
the same for Claude Code (2026-07-28) and Codex, Kilo, OpenCode (handshake); **one source
of truth**: the SDK in the server is the only maker of answers, no cache; **no silent
drops**: an unreachable or older server answers the request with an error and journals
it; **only what is used**: one route, the methods the four CLIs send. Against ROADMAP's
next steps: the same route kind takes `tools/call` when tool calls move to the server, and
the front's SDK and the cache go with the in-process path.

## How it works (server mode)

```
CLI ──stdin──▶ front (lado mcp, stdlib)
                 │ housekeeping request ──POST /mcp/answer──▶ lado server
                 │                                            SDK server built for the
                 │ ◀────────── {"messages": [...]} ────────── token's agent (memoized)
                 │ other request (tools/call): load the SDK in this process once,
                 │   replay initialize, then pass it on (as before)
CLI ◀─stdout── front
```

- Start: `mcp_refusal` as now (token check, the server started once, 10 s, exit with
  "LADO server is unreachable").
- `initialize` / `server/discover` / `ping` / the lists / `subscriptions/listen`: each one
  request to the server; a handshake client's `initialize` params go with each later
  request; the answers carry the client's id.
- `mcp_ready`: by the front after the first `tools/list` answer, once.
- The first tool call: the SDK loads (about 0.35 s once per launch) and serves it and the
  rest, as in the default mode.
- The end of the input: `die(0)` after at most 1 s for a line being written.

The decisions in full: the change's `design.md`, D1-D11.

## Tests by layer

| Requirement | Layer | Tests |
|---|---|---|
| The server owns the tool set and the tool list | unit, integration | `test_agent_socket.py` (route, 400, 401, memo), `test_mcp_stdio.py` (relay), `test_mcp_start.py` both modes and both eras (answers equal the default mode's), no server at the start (exit within 11 s) |
| A server-mode front loads no MCP SDK for the housekeeping | unit, integration, smoke | `test_mcp_stdio.py` (a backend whose load blocks), `test_mcp_start.py` (`sys.modules`, no `mcp-cache`, a tool call after), smoke `test_a_cli_on_a_server_calls_lado_s_tools` in `server` mode |
| The cache only in the default mode | integration | `test_mcp_start.py`: no cache file read or written in `server` mode |
| `mcp_ready` once per launch | unit, integration | `test_mcp_stdio.py`, `test_mcp_start.py` (two listings, one event) |
| The front ends when its input ends (1 s for a write) | unit, integration | `test_mcp_stdio.py`, `test_mcp_start.py` (a client that stops reading), both modes |
| `agent_api` does not load `mcp_stdio` | unit | a fresh process's `sys.modules` |

Plus: the start's time before and after (median of 20, both modes, both eras), live run of
the four CLIs, the manual checklist on macOS (the human, Claude Code) and Linux (Kilo,
OpenCode), in both modes.

## Version

A patch: no MCP tool, CLI or schema change, no CHANGELOG line (nothing a user sees).
