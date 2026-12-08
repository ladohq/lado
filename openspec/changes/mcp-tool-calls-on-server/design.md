## Context

The code at `5615e11d` (main after the front answers the housekeeping from the server):

- `lado mcp` is `mcp_stdio.main`: `agent_client.mcp_refusal` first (in `server` mode
  `GET /mcp/tools`, the tool set kept for the first `mcp_tool_set`), then `Front`. In
  `server` mode (`relay`) one handling thread sends each request of
  `agent_client.HOUSEKEEPING` to `POST /mcp/answer` in order; the first other request (a
  tool call) makes the main thread load the SDK (`InThreadBackend`), replay a handshake
  client's `initialize`, and from then on every line but the housekeeping goes to that SDK.
- `mcp_server._Server.call_tool` refuses unknown arguments and a read-only role's command
  tool, runs the tool, journals an unexpected error (`mcp:<tool>`), and carries the
  agent's mid-turn queue (`runtime.take_mid_turn`, marked delivered by `TOOL_RESULT`) in
  the result: a text block and `lado_messages` in the structured content.
  `read_messages` takes the queue before it runs as well.
- `mcp_server.answer(server, request, initialize)` runs one request through a built SDK
  server in a session of its own (`anyio.run`, `ANSWER_WITHIN` = 10 s). The server keeps
  the built servers per session and agent (`agent_api._built`), each under a lock that
  also keeps its answers one at a time.
- `agent_requests` (schema 45) keeps hook events: `(session, agent, instance, id, kind)`
  key, `state` (`answered`), `answer`, `at`; `kind` and `state` are text, meant for tool
  calls too. `prune_requests` forgets `hook` rows a day old.
- `server/agent_socket.py`: a thread per connection, `MAX_BODY` 8 MiB for every route,
  the in-flight map of hook events (`_in_flight`, a repeat waits on the first's flag up to
  its `Lado-Wait`, then 503 `event in progress`). `/mcp/answer` turns any `ValueError` of
  the call into 400 "not a request the SDK reads", with no line in `server.log`.
- `artifacts.write(file=)` resolves `Path(me.cwd, file)` and checks it against the agent's
  folders (`me.cwd`, `recorded_temp_dir(me)`, never `state.home()`) in `_own_file`, then
  reads it (`_read_file`, `MAX_SIZE` 25 MiB).
- `runs.advance` (flow_advance) checks, commits the run's move and posts messages
  (`runtime.post`); it starts no process.

## Goals / Non-Goals

Goals: in `server` mode the ten simple tools run in the server, one request per call with
an id, by the spec's outage and restart rules; the front loads no SDK and opens no LADO
file for them; `write_artifact(file=)` read in the front; refusals as reasons; one
session's hanging call holds up no other session. Non-goals: the heavy tools, removing the
in-process path, a long-lived connection.

## Decisions

### D1. The server runs a call through the agent's built SDK server (option A)

A new route `POST /mcp/call` takes `{"request": <the client's tools/call request>,
"initialize": <the params of the client's initialize, or null>, "file": null,
{"path": <the resolved path>, "data": <base64>} or {"error": <why the front refused it>}}`
with a header `Lado-Call-Id` (32
lowercase hex digits, the same in every attempt of one call), and answers `{"message":
<the JSON-RPC message the SDK sends for the request>}`. The server half
(`agent_api.mcp_call`) takes the SDK server it builds for the token's agent and tool set
(`_built`, as `/mcp/answer`), and runs the request through it as `mcp_server.answer` runs a
housekeeping request: a handshake client's after the given `initialize`. The tool's
function of `mcp_server.build` runs for the token's agent; the tool set is the agent row's
(a tool outside it is the SDK's "unknown tool", a read-only role's command tool the
existing refusal). The route accepts only `tools/call` of a tool in `SERVER_TOOLS`
(`agent_client`, the ten names; one tuple both halves read); anything else is 400.

Rejected: B, the front's SDK stream carried over the socket (the spec forbids a connection
between calls; the prototype's stream died with the server); C, the tool functions called
directly and the result shaped by hand (a second maker of the SDK's result shapes:
structured content, images, error results, the protocol's `resultType` and `_meta` for
2026-07-28). A keeps every shape the SDK's and needs no change of the tools.

### D2. The call is not bounded by the SDK's 10 s; the front waits 50 s

`mcp_server.answer`'s `ANSWER_WITHIN` stays for the housekeeping; a tool call has no such
cut: cancelling the SDK's task would leave a synchronous tool running in its worker thread
with its answer lost, and the id recorded started for ever. The server finishes a call and
keeps its answer however long it takes, as it finishes a hook event the client gave up on.
The front waits for one attempt's answer up to `TOOL_ANSWER_WITHIN` = 50 s, below Codex's
default tool timeout of 60 s (Claude Code's, Kilo's and OpenCode's are longer), and sends
`Lado-Wait` with it; the server's deadline is the arrival plus `Lado-Wait` less
`WAIT_MARGIN`, as for hooks.

### D3. Started and answered rows in `agent_requests`, no schema step

A call that changes LADO's state (`send_message`, `ask_human`, `recommend`,
`write_artifact`, `flow_advance`) is recorded `kind` `tool`, `state` `started`, in a
transaction of its own committed before the call runs; once the SDK answered, its row
becomes `answered` with the answer, in one transaction with the mid-turn take (D6). A
repeat of the id: `answered` gives the kept answer and runs nothing; `started` gives the
restart error (D4) and runs nothing. A failure to record `started` (busy past SQLite's
wait, another schema) runs nothing and answers 503 `call not made` (another schema: 409
with its text), which the front treats as unreachable. `prune_requests` forgets `tool` rows
a day old as it does `hook` rows, a started one too.

