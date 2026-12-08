Task: LAD-380

## Why

In `server` mode (`LADO_AGENT_API=server`) an agent's hooks and the MCP protocol's
housekeeping (handshake, lists) already reach LADO through `lado server`, but every tool
call still runs in the agent's own `lado mcp`: on the first `tools/call` the front loads the
MCP SDK (about 0.35 s of imports) and LADO's tool code (`lado.mcp_server`), which opens
`lado.db`, writes the artifacts' store and types into tmux from the agent's process tree.
What it costs:

- **The agent's process still owns LADO's state.** The Agent API's goal is that hooks and
  `lado mcp` reach LADO only through the server; a tool call is now the biggest path left
  that opens LADO's files from an agent's process.
- **The spec's outage rules are not met for tool calls.** "A tool call is one request and
  outlives a restart of the server" and "A tool call cut by a restart of the server is
  never made twice" are approved but unbuilt: today a tool call does not reach the server
  at all, so a call cut by a crash has no record and nothing tells the agent whether it
  was made.
- **The first tool call waits for the SDK's load** in every `server`-mode agent.
- **`write_artifact(file=)` reads the file in whichever process runs the tool.** Moved to
  the server as it is, the server would read an agent's files; the file has to come from
  the agent's side.

Root cause: in `server` mode the front still hands `tools/call` to an SDK in its own
process (the M1 seam `McpBackend.open → McpStream`, a long-lived pair of line pipes), so
LADO's tool code runs in the agent's process and no call has an id the server could keep.

Options weighed (`design.md` D1):

- A (taken): in `server` mode the front sends each `tools/call` of the ten simple tools as
  one request with an id of its own to a new Agent API route; the server records the id,
  runs the call through the SDK server it already builds for the agent's housekeeping,
  and answers the JSON-RPC message the SDK makes. Long-term cost: one route and one kind of
  row in an existing table; the result shapes stay the SDK's; the heavy tools move to the
  same route one by one.
- B: carry the front's SDK stream over the socket (one long-lived connection per
  `lado mcp`). Rejected by the spec ("holding no connection between calls"): the prototype's
  stream died with the server and the CLI never restarted its MCP server.
- C: the server calls the tool functions directly and builds the MCP result by hand.
  A second maker of the result's shapes (structured content, images, errors, the
  mid-turn lines) beside the SDK, which drifts with every SDK or protocol change.

## What Changes

- **In `server` mode ten tools run in `lado server`:** `send_message`, `read_messages`,
  `ask_human`, `recommend`, `list_agents`, `list_artifacts`, `read_artifact`,
  `write_artifact`, `flow_status`, `flow_advance`. Each call is one request to a new route
  with a call id of its own (128 random bits), on a thread of its own in the front, so a
  slow call holds up no other call of the agent. The server checks the token, takes the
  agent and its tool set from it, and runs the call in the SDK server it builds for the
  agent, on the session's recorded tmux socket.
- **Retries and ids.** The front tries again with the same id while the server is
  unreachable, for at most 10 s, then answers "LADO server is unreachable; the call was not
  made; it can be repeated", and goes on. A call that changes LADO's state is recorded as
  started, durably, before it has any effect, and its answer once done; a repeat of an id
  answered gets the kept answer; a repeat of an id started and never answered (the server
  died meanwhile) ends with "LADO server restarted during <tool>; check <where its effect
  shows> before calling it again" and is not made again. Calls that change nothing, and
  `read_messages`, whose effect and answer are one transaction, are made again instead.
- **A call whose request reached the server but whose answer never came** (the server went
  away, or did not answer within 50 s) ends with an error that says the call may have
  been made and where to check, never with "the call was not made".
- **`write_artifact(file=)` is read by the front** from the agent's folders, by the same
  rule and with the same errors as now (the rule moved into a function the front can
  import), and sent with the call as bytes; the server writes the artifact from them. The
  parameters agents see are the same.
- **No MCP SDK in the front for these ten tools.** The SDK loads in the front only for
  the tools still run there (`list_models`, `finish_worker`, `spawn_worker`, `flow_start`,
  `flow_cancel`, `start_session`).
