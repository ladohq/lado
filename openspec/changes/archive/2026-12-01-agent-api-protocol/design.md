## Context

Today `lado hook` and `lado mcp` run their client half (`agent_client.py`) and their server
half (`agent_api.py`) in one process: one clock, one lifetime, the agent token checked by a
function call. The process model of the server mode is recorded in
`docs/design/agent-api.md` (decisions 1 to 11): `lado server` is mandatory and serves the
Agent API on a Unix socket of its own, a thread per connection; tools run in the server with
the session's environment; the client has a light entry of its own.

Facts this design rests on, checked in the code at `0470eb52`:

- Hook limits (`Provider.hook_limit`): Claude Code 60 s for `Stop` and `StopFailure`, 600 s
  for every other hook, its async hooks (`PostToolUse`, `PostToolUseFailure`,
  `ElicitationResult`) not waited for, although `hook_limit` gives them 600; Codex 60 s for
  `Stop`, 3 s for `Interrupt`, 600 s for the rest; Kilo and OpenCode none.
- Reserves: `agent_client.STARTUP_RESERVE` 0.5 s, `QUEUE_RESERVE` 1.0 s.
- `hooks.MCP_READY_TIMEOUT` 20 s: Claude Code's session-start hook waits for the agent's
  `lado mcp` to record `mcp_ready`, polling `lado.db` every 20 ms.
- Delivery: a typed message is confirmed by the turn-start hook, which matches the prompt's
  text with `runtime.format_message` (`state.confirm_sent`); without a hook since and with
  the agent busy, the sweep types it again after 15, 30 and 60 s (`runtime.RETRY_DELAYS`,
  `_plan`), then fails it and tells the sender (`_report_failure`): a message typed into an
  agent whose hooks are refused is typed four times.
- Tool sets (`mcp_stdio.tool_set`): `none`, `worker`, `read-only`, `supervisor`,
  `read-only-supervisor`; `mcp_server.COMMAND_TOOLS` are refused to a read-only role.
- The front of `lado mcp` caches the SDK's answers to `initialize` and `tools/list` in
  `~/.lado` keyed by the tool set (`mcp_stdio.cache_key`).
- The prototype's numbers (draft pull request #388, Mac with Docker Desktop): a socket call
  0.3 ms, TCP 0.8 ms, a whole `lado hook` 96 ms, the client alone 27 ms; `session_start`
  126 to 782 ms on the server; `spawn_worker` 0.27 to 0.47 s, `start_session` 0.15 to
  0.18 s.

## Goals / Non-Goals

Goals: a protocol the server mode can be built and tested against, the same for every agent
CLI, kit and role; nothing lost or applied twice across an outage of the server; every
failure told to someone who can act on it.

