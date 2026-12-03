## Context

A hook in `server` mode runs `lado.hook_entry`, whose `agent_client` sends `POST /hook/event`
and `POST /hook/done` over the Agent API's socket with `Lado-Event-Id` (32 hex digits per
hook run, the same in every attempt and in its `/hook/done`), `Lado-Age` and `Lado-Wait`
(the attempt's timeout). The server's entry (`server/agent_socket.py`) checks the route,
version, token, size, body and launch, then calls `agent_api.hook_event` with a `HookCall`
whose `began`/`started` it computes from `Lado-Age` (`_hook_call`). The id and `Lado-Wait`
are ignored. A client that needs an answer retries an unreachable server (503 included) with
the same id for at most 10 s, and waits for an answer up to 25 s from the hook's start or the
CLI's limit less the reserves (`agent_client._hook_budget`).

`agent_api.hook_event` runs `hooks.handle`, which writes `lado.db` through many `state`
calls. Each opens its own connection (`state.connect()`, `isolation_level=None`) and its
own `BEGIN IMMEDIATE ... COMMIT` or autocommit statement. tmux typing (`runtime.hand_over`,
`runtime._sweep_sent`) and file writes (a read-only agent's baseline, the agent's config
folder at its end) happen in between. The session-start hook of a provider with
`hold_first_turn` (Claude Code) polls `lado.db` every 20 ms for `mcp_ready`, up to 20 s
(`hooks._wait_for_mcp`), inside `handle`.

At a turn's end `handle` makes the agent idle and hands its queue over (`hooks._idle`,
`runtime.hand_over` with `become`), whatever the event's time. The hook facts
(`docs/design/agents.md`, Notes, finding 2) show a turn's end can come after the next turn's
start.

`state.SCHEMA_VERSION` is 45. `state.migrate()` backs `lado.db` up to
`backups/lado.db.schema-45` before a step. `lado update <older>` restores that copy.

## Goals / Non-Goals

