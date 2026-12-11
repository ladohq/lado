## Context

`server` mode runs every tool and hook of an agent through `lado server`; the default
mode still runs them in the agent's own processes. Before `server` becomes the default the
protocol's numbers, estimated at its design, are measured on the machines users run, and
the hook events table it was built not to lean on is complete and current. The numbers and
where they live:

| Number | Constant | What it bounds |
|---|---|---|
| 10 s | `agent_client.RETRY_FOR`, `MCP_RETRY_FOR` | how long a hook that needs an answer, and the front of `lado mcp`, try an unreachable server |
| 2 s | `agent_client.ONE_ATTEMPT`, `LONG_ANSWER_WITHIN` | a notification's one attempt; a long call's first answer |
| 60 s | `runtime.START_HOLD` | the hold of a retype after the server's start |
| 25 s | `agent_client.ANSWER_WITHIN` | how long a hook waits for an answer |
| 24 h | `server/run.KEEP_EVENTS` | a processed event's id and answer kept |
| 10 min | `agent_client.KEEP_OPERATION` | a long operation's answer kept for its poll |
| 120 s | `agent_client.LONG_TOOLS` | a long call's deadline |
| 1 MiB, 1000, 16 MiB | `agent_queue.ENTRY_MAX`, `ENTRIES_MAX`, `QUEUE_MAX` | the on-disk queue's caps |

The false "server could not be reached" at a session's start: Kilo's `tui.ready` is a
notification (`agent_client._one_attempt`); an attempt without an answer in 2 s queues
the event (`_call_hook`), and the server's read of the queue adds `server_unreachable`
(`agent_socket._notice`) whether the server was down or slow. At an agent's start Kilo
starts `lado mcp` and its TUI together, so the first `/mcp/tools` and `tui.ready` reach the
server together; the first `/mcp/tools` of a server process imports the MCP SDK
(`agent_api._server`, `from lado import mcp_server`: 0.2 to 1.1 s in LADO's container) and
builds the agent's SDK server.

## Goals / Non-Goals

Goals: every number above measured on LADO's container, Linux (`lado-check`) and macOS,
kept or changed with a reason; no false notice at a session's start; no "not checked" in
the hook table's rows the protocol names, every row on the CLIs' current versions; a late
turn's end caused by hand; the decision measurements accepted or proposed as tasks.

Non-goals: any new mechanism (a cache, a parallel listing, a field of the protocol or the
queue); the server's lifetime around sessions; the default flip.

## Decisions

### D1. Measured from LADO's records, median of 20 successful runs

Each number is measured where it applies: in LADO's container, on `lado-check` (Kilo and
OpenCode) and on the human's Mac (Claude Code), in `server` mode, 20 runs, the median and
the slowest of the successful ones only, `LC_ALL=C` for `sort`/`awk`. The times come from
LADO's own records (`hooks.log`, `server.log`, `lado log`, `lado.db`, the queue folder),
or from the client's timing of a request in a measurement command; never from a model's
words or its window. The commands are in the pull request's checklist, not in the
repository: they are a one-off of this change (Only what is used). The table in the pull
request and the build report: number, where measured, median, slowest, decision.

### D2. The rule that keeps or changes a number

- A bound a request or a hold must fit in (10 s, 2 s, 25 s, 60 s, 120 s): kept when the
  slowest successful run on the slowest machine takes at most half of it; otherwise raised
  to twice that slowest run, rounded up to a whole second. A number lowered only when the
  measurement shows a cost the user sees (a hold that delays a retype they wait for).
- A retention (24 h, 10 min): kept when it outlasts what it serves by the same margin: the
  10 minutes at least twice the longest deadline polled (120 s); the 24 h at least twice the
  longest gap between a hook's write to its queue and the server's read measured (an outage
  across a night's sleep of the Mac is the case to try).
- The queue's caps: kept when the largest entry seen (a turn's last answer, a long prompt)
  is under a quarter of 1 MiB and a busy session's agent writes fewer than 250 entries in a
  10-minute outage; otherwise raised by the same rule.
