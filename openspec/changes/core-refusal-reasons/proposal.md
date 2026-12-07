Task: LAD-366

## Why

When the core refuses what the human asked for in the UI because of tmux, the UI shows
"Internal Server Error" instead of the reason the CLI prints for the same refusal, and the UI
server writes the refusal to LADO's error journal as if it were a bug of LADO.

Cause, confirmed in the source:

- `server/app.core()` turns only `runtime.LadoError` and `artifacts.ArtifactError` into a
  400; the start and resume endpoints catch only `LadoError`, `kits.KitError` and
  `runtime.ModelRefused`. `tmux.TmuxError` (and its `TmuxMissing`) is a `RuntimeError`, so it
  reaches the server's catch-all handler, which answers 500 and calls `telemetry.record`.
- `POST /api/sessions` and `POST /api/sessions/{name}/resume` with no tmux on the server's
  `PATH`: `start_session` raises `TmuxMissing`. When undoing a failed start fails too,
  `runtime._undo` puts notes on the error (`__notes__`); `cli.py` prints them, the 400s of the
  server drop them, also for a `LadoError`.
- `POST /api/sessions/{name}/messages` to an agent whose window is closed while its session
  runs: `tmux.send_text` fails with "can't find window". `runtime._deliver` refuses a tmux
  failure only when the session ended (LAD-227); this one goes on as a `TmuxError`. It lasts
  until the session loop's window check stops the agent and tells the sender that the message
  was dropped.
- The rule "which exceptions are the core's refusals" is written three times, each a little
  differently: `cli.main`, `mcp_server._reasons`, `server/app.core()`. A tool route of the
  Agent API in `lado server` will need it a fourth time.

Options weighed (`design.md` D1):

- A (taken): one rule in `runtime`, the tuple of the core's refusals and the reason of one
  (its message and its notes); the UI server answers every such refusal 400 from one
  exception handler and journals nothing; `mcp_server._reasons` and `cli.main` use the same
  tuple. The closed window is refused in `_deliver`, where LAD-227 refuses a session's end.
  Long-term cost: low; a new refusal is added in one place and a future route uses it.
- B: add `TmuxError` to `core()` and to each endpoint's `except`. Every endpoint that calls
  the core keeps its own list; the next route forgets one again.
- C: make every refusal one exception type in the core (wrap `TmuxMissing`, `ArtifactError`,
  `KitError` into `LadoError` where raised). Cleanest for readers, but it touches many places
  of the core and changes what the CLI and the MCP tools catch; too wide for a fix.

## What Changes

- The UI server answers each refusal of the core (`LadoError` with `ModelRefused`,
  `ArtifactError`, `KitError`, `TmuxMissing`) with 400 and its reason, followed by its notes
  one per line, and never 500; it writes no line to `errors.jsonl` for it. The answers that
  already have a shape of their own keep it: `ModelRefused` 409 with `ModelRefusal`,
  `KitError` 400 with `Refused`, `SessionExists` 409 with `Taken`, the 404s of unknown
  projects and sessions.
- An exception outside that rule, a tmux failure other than a missing tmux among them, stays
  500 "Internal Server Error" and gets its line in the journal, as today.
- A message to an agent whose window is closed in a running session is refused with
  "<agent>'s window is closed, so the message did not reach it. LADO will mark <agent> stopped
  shortly and tell you the message was not delivered.", for the human in the UI and for an
  agent's `send_message`. The message's fate stays the window check's, as today.
- `mcp_server._reasons` and `cli.main` take their list of refusals from the same rule; what
  the MCP tools and the CLI answer does not change, except for the closed window above.

## Scope

In: `src/lado/runtime.py`, `src/lado/server/app.py`, `src/lado/mcp_server.py`,
`src/lado/cli.py`, their tests, `docs/design/ui.md`, `docs/design/agents.md`, CHANGELOG.md,
BACKLOG.md. No API model, schema, `web/` or Agent API change.

## Out of scope

- Moving the agents' tool calls into `lado server` (the Agent API's tool route): a later
  task of the same epic, which will use this rule; nothing of it is built here.
- Recording a session's environment and tmux socket for the UI server's own calls (BACKLOG
  "The UI's server types on its own tmux socket, not the session's"): a later task.
- The Agent API's socket (`server/agent_socket.py`): its routes are hooks, which handle a
  session's end themselves; it keeps "500 internal error" for LADO's bugs only, unchanged.
- Tmux failures other than a missing tmux as refusals in the UI: they stay 500 and journaled
  (D2), as LAD-227 decided; tmux's words with a socket path are no reason for the human, and
  an unknown tmux failure is worth a journal line.
- A shape of its own for the notes in the API (a list field): the UI shows the detail's lines
  as they are (`.problem` keeps line breaks), and a new field would change the API models.

## Impact

Patch-level fix: a line under `### Fixed` of `## 0.51.0 (unreleased)`. Nothing below
`runtime.py` knows a provider: works the same for every agent CLI. The answer of an MCP tool
changes in one rare case, the closed window; a live run cannot close an agent's window on
demand, so the integration test with the fake agent in both Agent API modes covers it. A live
run of the agents' messages shows that the usual `send_message` is unchanged.