Goals: exactly-once processing of hook events through the server (the spec's "processed
exactly once"); G4; the server's waits within `Lado-Wait`; the session-start wait inside its
request; a late turn's end ignored in both modes; schema 46 and its way back; the first
isolation test.

Non-goals: the on-disk queue, the receipt apart from the answer, holding back retyping
after a start, the refused mark, tool calls and operations over the socket. See the
proposal's Out of scope.

## Decisions

- **D1. One table for the requests the server must not apply twice.**
  `agent_requests(session TEXT, agent TEXT, instance TEXT, id TEXT, kind TEXT, state TEXT,
  answer TEXT, at REAL, PRIMARY KEY (session, agent, instance, id, kind))`, no foreign key
  to `agents`: a row outlives the agent's next launch and its forget, and pruning (D8) ends
  it.
  - `kind` is `hook` for a hook event. The later parts add `tool` (a tool call) and
    `operation` (a long operation) without a schema step.
  - `state` is `answered` for every hook row. The tool calls' part adds `started`, written
    durably before a call's effect, as the spec's "A tool call cut by a restart" needs.
  - `answer` is the JSON body the server sent (`{"answer": ...}`), returned as it is.
  - `at` is the server's `time.time()` at the commit.
  - Options: (a) **this**; (b) a table for hook events alone, with a schema bump in each
    later part; (c) ids in memory only, so a restart after a commit forgets them and a
    retry applies the event again. Reason: the plan bundles bumps, and the columns are the
    ones the spec's three kinds need. `kind` and `state` are the only columns a later part
    uses first, and they cost nothing now.
- **D2. One transaction per event, in both modes (G4).**
  - `state.transaction()` is a context manager that opens one connection with
    `BEGIN IMMEDIATE` and makes it the thread's ambient connection (`threading.local`).
  - Inside it, `state.connect()` yields a wrapper of that connection instead of a new one.
    Its `BEGIN IMMEDIATE` becomes `SAVEPOINT sp<n>`, its `COMMIT` becomes `RELEASE sp<n>`,
    and its `ROLLBACK` becomes `ROLLBACK TO sp<n>` then `RELEASE sp<n>`. Its close releases
    a savepoint left open by rolling it back, as closing a connection does today. Any other
    statement passes through.
  - The transaction commits when its block ends and rolls back on an exception.
  - `state.after_commit(fn)` queues `fn` while a transaction is open (run in order after
    the commit, dropped on rollback) and calls it at once otherwise.
  - The effects outside `lado.db` reached from `hooks.handle` go through it: tmux typing in
    `runtime.hand_over` and `runtime._sweep_sent`, `providers.base.remove_config_dir` in
    `runtime.agent_ended`, and `hooks._write_baseline`. Log lines (`hooks.log`, the error
    journal) are written at once: they say what happened even when it rolled back.
  - `agent_api.hook_event` runs the parse and `hooks.handle` inside one transaction. In
    `server` mode the event's row (D1) with its answer is the last write before the commit.
  - An exception the server half raises is caught inside the transaction, as today
    (`agent_api.hook_event` logs and journals it). The failing `state` call's own savepoint
    is rolled back, and what the event did before it commits with the id and the answer
    `None`. So a failure keeps today's behaviour: the messages handed over before the error
    are typed in by the sweep (the spec's "A turn end the server failed"), and a retry gets
    the stored `None` instead of a second, partial run. Only a death of the process (or a
    `BaseException` escaping the block) rolls the event back whole: then neither its
    effects nor its id are kept, and a retry processes it anew.
  - Options: (a) **this**; (b) the id started, then the effects, then the answer, which
    leaves an event half applied after a crash; (c) idempotent effects per id, a guard in
    every table an event touches. Reason: G4 as written, with no change to the ~40 `state`
    functions `handle` reaches.
  - Consequence: one write lock held for an event's database work (milliseconds; one
    connection instead of a dozen opens). Nothing slow may run inside it (D3).
- **D3. Nothing slow inside the transaction.** The session-start hook's wait for LADO's MCP
  tools (`_wait_for_mcp`) and the fingerprint the server half takes for a hook without the
  client's snapshot (`hooks._fingerprint` with no snapshot, the previous argv) run before
  `state.transaction()` opens. `handle` is split into a preparation (read the agent, decide
  and run those waits) and the transaction's part.
  - Reason: `lado.db` is one file for all sessions. A write lock held across a 20 s wait
    would block every other session's hooks, which the isolation requirement forbids and
    the isolation test (D10) catches.
  - Consequence: `state.seen` and `report_model` of a session-start hook are written after
    the wait, not before it. Nothing reads them in between: the agent is starting, and
    nothing is typed into a starting agent.
- **D4. The order of a request on the server.**
  1. The entry's checks, as today.
  2. The key `(session, agent, instance, id)` from the token's claims and `Lado-Event-Id`
     (32 hex digits, else 400 `Lado-Event-Id: not an event id`; required on
     `/hook/event`).
  3. The in-flight registry: a dict from key to a `threading.Event` and the answer, behind
     a lock held only for the dict's lookup and update, never across a wait. When the key
     is in flight, the request waits on that key's event up to its deadline (D5), then
     returns the first answer or 503 `event in progress`.
  4. Otherwise the key is registered, and the stored row (D1) is read. A row's answer is
     returned with nothing applied.
  5. Otherwise the event is processed (D2) and the row written in its transaction.
  6. The registry entry is set and removed in a `finally`, whether processing succeeded,
     raised, or the client is gone.
  - Another launch's same id has another key, so it is processed as its own (the spec's
    "same id from another launch").
  - `/hook/done` is not stored or deduplicated: one attempt, never retried, and its
    effects (mark printed, journal a failure) are harmless twice.
  - Options for the in-flight state: (a) **memory**; (b) a `started` row, which a crash
    would leave behind and a retry would find started. Since D2 rolls a crashed event back
    whole, a retry after a restart must process it anew, and only memory forgets with the
    process.
