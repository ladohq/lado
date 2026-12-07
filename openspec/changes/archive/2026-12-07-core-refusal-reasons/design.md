## Context

The core refuses what it will not do with an exception of its own; each front translates
those exceptions into what its user reads. Today three fronts keep three lists:

| Front | Catches | Notes shown | Journal |
|---|---|---|---|
| `cli.main` | `LadoError`, `ArtifactError`, `SchemaError`, `TmuxError`, `KitError`, `MarketplaceError` | yes | no |
| `mcp_server._reasons` | `LadoError`, `ArtifactError`, `KitError`, `TmuxError` | yes | no |
| `server/app.core()` and the start, resume endpoints | `LadoError`, `ArtifactError` (`core`); `LadoError`, `KitError`, `ModelRefused` (start, resume) | no | everything else |

The Agent API's tool route, when tools move into `lado server`, will be a fourth front.

## Decisions

### D1. One rule in `runtime`

`runtime.REFUSALS` is the tuple of the core's refusals: `LadoError` (with `ModelRefused` and
every other subclass), `artifacts.ArtifactError`, `kits.KitError`, `tmux.TmuxMissing`.
`runtime.refusal_reason(error)` is its text: `str(error)`, then each of `error.__notes__` on a
line of its own (what `runtime._undo` could not undo). It lives in `runtime`, the core, which
already imports `artifacts`, `kits` and `tmux`; a module of its own would need a line in
AGENTS.md, which is at its limit, for two names.

Why not one exception type (proposal, option C): `ArtifactError` and `KitError` are raised by
modules below `runtime` and caught by their own type in many places; folding them into
`LadoError` changes every such `except`. The tuple gives the same single answer to "is this a
refusal?" without touching where they are raised.

### D2. `TmuxMissing` is a refusal, other tmux failures are not, in the UI

A missing tmux is the machine's state, and its message says what to fix (install tmux, or the
`PATH` the server saw). Any other `TmuxError` says tmux's own words, often with a socket path;
it is either a case the core should refuse in words of its own (a session's end, LAD-227; a
closed window, D5) or a defect worth a journal line. So the UI server answers it 500 and
journals it, as LAD-227 decided.

`mcp_server._reasons` and `cli.main` keep catching every `TmuxError`, as today: an agent that
gets "Error executing tool" cannot act, and the CLI has no journal of refusals. They write
`(*runtime.REFUSALS, tmux.TmuxError)` (and the CLI its `SchemaError` and `MarketplaceError`),
so the shared part has one source and what they answer does not change. The MCP tools answer
with `refusal_reason`; the CLI keeps its own lines, as it prints a folder's or a clone's hint
between the message and the notes.

### D3. One exception handler in the UI server; `core()` goes

`server/app.make_app` registers a handler for each class of `runtime.REFUSALS` that answers
400 with `{"detail": runtime.refusal_reason(error)}` and records nothing. Starlette picks the
handler of the nearest class in the exception's MRO, so a refusal never reaches the catch-all
`unexpected` (500 and `telemetry.record`), and a plain `TmuxError` still does.

`core()` then does nothing a direct call does not; its calls become direct calls, so no route
keeps a list of its own. The `except runtime.LadoError` clauses of the start and resume
endpoints go too: the handler gives the same 400 with the notes. The clauses with a shape of
their own stay before it: `SessionExists` 409 `Taken`, `NoSuchSession` and unknown
project or repository 404, `KitError` 400 `Refused` (`_kits_refused`, `kits_core`),
`ModelRefused` 409 `ModelRefusal`. The other `except runtime.LadoError` clauses of the server
(`server/launch.py`, `git_entries.py`, `model_entries.py`, `models.py`, `run.py`) build
answers of their own and stay.

No API model changes: the detail of a 400 is the string it is today, with more lines when
there are notes. The UI shows a start's problem in `.problem` (`white-space: pre-wrap`) and the
composer's in `.field-problem`; neither needs a change.

### D4. The notes come with every refusal of the server, not only a start's

`refusal_reason` adds the notes whatever raised the error; today only `_undo` writes them
(start, spawn). A refusal without notes reads as before.

### D5. The closed window is refused in `_deliver`

In `runtime._deliver`'s `except tmux.TmuxError`, after the checks of LAD-227 (unknown session,
session ended): when the error is not `TmuxMissing` and the recipient's window is not among
the session's windows (`tmux.list_windows`, the window check's own list), it raises
`LadoError(WINDOW_CLOSED)`: "<agent>'s window is closed, so the message did not reach it. LADO
will mark <agent> stopped shortly and tell you the message was not delivered." Otherwise,
windows that cannot be listed among them, the error goes on as today: `tmux.window_names`
would answer such a failure with no windows, and so call an open window closed.

The message stays as `hand_over` left it; the window check stops the agent after its two looks
and `agent_ended` tells the sender it was dropped, as today. `_deliver` is the one way in for
the human's message, a reply to a question, an agent's `send_message` and LADO's own, so they
all get the sentence. A window that comes back before the second look is the window check's
case, unchanged.

### D5a. The change feed journals no missing tmux

Between a start's insert of its session and the undo of a start refused for no tmux, a pass
of the UI server's change feed builds the session's item, reads its status
(`runtime.session_status`, `tmux.has_session`) and fails with `TmuxMissing` (found by the
manual check on macOS, 3 of 3 starts). `loop.RepeatedErrors` takes `quiet`, classes it logs
like any error but never journals; the feed's passes it `tmux.TmuxMissing` alone. Only that
case was found, and it is the user's tmux; another refusal of the core in a pass (a
`LadoError`, `ArtifactError`, `KitError` building an item) is more likely LADO's defect, so it
stays journaled (review R2-1). The pass fails
and counts towards `FAILED_PASSES` as before, and the next one, after the undo, goes on. The
session loop keeps journaling every error: its refusals are no case of this change.

### D6. The Agent API's socket is unchanged

Its routes are hooks; a hook that meets a session's end handles it in its server half, and an
exception that escapes is a defect of LADO (500 "internal error", journaled). The tool route,
when it comes, uses `REFUSALS` and `refusal_reason` for its answers.

## Risks

- An endpoint that relied on a `LadoError` becoming 500: none found; `grep "core("` and the
  `except` clauses of `server/` were read. The unit test of D3 covers each class.
- `tmux.list_windows` after a failure costs one more tmux call, only on a failure of typing.
