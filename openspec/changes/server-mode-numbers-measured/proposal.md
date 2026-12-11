Task: LAD-397

## Why

`server` mode (`LADO_AGENT_API=server`) is about to become the default. Its protocol's
numbers were first estimates of the design, never measured on the machines users run:
how long a hook retries an unreachable server (10 s), a notification's one attempt (2 s),
the hold of retyping after a server's start (60 s, `runtime.START_HOLD`), how long a hook
waits for an answer (25 s), how long a processed event's id is kept (24 h), how long a long
operation's answer is kept (10 minutes), a long call's deadline (120 s) and the on-disk
queue's caps (1 MiB per entry, 1000 entries and 16 MiB per launch). The hook events table
of `docs/design/agents.md`, which the protocol must not lean on unchecked, still has one
row with a "not checked" (Kilo's and OpenCode's wait for the plugin's `chat.message` past
15 s), and its rows were checked on CLI versions some users have left (Kilo 7.8.8 against
7.8.40; Claude Code 2.1.295 against 2.1.332 and later, which speaks MCP's 2026-07-28
protocol). A turn's end that reaches LADO after the next turn's start is handled
(`hooks._late`) but has never been caused by hand.

One defect was seen: on the 0.51.0rc1 check on Linux, 16 s after the first start of a
session in `server` mode, the feed said "LADO server could not be reached from <agent>"
while the server ran. Kilo's `tui.ready` is a notification: one attempt of 2 s
(`agent_client.ONE_ATTEMPT`); without an answer in time the event goes to the launch's
queue, and the server's read of that queue adds `server_unreachable` whether the server
was down or only slow (`agent_socket._notice`).

Root cause (suspected; the build measures it first): at an agent's start Kilo starts
`lado mcp` and its TUI at once, so the agent's first tool list and its `tui.ready` reach
the server together; the server loads the MCP SDK on its first `/mcp/tools`
(`agent_api._server`, a lazy `import lado.mcp_server`: 0.2 to 1.1 s in LADO's container,
1.1 s from a cold cache) and builds the agent's SDK server, and a cold first start under
load may hold the notification past its 2 s.

Options weighed (`design.md` D3):

- A (taken): measure the server's answer to a launch's first events; remove the measured
  cause when it is a small change (for the suspected one: the server loads the SDK at its
  own start, before the agents need it), and keep the 2 s and the notice's text. Long-term
  cost: none beyond a slower server start by the SDK's load, paid once and off any hook's
  path. A cause that needs a new mechanism stops the build for the human.
- B: raise the notification's one attempt (2 s to 5 s). Rejected as the fix: a slow first
  answer stays slow, every notification of a really unreachable server waits longer, and
  where a CLI waits for the hook (Codex's `Interrupt`: 3 s; Claude Code's `SessionEnd`:
  4 s) the limit less the reserves caps the attempt below 5 s anyway.
- C: tell "unreachable" from "answered late" in the queue entry and the notice. Rejected
  for this change: a new field of the protocol and the queue's format; a task of its own
  if the measurement shows slow answers that are not a start's.

## What Changes

- **The spec's numbers are measured** in `server` mode in LADO's container, on Linux
  (`lado-check`) and on macOS (the human, by the pull request's checklist): each number
  with where it was measured, the median of 20 successful runs and the decision (kept or
  changed, with why). A number the measurement says is wrong changes in the code, the spec
  (a MODIFIED requirement of this change's delta) and the design documents together.
- **No false "server could not be reached" at a session's start**: the measured cause of
  the slow first answer is removed; a session started with a running server gets no
  `server_unreachable`.
- **The hook events table** has no "not checked" in the rows the protocol names: Kilo's and
  OpenCode's `chat.message` wait checked past 15 s; every row rechecked on the CLIs'
  current versions (Kilo 7.8.40, OpenCode 1.18.35, Codex 0.162.0, Claude Code 2.1.295 in
  the container, and the human's Claude Code on macOS) by the smoke's `hook_waits`, each
  row with its version and date.
- **A late turn's end is caused by hand** once per family (Claude Code's `StopFailure`;
  Kilo's or OpenCode's `session.idle`), and the record shows it changed nothing
  (`hooks.log`'s late line, the agent busy until the running turn ends).
- **The decision measurements** (the server's CPU at rest with 0, 1 and 5 sessions; a
  simple tool call in both modes; `list_models`; the model check of `spawn_worker`;
  `flow_start`; `start_session`; the retype of a message a killed server never confirmed)
  are taken again on both machines, each accepted or proposed to the human as a task of its
  own.

## Scope

In: the measurements above and their table in the pull request and the build report;
changes of the numbers and thresholds they call for, in the code, the spec and
`docs/design/agent-api.md` / `docs/design/agents.md`; the fix of the false notice at a
session's start; the hook table's rows; the smoke's `hook_waits` where a row needs a new
check; the manual checklist on Linux and macOS.

## Out of scope

- The rotation of the agents' key: a later change (it protects nothing while agents read
  `LADO_HOME`).
- Stopping and starting the server around sessions, detaching a server `lado mcp` started,
  `lado update`, `attach` and `start` from another socket: the next change.
- `server` mode by default: the change after that.
- Removing the in-process path: after the default, with the closing of the agents' access.
- A cache or parallel listing in `list_models`, telling "unreachable" from "answered late"
  in the notice, or any other new mechanism the measurements call for: each a task of its
  own, created on the human's yes.
- The default mode's behaviour: unchanged unless a measurement shows otherwise (then the
  human decides).

## Impact

- `src/lado/agent_client.py`, `src/lado/runtime.py`, `src/lado/agent_queue.py`,
  `src/lado/server/run.py`, `src/lado/server/agent_socket.py`, `src/lado/agent_api.py`:
  only where a number changes or the false notice's cause is.
- `openspec/specs/agent-api`: "The feed says when the server was unreachable" gains a
  scenario; a requirement whose number changes is modified.
- `docs/design/agents.md` (the hook table), `docs/design/agent-api.md` (the numbers).
- `tests/smoke/test_hook_waits.py` (the `chat.message` wait past 15 s), unit and
  integration tests of each changed number and of the start without a false notice.
- Version: patch (a fix and measured numbers; no tool, command or schema). CHANGELOG: one
  `### Fixed` line under `## 0.52.0 (unreleased)` for the false notice in `server` mode.