- **D5. `Lado-Wait` bounds the server's own waits.**
  - Required on `/hook/event` and `/hook/done`, `[0-9]{1,9}(\.[0-9]{1,9})?` seconds, else
    400 naming it. Every client of version 1 sends it.
  - The deadline is the request's arrival (when its headers were read, `time.monotonic()`)
    plus `Lado-Wait` less `WAIT_MARGIN` (0.25 s), so the answer is on the way before the
    client's timeout.
  - The MCP wait (D3) ends at `min(MCP_READY_TIMEOUT, deadline)`. A repeat's wait (D4)
    ends at the deadline. Both pass the deadline in through `HookCall` (a new field
    `wait_until`, `None` in one process, where the wait stays `MCP_READY_TIMEOUT`).
  - Hitting the deadline in the MCP wait logs the line `hooks._wait_for_mcp` writes today,
    with "within the hook's deadline" in place of the 20 s.
  - SQLite's busy wait (10 s) is not bounded: a request the client gave up on is finished.
  - The 25 s on the client's side is built already (`agent_client.ANSWER_WITHIN`). It is
    kept, as is `MCP_READY_TIMEOUT` (20 s).
- **D6. Work the client gave up on.** The connection's thread finishes the event, commits
  its row and answer, and the answer's write fails quietly (`BrokenPipeError`, as today).
  Nothing marks the handed-over messages as not taken: a retry of the same id may still come
  and print the stored answer, and a mark would get them typed as well. With no `/hook/done`
  the messages stay `hook_output` and unprinted, and the sweep types them in after
  `HOOK_OUTPUT_WAIT` (75 s). That wait is longer than any client's budget (25 s), so a
  replay always comes first. A test holds `HOOK_OUTPUT_WAIT` > `ANSWER_WITHIN`.
- **D7. A late turn's end.**
  - `agents.turn_at REAL`: the time the agent's latest turn began, by the event's time:
    `HookCall.started` (the server's clock less `Lado-Age`, or the hook's own clock in one
    process).
  - `handle` sets it at `prompt_submit`, in the event's transaction. `handle` takes the
    event's time as a new argument `at`.
  - A `turn_end` whose `at` is earlier than `turn_at` is late. It writes one line to
    `hooks.log` (`<event> <session>/<agent>: a turn's end from before its latest turn's
    start (<s> s earlier); ignored`) and changes nothing else: no `seen`, no status, no
    hand-over, no reminders, no `turn_failed`, no read-only comparison, no output.
  - `turn_at` NULL (an agent launched before the migration, or before its first turn)
    makes no turn's end late.
  - Options: (a) **ignore the late end**, the human's choice (question
    #10201); (b) record its error and tell the lead without changing the status, where the line "it is idle" would be false;
    (c) order every live event by its time in a per-launch buffer, a delay for every
    hook to fix one race.
  - Only a turn's end is checked: the hooks a CLI waits for (a prompt's submit, a session's
    start) cannot be overtaken by the turn they start.
- **D8. Pruning.** `state.prune_requests(before)` deletes `agent_requests` rows with
  `kind = 'hook'` and `at` older than 24 h. `server/run.housekeeping` calls it at the
  server's start and every `telemetry.KICK_EVERY` (10 minutes). A failure is journaled
  (`server:prune`) and the chores go on. In-process nothing writes rows, so nothing prunes.
  - Reason: a client retries for at most 25 s, and the queue's later part replays entries
    of an outage. 24 h covers any outage a queue's cap allows.
- **D9. Schema 46.** `MIGRATIONS[45] = [AGENT_REQUESTS_TABLE, AGENTS_TURN_AT]`. The new
  table is in `SCHEMA` for a new database, and the column in its `agents` table.
  `tests/agent_helpers.schema_before` undoes step 45 (`DROP TABLE agent_requests`,
  `ALTER TABLE agents DROP COLUMN turn_at`, as it undoes the earlier steps) and asserts the
  step's shape. The way back is the migration's copy:
  `lado update 0.50.x` restores `backups/lado.db.schema-45` (spec `update-database`),
  checked on a trial home.
