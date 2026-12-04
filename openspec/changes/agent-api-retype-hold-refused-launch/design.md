## Context

The code at `71937c77` (main after the hook queue):

- `runtime.sweep` → `_sweep_sent` → `state.sweep(session, name, now, plan)` calls
  `_plan(agent, sent, now, delays, output_waits)`, a pure function. A message is left alone
  until `sent_at + delays[attempt - 1]`; then, with no hook since it was typed
  (`agent.seen_at < sent_at`) and the agent busy, it is typed again; after the last
  attempt's delay it fails (`plan.fail`), and `_report_failure` tells its sender. The sweep
  runs in the session loop (`lado loop`, a process of its own), in `_deliver` (whatever
  process sends: `lado mcp`, the CLI, the UI server) and in hooks.
- `state.seen` is the only writer of `agents.seen_at`; every hook event handled, live or
  queued, calls it (`hooks.handle`), at the server's time of the write.
- `server/run.serve` takes the server's lock, opens the Agent API's entry, reads every
  queue (`agent_socket.read_queues`) and then binds the UI's port and writes `server.json`
  (`url`, `host`, `port`, `pid`, `version`, `agent_api`). `run.running()` returns it, or
  None when no server holds the lock.
- `agent_token.verify` raises `Refused("unknown key")` for a key id whose file is missing or
  unreadable: a key removed and an invented id look the same. `agent_token.refusal` (one
  process: `agent_api._refusal`) and the entry (`agent_socket._serve`, `_refuse_token`,
  `_current_launch`) log every refusal to `hooks.log` and journal it
  (`telemetry.record(...:token)`), one line per request. A version not served is 409
  before the token is looked at. A queued entry with a refused token is moved to
  `refused/` (`agent_socket._refusal`, `_refuse`).
- The launch's token is minted in `providers/base.agent_env` into `env.json`, which the
  window reads and removes; the agent's config folder (`providers/base.config_path`,
  `LADO_HOME/agents/<session>/<agent>`) is written anew at each launch and removed when the
  agent stops; it already holds the no-token marker (`agent_token.MISSING_MARKER`).
- Every launch stores the agent's row and a `spawned` event (`runtime._add_agent`); a
  `blocked` event's reason holds until the next `status` or `spawned` event
  (`state.block_reasons`), and `runtime._Reasons` shows it as why the agent waits.
- `telemetry.record_client` writes a `POST /errors` report to `errors.jsonl` and, while
  sending is on, queues its scrubbed fields for the usage statistics.

## Goals / Non-Goals

Goals: a message is not typed twice into a `server`-mode agent because its confirmation
was held up by the server's absence; a launch whose hooks LADO refuses gets no message
typed again, its senders learn it at once, the human sees one notice with the way out, and
the journal one line. Both modes for the mark.

