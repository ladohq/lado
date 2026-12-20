# The hook's on-disk queue and the receipt apart from the answer: design

Task: LAD-371. Change: `openspec/changes/agent-api-hook-queue/` (its proposal, the deltas of
`agent-api` and `turn-end-hand-over`, and `design.md` with decisions D1–D12). This document
puts them together for a reader new to the work.

## 1. The problem

With `LADO_AGENT_API=server` a hook reaches LADO only through `lado server`. When the server
is down (stopped, restarting, its socket removed by a cleaner of `/tmp`), the hook retries
within its budget and then gives up; what it knew is lost:

| What the human sees | Why |
|---|---|
| An agent whose turn ended stays "busy"; a message sent to it waits until a new turn starts in its terminal by other means | the turn-end event is lost (`agent_client._outcome`: "not queued: no queue yet") |
| A message the agent already took is typed again 75 s later | the `/hook/done` that confirms the print is one attempt and is lost |
| A turn's end is lost although the server was up | a database failure outside the event's handling (busy `BEGIN IMMEDIATE`, a failed commit, a failed wait before it) is answered 200 with no answer, so the client never retries |

The default mode (`inprocess`) has none of these and must stay as it is.

## 2. What is built

```
hook client (agent's process)                          lado server
  POST /hook/event ──── unreachable / no answer ──┐
  (retries within its budget)                      │
                                                   ▼
  LADO_AGENT_API_QUEUE = <agent state>/agent-api-queue/<launch>/
      1733312345678901234-<id>-event.json     (written as .tmp, renamed; 600)
      1733312347000000000-<id>-printed.json
      dropped                                 (one line per entry over a cap)
      refused/                                (the server moves bad entries here)
                                                   │
             read at the server's start ───────────┤
             read before any live request of the launch
             read every 2 s by the socket watcher ─┘
                                                   ▼
                       per launch, under its lock, oldest first:
                         parse strictly, check token and launch   → else refused/
                         date the batch by the read (D7)
                         event   → agent_api.hook_event(queued=True)  (same ids, no answer)
                         printed → hook_done: mark the answer's message ids printed
                         error   → telemetry.record_client
                         remove the file after the commit
                       one `server_unreachable` event per agent and outage
```

## 3. Options and their long-term cost

**What an entry holds.**

| Option | Long-term cost | Taken |
|---|---|---|
| The event as the CLI gave it (native event, payload, snapshot) with its id, token and the client's times | entries up to the payload's size: a cap of 1 MiB per entry; one parser and one path to apply | yes |
| Facts parsed by the client | the light hook entry would import the providers; each CLI's rules in two places | no |
| Nothing kept; the server asks the CLI later | no CLI can be asked | no |

**How a queued turn's end is ordered against live events.**

| Option | Long-term cost | Taken |
|---|---|---|
| Date a batch by the server's read time, keeping the client's spacing | none per hook; errs later by at most the read's delay (2 s) | yes |
| A per-launch sequence number on disk, sent with every request | a file lock on every hook in server mode, a new header | no |
| Date queued entries at the read time alone | a late turn's end marks a busy agent idle; LADO types into its turn | no |

**When the server reads.** At its start, before any live request of the launch (so a live
event never overtakes the queue), and every 2 s with the socket's check: a turn's end found
minutes later would leave the agent busy that long and let the 75 s wait of a printed batch
run out first.

**A failure outside the event's handling.** 503 `event not processed` (the client retries,
then queues) for database failures outside `hooks.handle` and failures of `prepare`; an
error inside `handle` keeps today's 200 with no answer, since a half-done event must not run
twice.

## 4. Against the roadmap and the design principles

- **Neutral core.** The client queues whatever the CLI sent; no provider's rule moves into
  the client. Works for all four CLIs: Claude Code and Codex hooks and the plugin of Kilo and
  OpenCode run the same client.
- **One source of truth.** One entry format in one module, shared by the writer and the
  reader; one path applies live and queued events (the same in-flight table and stored ids).
- **No silent drops.** An entry over a cap is counted and told in the journal and the feed;
  a refused entry is moved aside and journaled; a client without a queue folder says so in
  `hooks.log`.
- **Only what is used.** No new header, no schema change, no setting; the caps are
  constants.
- **The coming stages.** The folder is per launch under the agent's state, so the stage that
  puts agents in containers mounts one folder per agent; the client finds it by its variable
  alone, without `LADO_HOME`; the server never compares the client's clock with its own.

## 5. Acceptance

See the proposal and the delta; the plan
`docs/superpowers/plans/2026-12-04-agent-api-hook-queue.md` names the test of each
requirement: unit tests of the format, caps, parse, dating, notice, 503 and the print by ids;
integration tests with the fake agent and a real server stopped mid-turn, in both modes; a
live run of all four CLIs; the manual check on macOS and Linux.

## 6. Versions

No CHANGELOG line and no version step of its own (it rides in 0.51.0, already a minor for
the Agent API): the server mode is a switch of the
unreleased 0.51.0, and the default mode does not change for its users. No schema change.
