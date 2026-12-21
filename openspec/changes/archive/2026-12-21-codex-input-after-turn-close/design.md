## Context

Codex 0.162.0 runs its `Stop` hook before it writes `task_complete` to its journal; input
typed in between joins the ending turn and is never sent to the model (proposal, Why).
LADO already reads the same journal for a turn that ends on an error with no hook
(`CodexProvider.failed_turn`, `runtime.check_turns`).

## Decisions

### D1. A provider fact: `Provider.turn_open(agent)`, False by default

The fact "the CLI still holds its turn open after its turn-end hook" lives behind
`providers/` (AGENTS.md, Neutral core); `runtime` asks it without knowing which CLI it is.
The default is False, so Claude Code, Kilo and OpenCode keep their path unchanged. A method,
not a `Capabilities` flag: the answer is read per agent, at the moment, from the CLI's own
files.

### D2. Codex reads the end of its newest journal

`CodexProvider.turn_open` takes the agent's newest journal (`_newest_journal`, as
`failed_turn` does) and reads it backwards from its end, 64 KiB at a time (`JOURNAL_CHUNK`), a
line cut by one read made whole by the next, for the last `event_msg` whose payload type is
`task_started`, `task_complete` or `turn_aborted` (all three are in Codex 0.162.0's binary;
`turn_aborted` is what an Esc or a refused approval ends a turn with), back to the file's
start if need be: a working turn writes tens of KB per tool call, so an open turn's
`task_started` may lie megabytes back, while a closed turn's event is at the very end (review
round 1, F1; at first a fixed 256 KiB read, which read a long open turn as closed). Open is
`task_started` last. No journal, no turn event in the whole journal, a line that is no JSON,
or an `OSError` is False: the check fails open to
today's behaviour, never closed. It reads the journal for every agent on a built-in model as
on a server (unlike `failed_turn`, whose reading for a built-in model the human declined on
2026-10-09: that was about reporting errors; this only delays typing). It does not touch
`journal-offset`, which belongs to `failed_turn`. The developer checks by hand, on Codex
0.162.0, that an Esc writes `turn_aborted` (or `task_complete`) after the turn's
`task_started`, and names it in `docs/design/agents.md`.

### D3. The check sits in `runtime.hand_over`, channel `typed` only

`hand_over` is the one path that takes a queue (docs/design/agents.md), so one check covers
a sender's `send_message`, the hook's `_idle`, the sweep's hand-over and a requeue. Only
`typed`: `hook_output` goes in the Stop hook's output, which Codex takes; `tool_result`
(`take_mid_turn`) is mid-turn and does not type. The provider is read only when the
recipient has pending messages and takes input (the cheap state check first), so an idle
session's passes read no journal. With a hook's `become`, the status is still set (the agent
is idle in LADO, as the hook says), and nothing is taken.

### D4. The session loop's sweep is what types it in later

No new timer or thread: the loop's sweep already calls `hand_over` for every agent every
`loop.INTERVAL` (2 s); once the journal shows `task_complete` it types the queue in. In
`server` mode the passes run in the server and so does the sweep: no difference. The delay
a message pays is at most one pass, and only when it falls into the window.

### D5. A backstop of `HOOK_OUTPUT_WAIT` after the latest hook, with a log line

While the turn reads open and the agent's latest hook (`agents.seen_at`) is younger than
`runtime.timing("HOOK_OUTPUT_WAIT")` (75 s: Codex's Stop limit of 60 s, which bounds how long
the hook can hold the turn, and 15 s), nothing is typed. Past it the queue is handed over
anyway and one line goes to `hooks.log` (`<session>/<agent>: Codex's journal still shows its
turn open <n> s after its latest hook; typed anyway`), once per hand-over. So a journal Codex
stops writing, or writes in another format, costs a delay with a trace, never a held queue
(AGENTS.md, No silent drops). Tests shorten it by `LADO_HOOK_OUTPUT_WAIT`, as the existing
ones do.

### D6. Tests: unit for the reading and the check, integration with "fake-codex"

- Unit (`tests/test_codex.py`): `turn_open` over journals the test writes: `task_started`
  last → True; `task_complete` or `turn_aborted` last → False; no journal, empty journal, a
  half-written last line, an unparsable line → False; an open turn several reads long, a
  line longer than a read and a turn event cut by a read's edge → True; the newest of two
  journals is the one read.
- Unit (the module that tests `runtime.hand_over`): a provider whose `turn_open` is True
  takes nothing by `typed` and leaves the messages pending, sets `become`; the same past the
  backstop hands over and logs one line; `hook_output` is not held; a provider with the
  default is unchanged.
- Integration, red first (crosses the hook, `lado mcp`/sender, the loop and tmux): "fake-codex"
  takes `turn_open` from Codex's code (as it takes `failed_turn`); with the agent idle after
  a turn, the test writes `task_started` to its journal, sends a message: nothing is typed
  (the fake agent's inputs unchanged after more than two loop passes), the message stays
  pending; the test appends `task_complete`: the message is typed once and confirmed. On
  `main`'s code the message is typed at once (red).
- Regression: `make lint`, `make test`, the integration files of Codex and of the hand-over
  (`test_codex_model_server.py`, `test_session_loop.py`, `test_mid_turn_messages.py`,
  `test_hook_events_server.py`, the new file) with `-m integration`, and `openspec validate`.
  The smoke (LAD-430's Codex test) runs on CI.

## Risks

- A Codex agent that ends a turn and gets a message within the hook's life waits up to 2 s
  more: accepted, the human's decision.
- A misread journal delays typed messages to that Codex agent by up to 75 s, with a line in
  `hooks.log`: bounded and visible.
- Reading a journal per hand-over to a Codex agent with a queue: 64 KiB when the turn is
  closed; back to the open turn's start (megabytes at most) on each loop pass only while a
  message waits for that turn to close; never per pass of an idle session.
