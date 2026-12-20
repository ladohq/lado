Task: LAD-388

## Why

In `server` mode (`LADO_AGENT_API=server`) `finish_worker` runs in `lado server`, on the
call route of the simple tools: one request, and the front of `lado mcp` waits 50 s for its
answer (`agent_client.TOOL_ANSWER_WITHIN`). A finish slower than that (a large worktree, a
slow git hook, a slow disk) ends for the agent with "LADO server did not answer
finish_worker within 50 s; check list_agents before calling it again", while the server
goes on and finishes it. The agent sees a failure for work that succeeds, and calling again
while the first finish still runs starts a second finish of the same worker.

The 50 s is not LADO's choice but the CLIs': it stays below Codex's default tool timeout of
60 s, the shortest of the four. Waiting longer in one request would be cut by the CLI
itself. The Agent API's spec already names the remedy for tools that may run long (a long
operation: the result within 2 s, else an operation id the front polls until the tool's
deadline), but nothing builds it yet; `spawn_worker`, `flow_start` and `start_session` will
need it when they move to the server.

Root cause: a call's answer is bounded by the CLI's tool timeout, which LADO never sets,
and the route has no way to answer "still running" and be asked again.

Options weighed (`design.md` D1, D2):

- A (taken): a long operation on the existing call route. A call of a long tool answers its
  result within 2 s, else 202 with the call's own id as the operation id; the front polls a
  new route `POST /mcp/operation` until the result or the tool's deadline (120 s for
  `finish_worker`). The operation's state is the call's row of `agent_requests` (started,
  answered), so no schema step; LADO writes the tool timeout of its own MCP server in each
  CLI's config it already writes, above the deadline. Long-term cost: one route, one table
  of long tools, one setting per provider; `spawn_worker`, `flow_start` and
  `start_session` join by a line each.
- B: one request with a longer wait (120 s) and the CLIs' timeouts raised. Rejected: no
  "still running" answer short of the deadline, a connection held for minutes, and nothing
  the UI's Finish button or the heavy tools can poll later; the spec asks for an id.
- C: an operations table of its own with a schema step. Rejected: `agent_requests` already
  keeps each call under its launch, started then answered, durably before the call acts;
  a second table would be a second record of the same call (one source of truth) and a
  migration with a way back for nothing.

## What Changes

- **A long `finish_worker` reaches its result** in `server` mode: the server answers within
  2 s with the result or an operation id, and `lado mcp` polls until the result, up to 120 s
  from the call. A quick finish answers as before, in one request, with no id.
- **Past the deadline** the call ends with "LADO server is still running finish_worker after
  120 s; check list_agents before calling it again"; the finish is not stopped.
- **A restart of the server during the poll** ends the call with "LADO server restarted
  during finish_worker; check list_agents before calling it again", and the finish is not
  made a second time.
- **An operation id is the call's own id**, kept under its launch: another launch's, or an
  id the server no longer keeps, is 404. A result is given for 10 minutes after the
  operation ended, then forgotten.
- **A second `finish_worker` of a worker whose finish still runs** is refused, naming it,
  and changes nothing.
- **LADO's MCP server gets a tool timeout above the longest deadline** in the config LADO
  writes for each agent in `server` mode (Claude Code, Codex, Kilo, OpenCode), so no CLI
  gives up on a call LADO still polls.
- The spec's list of long tools names `finish_worker`.
- Unchanged: the default mode (no poll, no config change), the simple tools' 50 s wait,
  `lado finish`, the UI.

## Scope

- The long-operation mechanism in the server and in the front of `lado mcp`, with
  `finish_worker` as its first and only tool.
- The tool timeout in the four providers' configs, `server` mode only.
- Docs: `docs/design/agent-api.md` (the route, the poll, the texts, "Not built yet"),
  `docs/design/agents.md` (each CLI's tool timeout as LADO writes it), `docs/design/
  modules.md` where it names what the route does.

## Out of scope

- `spawn_worker` on the server: its own change, on this mechanism.
- `flow_start`, `flow_cancel`, the run's end in `flow_advance` and the UI's Finish button:
  later changes; the button would poll the same operation.
- `start_session`: later.
- `lado update`, `attach` and `start` from another tmux socket waiting for `lado server
  stop`: later.
- The removal of the in-process path: when `server` becomes the only mode.
- The default mode's tool timeouts: the brief keeps the default mode as it is; a CLI's own
  timeout there stays its default (a finish over 60 s under Codex is cut by Codex, as
  today).
- `write_artifact` reading and encoding its file before a refusal: left as it is, this
  change does not touch that code.
- A progress notification while polling: with the timeout written in each CLI's config it
  is not needed; OpenCode's and Kilo's reset of the timeout on progress stays unused.

## Impact

- Code: `agent_client.py` (long tools and their deadlines, the poll, the texts),
  `server/agent_socket.py` (a long call on a thread of its own, the 2 s answer, the route
  `POST /mcp/operation`, the refusal of a second finish), `agent_api.py` (the poll's read
  of a call's row), `state.py` (a kept answer's age), `providers/claude.py`, `codex.py`,
  `opencode_family.py` (the tool timeout), `mcp_stdio.py` (the front's poll).
- No schema step, no new dependency, no new MCP tool or parameter, no CLI change.
- Version: within 0.52.0 (main is open under it); the change alone would be a patch of the
  opt-in `server` mode. No CHANGELOG line: `server` mode is not the default, and nothing a
  user of the default mode sees changes.
