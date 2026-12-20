## Context

The code at `4676ffff` (main after `finish_worker` moved to the server):

- The front of `lado mcp` sends a call of a tool in `agent_client.SERVER_TOOLS` as one
  `POST /mcp/call` with a random `Lado-Call-Id` (128 bits, `secrets.token_hex(16)`) and
  `Lado-Wait: 50` (`agent_client.TOOL_ANSWER_WITHIN`). It retries with the same id while the
  server is unreachable, for 10 s (`MCP_RETRY_FOR`); an attempt that got no answer in 50 s
  ends the call with `cut(NO_ANSWER, tool)`.
- `server/agent_socket._mcp_call` runs `agent_api.mcp_call` in the connection's thread
  under `_once`: an in-memory flight per (session, agent, instance, "call", id); a repeat
  that comes while the first runs waits for its answer until its own deadline, then gets
  503 `call in progress`.
- `agent_api.mcp_call` records a call of a tool in `WHERE_SEEN` as `started` in
  `agent_requests` (`state.start_request`, committed before the call acts) and its answer
  as `answered` (`state.store_request`, with `at`). A repeat of an `answered` id gets the
  kept answer; a repeat of a `started` id that no flight makes gets `cut(RESTARTED, tool)`.
  `server/run.py` prunes rows older than 24 h (`KEEP_EVENTS`).
- `lado server stop` and a crash end the server's threads (daemon threads); a call's work
  stops with them, its row stays `started`.
- No provider writes a tool timeout for LADO's MCP server. Read in the CLIs' binaries in
  LADO's image (to be confirmed by hand, task 1): Codex 0.162 bounds a tool call by the
  server's `tool_timeout_sec`, default 60 s; Claude Code 2.1.295 by the server's `timeout`
  (ms, at least 1000) in its MCP config, else `MCP_TOOL_TIMEOUT`, else its default;
  OpenCode 1.18.35 (and Kilo, of the same family) by the server's `timeout` (ms) with the
  MCP SDK's default of 60 s otherwise, reset on progress notifications.

## Goals / Non-Goals

Goals: in `server` mode a `finish_worker` slower than 2 s answers with an operation id and
the front polls it to the result, up to 120 s; past that, or after a restart, the agent gets
a text that says where to check, and nothing is made twice; a second finish of the same
worker while one runs is refused; no CLI gives up before the deadline. Non-goals: the other
heavy tools, the UI, the default mode.

## Decisions

### D1. The operation rides the call route, and its id is the call's id

A long tool (`agent_client.LONG_TOOLS`, a map of tool to deadline: `finish_worker` 120 s)
is sent as any server tool, one `POST /mcp/call`. The server answers within 2 s
(`LONG_ANSWER_WITHIN`) its result as now, or 202 `{"operation": <the call's id>}`. The
front then polls `POST /mcp/operation` with the same `Lado-Call-Id` until the result or the
deadline. The call's id is already random, 128 bits, chosen once per call and kept under
its launch (session, agent, instance), so it is the operation id; a second id would be a
second name of the same call. Another launch's id is not found under its own launch: 404.

Rejected: one request with a 120 s wait (no "still running" before the deadline, nothing to
poll later for the UI or the heavy tools); a server-made id (a second key of the same row).

### D2. The operation's state is the call's row; no schema step

`agent_requests` keeps the call `started` before it acts and `answered` with its answer and
`at` after: that is the operation's record, durable across a restart. The poll reads it:
answered within the last 10 minutes (`KEEP_OPERATION` = 600 s, the row's `at`) gives the
answer; answered earlier, or no row, is 404; `started` with a flight of this server is
running; `started` with no flight (the server that made it died) is the restart. The prune
of 24 h stays as it is: the 10 minutes are checked by the poll itself, so they hold to the
second whatever the prune's period. No new table, no migration, no way back to test.

Rejected: an operations table of its own (a second record of each call; a schema step and a
`lado update <previous>` path for nothing).

### D3. The server makes a long call on a thread of its own

For a tool of `LONG_TOOLS`, `_mcp_call` starts the call's work (the same `agent_api.mcp_call`
under the same flight of `_once`) on a daemon thread and waits on the flight for at most
2 s, or the request's own deadline when shorter: done, 200 `{"message": ...}`; else 202
`{"operation": id}`. The thread finishes and keeps the answer whether or not anyone polls.
`POST /mcp/operation` (same token, `Lado-Call-Id`, `Lado-Wait`; empty body) answers:

| The call's state | Answer |
|---|---|
| in flight in this server | waits on the flight until `Lado-Wait` less the margin: done, 200 `{"message"}`; else 202 `{"operation"}` |
| answered, `at` within 10 minutes | 200 `{"message": <the kept answer>}` |
| `started`, no flight | 409 `restarted` |
| no row, another launch's, or answered over 10 minutes ago | 404 `unknown operation` |
| the database busy past SQLite's wait | 503 `operation not read` (the front treats it as unreachable) |

