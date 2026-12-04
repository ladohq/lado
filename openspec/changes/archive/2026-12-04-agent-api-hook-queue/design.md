## Context

In `server` mode a hook's client (`lado.hook_entry`, `agent_client`) sends each event to
`lado server` over the Agent API's socket; the server's entry (`server/agent_socket`) checks
it and calls the server half (`agent_api.hook_event(in_server=True)`). The code at
`c8bf0e12`:

- `agent_client._call_hook` returns None for any outcome but an answer; `_outcome` logs it
  and, for what would be queued, adds "not queued: no queue yet". A hook that needs an
  answer retries an unreachable server for up to 10 s from its start (`RETRY_FOR`), within
  the CLI's limit less the reserves; a notification makes one attempt of 2 s at most.
  `NoAnswer` (the request went out, no answer within the budget) ends the call.
- `hook_done` is one attempt (`_one_attempt`). `report_error` likewise.
- `agent_api.hook_event` runs `hooks.prepare` (the MCP wait of a session start, a
  fingerprint), then `hooks.handle` in `state.transaction()`; an error inside `handle` is
  caught there (the id is kept with the answer `null`), and any other error is caught by the
  function's outer `except Exception`, which returns None. The entry sends both as 200
  `{"answer": null}`, so a failure of `BEGIN IMMEDIATE`, of the commit or of `prepare`
  keeps no id and is never tried again.
- `agent_api.hook_done` marks printed what the agent's turn-end hook handed over since the
  hook's start (`state.output_printed(since=started)`).
- `hooks._late` compares a turn end's `at` with `agents.turn_at`, both the server's clock
  less the hook's age in `server` mode (`agent_socket._hook_call`).
- `providers/base.agent_api_env` gives `LADO_AGENT_API` and, in `server` mode,
  `LADO_AGENT_API_ADDRESS`; `state_path(agent)` is `<LADO_HOME>/agent-state/<session>/<agent>`,
  kept over a stop and a resume.
