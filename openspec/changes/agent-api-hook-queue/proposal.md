Task: LAD-371

## Why

With `LADO_AGENT_API=server` every hook event is a request to `lado server`. When the
server cannot be reached, the client logs "not queued: no queue yet" and the event is
lost (`agent_client._outcome`). The checks of the server mode on Kilo, OpenCode and Codex
showed what that costs: a turn's end lost while the server was down leaves the agent
"busy" in LADO, and a message sent to it waits until a new turn starts in its terminal by
other means. The spec already asks for an on-disk queue and for the receipt of messages
apart from the hook's answer (`openspec/specs/agent-api`: "The on-disk queue lives where
the launch says and holds only what may wait", "The server reads a queue strictly and never
lets it override a live event", "Receiving a message is confirmed apart from the hook's
answer", "The feed says when the server was unreachable"); none of it is built.

Three gaps beside the missing queue:

- **A database failure outside the event's own handling loses the event.** In the server,
  `agent_api.hook_event` catches every error and answers 200 `{"answer": null}`. When the
  error is the transaction's begin (SQLite's busy wait running out), its commit, or the
  waits before it (`hooks.prepare`), nothing was applied and no id was kept, yet the client
  takes the 200 as done and never tries again.
- **The print's confirmation is lost with the server.** `/hook/done` is one attempt. When it
  fails, the messages a Claude Code or Codex turn-end hook printed stay unmarked, and after
  `runtime.HOOK_OUTPUT_WAIT` (75 s) the sweep types them into the turn that already took
  them. It also marks "what was handed over since the hook's start" by time, not by the
  messages the answer carried.