A poll's kept answer is the JSON-RPC message with the client's own request id, as the call
would have answered, so the front writes it as is. Kind `tool` only: a hook event's id is
never an operation.

### D4. The front polls with long waits up to the tool's deadline

`agent_client.mcp_call`, on a 202, polls `POST /mcp/operation` with `Lado-Wait` of
`OPERATION_POLL` (10 s) or what is left of the deadline, so the result comes as soon as the
server has it. The deadline counts from the call's start. Unreachable during a poll: tried
again as a call is (after 0.1 s doubling to 1 s, for 10 s), then `cut(WENT_AWAY, tool)`.
The outcomes the agent sees:

| Case | The error the agent gets |
|---|---|
| the deadline passed with the operation running | `LADO server is still running <tool> after <deadline> s; check <where> before calling it again` (`cut(STILL_RUNNING, tool)`) |
| 409 `restarted` | `LADO server restarted during <tool>; check <where> before calling it again` (as now) |
| 404 | `LADO server no longer knows <tool>'s operation; check <where> before calling it again` |
| the server unreachable for 10 s during a poll | `LADO server went away during <tool>; check <where> before calling it again` (as now) |

Each is one line in `hooks.log`, as the call route's outcomes are. The front runs each call
on a thread of its own already (`mcp_stdio.Front`), so a polled call holds up no other.

### D5. One finish of a worker at a time

`runtime.finish_worker` keeps a process-wide set of the (session, worker) pairs being
finished, under a lock held only to add and remove a pair; a call for a pair in the set is
the tool's refusal `finish_worker of <worker> is still running; check list_agents`, before
it reads or changes anything, and leaves the set as it is. The pair leaves the set when the
finish ends, by result or exception. In `server` mode the server is the one process that
finishes; in the default mode each `lado mcp` guards its own calls, which is all a
supervisor's one process can race. A restart empties the set: the finish it cut is over.

The refusal is a tool result (`is_error`), not a cut: nothing was made, and the call's row
keeps it as its answer like any other result.

### D6. Each provider writes LADO's tool timeout, in `server` mode only

`providers/base.TOOL_TIMEOUT` = the longest deadline of `agent_client.LONG_TOOLS` plus 30 s
(150 s), one value derived from the table. When the launch is in `server` mode
(`base.agent_env`'s mode), each provider writes it on LADO's own MCP server in the config it
already makes for the agent:

| Provider | Where | Value |
|---|---|---|
| Claude Code | `timeout` of `lado` in the `--mcp-config` file | 150000 (ms) |
| Codex | `tool_timeout_sec` of `mcp_servers.lado` | 150 |
| Kilo, OpenCode | `timeout` of `mcp.lado` | 150000 (ms) |

A kit's MCP servers get nothing new. The default mode writes nothing, so it stays as it is.
The facts behind each key are confirmed by hand before the code (task 1): a tool held 90 s
by a fake slow server is answered, not cut by the CLI, with the key; and cut at the CLI's
default without it. Claude Code also has `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS` and
`CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT`: the check notes whether a 90 s call goes to the
background or is cut as idle, and `docs/design/agents.md` records what each CLI does. A CLI
that cannot wait 120 s with any key is the brief's threshold: stop and ask the human, with
the measurement.

Measured (task 1.1, LADO's container): every key works (a smaller value cuts the call at
it), and every CLI waited 90 s with it. Without it Kilo 7.8.40 and OpenCode 1.18.35 cut a
call at 60 s; Codex 0.162 (`exec`) answered a call held 200 s, and Claude Code 2.1.295
answered 90 s in `-p` and in the TUI, neither in the background nor cut as idle. So the
shortest default is Kilo's and OpenCode's 60 s, not Codex's; the key stays for all four.

OpenCode's and Kilo's `timeout` also bounds their other requests to the server (the tool
list at start, 5 s by default); `lado mcp` answers those within its own 10 s or exits, so
the longer bound changes nothing seen.

Rejected: progress notifications while polling (only OpenCode's family resets its timeout
on them; Codex's 60 s would still cut the call); a deadline under 60 s (no gain over the
50 s of today).

### D7. Isolation

A thread per connection and per operation, no lock held while git runs; the poll's read is
one short query. The isolation test holds A's finish in a git hook that writes a mark when
its hold begins (not a sleep before the measure), and measures B's hooks, poll and simple
call against B's baseline: within 2× and under 1 s.

### D8. No schema step, no CHANGELOG line, the version

D2 needs no schema step. `server` mode is opt-in and the default mode does not change, so
no CHANGELOG line (as for the moves of the tools before). main is open under 0.52.0; the
change alone would be a patch.

## Risks / Trade-offs

- A CLI's key read from its binary may not do what it seems → task 1 checks each by hand
  before the code, and the threshold stops the build.
- A stop of the server mid-finish leaves the worker half finished (worktree gone, row
  there) → as today: the agent is told to check `list_agents`, and calling `finish_worker`
  again finishes it (a worktree or branch already gone is no reason to refuse).
- A poll every 10 s of a long-waiting thread → one short query per wake, measured in the
  isolation test.