- `server/run.py` starts `housekeeping` (every `telemetry.KICK_EVERY`) and
  `agent_socket.watch` (the socket's check every 2 s, `CHECK_EVERY`).

## Goals / Non-Goals

Goals: in `server` mode nothing a hook learned is lost while the server cannot be reached:
it waits in the launch's queue on disk and is applied once when the server reads it; the
agent is never left busy by a lost turn's end; the print's confirmation survives the
outage and goes by the messages' ids; a database failure outside an event's handling is
tried again; the feed has one notice per agent and outage. The default mode behaves as
before.

Non-goals: the hold on retyping after the server's start; refusing a launch whose key is
gone; the server's start on demand; the sessions' passes in the server; tool calls over the
socket (see the proposal's Out of scope).

## Decisions

- **D1. The queue folder and its variable.** `providers/base.queue_path(agent)` is
  `state_path(agent) / "agent-api-queue" / agent.instance`; `agent_env` adds
  `LADO_AGENT_API_QUEUE` in `server` mode only (`agent_api_env` stays the starters' first
  check of the mode). The launch (`runtime`, beside
  `make_temp_dir`) makes the folder with mode 700 and removes the agent's other folders under
  `agent-api-queue/`. Subfolders: `refused/` (D11); a file `dropped` (D3).
  - Options: (a) **under the agent's state folder, per launch**; (b) under the agent's
    temporary folder in `/tmp`: cleaners of `/tmp` may delete it mid-outage, and it is the
    agent's scratch; (c) one folder per `LADO_HOME`: an agent in a container (the next stage)
    would need all of `LADO_HOME`'s queue mounted. Reason: (a) goes with the agent's state,
    survives a server restart and a stop, is one mount per agent later, and a launch's folder
    makes "another launch's entry" a question of the path.
- **D2. An entry.** One JSON object per file, `<written ns>-<id>-<kind>.json`, written as
  `.<name>.tmp` in the same folder (mode 600) and renamed. Fields, all required, no other:
  `format` (1), `api` (`API_VERSION`), `kind` (`event`, `printed` or `error`), `session`,
  `agent`, `instance`, `token`, `id` (the event's id; a new random one for `error`),
  `written` (the client's `time.time()`), `age` (seconds since the hook began, monotonic, at
  the write), and by kind: `event`: `native`, `payload`, `snapshot`, `class`; `printed`:
  `native`, `answer` (`{provider, where}`), `failure` (text or null), as `/hook/done`'s body;
  `error`: `/errors`'s body. The format is one module, `lado/agent_queue.py` (standard
  library only: the light entry imports it), with the writer for the client and the strict
  reader for the server.
  - Options: (a) **the event as the CLI gave it**; (b) facts parsed by the client: the light
    entry would import the providers; (c) the server asks the CLI later: no CLI can be asked.
    Reason: (a) keeps one parser (the provider's) and one path to apply (`hook_event`); an
    entry holds what the CLI said, never an answer.
- **D3. The caps: 1 MiB per entry; 1000 entries and 16 MiB per launch.** Over a cap the
  client writes no entry and appends one line (`<written> <kind> <native>`) to `dropped`
  beside the entries, with `O_APPEND` (a line under 512 bytes is written whole by every
  POSIX system); `dropped` itself stops growing at 64 KiB, and a count read from a full file
  says "at least". The client counts the folder with one `os.scandir` before it writes,
  only on the queuing path; concurrent hooks may pass a cap by a few entries, which the
  server's read bounds again (entries beyond the 1000th, oldest kept, or past 16 MiB are
  refused as over the cap).
  - Why above the brief's 64 KB: an entry carries the CLI's payload. A turn end's payload
    holds the turn's last answer (Claude Code's and Codex's `last_assistant_message`), and a
    prompt-submit's the whole prompt, whose typed lines confirm the messages in it: tens of
    KB are common, and 64 KB would drop exactly the facts the queue exists for. 1 MiB is
    an eighth of the request cap (8 MiB). 1000 entries cover an hour of a busy Claude Code
    agent's async `PostToolUse` (one per tool call); 16 MiB per launch bounds the disk.
- **D4. When the client queues.** After its budget, an unreachable server (`Unreachable`,
  `NoServer` included: a missing address) or a request that got no answer (`NoAnswer`)
  queues the hook's event, of either class, its `/hook/done` and a `/errors` report.
  `NoAnswer` is queued too: the event's id makes a second application a no-op, and an event
  the server never finished is not lost. A refusal (400, 401, 404, 409, 413) or another
  5xx is never queued, as now. A client without `LADO_AGENT_API_QUEUE` (launched before this
  change) logs "not queued: no queue folder". A failure to write the entry is one line in
  `hooks.log`; the hook still exits 0 within its budget (the write is local and small; it
  is the last thing the hook does and runs inside `QUEUE_RESERVE`).
- **D5. When the server reads.** (1) At its start, after the entry is open and before it
  serves: every queue folder under `agent-state/*/*/agent-api-queue/`. (2) Before it serves
  any request of a launch whose token and launch checks passed, on every Agent API route:
  that launch's folder. (3) Every 2 s, in the thread of `agent_socket.watch` after its
  socket check: every folder. A folder whose launch is not the agent's current one in
  `lado.db` is removed with one `hooks.log` line, unread: an earlier launch's facts say
  nothing of the current one, as a hook of an earlier launch changes nothing. One lock per
  launch, held while its folder is read and applied, so the 2 s pass and a live request
  never apply one batch twice; a live request waits for it up to its `Lado-Wait`, then gets
  503 `event in progress`.
  - Options for (3): (a) **the socket watcher's 2 s**; (b) `housekeeping`'s period (minutes):
    a turn end found only minutes later leaves the agent busy that long, and the sweep's
    75 s for a printed batch would run out first. Reason: listing a few folders every 2 s
    costs microseconds and needs no thread of its own.
- **D6. Applying a batch.** Entries in order of `written`, then the file name. Each is
  parsed (D11); then by kind: `event` goes through `agent_api.hook_event(token, call,
  in_server=True, queued=True)` under the same in-flight table and stored ids as a live
  request (`agent_socket._hook_event`'s logic, shared), so an id already processed applies
  nothing; `printed` through `agent_api.hook_done` (D8); `error` through
  `telemetry.record_client`. A queued event: `prepare` skips the session start's wait for
  LADO's MCP server (nobody waits for it now) and takes no fingerprint (the client's
  snapshot is in the entry, or `{"failed": …}` when it had none); `handle` treats the
  turn's end as one whose output nobody prints (`by_output` false), so the queue is typed
  in; the answer kept with the id is `null`. The file is removed after the event's commit.
  A failure of D9's kind leaves the file; its count of failed reads is kept in memory per
  file, and at the third it is moved aside (D11).
- **D7. Dating a batch.** For a batch read at the server's time `R`, with `W` the newest
  entry's `written`: entry `i`'s hook start is `R − (W − (written_i − age_i))`, which
  `HookCall.started` (and so `turn_at` and `_late`'s `at`) takes; the event's rows in
  `lado.db` are written at the time of the read, as now. Only differences of the client's
  clock are used. A date is never after the read and errs only later than the truth, by the
  time between the newest write and the read (at most the 2 s pass, or less when a live
  request reads it); so a turn end the server dates before a live turn start did begin
  before it.
  - Options: (a) **dating by the read**; (b) a sequence number per launch in a file under
    a lock, sent as a header with every request: exact, but a file lock on every hook of the
    server mode and a header more; (c) dating queued entries at the read time alone: a
    queued turn end from before a live turn start would mark the busy agent idle and LADO
    would type into its turn (`docs/design/agents.md`, finding 2). Reason: (a) closes (c)'s
    gap with no new header and no per-hook cost.
- **D8. The print by ids.** `runtime.hand_over` returns the ids of what it handed over with
  the lines; `hooks._idle` passes them up with the output; `agent_client.Answer` gets
  `messages: tuple[int, ...]`, and the answer the server keeps and sends carries them
  (`"messages": [...]`, which older clients ignore). `agent_api.hook_done` marks printed
  those ids that are still sent by the hook's output (`state.output_printed(ids=...)`); a
  failure after the answer makes those ids typed (`output_not_taken(ids=...)`). In the
  server, `/hook/done` and a queued `printed` entry take the ids from the answer kept under
  the event's id, so neither carries them; a kept answer without `messages` (from before
  this change, within its day) falls back to today's `since`. In one process `hook_done`
  gets the `Answer` itself. One rule in both modes.
  - Options: (a) **by ids**; (b) keep `since` and send the hook's start with the queued
    entry: the start is a client time, which the server may not compare with its clock, and
    "since" also catches a later batch (the spec's "Only the messages the answer carried").
- **D9. 503 `event not processed`.** In the server, `hook_event(in_server=True)` lets
  `sqlite3.Error` raised outside `handle` (the transaction's begin, its commit, the reads
  before it) and any error of `prepare` out as `agent_api.NotProcessed`, after journaling it
  (`server:agent-api`); the entry answers 503 `event not processed` and stores nothing. The
  client takes 503 as unreachable: it retries within its budget, then queues (D4). An error
  inside `handle` keeps today's rule (id kept, answer `null`): trying a half-done event
  again would apply its first half twice. `state.SchemaError` and `tmux.NoSocket` keep
  their rules. In one process nothing changes.
  - Options: (a) **503 for failures outside `handle`**; (b) 503 for every error: a
    deterministic error would be retried and queued forever, bounded only by D6's three
    reads; (c) 500: the client never retries a 500, and the event stays lost.
- **D10. The feed's notice.** A new event kind `server_unreachable`, its actor the agent,
  its detail "LADO server could not be reached from <agent>: its hooks tried for <n> s, <w>
  of its events waited in its queue", `n` the batch's `W − (written_first − age_first)`
  rounded up to a whole second, `w` the entries applied, with "; <k> were lost (its queue
  was full)" when `dropped` counted `k` (then journaled as one line, and `dropped`
  removed). `n` is how long the agent's hooks tried, not the outage's length: the newest
  write may come long before the server is back, and the client's clock may not be compared
  with the server's (D7); the words say what is measured (the lead's decision after the
  manual check, which first read "LADO server was unreachable from <agent> for <n> s"). One per agent and outage: the server keeps in memory, per launch,
  the client time `W` of the last batch it noticed; a batch whose first hook start is within
  10 s (`RETRY_FOR`) of it continues that outage and adds no notice. A batch with no
  entry and no drop adds none. A restart of the server forgets it: at most one more notice
  when the server restarts in the middle of an outage's reads. `lado log` shows it as any
  event. The human chose this place, the event alone, at the design's question (#10381).