Non-goals: key rotation, the server's start on demand, the sessions' passes in the server,
tool calls over the socket, the outage notice in the UI (the proposal's Out of scope).

## Decisions

- **D1. Where the hold is decided.** In the sweep, for every process that runs it: a
  retype or a failure of a message to a launch in `server` mode is held while no server
  runs, and after the server's start while `agent.seen_at < started` and `now < started +
  60`. Then the delays count from the hold's end: a message's base is `max(sent_at,
  started + 60)` while `seen_at < started`. A request of the agent after the start makes
  `seen_at ≥ started > sent_at`, so the existing branch "a hook ran since" applies (back to
  the queue, or left to the turn's end): no new state for that release. A requeue and the
  hook-output channel's waits are not held: they do not type into a window that may have
  taken the text.
  - Options: (a) **in `_plan`, fed by the caller**; (b) a per-agent hold written by the
    server at its start into `lado.db`: a schema change, and the time the server is down,
    when the duplicate of the Mac check happened, has no writer; (c) only after the start,
    as the spec worded it: leaves that duplicate. Reason: (a) is one rule where the retyping
    is decided, in every process, with no new state.
  - "Its queue was read with nothing for that message", the spec's other release, is not
    kept: a read that applies entries calls `state.seen`, which is the request's release,
    and a read of an empty queue says nothing (the hook may still be in its 10 s of
    retries), so taking it as a release would bring back the duplicate. The requirement is
    reworded so.
- **D2. How a process knows the start and the mode.** `server.json` gets `started`, the
  server's `time.time()` taken right after its lock and before its start's queue read; a
  process reads it with `run.running()` once per sweep call, only when a retry or failure
  of a `server`-mode launch is due (lazily, so the default mode pays nothing). A launch is
  in `server` mode when its queue folder exists (`providers/base.queue_path(agent)`, made by
  the launch in that mode only). No `server.json`, or one without `started` (a server of an
  earlier LADO): held as down. `_plan` gets the result as one argument, `hold_until: float
  | None` (None: not held), and stays pure.
  - Options: (a) **`server.json` and the queue folder**; (b) the mode in the agent's row:
    a schema change for a fact the folder already tells. Reason: one source each, both
    already there.
- **D3. The refused mark is an event.** `state.HOOKS_REFUSED = "hooks_refused"`, an event
  of the agent whose detail is the notice's text. A launch is refused when the agent's
  latest `hooks_refused` event has no `spawned` event after it (as `block_reasons` reads
  `blocked`). Marking is one transaction: if the launch is not marked yet, add the event,
  set the agent `waiting`, and fail its `pending` and `sent` messages (`failed_at` now);
  return those messages, whose senders `_report_failure` tells after the commit. A second
  refusal of the same launch finds the mark and does nothing.
  - Options: (a) **the event**; (b) a column `agents.refused`: a schema bump for what the
    event already says; (c) a marker file in the agent's config folder: a second store of
    the agent's state outside `lado.db`, which the sweep would read inside its transaction.
    Reason: (a) is the notice and the mark in one row, which `lado log` and the feed show
    as they are.
  - The developer checks that every launch writes `spawned` (start, resume, a worker's
    spawn, a restart of one agent); a launch path that does not would inherit the previous
    launch's mark: then it writes one, or the mark takes the instance into its detail's
    match. Either is a finding for the build report.
- **D4. A key gone, told from a forged id.** At each launch, beside the token,
  `providers/base` writes the key id the token was made with to `<config folder>/token-key`
  (600). A hook's refusal with "unknown key" marks the launch only when the request names
  the agent's current launch (the headers in `server` mode, the call's arguments in one
  process; the token cannot be verified, so its claims are not used) and the token's key
  id equals that file's content. An invented key id differs, so it marks nothing; a
  launch from before this change has no file and marks nothing. "Another launch" never
  marks. In `server` mode, a 409 for the version marks when the token then verifies and
  names the current launch (`_current_launch`'s rule); in one process there is no version
  to refuse.
  - Options: (a) **the key id per launch, in the config folder**; (b) "no readable key at
    all": undone by the next key `mint` makes (a new worker's launch); (c) the list of key
    ids LADO ever made, in `lado.db`: a schema change, and `_make_key` would write the
    database. Reason: (a) holds whatever happens to the keys folder, and the folder is
    already the launch's own.
  - Accepted: a process that can read the agent's environment (any process of LADO's user)
    can get a launch marked once its key is gone; with the key gone the launch is dead
    anyway.
- **D5. Where marking runs.** One function of the server half, `agent_api.mark_refused(session,
  agent, instance, reason)`, called by `agent_api._refusal`'s path in one process and by
  the entry in `server` mode (`_refuse_token`, the 409 path, a queued entry's refusal in
  `agent_socket._refusal` / `_refuse` for the launch's own folder). It runs only when the
  database exists and the agent's row names that launch; it never raises (logged and
  journaled under `agent-api:mark`), and it binds the session's tmux socket for the
  senders' notices as a hook event does (`tmux.using`).
- **D6. What a marked launch's messages do.** `hand_over` and `_sweep_sent` take nothing
  for, and type nothing into, a marked launch (checked in `state.take_pending` and
  `state.sweep`, the transactions that take the messages); a message posted to it
  (`runtime.post`) is stored `failed` at once and `send_message` answers "not delivered:
  LADO refuses <agent>'s hooks (<reason>); the human restarts the session: lado stop, then
  lado start"; for a message LADO sent (a flow step), `_report_failure` tells the
  supervisor. `state.seen` never runs for a refused hook, so failed messages do not come
  back to the queue. The `waiting` status's reason (`runtime._Reasons`) is the mark's text
  until the next `spawned` event.
- **D7. The dating of a queued batch stays as it is.** The hook queue's D7 dates a batch
  by its read: a turn's start that waited in the queue is dated no earlier than the truth.
  When a turn's end reaches the server live at the very end of its 10 s of retries and its
  request is what triggers the read of that queue, the start can be dated a few
  milliseconds after the end's start, and the end is taken as late: the agent stays `busy`
  until its next hook. It needs the server down for at least 10 s exactly at a turn's
  start and a turn shorter than the retries.
  - Options: (a) **leave it, with a unit test that pins the boundary** (a batch read by a
    live turn end whose age is just under, at and just over `RETRY_FOR`); (b) every hook
    request carries its start on the client's clock (`Lado-Started`, `time.time()`), which
    the server compares with the queued entries' `written − age`, client time against client
    time: a header on every hook, an older client without it dated as today, the spec and
    the design record; about half a day, no file lock; (c) a sequence number per launch in
    a locked file (the hook queue's option b): a file lock on every hook. Reason: the
    window is milliseconds and the outcome recoverable (the next hook ends it); (b) is the
    way to close it if it is ever seen, as a task of its own. The human decides at
    `design_ok`.
- **D8. One journal line per launch and reason.** A refusal that marks journals only when it
  adds the mark (the reason with the agent), as `agent-api:token` or `hook:token`; one that
  finds the mark journals nothing. A refusal that marks nothing (a forged token, another
  launch, no record) journals as now. `hooks.log` keeps its line per refusal: it is the
  trace, bounded already.
- **D9. Agents' error reports stay out of the statistics.** `telemetry.record_client`
  writes its line and queues nothing. LADO's own errors in its processes, the server half
  in the server included, keep going to the statistics as now. Cost: the maintainers see no
  count of client-side hook errors; the journal on the machine has them, and
  `lado bug-report` carries the journal.
- **D10. The notice's words.** Reason texts: "LADO's agent key is gone or cannot be read"
  and "its hooks speak an API version this LADO does not serve (LADO was upgraded under the
  running session)". The event's detail: "LADO refuses <agent>'s hooks: <reason>. Its
  messages are not delivered; restart the session: lado stop, then lado start". The
  `waiting` reason is the same text. The UI shows agent events where it shows the others
  (`lado log`, the agent's events); nothing new in the UI.

- **D11. The 60 s in tests.** `runtime.START_HOLD`, 60 s, replaced by
  `LADO_START_HOLD` for the processes started with it, as `LADO_RETRY_DELAYS` is: only tests
  set it (the integration tests' retry delays are 2, 0.5 and 0.5 s, so their hold is a few
  seconds). Not a user setting; not documented as one.

## Risks / Trade-offs

- **A `server`-mode launch whose server never comes back keeps its typed messages sent,
  never retyped nor failed.** Nothing could confirm them; the server's start on demand (a
  later change) ends that state.
- **A sweep reads `server.json` when a retry of a `server`-mode launch is due.** At most once
  per sweep call; the measurement of the hook's time (the brief's thresholds) covers the
  hook's path, which runs the sweep in `_deliver` only when it sends.
- **Clocks.** `started` and `sent_at` are both `time.time()` of the same machine; the agents
  of the next stage run in containers, but the sweep and the server stay on the host.
- **A refusal mid-turn with the key back later.** The mark stays until the next launch, even
  if the key file comes back: the way out is the restart the notice names, and a mark that
  came and went would retype what already failed.