- A change of more than twice, or one that touches the default mode, stops the build: the
  lead is asked with the measurement (the step's thresholds); a default-mode hook or simple
  call more than 10 % slower than `main` (median of 20) stops it for the human.
- A changed number changes in one go: its constant, `docs/design/agent-api.md`, the
  requirement that states it (a MODIFIED requirement copied whole into this change's
  delta), and the unit test that pins it.

### D3. The false notice: measure, then remove the cause; the 2 s and the text stay

The build first times the server's answer to each request of a launch's first 30 s
(`/mcp/tools`, `/mcp/answer`, `/hook/event` of the start event) after a cold start of the
server (a fresh `lado start` with no server running, the page cache not warmed where the
machine allows), 20 starts per machine. When the slow answer is the SDK's first load
(suspected), the server loads `lado.mcp_server` once at its own start, in
`server/run.serve` before it serves: the start of `lado server` gets slower by that load,
off every hook's path and inside `lado start`'s wait of 15 s. When the build of an agent's
SDK server is the slow part, it is built when the server takes the launch's first request
instead of in the hook's path, if that is a move of a call; anything more is a new
mechanism and stops the build for the human ("still this change, or a task of its own?").

Raising `ONE_ATTEMPT` is not the fix (options B in the proposal): a slow first answer stays
slow, and every notification to a down server waits longer. Telling "unreachable" from
"late" in the notice (option C) changes the queue's format: a task of its own, proposed to
the human only if the measurement shows late answers outside a start.

### D4. The hook table rechecked by the smoke's `hook_waits`, on the CLIs installed

Every row is rechecked by `tests/smoke/test_hook_waits.py` on the versions installed in
LADO's container (Claude Code 2.1.295, Codex 0.162.0, Kilo 7.8.40, OpenCode 1.18.35) and,
for Claude Code's rows, on the human's Mac with their Claude Code (2.1.332 or later, MCP's
2026-07-28 protocol), if the human agrees to run it; each row then names the version and
date it holds for, and a behaviour that changed is a finding the design answers before the
number or the code changes. The smoke's pins (`scripts/smoke_ci.py`, the Dockerfile) are
not bumped: changing the CLIs LADO tests is a task of its own.

Kilo's and OpenCode's `chat.message` wait past 15 s ("a limit of the CLI past that is not
checked") is checked once by hand: the plugin's handler sleeps 180 s (past the 150 s tool
timeout and the 120 s deadline), on Kilo 7.8.40 and OpenCode 1.18.35; the row records when
the turn's request reached the endpoint. No CI test is added for it: the client's own cap of
10 s bounds that hook, so the protocol does not rely on the CLI's limit, and a 180 s test
would take a smoke cell's budget.

### D5. A late turn's end caused by hand

Claude Code: one turn against an unreachable `ANTHROPIC_BASE_URL` (a port nothing listens
on) ends with `StopFailure`; the next prompt is typed at once. Kilo or OpenCode: a provider
`baseURL` that refuses ends the turn on an error, and the next prompt is typed while its
`session.idle` handler still runs. A round counts only when `hooks.log` shows the late line
(`hooks._late`); when the natural race never gives one in 5 rounds, the round is made
with the smoke's slow hook (`tests/smoke/slow_hook.py`) on the turn-end event of a real
agent, and the checklist says so. The expectation in each case: the agent stays busy until
the running turn's end, its queue waits for it, no resume is planned, nobody is told.

### D6. The decision measurements: accepted, or proposed to the human

The server's CPU at rest with 0, 1 and 5 sessions; a simple tool call in both modes;
`list_models`; the model check of `spawn_worker` and its extra time in `server` mode;
`flow_start` and Finish in the UI; `start_session`; the retype of a message a killed server
never confirmed (about 75 to 80 s: the 60 s hold plus the 15 s retry). Each is taken again
on both machines and set beside the earlier figure. Accepted when within 25 % of it and
within the thresholds of D2; otherwise the build report proposes a task with the figure
(for `list_models`: a cache or a parallel listing when its median passes 5 s on either
machine), and a task is created only on the human's yes, derived from this change's task.

### D7. Test layers

- Each changed number: a unit test that pins the constant and the behaviour it bounds
  (`tests/test_agent_client.py`, `tests/test_agent_socket.py`, `tests/test_runtime*.py`,
  `tests/test_agent_queue.py`), red on `main` first.
- The false notice: a unit test that the server has loaded the SDK before it serves (red on
  `main`), and an integration test (`tests/integration/`, `-m integration`, the fake agent)
  that a session started in `server` mode on a server started cold gets no
  `server_unreachable` and an empty queue, run in both `make test-integration` and
  `AGENT_API=server` (it is skipped in the default mode with the reason).
- The hook table: the smoke's `hook_waits` (marker `smoke`), run by hand on the installed
  CLIs and by CI on the pins.
- Live (`make test-live-local`, 4 CLIs) only if a number of the hooks or a timeout changes,
  after the OpenRouter balance is checked; a run over $1 stops for the human.

### D8. Version and CHANGELOG

A patch: a fix and measured numbers; no tool, command, field or schema. One `### Fixed`
line under `## 0.52.0 (unreleased)`: in `server` mode a session's start no longer shows
"LADO server could not be reached" while the server runs. A changed number the user can
see (a hold, a deadline) adds its own line.

## Risks / Trade-offs

- The measurement on the Mac depends on the human's time; the Linux run comes first and
  the checklist is fixed before the Mac (the step's order).
- The suspected cause may be wrong; D3 lets the build follow the measurement within a
  small change and stops it otherwise.
- Loading the SDK at the server's start makes the start slower by up to about a second on
  a cold cache: inside `lado start`'s 15 s wait, and paid once per server.