- **A queued turn's end has no place in the order of live events.** A turn's end that a CLI
  does not wait for (Claude Code's `StopFailure`, Kilo's and OpenCode's `session.idle`) may
  be written to the queue after the next turn's start reached the server. A live event is
  dated by the server's clock less its age, a queued one only by the client's clock, which
  the server must not compare with its own; so `hooks._late` cannot tell that it is late,
  and the agent would be marked idle in the middle of its turn.

The root cause is one: the client has no place to keep a fact the server did not take, and
the server has no way to take a fact later. The rest follows from adding that place.

Options weighed for what an entry holds (`design.md` D2):

- A (taken): the event as the CLI gave it (the native event, its payload, the read-only
  snapshot), with the event's id, the token and the client's times. The server applies it
  through the same `agent_api.hook_event` as a live event, without an answer to print.
  Long-term cost: an entry can be as large as a payload, so its cap is 1 MiB (D3).
- B: facts parsed by the client (messages received, the turn's end, its error). Smaller
  entries, but the client would need the providers' parsers, which the light hook entry
  must not import, and the rules of each CLI would live in two places.
- C: the client keeps nothing and the server asks the agent's CLI later. No CLI can be
  asked; it is not portable.

Options weighed for ordering a queued turn's end against live events (`design.md` D7):

- A (taken): the server dates a batch read from a launch's queue by its own read time,
  keeping the client's spacing between the entries: the newest entry's written time is
  taken as the read time, and each entry's hook start as that less the client's own
  difference. Only the client's differences are used, never its time of day; a date is
  never later than the read. `hooks._late` then works as for live events.
- B: a per-launch sequence number on disk, sent with every live request. Exact, but a
  file lock on every hook of the server mode and a new header.
- C: leave it and name it. The agent would be marked idle while its turn runs, and LADO
  would type into it.

## What Changes

- **The queue folder.** In `server` mode each launch gets `LADO_AGENT_API_QUEUE`, the path of
  its own queue folder `<agent state>/agent-api-queue/<launch>/` (mode 700), made by the
  launch; the folders of the agent's earlier launches are removed then. The default mode
  gets no variable and no folder.
- **The client queues what the server did not take.** A hook whose server stayed
  unreachable, or whose request got no answer within its budget, writes one entry: the
  event (needs an answer or a notification), the print's confirmation (`/hook/done`), or
  the client's own error report (`/errors`). One file per entry, written whole and renamed,
  within caps of 1 MiB per entry, and 1000 entries and 16 MiB per launch; an entry over
  them is counted in a `dropped` file beside the queue. A refusal (4xx) or the server's own
  failure (5xx other than 503) is never queued, as now.
- **The server reads the queues** at its start, before any live request of a launch, and
  every 2 s; it applies a launch's entries oldest first, each once (the event's id), and
  refuses an entry that is over a cap, not JSON, has an unknown field or type, carries a
  token the live request would be refused for, or names another session, agent or launch
  than its folder: moved aside to `refused/`, written to `hooks.log` and `errors.jsonl`.
- **A queued event is applied without an answer.** Nothing waits to print it: a queued
  turn's end makes the agent idle and its messages are typed in; a queued prompt-submit
  confirms the messages typed in it.
- **The print is confirmed by the messages' ids.** The answer the server keeps for a turn's
  end records the ids of the messages it carried; `/hook/done`, live or queued, marks those
  ids printed. One rule in both modes.
- **A database failure outside the event's handling is 503 `event not processed`**: nothing
  of the event kept, no id; the client tries again within its budget and then queues it.
  An error inside the event's handling keeps today's rule.
- **One feed notice per agent and outage**: an event of the agent, "LADO server could not be
  reached from <agent>: its hooks tried for <n> s, <w> of its events waited in its queue",
  with "; <k> were lost (its queue was full)" when the `dropped` file counted any; shown by
  `lado log`.
- Docs: `docs/design/agent-api.md` ("The client as built", "Hook events in the server", a
  section on the queue), `docs/design/agents.md` (finding 2's last sentence: the queue now
  takes part in the order), `docs/design/modules.md`, `docs/cli.md` (the new event in
  `lado log`), `docs/testing.md` when a fixture changes. No CHANGELOG line: the server mode
  is a switch not yet released (0.51.0 unreleased), and the default mode does not change
  for its users.

## Scope

In: the client's queue (writing, caps, the dropped count) for hook events, `/hook/done` and
`/errors`; the launch's variable and folder; the server's reads (at its start, before a live
request, every 2 s), strict parsing, ordering, applying once, moving aside; the dating of a
queued batch; the print confirmed by ids; 503 for a failure outside the event's handling;
the feed notice. Tests at the unit and integration layers in both modes, a live run, the
manual check on macOS and Linux.

Out of scope:

- Holding back the retyping of a message after the server's own start (the spec's "The
  server holds back retyping after its own start"): a later change. Until then a message
  the agent took during an outage longer than the first retry delay (15 s) may be typed
  again once by the session loop, before the queue's receipt is read.
- Refusing a launch whose token the server's key no longer verifies, with its messages
  failed and its senders told ("An agent whose hooks are refused gets no message typed
  again"): a later change. A queued entry with such a token is refused and moved aside.
- Starting the server when a client finds it down: a later change; the queue is what holds
  the facts until then.
- The sessions' passes in the server: a later change; the session loop keeps running as a
  process of its own and types what is due as today.
- Tool calls over the socket: later changes. `lado mcp`'s front queues only its error
  reports.
- A notice in the UI's Activity chat: the UI shows no agent events today; decided when the
  server mode becomes the default.
- The agent's container and its socket: the next stage.

## Capabilities

### Modified Capabilities

- `agent-api`: the queue's variable, folder, entries and caps; when the client queues; when
  and how the server reads; the dating of a queued batch; the print confirmed by ids; 503
  for a failure outside the event's handling; the feed notice's form and the lost count.

## Impact

- Code: `src/lado/agent_client.py` (the queue's writer, the outcomes), a new module
  `src/lado/agent_queue.py` (the entry's format, shared by both halves, standard library
  only), `src/lado/agent_api.py` (a queued event, the print by ids, the 503 failure),
  `src/lado/hooks.py` (`handle` and `prepare` for a queued event), `src/lado/runtime.py`
  (the hand-over returns the ids; the launch makes the folder), `src/lado/state.py` (mark
  printed by ids; the new event kind), `src/lado/providers/base.py` (the variable),
  `src/lado/server/agent_socket.py` (the read before a request, the 503), `src/lado/server/run.py`
  (the read at the start and every 2 s), `src/lado/log.py` if the event needs its own line.
- Tests: `tests/test_agent_queue.py` (new), `tests/test_agent_client.py`,
  `tests/test_hook_halves.py`, `tests/test_agent_socket.py`, `tests/test_runtime.py`, `tests/test_state.py`,
  `tests/test_providers.py`, `tests/test_lazy_imports.py`; integration: a new `tests/integration/test_server_outage.py`.
- No schema change, no new dependency, no Agent API version change (no client of version
  1 has been released). No CHANGELOG line.