The calls that change nothing (`list_agents`, `list_artifacts`, `read_artifact`,
`flow_status`) keep no `started` row: a repeat after a restart just runs them again. Their
answer is kept as `answered` only when it carried the agent's queue (so a repeat takes no
second mid-turn batch); with nothing queued (a read of `messages`, no lock) no row is
written and no write transaction begins, and a repeat reads again: a kept answer would be
up to an image's 5 MB under the write lock of every session, for a call that changes
nothing. `read_messages` marks the messages it returns
read: it runs, with its mid-turn takes and its `answered` row, in one `state.transaction()`,
so a death before the commit leaves nothing done and a repeat runs it anew; it keeps no
`started` row either. The transaction is the calling thread's and the SDK runs a sync tool
in a worker thread, so the tool is async (it runs on the loop's, the calling, thread); one
finished past the client's wait is rolled back (503 `call not made`), as its answer would
reach no one. Its path (`state.read_messages`, `artifacts.read_attachments`,
`runtime.take_mid_turn`) is read for a nested `COMMIT`/`ROLLBACK` or `BEGIN` of its own,
which inside the event's transaction would end it: none may remain (a test runs it inside
`state.transaction()` and checks the rollback undoes all). The other tools do not run
inside `state.transaction()`: they type into tmux and write the artifacts' store, and a
transaction around them would hold the write lock for every session meanwhile.

Rejected: a table of its own (a schema step for what the existing table was made for);
one transaction around every tool (the write lock held across tmux and file writes, and
every nested commit path of five tools to audit).

### D4. The error texts

| Case | Text the agent gets (a JSON-RPC error of the call) |
|---|---|
| unreachable for 10 s, no attempt's request was written whole | `LADO server is unreachable; the call was not made; it can be repeated` |
| a request was written whole, then the connection ended or 503 `call in progress`, and the server stayed unreachable to the end of the 10 s | `LADO server went away during <tool>; check <where> before calling it again` |
| no answer within 50 s | `LADO server did not answer <tool> within 50 s; check <where> before calling it again` |
| a repeat of an id started and never answered | `LADO server restarted during <tool>; check <where> before calling it again` |
| a refused token | `the agent's token is refused: <reason>` (as the housekeeping) |
| the server's own failure (500) | `LADO server failed: <error>`, journaled once (as the housekeeping) |