Non-goals: code; the runner's channel; the threat model; the record's open items (decisions
3's parent folder, 7 and 10).

## Decisions

The human's answers of 2026-12-01 (question #9581) are D1, D10, D11 and D12's visible parts;
the rest are engineering decisions taken for the record.

- **D1. Transport: HTTP/1.1 and JSON, confirmed.** On the Unix socket of the record's
  decision 3; TCP with the same token where a socket cannot reach the agent (the record's
  decision 10, open). Headers: `Authorization: Bearer <token>`, `Lado-Api-Version: <n>`,
  `Lado-Event-Id: <32 hex>` on every request that changes state, `Lado-Age: <seconds>` on
  hook events and tool calls, `Lado-Wait: <seconds>` (how long the client waits for this
  answer, D14) on every request. The client is `http.client` on an `AF_UNIX` socket, no
  dependency. Options: (a) **HTTP/JSON** (taken: the standard library has both sides, `curl
  --unix-socket` debugs it, the server's threads serve it); (b) JSON lines on a raw socket
  (no framing of errors, a parser of our own); (c) gRPC (a dependency in the client, against
  the light entry). The human confirmed it.
- **D2. The version is an integer in a header, not in the path.** The first is 1. The
  server serves its own and the one before, so that a `lado mcp` started before an update in
  place keeps its tools; a client newer than the server is refused (409) and never retried.
  Options: a path prefix `/v1` (two copies of every route for the window of two versions); a
  range negotiated per connection (a handshake request before each call: one round trip more
  for every hook). The way back to an earlier release stops sessions first, as `lado update`
  already does and as `docs/design/agents.md` says for the hook's arguments.
- **D3. Routes.** `POST /hook/event`, `POST /hook/done`, `GET /mcp/tools` (the tool set and
  the list with schemas), `POST /mcp/ready`, `POST /mcp/call`, `GET /operations/<id>`,
  `POST /errors`. Every route takes the token: no client of the Agent API needs a route without
  one (an earlier draft had `GET /health` without a token, which no client used). The names are this design's; the
  build may rename them with the spec unchanged.
- **D4. Status codes and what the client does.** 200 done; 202 an operation started (D12);
  400 malformed (not retried; logged); 401 token refused (not retried; D11); 404 unknown
  route or operation; 409 version (not retried); 413 too large (not retried); 503 the server
  is stopping (retried as unreachable). Connection refused, a missing socket and a timeout
  count as unreachable.
- **D5. Event ids and their store.** The client makes a random 128-bit id per hook run and
  per tool call and sends it with every attempt and in its queued entries. The server keeps
  each id under its launch (session, agent, instance from the token) for 24 hours in
  `lado.db` (a new table, built with a schema step): a tool call's as started before its
  first effect, then with its answer; a hook event's with its answer. A repeated id gets the
  stored answer; one that comes while its first request is still processed waits for that
  answer up to its `Lado-Wait`, else gets 503 and retries; a tool call's id started and
  never answered (the server stopped in the middle) gets the restart error of D13 and is
  not run again. The same id of another launch is another key. Options: a sequence per launch (needs
  state on the client side, which a hook process does not keep); a hash of the payload (two
  equal events would merge).
- **D6. Age, not time.** The client sends `Lado-Age`, the seconds since the hook or call
  began by its monotonic clock, on hook events and tool calls; the server dates a live event
  by its own clock less the age. A queued entry keeps the client's wall time it was written
  (`written`) and its age then; the server never compares them with its own clock: it
  orders one launch's entries by `written`, measures an outage from the first entry's hook
  start (`written` less `age`) to the newest `written`, both on the client's clock, and
  records a queued event as late, at the time it reads the queue. From the prototype: a
  container's clock differs from the host's.
- **D7. Retry budgets by class.** "Needs an answer": retries with backoff (0.1 s doubling to
  1 s) until min(the CLI's limit from the age less `STARTUP_RESERVE` and `QUEUE_RESERVE`,
  10 s); the CLIs without a limit (Kilo, OpenCode) take the 10 s cap; then exit 0, print
  nothing, queue the facts. The cap bounds only the retries of an unreachable server: a
  request the server took is waited for up to its `Lado-Wait` (D14), within the CLI's
  limit. "Notification": one attempt within 2 s, then queue if unreachable; the async
  hooks of Claude Code are notifications and take this budget, not `hook_limit`'s 600 s.
  Why 10 s: a longer cap holds an agent's turn (up to Claude Code's 600 s) for an outage
  that the queue absorbs anyway; a restart of the server takes about 1 s. Options: retry up
  to the CLI's limit (an agent frozen up to 10 minutes); no retry (every short restart
  queues every turn end and delays delivery by a sweep).
- **D8. The queue.** A folder per launch given in a new variable of the launch (name decided
  in the build, `LADO_AGENT_QUEUE` proposed), on the host `<agent state folder>/api-queue/<instance>/`
  (`providers/base.state_path`), in a container that launch's folder, which the execution
  backend mounts from the host's state folder. One file per entry, `<written time>-<event id>.json`, written to
  a temporary name and renamed. Caps: 64 KiB per entry, 1000 entries and 4 MiB per launch;
  an entry over the cap is dropped and counted in `dropped` beside the queue. Entry fields:
  `version`, `session`, `agent`, `instance`, `event_id`, `native`, `class`, `written`,
  `age`, `facts` (for a "needs an answer" event: `received` prompt text, `turn_end`,
  `error`; never an answer), `payload` only for a notification. A client queues only when
  the server is unreachable (D4), never an event the server refused (400, 401, 409, 413).
  The server reads it at its
  start, at the launch's next request and in its chores (`server/run.housekeeping`).
  Options: the queue in `lado.db` (the client has no access to it in a container); in the
  agent's temporary folder (deleted by macOS's and systemd's cleaners).
