Task: LAD-400

## Why

In `server` mode `lado server` spends more CPU at rest than earlier figures, and the more
sessions run, the faster it grows: 0.32 / 0.58 / 2.98 CPU seconds a minute with 0, 1 and 5
sessions in LADO's container, 0.44 / 1.04 / 4.48 on a slower Linux machine (5.42 with
OpenCode), 0.80 / 1.48 / 5.34 on a Mac (Apple M2), against 2.44 with five sessions measured
once before in the container. Once `server` becomes the default mode, every user runs this
server all the time.

What the server does at rest, by a sampling profile (py-spy, 100 Hz, 40 s) of a server with
five idle sessions of one agent each in LADO's container, the samples in a wait left out:

| Part | Share of the busy samples |
|---|---|
| the sessions' passes (`loop.passes` in the keeper's threads, every 2 s) | 94 % |
| … of them opening and closing `lado.db` connections (`state.connect`, `state._open`) | 90 % of all |
| … of them the four checks' own work, tmux's `list-windows` included | under 4 % |
| the keeper's look at the sessions (every 1 s) | 2 % |
| the event loop of the UI server (uvicorn's tick) | 4 % |
| the Agent API socket's check and the hooks' queues (every 2 s) | under 1 % |

Root cause: every `state` call opens a new SQLite connection and closes it, and the first
statement of a new connection reads and parses the whole schema of `lado.db` (23 tables,
39 triggers, 21 indexes). One pass of one session makes about eight such calls (the
session's row twice, its agents' list four times, the sweep's reads and writes), so a pass
costs 3.6 ms of CPU in the container; with one connection kept for the pass's thread it
costs 0.34 ms. A prototype that keeps the connection gave 0.23 s a minute with one session
and 0.67 with five, against 0.50 and 2.26 (4.47 with the machine loaded) of `main` on the
same machine.

Options weighed:

- A (taken): the thread of a session's passes keeps one connection to `lado.db` for as long
  as its passes run, and the keeper's look keeps one for its loop. Long-term cost: one
  context manager in `state` with three rules (no transaction and no read snapshot left
  between calls, a new connection when `lado.db` is replaced or gone), used by two callers.
  The gain covers the default mode's `lado loop` too, which runs the same passes.
- B: fewer `state` calls per pass (one list of agents shared by the four checks). Long-term
  cost: four checks' signatures change; about half the calls go, and each still parses the
  schema: two times cheaper at best.
- C: passes only when something changed, or a longer interval for an idle session.
  Long-term cost: the retries, the start's silence and the window check are timed by the
  pass, so their timing and the delivery's latency would change; a new model of the loop.
  Rejected: the behaviour must stay as it is.
- D: one kept connection per thread in the whole server, the request handlers included.
  Long-term cost: the hooks' and tools' path changes, which needs a live run on four CLIs;
  no measured need for it now. Left for later.

## What Changes

- **A session's passes keep one connection to `lado.db`** while they run, in `lado server`'s
  thread of a session and in `lado loop` alike; the keeper's look keeps one for its loop.
  Each call still sees what other processes wrote, a connection is never left in a
  transaction or holding a read snapshot between calls, a database of another schema still
  ends the passes, and a deleted or replaced `lado.db` is never written through the old
  file.
- **Nothing else of the passes changes**: their interval, their checks and their order,
  the delivery and its retries, the notices and the window check.
- **A regression test**: the passes open at most one connection per thread over many passes
  without events (red on `main`: about eight a pass).
- **The numbers**: the CPU at rest with 0, 1 and 5 sessions measured again on `main` and on
  the branch in LADO's container, on the slower Linux machine (Kilo, OpenCode) and on the
  Mac (Claude Code), the same way, and written in docs/design/agent-api.md ("The numbers,
  measured").
- **Docs**: docs/design/agent-api.md, docs/design/agents.md (the session loop), the
  docstrings of `state`, `loop` and `server/run`; CHANGELOG.md under 0.52.0, Fixed.

## Out of scope

- **The server's CPU with no session** (0.31 s a minute in the container): mostly the UI
  server's event loop tick and the keeper's look; it does not grow with sessions.
- **Fewer calls per pass, passes on change only, a longer interval** (options B, C): not
  needed for the bar, and C changes behaviour.
- **A kept connection for the Agent API's and the UI's requests** (option D): another path,
  with a live run of its own; no measured need now.
- **`server` as the default mode, the server's cold start, `server.log` marks, a `lado
  server` hint**: a later change. **`list_models` on a slow machine**: LAD-399. **Removing
  the old path and `lado loop`**: later.
- **Unstable tests** (LAD-396, LAD-401, LAD-382, LAD-384, LAD-393, LAD-405,
  `test_no_tmux_is_told_as_its_reason`): their own tasks.

## Impact

- Code: `src/lado/state.py` (the kept connection), `src/lado/loop.py` (`passes` keeps it),
  `src/lado/server/run.py` (the keeper's look keeps it). No provider code, no hook or
  `lado mcp` path, no Agent API change: every CLI behaves alike.
- Tests: unit (the connections a pass opens, the kept connection's rules with real SQLite
  files); the integration suite in both modes as the regression; no live run, since nothing
  between LADO and an agent CLI changes.
- No schema change, no new option, MCP tool or CLI command: a fix, the patch rule; the
  line goes under the unreleased 0.52.0.