- **D10. The isolation test.** An integration test with the fake agent and a real
  `lado server` started by the test (the `server` fixture of
  `tests/integration/test_server_launch_process.py`), `LADO_AGENT_API=server`.
  - Two sessions, A and B. A's agent is held in the server: a session-start request for A's
    launch whose `mcp_ready` never comes is sent to the socket with A's token. A
    `hold_first_turn` provider of the fake agent, or a direct request with `Lado-Wait: 20`,
    leaves its thread in the MCP wait for up to 20 s.
  - B's hook is a real hook process: `lado.hook_entry` with B's argv, environment and a
    `UserPromptSubmit`-class event, timed from spawn to exit.
  - The baseline is the median of 10 runs before A is held. The measure is the median of
    10 runs while A is held. The test asserts measure ≤ 2 × baseline and < 1 s, and that A
    is still held at the end.
  - The test holds no lock or thread shared across sessions. A pass that needs one stops
    the build: ask the lead.
- **D11. Tests per requirement, lowest layer first.**
  - Unit (`tests/test_state.py`): the transaction (savepoints, rollback, `after_commit`
    run after commit and dropped on rollback, the ambient connection per thread), the
    migration and `previous_schema`, pruning.
  - Unit (`tests/test_agent_socket.py`, a real `Entry` on a temp socket): stored answer on
    a repeat; a repeat while processing (a server half held on an event) gets the first
    answer, or 503 past its `Lado-Wait`; the same id from another launch; `Lado-Wait`
    missing or malformed is 400; `Lado-Wait: 8.5` with an MCP never ready answers within
    8.5 s; an MCP ready 15 s in (a fake clock or a shortened `MCP_READY_TIMEOUT`) is
    answered with the hold. These are the spec's scenarios.
  - Unit (`tests/test_hook_halves.py`): G4, a `BaseException` (the stand-in for the
    process's death) injected after the last effect and before the commit leaves neither
    the effects nor the row, and an `Exception` there keeps the effects before it with the
    row and the answer `None`; a late turn's end changes
    nothing and logs one line; `HOOK_OUTPUT_WAIT` > `ANSWER_WITHIN`.
  - Integration, a new `tests/integration/test_hook_events_server.py`:
    - a lost answer: a turn-end request whose answer is dropped by a proxy, or a
      connection closed by the test before reading, re-sent with the same id, gets the same
      output, and the worker gets its message once;
    - the isolation test (D10);
    - a late turn's end in both modes: the fake agent's `StopFailure`-like turn end sent
      with an age older than its next prompt-submit; the agent stays busy and nothing is
      typed. It is red first in the default mode, on `main`'s code.
  - Migration: `tests/test_state.py`'s migration tests with schema 45 → 46; the way back by
    hand on a trial home (the plan's manual check).
- **D12. Versions and release.** A schema migration: a minor release, `## 0.51.0
  (unreleased)` or the heading there. One CHANGELOG line under Fixed for the late turn's
  end, as the human approved it (question #10201): "**An agent stays busy when its previous
  turn's end arrives late** — a turn's end that reaches LADO after the next prompt started
  no longer marks the agent idle or types messages into its running turn." `API_VERSION` stays 1: the protocol's routes and
  headers do not change; `Lado-Wait` was always sent.

## Risks / Trade-offs

- A state function that opens a second connection inside the transaction would wait on the
  write lock for 10 s and fail. All of `state` goes through `connect()`, which the
  transaction serves. A unit test runs `handle` for each neutral event inside a
  transaction with a guard that fails on a second `_open()` in the thread.
- A process that dies inside the transaction now undoes the whole event, where it used to
  keep the part before its death. That is the intended G4. An exception keeps the part
  before it, as today.
- The default mode's hook may get faster (one connection) or slower (a longer write lock).
  It is measured against `main` (median of 20, the brief's thresholds).
- `turn_at` by the hook's clock in one process: every hook of a host agent runs on the
  host's clock, so the comparison is within one clock.

## Migration Plan

Step 45 → 46 on the first `lado` command with no session running. `migrate()` backs up
first. Going back: `lado update 0.50.x` restores the copy, and everything recorded since is
lost, as for every schema step.

## Open Questions

None.