- **D11. Refusing an entry.** Over a cap (D3), not a JSON object, a field missing, unknown
  or of the wrong type, `format` or `api` not served, a token `agent_token.verify` refuses,
  or `session`/`agent`/`instance` other than the token's claims or the folder's launch:
  moved to `refused/` (the 20 newest kept), one line in `hooks.log` naming the file and why
  (never the token), one line in `errors.jsonl` (`server:agent-queue`). Never applied. A
  `.tmp` file older than a minute (a client killed mid-write) is removed without a line.
- **D12. The cost.** The client's success path does nothing new. The server's live request
  lists the launch's folder once (an `os.scandir` of a small folder) before it serves; the
  2 s pass lists every running agent's folder. Measured as the brief asks (median of 20,
  both modes): the default mode must not be slower than `main` by more than 10 %, the
  server mode by more than 20 % (a finding for the lead).

## Risks / Trade-offs

- **A message the agent took during a long outage may be typed again once.** The session
  loop runs as a process of its own and writes `lado.db` itself; when the agent's
  prompt-submit could not reach the server, the loop sees no hook since the message was
  typed and types it again after the first retry delay (15 s), before the queue's receipt
  is read. The hold on retyping and the sessions' passes in the server (later changes)
  close it; this change does not make it worse.
- **Dating errs later by up to the read's delay.** A queued turn end whose hook began less
  than about 2 s before a live turn start may be taken as in order. The same gap exists for
  a live event (its age is measured to the request, not to the CLI's event).
- **The token on disk.** An entry holds the launch's token, which is already in the agent's
  environment and launch file; the folder is 700 and the file 600, under the agent's own
  state folder.
- **The in-memory notice memory and failed-read counts are lost at a restart**: at most one
  more notice, and an entry that keeps failing gets three more reads.

## Migration Plan

No schema change: the queue is files, the new event kind is a value of `events.kind`, and
the ids of a kept answer live in its JSON. Agents launched before the change have no
`LADO_AGENT_API_QUEUE` and keep today's behaviour ("not queued: no queue folder") until they
are launched again. The way back to an earlier release leaves the folders under
`agent-state/`; they go with the agent's state.