- **D9. Refused tokens.** A refusal that a restart cures, for the agent's current launch,
  marks the launch refused: its messages fail at once and the feed gets one notice per
  launch. Two refusals qualify, each decided by a fact no request can forge. (1) LADO's key
  gone or unreadable: the server sees it on its own side (`LADO_HOME` has one key, which
  signs every launch's token), never from the key id a token names; a token of an invented
  key id while the key is in place is a plain 401 and marks nothing. (2) A version refused
  (409, whatever the token, so that a newer client learns why), with the request's token
  checked valid for that launch. A request with no token, a wrong one or another launch's
  reads and changes no state, so no process without the launch's token can make its
  messages fail. A refusal for an earlier launch changes nothing. Options: never mark on a
  refused version (simpler, but every message to such an agent is typed four times and fails
  late, seen only in `hooks.log`, which is what the refusal rule removes); mark on any
  "unknown key" refusal (a forged key id would then fail a healthy agent's messages).
- **D10. Receipts apart from the answer, by message id.** The receipt is the prompt's text
  as today; the server maps it to message ids with `runtime.format_message`, and a
  confirmed id is never typed again. Options: the message id in every typed line (changes
  what every agent and the human see in the windows; not needed for idempotence on the
  server). Visible part approved by the human: messages are late, never lost or twice.
- **D11. After the server's start, no retyping to agents not back.** Until the agent's first
  request, or its queue read without a receipt for the message, or 60 s after the start;
  then the retry delays count from that moment. 60 s covers a hook's 10 s cap and the
  sweep's first delay with room; the prototype's duplicate came 15 s after the typing.
- **D12. Tool calls: one request each.** The front of `lado mcp` stays a stdio MCP server
  for the CLI and answers `initialize` and `tools/list` from the server's `GET /mcp/tools`
  at its start (no cache: the server has the SDK loaded, the prototype's start through the
  API took 45 ms); each `tools/call` is a `POST /mcp/call` with its own id; while
  unreachable it retries with the same id for 10 s, then answers with the approved error. A
  front that cannot reach the server at its start retries 10 s and exits. Options: (a) a
  long-lived stream (the prototype: a restart cut every agent off for good); (b) a stream
  that reconnects (the SDK's session state is lost with the server anyway, and a call in
  flight is ambiguous). A call cut by the server's stop after its first effect (a message
  stored, a worktree begun) is never run again: its id was recorded as started first (D5),
  and the repeat gets "LADO server restarted during <tool>; check <where its effect shows>
  before calling it again", as an operation does (D13); the human's answer to #9581 asks
  that nothing is done twice. `mcp_stdio.tool_set` moves to the server, so `agent_api` no longer
  loads `mcp_stdio` a second time.
- **D13. Long operations.** `spawn_worker` and `start_session` answer 200 with the result
  when done within 2 s, else 202 with an operation id; the front polls `GET /operations/<id>`
  every 0.5 s until the result or the tool's deadline (120 s for both); the server keeps a
  result 10 minutes; an operation is never stopped by a deadline (a half-made worktree or
  window is worse than a late one), and the call ends with an error saying it still runs and
  to check before calling again. An operation id is random (128 bits) and kept under its
  launch: another launch's id is answered 404 as unknown. After a restart the id is unknown
  (404) and the agent gets the approved error. Operations are held in memory only: a restart loses them, which
  the error tells.
- **D14. Deadlines on both sides.** The client's timeout of each request is what is left of
  its budget (D7), and 25 s for the session-start hook of a CLI that waits for MCP
  readiness (its 20 s wait runs on the server, inside the request), or the CLI's limit less
  the reserves where shorter (Claude Code gives it 600 s). The client sends
  that timeout as `Lado-Wait`; the server counts it from the request's arrival and stops
  any wait of its own there. Options: the server computes the deadline from the age and the
  provider's `hook_limit` (no header, but it is the CLI's limit, not the client's: 600 s
  for Claude Code's `SessionStart`, whose client waits 25 s, and the 10 s cap is unknown to
  it). Work the client stopped waiting for is finished and
  recorded; a turn end's handed-over messages stay unmarked and the sweep types them, as
  with a hook killed today. Tool calls: the server has no deadline of its own but the
  tool's; the front waits up to the tool's deadline (D13) or 120 s.
