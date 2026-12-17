Task: LAD-398

## Why

In `server` mode the feed shows "LADO server could not be reached from <agent>: its hooks
tried for <n> s, <k> of its events waited in its queue" whenever an agent's event waited in
the launch's queue on disk. Two cases give it while the server was never unreachable:

- **A late answer.** The server took the connection and answered after the hook's budget:
  its database locked for 3 s while Kilo's `tui.silent` hook made its 2 s attempt, or a
  loaded machine. The event waited and was applied later, as it should, but the feed called
  it an outage.
- **A server starting.** A hook that found no server started one (`started lado server
  (pid …)`) and queued its event the same second (`nothing listens at the address;
  queued`): a notification makes one attempt and never retries. The same when another
  process of the agent started it: Kilo's `lado mcp` started the server while the agent's
  `tui.ready` hook found nothing listening yet and queued.

Root cause: only the hook knows why its event was not taken (nothing listening, a server
starting, or no answer in time), and it writes nothing of it into the entry. The server,
reading the queue, adds the notice for any entry (`server/agent_socket._apply_folder`,
`_notice`). And a notification's single attempt (`agent_client._attempts` with
`retry_until=None`) does not wait for a server that is starting, though its 2 s would often
be enough (0.73 s for a warm start in the container).

Options weighed:

- A (taken): the hook writes the cause into each entry it queues (`late`, `starting`,
  `unreachable`; none read as `unreachable`), the notice counts only `unreachable` entries
  and dropped ones; and a hook that finds a server starting tries again within its own
  budget, a notification's 2 s included. Long-term cost: one optional field of the queue's
  entries, read by one server function; no new header, setting, wait or schema. Covers a
  cold start longer than the budget (3.5 s measured on a fresh Linux install), which is
  what a new user meets first.
- B: the server remembers in memory the event ids that reached it live and does not count
  them, and the hook waits for a server starting. Long-term cost: in-memory state lost at a
  restart; a cold start longer than 2 s still gives the false notice.
- C: a longer notification attempt (5 s). Rejected before (the measured numbers change):
  slow stays slow, and every notification to a down server waits longer.

## What Changes

- **A queued entry says why it waits**: `late` (the server took the connection and did not
  answer in time, or answered 503 that it is busy), `starting` (nothing listened while a
  server was starting: started by this process and still running, or the server's lock held
  and LADO not keeping the server down), `unreachable` (everything else, LADO keeping the
  server down included). An entry without it is read as `unreachable`.
- **The feed's "could not be reached" notice counts only `unreachable` entries and dropped
  ones**, its seconds and count measured over them. A late answer or a starting server gives
  no notice and no `server_unreachable` event in `lado log`; `hooks.log` keeps the hook's
  line. An entry of either that waited in the queue over a minute counts all the same (the
  human's condition at the design gate): a server hung or never up is told.
- **A hook that finds a server starting tries again within its own budget**, a
  notification's one attempt of 2 s included; no budget grows. A hook that started the
  server is answered live when the server listens in time.
- **Docs**: docs/design/agent-api.md (the queue's entry, the notice, the client's attempts),
  docs/cli.md (`server_unreachable`), the docstrings of `agent_client`, `agent_queue`,
  `server/agent_socket`; CHANGELOG.md under 0.52.0, Fixed.

## Out of scope

- **A hook whose started server died before it listened** starts no second server in that
  process and queues its event as `unreachable`: the notice is honest there (the server
  went away), and a second start within the throttle is a change of the start's rules.
- **An honest notice of its own for a late answer**: none; the events arrive, and the
  human has nothing to do about it (the human's choice, see design).
- The server's CPU at rest: LAD-400. `server` as the default mode, the notice in the UI, a
  `lado server` hint and the `started by ui` mark: a later change. The supervisor-ended
  notice without a socket (BACKLOG), LAD-407: later.
- Unstable tests (LAD-396, LAD-401, LAD-382, LAD-384, LAD-393, LAD-405): their own tasks.

## Impact

- Code: `src/lado/agent_client.py` (the cause of a queued entry, the retry while a server
  is starting), `src/lado/agent_queue.py` (the optional field), `src/lado/server_start.py`
  (whether a server is starting, if a helper is needed), `src/lado/server/agent_socket.py`
  (the notice counts `unreachable` entries). No provider code: every CLI behaves alike.
- Tests: unit; integration with the fake agent in both modes; live on four CLIs, since the
  hook's path to the server changes; the hook's timing against main; the manual checklist
  on Linux (Kilo, OpenCode), then macOS (Claude Code).
- No schema change, no new option, MCP tool or CLI command: a fix, the patch rule; the line
  goes under the unreleased 0.52.0.
