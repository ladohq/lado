# Tool calls on the server: design

Task: LAD-380. Change: `openspec/changes/mcp-tool-calls-on-server/`.

## What the user sees

Nothing in the default mode. In `server` mode (`LADO_AGENT_API=server`, opt-in) an agent
gets the same LADO tools with the same parameters and results; ten of them
(`send_message`, `read_messages`, `ask_human`, `recommend`, `list_agents`,
`list_artifacts`, `read_artifact`, `write_artifact`, `flow_status`, `flow_advance`) now run
in `lado server`. What changes for an agent there:

- a call made while the server is down for over 10 s ends with "LADO server is
  unreachable; the call was not made; it can be repeated", and the next call after the
  server is back works;
- a call the server was making when it went away is never made twice: the agent is told
  where to check (`flow_status`, `list_artifacts`, the recipient) before calling again;
- its first tool call no longer waits about 0.35 s for the MCP SDK to load.

## Root cause

In `server` mode the front of `lado mcp` still hands every `tools/call` to an MCP SDK in
its own process, so LADO's tool code opens `lado.db`, the artifacts' store and tmux from the
agent's process tree, and no call carries an id the server could keep across a restart.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | each call of the ten tools is one request with an id to `POST /mcp/call`; the server runs it through the SDK server it already builds for the agent | one route, one kind of row in an existing table; result shapes stay the SDK's; the heavy tools move onto the same route one by one |
| B | the front's SDK stream carried over the socket | forbidden by the spec (no connection between calls); the prototype's stream died with the server and the CLI never restarted it |
| C | the server calls the tool functions directly and shapes the MCP result itself | a second maker of the result's shapes (structured content, images, errors, 2026-07-28's `resultType` and `_meta`) beside the SDK |

Against AGENTS.md: **neutral core**: the route carries the MCP request whatever CLI sent
it; the four CLIs differ only in their tool timeouts, and the front's 50 s wait fits the
shortest (Codex, 60 s); **one source of truth**: the SDK makes every result in both modes,
the file rule is one function both modes call, the ten tools' names one tuple both halves
read, the cut texts one table; **no silent drops**: a call never ends as "not made" when
it may have been made, a refusal reaches the agent as its reason, a failure of the
server's own is 500 and journaled; **only what is used**: no schema step, no new
parameter agents see. Against ROADMAP's coming stages: the heavy tools take the same route
(the long ones with an operation id on top); the front's SDK, the cache and the in-process
path go together when `server` becomes the only mode.

## How it works (server mode)

```
CLI ──stdin──▶ front (lado mcp, standard library)
                 │ housekeeping ─────────── POST /mcp/answer ──▶ lado server (as before)
                 │ tools/call of the ten:
                 │   a thread per call; write_artifact(file=): resolve, check, read here
                 │   ── POST /mcp/call, Lado-Call-Id, Lado-Wait 50 s ──▶ entry (thread)
                 │                                     token → agent, tool set
                 │                                     row started (write tools)
                 │                                     SDK server of the agent runs it
                 │                                     on the session's tmux socket
                 │                                     take mid-turn + row answered
                 │   ◀──────────── {"message": <the JSON-RPC answer>} ──────────
                 │ other tools/call: load the SDK in this process (as before)
CLI ◀─stdout── front
```

- **Ids.** 128 random bits per call, the same in every attempt. Write tools are recorded
  `started` before any effect and `answered` with their answer; a repeat gets the kept
  answer, or for a started one "LADO server restarted during <tool>; check <where> before
  calling it again". Read tools and `read_messages` (one transaction) are made again.
- **The front's texts.** Unreachable for 10 s with no request delivered: "not made, can be
  repeated"; a request delivered and the server gone: "went away during <tool>; check
  <where>"; no answer in 50 s: "did not answer <tool> within 50 s; check <where>".
- **The file.** The folder rule is one pure function; the front learns the agent's
  folders from `GET /mcp/tools`, checks and reads the file, and sends its bytes; the server
  checks the resolved path again and never opens it.
- **Isolation.** A thread per connection, the agent's built SDK server locked for its
  build only, no transaction held across a tool's tmux or file work.

## Decisions for the record

The numbered decisions D1 to D12 are in the change's `design.md`. In short:

1. Run the call through the agent's built SDK server, not the tool functions by hand
   (one maker of results).
2. No 10 s cut for a call in the server; the front waits 50 s (Codex's 60 s default).
3. `agent_requests` rows of kind `tool`, `started` then `answered`; no schema step.
4. Read tools and `read_messages` are made again after a restart instead of refused.
5. A thread per call in the front: a slow call holds up no quick one.
6. The mid-turn lines taken with the answer, within the client's wait, by one function.
7. The file read in the front by one shared rule; the route's cap fits a 25 MiB file.
8. The in-flight repeat and the session's recorded environment, as for hook events.
9. 400 only for what the SDK cannot read, on both MCP routes.
10. The SDK loads in the front only for the six tools still run there.
11. The leftovers of earlier server-mode work, taken where this change touches them.
12. Tests at the lowest layer; integration for everything that crosses the socket.

Version: a patch. CHANGELOG: none (nothing a user sees changes).
