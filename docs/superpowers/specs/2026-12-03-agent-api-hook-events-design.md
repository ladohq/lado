# Hook events through the server, processed once: design

Task: LAD-356. Change: `openspec/changes/agent-api-hook-events/` (its proposal, the deltas
of `agent-api`, `agent-hook-halves` and `turn-end-hand-over`, and `design.md` with decisions
D1–D12). This document puts them together for a reader new to the work.

## 1. The problem

With `LADO_AGENT_API=server` a hook's event reaches `lado server` over the Agent API's
socket, and the server runs the server half for it. Three gaps keep `server` mode a test
switch, and one race exists in both modes:

- **No event store.** The client sends `Lado-Event-Id` with every attempt, and the server
  drops it. A retry after an answer lost on the way is processed again: a turn's end
  hands the queue over a second time, or a resume is planned twice.
- **No atomic event.** `hooks.handle` writes `lado.db` through a dozen `state` calls, each
  with its own connection and transaction, and types into tmux between them. An event's id
  written in a transaction of its own could not say whether the rest was applied (G4).
- **The client's deadline is unknown to the server.** The session-start hook's wait for
  LADO's MCP tools runs up to 20 s whatever `Lado-Wait` says, so a CLI with a shorter limit
  kills the hook before the answer.
- **A late turn's end** (`docs/design/agents.md`, Notes, finding 2). Claude Code does not
  wait for `StopFailure`, nor Kilo and OpenCode for the plugin's `session.idle` handler.
  A prompt typed meanwhile starts the next turn, and its turn-start hook reaches LADO
  first. `handle` then makes the busy agent idle and types its queue into the running
  turn.

What a user sees: in the default mode, an agent that stays busy when its previous turn's
end arrives late (a CHANGELOG line under Fixed). In `server` mode, hooks that are never
applied twice, and session starts that answer within the CLI's limit.

## 2. What is built

```
client (hook_entry)                       lado server (agent_socket, a thread per connection)
  POST /hook/event                         checks: route, version, token, size, body, launch,
  Lado-Event-Id, Lado-Age, Lado-Wait   ─>          Lado-Wait, Lado-Event-Id   (else 400)
                                           key = (session, agent, instance, event id)
                                           in flight? ── wait ≤ deadline ─> first answer | 503
                                           stored row? ─> its answer, nothing applied
                                           else:
                                             preparation: MCP wait ≤ min(20 s, deadline),
                                                          fingerprint w/o snapshot
                                             state.transaction():         ── one write lock
                                               hooks.handle(...)          ── savepoints
                                               INSERT agent_requests(answer)
                                             commit ─> after_commit: tmux typing, files
                                           answer (a gone client: finished anyway)
```

`deadline = arrival + Lado-Wait − 0.25 s`. In one process (`inprocess`) the same
preparation and transaction run in the hook's process. No row is written there, and the
MCP wait stays 20 s.

## 3. The pieces

### The table (D1, D9)

`agent_requests(session, agent, instance, id, kind, state, answer, at)`, keyed by the first
five. A hook event is `kind = 'hook'`, `state = 'answered'`. The tool calls' part will add
`kind = 'tool'` with `state = 'started'` before a call's effect. The long operations' part
will add `kind = 'operation'` with a result kept 10 minutes. Neither needs another schema
step. The agents' table gains `turn_at`. Schema 45 → 46, one step. The way back is the
migration's copy, which `lado update 0.50.x` restores.

### The transaction (D2, D3)

`state.transaction()` makes one connection the thread's ambient one. Every `state` call in
that thread uses it, and its own `BEGIN IMMEDIATE`/`COMMIT`/`ROLLBACK` become a savepoint.
`state.after_commit(fn)` defers tmux typing and the agent's files until the commit, and
drops them on a rollback. Waits never run inside: the MCP wait and a fingerprint the server
half takes itself come first. Otherwise one session's 20 s wait would hold the write lock of
the `lado.db` every session shares.

The rule for a failure:

- An exception the server half catches (as today) keeps what the event did before it,
  with its id and an empty answer. The sweep types in what was handed over, as the spec's
  "A turn end the server failed" says.
- The process's death before the commit keeps nothing. The id sent again is processed
  anew.

### The order of a request (D4, D5, D6)

The registry of in-flight keys lives in the server's memory, behind a lock held only for a
dict lookup. A repeat waits on its own key's event, never on a shared one. A crash rolls the
event back whole (D2), so a "started" row would be wrong after a restart: only memory
forgets with the process.

A client that gave up gets no special treatment. The event commits with its answer, and the
handed-over messages stay `hook_output` and unprinted. A retry with the same id still
prints the stored answer, and with no retry the sweep types them after `HOOK_OUTPUT_WAIT`
(75 s, longer than any client's 25 s).

### The late turn's end (D7)

`turn_at` is set at each `prompt_submit` to the event's time (`HookCall.started`: the
server's clock less `Lado-Age`, or the hook's clock in one process). A `turn_end` whose time
is earlier is ignored, with one line in `hooks.log`: no status, hand-over, reminders,
resume, lead message or output. The human chose this over telling the lead about the late
error (question #10201).

### Pruning (D8)

Rows of `kind = 'hook'` older than 24 h go at the server's start and in its 10-minute chores.

## 4. Against the roadmap and the principles

- **Neutral core.** Nothing here names a CLI. The late turn's end is checked on the neutral
  `turn_end` and `prompt_submit` of every provider: Claude Code's `StopFailure` and Kilo's
  and OpenCode's `session.idle` are the cases seen, Codex's hooks the CLI waits for are
  never late. Works with all four providers.
- **One source of truth.** The event's time comes from the request (`HookCall.started`),
  computed in one place (`agent_socket._hook_call`, or the client's clock in one process).
  The answer is stored once and replayed as stored.
- **No silent drops.** A late turn's end and an MCP wait cut by the deadline each write a
  line to `hooks.log`. A missing `Lado-Wait` is a 400 naming it. A pruning failure is
  journaled.
- **Only what is used.** `kind` and `state` serve the next two parts of the same plan, and
  save a schema step and a minor release each.
- **Coming stages.** The on-disk queue replays a launch's entries by their ids through the
  same store. Tool calls use the table with `state = 'started'` and the same transaction.
  The sessions' passes in the server run beside the hook threads, and the isolation test
  grows with them.

## 5. Tests

| Requirement | Layer | Test |
|---|---|---|
| A processed event's id and answer are kept for 24 hours | unit | `test_agent_socket.py` (repeat → stored answer; pruning in `test_state.py`) |
| An event's effects and its id are committed together | unit | `test_hook_halves.py` (a `BaseException` before the commit; an `Exception`) |
| A hook's request without a valid Lado-Wait is refused | unit | `test_agent_socket.py` |
| Every hook event has an id and is processed exactly once (spec, built now) | unit + integration | `test_agent_socket.py` (in flight, another launch); `test_hook_events_server.py` (a lost answer) |
| Both sides keep deadlines (spec, built now) | unit | `test_agent_socket.py` (`Lado-Wait: 8.5`; MCP ready at 15 s) |
| A hook event's effects are committed in one transaction | unit | `test_state.py` (the transaction), `test_hook_halves.py` |
| A hook event's waits run outside its transaction | integration | the isolation test |
| A turn's end from before the latest turn's start changes nothing | unit + integration | `test_hook_halves.py`; `test_hook_events_server.py` in both modes, red first in the default mode |
| A connection never holds up another (spec) | integration | the isolation test |
| Schema 46 | unit + by hand | `test_state.py`; the way back on a trial home |
