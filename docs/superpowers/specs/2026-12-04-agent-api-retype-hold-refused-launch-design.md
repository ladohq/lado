# No retyping after an outage, and no message for a refused launch: design

Task: LAD-372. Change: `openspec/changes/agent-api-retype-hold-refused-launch/` (its
proposal, the delta of `agent-api`, and `design.md` with decisions D1–D11). This document
puts them together for a reader new to the work.

## 1. The problem

LADO types a message into an agent's window and waits for the agent's prompt-submit hook
to confirm it. With no hook after 15 s and the agent busy, the sweep types it again (up to
four attempts, 15, 30 and 60 s apart), then fails it and tells the sender.

| What the human sees | Why |
|---|---|
| In `server` mode, a message (and the answer to it) typed twice after `lado server` was down for more than 15 s | the confirmation waits in the hook's queue on disk; the session loop, a process of its own, sees no hook and types again before the server reads the queue |
| After the server's start, a message typed again although the agent took it | the hook is still in its 10 s of retries, or its entry is not read yet |
| With LADO's agent key removed or unreadable, every message typed into an agent up to four times; the cause only in `hooks.log`; a journal line per request | every hook is refused, so nothing is ever confirmed, and nothing tells delivery that the launch is deaf |

## 2. What is built

```
sweep (session loop, lado mcp, CLI, UI server, hooks)
  _sweep_sent ─► state.sweep ─► _plan(agent, sent, now, delays, output_waits, hold_until)
                                   │
       hold_until (D1, D2):        │  retype / fail only when now ≥ max(sent_at, hold_until) + delay
         default-mode launch → None
         server-mode launch (its queue folder exists):
           no server running                → +inf   (held)
           seen_at < server.json "started"  → started + 60
           else                             → None   (a request since: "a hook ran" rules)

hook refused (one process: agent_api._refusal; server: agent_socket, live or queued)
  "unknown key" and the token's key id == <config folder>/token-key and current launch
  version 409 and the token valid for the current launch (server only)
        │
        ▼
  agent_api.mark_refused (D3, D5), once per launch, one transaction:
     event hooks_refused (the feed's notice), agent waiting, pending + sent → failed
  after the commit: each sender told ("message #n to w1 not delivered: …")
  later: hand_over / sweep take nothing; post() fails at once with the reason (D6)
```

## 3. Options and their long-term cost

**Where the hold lives.** (a, taken) in `_plan`, fed by `server.json`'s `started` and the
launch's queue folder: no new state; it covers the server's absence, which no writer can.
(b) a hold per agent in `lado.db`, written at the server's start: a schema change, blind to
the outage itself. (c) after the start only: the Mac duplicate stays.

**The refused mark.** (a, taken) an event of the agent, which is the notice too, valid until
its next `spawned` event. (b) a column: a schema bump for the same fact. (c) a marker file:
a second store of agent state, read inside the sweep's transaction.

**Telling a key gone from a forged id.** (a, taken) the key id per launch in its config
folder. (b) "no readable key at all": undone by the next key LADO makes. (c) a list of
every key id in `lado.db`: a schema change and a database write from the key's maker.

**The dating window of a queued batch** (D7). (a, taken, the human decides at `design_ok`)
leave it, pin the boundary with a test. (b) the hook's start on the client's clock as a
header of every hook request, compared with the queued entries: a protocol change, about
half a day. (c) a locked sequence file: a lock on every hook.

## 4. Against the roadmap and the principles

- **The sessions' passes move into the server** (a later stage): the hold's input then
  comes from the server's memory instead of `server.json`; `_plan`'s argument stays.
- **The server's start on demand** (a later stage) ends the "held while down" state sooner;
  nothing here changes for it.
- **Key rotation** (a later stage): a rotated key keeps its old file until the launches
  using it end, so its refusals never reach this mark; its own spec says so.
- **Neutral core.** Nothing here reads a CLI's detail: the hold and the mark work on
  LADO's own events; every provider, Claude Code, Codex, Kilo and OpenCode alike.
- **One source of truth.** The mode is the queue folder's existence, the start is
  `server.json`, the mark is the event; nothing is copied.
- **No silent drops.** A refused launch's messages fail loudly to their senders, with one
  notice and one journal line.
- **Only what is used.** One field in `server.json`, one event kind, one small file per
  launch.

## 5. Tests by layer

| Requirement / rule | Layer | Test |
|---|---|---|
| `_plan`'s hold, the base after it, requeue not held | unit | `tests/test_runtime.py` |
| `hold_until` from `server.json` and the queue folder | unit | `tests/test_runtime.py` |
| `started` in `server.json` | unit | `tests/test_server_run.py` (or the file that tests `serve`'s record) |
| The prototype's duplicate; sent while the server is down; the agent never got it; the default mode | integration, fake agent | `tests/integration/test_server_outage.py` (server mode; the default-mode one in both) |
| Key gone vs forged vs earlier launch; version 409; queued entry | unit + integration | `tests/test_agent_token.py`, `tests/test_agent_socket.py`, `tests/test_hook_halves.py`; `tests/integration/test_refused_launch.py` (new), both modes |
| Marked launch: messages failed, senders told, later sends fail, status `waiting`, one journal line | unit + integration | `tests/test_runtime.py`, `tests/test_state.py`; the new integration file |
| `/errors` not in the statistics | unit | `tests/test_telemetry.py`, `tests/test_agent_socket.py` |
| The dating boundary (D7) | unit | `tests/test_agent_socket.py` |
| Regression | all | `make test`, the integration suite in both modes (CI), a live run of the four CLIs |

## 6. Versions and docs

A patch: a fix with no schema, MCP or CLI change (0.51.0 is already unreleased as a minor).
CHANGELOG `### Fixed`, the human's wording. Docs: `docs/design/agent-api.md`,
`docs/design/agents.md`, `docs/design/modules.md`, `docs/cli.md` (`lado log`'s new event,
`server.json`'s `started`).