`<where>` by tool: `send_message` "with the recipient whether the message arrived";
`ask_human` "with the human whether the question arrived (send_message to=\"human\")";
`recommend` "with the human whether the recommendation shows on the question";
`write_artifact` "list_artifacts"; `flow_advance` "flow_status". The calls that are made
again (D3) never get the cut texts from the server; a front that gave up on one
(went away, no answer) says "it can be repeated" instead of a `<where>`. The texts live
in one table in `agent_client` (the front's) and the server's restart text reads it.

### D5. One thread per call in the front

In `server` mode the front's handling thread starts a thread for each `tools/call` of
`SERVER_TOOLS` and goes on with the next line; the call's thread writes its answer when it
comes (JSON-RPC answers may come in any order; the SDK in the front answers concurrent
calls so too). The housekeeping stays in order on the handling thread. A tool call of
another tool goes to the front's SDK as now (lazy load, `initialize` replayed). At the
input's end the process ends at once, calls in flight cut (the existing rule).

### D6. The mid-turn lines are taken with the answer, within the client's wait

In the server the SDK server is built with the take switched off (`_Server` gets
`carry=False`); `agent_api.mcp_call` takes the queue (`runtime.take_mid_turn`) and keeps
the answer in one transaction after the SDK answered, and adds the lines to the JSON-RPC
message with the same function the in-process `call_tool` uses (`mcp_server.carry`, one
maker of the text block and `lado_messages`, on a result and on an error). A call that
finished after its deadline takes nothing: the messages stay queued and go at the turn's
end, as the front no longer waits for that answer. `read_messages` keeps its early take
(its messages' bodies at once), inside its transaction (D3).

### D7. The file of `write_artifact` is read in the front

The folder rule of `artifacts._own_file` becomes a pure function (`agent_client.own_file
(file, cwd, temp, home)`: resolves, checks, returns the path or raises with today's text),
which `artifacts` uses in both modes: one source of the rule and its message. In `server`
mode `GET /mcp/tools` also answers the agent's folders (`cwd`, `temp`, `home`, from its
row and the server's `LADO_HOME`); the front keeps them, and for a `write_artifact` call
with `file` resolves and checks it, reads it (size first, `MAX_SIZE`), and sends the call
with `file` as given and the route's `file` field. A refusal or a missing file is sent as
its text alone (`{"error": ...}`, nothing of the file), and the server's tool raises it, so
the error result is the SDK's, as in one process, and carries the queue as any error.
The server checks the resolved path by the same function without touching the file
(`artifacts.write` takes the given bytes through a context of the call; the tool's
arguments and its schema are unchanged) and writes the artifact. The route's body cap is
`MAX_SIZE` in base64 plus 1 MiB (about 35 MiB); other routes keep 8 MiB.

### D8. The in-flight repeat and the session's environment

The entry keeps calls being made in memory by session, agent, launch and call id, as hook
events: a repeat that comes meanwhile waits on the first's flag up to its `Lado-Wait`, then
503 `call in progress`. The call runs bound to the session's recorded environment
(`runtime.session_environment`: tmux socket and timings), as a hook event; a session with
no record gets `tmux.NoSocket`'s reason as the tool's error. Each connection has its own
thread and the built server's lock is held for its build only, not across a call, so a
call that hangs in session A holds up neither B's calls nor B's hooks, nor A's other
calls (the SDK server serves concurrent sessions; a test of two concurrent calls of one
agent checks it, and if it cannot, the lock stays per agent and the build report says so).

### D9. 400 only for the SDK's check of the message

`/mcp/answer` and `/mcp/call` answer 400 only for pydantic's `ValidationError` of the
message (the SDK cannot read it) and the route's own field checks; any other exception of
the call is 500 `internal error` with its trace in `server.log` and one line of the error
journal (`server:agent-api`), as every route's own failure.

### D10. The SDK in the front only for the other tools

`Front`'s lazy load (from the housekeeping change) now triggers on the first request that
is neither housekeeping nor a `tools/call` of `SERVER_TOOLS`. A `lado mcp` whose agent
calls only the ten tools never imports `mcp`, `mcp_types` or `pydantic` nor any of
`lado.state`, `lado.runtime`, `lado.tmux`, `lado.artifacts`.

### D11. Leftovers taken on the way

- `Front._record_ready` swallowing a failed `mcp_ready`: a unit test that the next listing
  tries again.
- `agent_client.mcp_tool_set`'s docstring names `lado.mcp_stdio.tool_set`, gone: fixed.
- The built SDK servers of gone agents are dropped when another agent builds
  (`_drop_gone`); the server's ten-minute chores (`server/run`) drop them too.
- `F4` (a handshake client's requests after an unanswered `initialize`): the front sends
  later requests with no `initialize` params; a call then runs without the handshake. Left
  as is and named in the build report, unless the build touches that path.
- The session passes' checks (`check_starts`, `check_turns` and what they call) are read
  line by line for a write transaction of `lado.db` held across a tmux call; a finding
  goes to the build report and BACKLOG.md, a fix only if it is one line.

### D12. Tests by layer

- Unit: `test_agent_client.py` (the call's retries, `Lado-Call-Id` kept across attempts,
  each text of D4, the file read and refused in the front); `test_agent_socket.py` (the
  route, 400 for other methods and tools, the cap, a repeat answered from the row, a
  started row's restart error, an in-flight repeat, 503 when `started` cannot be written,
  D9 for both routes); `test_mcp_server.py` (`carry` on a result and an error, a call's
  answer equal to the stdio SDK's, `read_messages` inside a rolled back transaction leaves
  nothing read); `test_mcp_stdio.py` (a call per thread, answers out of order, no SDK
  loaded for the ten, loaded for `list_models`); `test_artifacts.py` (the rule's function,
  a write from given bytes); `test_state.py` (started then answered, pruning).
- Integration (real `lado server`, fake agent): a new file for the spec's scenarios: an
  outage over 10 s (not made, can be repeated, `lado mcp` running), a short restart of
  4 s (made once), a send cut by a crash (the server killed between `started` and
  `answered`: error, sent once), a call that never started (made once), the isolation (a
  call of session A hangs, B's call and hook within their bounds), a refusal of the core
  (no tmux, a closed window, a `LadoError`) as its reason in both modes, no SDK and no
  `lado.db` opened in `lado mcp`'s process for a simple call;
  `test_mid_turn_messages.py`, `test_human_messages.py`, `test_flow_runs.py` in both
  modes (`--agent-api server`).
- Live: a `server`-mode case for each CLI that calls `send_message` and `write_artifact`
  through the server (`tests/conftest.py` clears `LADO_AGENT_API`; the case sets it for
  its own LADO).

## Risks / Trade-offs

- **A call cut by a restart is not re-made**: the agent has to check by the hint. It is
  the spec's rule; the hint per tool keeps it actionable.
- **50 s per call**: a tool slower than that (SQLite busy behind another session's long
  write) ends with "did not answer"; the server still finishes it.
- **The mid-turn lines of an answer lost after its commit** (the agent's CLI dies during
  the call) are lost to it, as in one process today.
- **Body cap of 35 MiB** on one route: a front could send that much; the server is the
  user's own process and reads it in its connection's thread.