- **LADO's refusals reach the agent as their reason** in both modes (no tmux, a window
  closed, a run that cannot move): the call's answer is the SDK's error result with the
  reason, never "internal error"; the route answers 500 only for LADO's own failure.
- **The messages a tool's result carries** (the agent's queue in the middle of its turn)
  are taken in the same transaction that keeps the call's answer, and only while the front
  still waits for it; past the front's wait they stay queued for the turn's end.
- **`POST /mcp/answer` no longer turns every `ValueError` into 400**: only the SDK's check
  of the message is 400; anything else is 500 with its trace in `server.log` and the
  error journal. The new route follows the same rule.
- Unchanged: the default mode, the tools agents see and their parameters and results, the
  heavy tools, the hooks.

## Scope

In: the route and its server side (ids, started and answered rows, the kept answer, the
in-flight repeat, the deadline, the mid-turn lines); the front's per-call requests, retries
and error texts; the file of `write_artifact` read in the front; the lazy SDK for the
remaining tools; `/mcp/answer`'s 400 rule; the isolation of one session's hanging call from
another's calls and hooks; the leftovers named below; the tests at the lowest layers, the
three integration files in both modes, a server-mode live case, the timings; the design
documents.

Leftovers of earlier server-mode work taken here because this change touches their code:
the untested swallowed failure of `mcp_ready` in the front (a test), the stale docstring of
`agent_client.mcp_tool_set`, the built SDK servers kept for gone agents until another
agent's build (dropped on a timer too, or said why not), and a reading of the session
passes' checks for a write to `lado.db` held across a tmux call (a finding, not a fix,
unless it is one).

## Out of scope

- **The heavy tools** (`list_models`, `finish_worker`, `spawn_worker`, `flow_start`,
  `flow_cancel`, `start_session`): each starts processes or reads the agents' environment
  and moves in a later part of the server mode, `spawn_worker` and `start_session` as long
  operations. `flow_advance` stays here: it moves a run and posts messages but starts no
  process (checked in the build; if it does, it moves with `spawn_worker` and the lead is
  told).
- **Removing the in-process path and the answer cache**: they go together when `server`
  becomes the only mode.
- **A long-lived connection from the front to the server**: decided against (the spec's
  one request per call).
- **`notifications/cancelled` for a call run in the server**: goes nowhere, as for any
  call the SDK in the front never saw; LADO's simple tools are short.
- **A CHANGELOG line**: nothing a user sees changes (the mode is opt-in; the tools,
  parameters and results agents see are the same).

## Impact

- Code: `src/lado/mcp_stdio.py` (the per-call requests, the lazy SDK only for the rest),
  `src/lado/agent_client.py` (the call's client, its retries and texts, the file rule),
  `src/lado/server/agent_socket.py` (the route, its cap, the in-flight repeat,
  `/mcp/answer`'s 400), `src/lado/agent_api.py` (the call on the built SDK server, ids,
  rows), `src/lado/mcp_server.py` (one call's answer, the carried lines as a function),
  `src/lado/artifacts.py` (the file rule split out, a write from given bytes),
  `src/lado/state.py` (a started row, the pruning of call rows).
- Specs: agent-api, mcp-front-halves, mcp-server-start, artifact-files.
- Docs: `docs/design/agent-api.md` (the route, the call rows, "Not built yet"),
  `docs/design/agents.md` (MCP), `docs/design/modules.md`, `docs/testing.md` if the
  live case adds a switch.
- Tests: `tests/test_agent_client.py`, `tests/test_agent_socket.py`,
  `tests/test_mcp_stdio.py`, `tests/test_mcp_server.py`, `tests/test_artifacts.py`,
  `tests/test_state.py`; integration: a new file for the call's outage, restart and
  isolation, and `test_mid_turn_messages.py`, `test_human_messages.py`,
  `test_flow_runs.py` in both modes; `tests/live/` a server-mode case.
- Schema: none (`agent_requests` takes a new `kind` and `state` value; its columns are
  text).
- Version: a patch (no MCP tool, CLI or schema change; the route is additive to Agent API
  version 1).
