Task: LAD-356

## Why

With `LADO_AGENT_API=server` an agent's hook reaches `lado server` over the Agent API's
socket, and the server's route already calls the server half (`agent_api.hook_event`,
`hook_done`) and dates the event by `Lado-Age`. But the server keeps no event ids and
ignores `Lado-Wait`, so `server` mode is still a test switch: a hook whose answer broke on
the way retries with the same id and is handled twice (a queue handed over twice, a resume
planned twice), and the session-start hook's wait for LADO's MCP tools may outlast the
client's timeout. This change makes every hook event through the server processed exactly
once and keeps the server's waits within the client's deadline, as the protocol spec
(`openspec/specs/agent-api`) already requires, and adds the first test that one session
never slows another through the server.

Root causes:

- **No event store.** `server/agent_socket.py` reads `Lado-Event-Id` and drops it; nothing
  records which events were processed or their answers.
- **Effects spread over many transactions.** `hooks.handle` writes `lado.db` through a
  dozen `state` calls, each its own connection and transaction, with tmux typing and file
  writes in between. A crash between them leaves part of an event applied, and an event id
  written in a transaction of its own could not say whether the rest was (G4, carried from
  the protocol's review).
- **A turn's end that comes late** (`docs/design/agents.md`, Notes, finding 2): Claude Code
  does not wait for `StopFailure`, nor Kilo and OpenCode for the plugin's `session.idle`
  handler, so a turn's end can reach LADO after the next prompt's turn start. `hooks.handle`
  makes the agent idle at any turn's end and hands its queue over, typing messages into a
  running turn. The race is there in both modes.

Options weighed for G4 (`design.md` D2):

- A (taken): one transaction per event. Within it `state.connect()` gives every call of the
  thread the same connection, and each call's own `BEGIN IMMEDIATE`/`COMMIT` becomes a
  savepoint. tmux typing and the agent's files run after the commit. The event's id and its
  answer are the last write of that transaction. Long-term cost: a mechanism in `state` that
  every later caller of the server half shares, and a rule that nothing slow runs inside it.
  The tool calls of a later part use the same mechanism.
- B: record the id as started in a transaction of its own, then run the event, then store
  the answer, as the spec does for tool calls. Cheaper now, but a crash in between leaves
  some effects applied and the repeat answered "started", which is the half-applied event
  G4 forbids.
- C: make each effect idempotent by the event's id (a column per table it touches).
  Every later effect would need its own guard; the cost grows with every feature.

Options weighed for the store's table (`design.md` D1):

- A (taken): one table `agent_requests` keyed by session, agent, launch, id and kind, with a
  state and the stored answer. Hook events use it now. The later tool calls (an id started
  durably before any effect, then answered) and long operations (a result kept 10 minutes)
  fit it without another schema bump.
- B: a table for hook events only. Each later part then needs a schema bump and a minor
  release of its own.
- C: ids kept in the server's memory only. A restart after a commit would forget them, and
  a retry would be applied again.

## What Changes

- **Exactly once through the server.** The server keeps each hook event's id under its
  launch with the answer it gave, for 24 h. A repeated id gets the stored answer and
  applies nothing. A repeat while the first request is still processed waits for that
  answer up to its own `Lado-Wait`, then gets 503. The same id from another launch is that
  launch's own event.
- **One transaction per event (G4)** in both modes. All of an event's writes to `lado.db`,
  and in `server` mode its id and answer, commit together; a process that dies before the
  commit keeps neither. An exception keeps what the event did before it, as today, now
  with its id. tmux typing and
  writes to the agent's files run after the commit. The wait for LADO's MCP tools and a
  fingerprint the server half must take itself run before the transaction.
- **The server keeps the client's deadline.** `Lado-Wait` is required on the hook's routes.
  It bounds each wait the server half chooses (the session-start hook's wait for MCP
  readiness, a repeat's wait for the first answer), counted from the request's arrival less
  a margin. Work the client gave up on is finished and recorded. What its answer handed over
  is typed in by the sweep when no confirmation of the print comes.
- **A late turn's end changes nothing** (both modes). LADO records when the agent's latest
  turn began, by the event's own time: the server's clock less `Lado-Age`, or the hook's
  clock in one process. A turn's end whose hook began before that is logged to `hooks.log`
  and otherwise ignored. The agent stays busy, its queue waits, its error plans no resume
  and is told to no one.
- **Schema 45 → 46:** the table `agent_requests` and the agents' column `turn_at`. Its way
  back is the migration's copy, which `lado update <0.50.x>` restores.
- **The first isolation test:** session A's hook held in the server, session B's hook within
  2× its own baseline and under 1 s, the baseline measured by the test on its machine.
- Docs: `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`,
  `docs/testing.md`; a CHANGELOG line (Fixed) for the late turn's end.

## Scope

In: the event store and its pruning; the stored answer and the wait of a repeat; one
transaction per event with tmux and files after the commit; `Lado-Wait` on the server; the
order of a turn's end against the latest turn start in both modes; the schema step and its
way back; the isolation test; docs; CHANGELOG.

Out of scope:

- The on-disk queue and the receipt of a message apart from the answer: the queue's own
  part. A hook whose server stays unreachable still logs "not queued: no queue yet".
- Holding back retyping after the server's start, and marking a refused launch: the part
  after the queue. The manual check of the client's part found an agent left busy after a
  server failure and a message typed twice after a restart; both belong to those parts.
- Tool calls over the socket and long operations: their own parts. They will use the table
  and the transaction built here, and need no schema bump of their own.
- Deduplicating `/hook/done`: one attempt, never retried, and its effects (mark printed,
  or journal a failure) are harmless twice.
- Recording event ids in `inprocess` mode: no retry happens there, and the default mode's
  hook must not get slower.
- A feed notice or any UI for `server` mode: the notice "LADO server was unreachable" comes
  with the queue.
- Bounding SQLite's own busy wait (10 s) by `Lado-Wait`: a request the client gave up on is
  finished and recorded anyway, and a shorter busy wait would fail work the spec says must
  finish.
- Ordering events other than a turn's end against a turn's start: the hooks a CLI waits for
  (a prompt's submit, a session's start) cannot overtake each other. The late events seen
  in the hook facts are the non-waited turn ends.

## Capabilities

### Modified Capabilities

- `agent-api`: the event store's 24 h, G4, `Lado-Wait` required on the hook's routes.
- `agent-hook-halves`: one transaction per event in both modes, with effects outside
  `lado.db` after its commit.
- `turn-end-hand-over`: a turn's end older than the latest turn start leaves the agent as
  it is.

## Impact

- Code: `src/lado/state.py` (the transaction, `agent_requests`, `turn_at`, the migration),
  `src/lado/agent_api.py` (the store, the transaction), `src/lado/hooks.py` (the MCP wait
  outside the transaction and bounded, the late turn's end), `src/lado/runtime.py` (tmux and
  the agent's files after the commit), `src/lado/server/agent_socket.py` (`Lado-Wait`, the
  repeat's wait, the stored answer), `src/lado/server/run.py` (pruning).
- Tests: `tests/test_state.py` (migration, transaction), `tests/test_agent_socket.py`,
  `tests/test_hook_halves.py`, `tests/agent_helpers.py` (`previous_schema`), new
  integration tests with a real `lado server` (a lost answer, isolation, a late turn's end
  in both modes).
- Schema 46, a minor release. No new dependency.