- **D15. The client's errors.** `POST /errors` with `where`, type, message, traceback, the
  client's LADO version, session and agent; the server writes them to its `errors.jsonl`
  with its own version beside the client's; while unreachable they are queued as
  notifications. The client keeps no journal of its own.
- **The numbers against the code's.** No number of this protocol is shorter than what the
  code waits for today, but where named here. The session-start hook's 20 s wait
  (`hooks.MCP_READY_TIMEOUT`) gets a client timeout of 25 s, past D7's 10 s cap, which bounds only the retries.
  D7's 10 s cap is shorter than `hook_limit`'s 60 s and 600 s, which the code never uses:
  the longest work of a hook is that 20 s wait and a read-only agent's git fingerprint of at
  most 2 s (`fingerprint.BUDGET`), taken by the client before its request. A notification's
  2 s attempt also stays within the CLI's limit less the reserves, like
  `agent_client.deadline`: Codex's `Interrupt` gives 3 s, which a read-only agent's
  fingerprint shares. D11's 60 s hold comes before `runtime.RETRY_DELAYS`' 15, 30 and 60 s,
  so a message to an agent that is not back is failed later than today, never sooner. D13's
  120 s is above `runtime.SPAWN_DEADLINE`'s 60 s from an agent's row to its window. D14's
  120 s for a tool call is new: in one process a call has no deadline; no tool runs near it
  (the prototype's longest, `spawn_worker`, 0.47 s).
- **D16. Size cap of a request.** The largest body a tool takes (an artifact's text) plus
  room; the number is the build's, checked by a test at the cap and one byte over.

## Open items, decided when the server mode is built

- The rotation of LADO's key (`agent-token`: one key, no rotation): when a key changes,
  which launches' tokens stay valid and how long.
- The hook's entry `hooks.main` leaves `hooks.py`, which loads LADO's state: the client's
  light entry (record, decision 9) takes its place; where the read-only fingerprint's code
  lives then.
- The record's open items, referred to only: Q-2 (decision 7), the socket in an agent's
  container (decision 10), the source of the socket's parent folder (decision 3).
- Checks against the real CLIs before the server mode is the default (spec: "The protocol
  leans on no fact of a CLI nobody checked"): past the limit for every hook but `Stop`;
  whether Kilo and OpenCode wait for the plugin's handlers; `dispose` at exit.

## Risks / Trade-offs

- A spec of a mode not built yet: the Purpose names the capabilities that describe today's
  mode; the build changes them part by part.
- The constants (10 s, 2 s, 60 s, 24 h, the caps) are first guesses held against the
  prototype's numbers; a build that measures otherwise changes the spec with the code.
- Turn-end facts replayed late can set an idle status a live event already changed: the
  server applies a launch's queue before each live request of that launch, so a live event
  always comes after the entries written before it, with or without a restart (an outage
  without one: the socket removed by a cleaner of temporary files, decision 3). An entry
  written while a live request of the same launch is processed is applied after it, which
  is right only if a launch's hooks do not overlap; the build checks that per CLI.

## Test layers for the build

No tests in this change (documents only). Each requirement names its layer for the build:
unit for parsing, versions, caps, budgets, the queue's files and the client's imports;
integration with the fake agent for everything across processes: the token before any read
over the socket, the outage (the server killed in a turn, a message sent meanwhile delivered
once, no event applied twice, the feed's notice), a tool call across a restart, a long
operation across a restart, the refused key; smoke and live runs for the real CLIs' limits
and the "not checked" rows. The plan lists them per requirement.
