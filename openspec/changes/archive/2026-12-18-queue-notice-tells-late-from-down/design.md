## Context

In `server` mode a hook's client (`agent_client`) sends its event to `lado server` over the
Agent API's socket within its class's budget (`_hook_budget`: a notification one attempt
of 2 s, `_one_attempt`; one that needs an answer retries for 10 s). What the server did not
take (`Unreachable`, `NoAnswer`) goes to the launch's queue on disk (`_call_hook` →
`_queue` → `agent_queue.write`), with a `hooks.log` line from `_outcome`. The first attempt
that finds nothing listening asks `server_start.start` for the server, once per process
(`_not_listening` → `_ask_for_server`); a start while the server's lock is held or within
the 10 s throttle starts nothing. The server reads each launch's queue
(`server/agent_socket._read_launch` → `_apply_folder`), applies the entries oldest first and
then adds the feed's `server_unreachable` notice (`_notice`) for every batch it applied,
whatever made the entries wait. The reader is strict: an unknown field refuses the entry
(`agent_queue._COMMON`, `_KINDS`).

## Decisions

### D1. The cause of a queued entry is the last attempt's outcome

`_call_hook` hands `_queue` the cause of the outcome that ended the call:

| Outcome | Cause |
|---|---|
| `NoAnswer` (the request went out, no answer in time) | `late` |
| `Unreachable` from a 503 other than `server stopping` (`event not processed`, `event in progress`) | `late` |
| a connect that timed out (`the connection timed out`: something holds the socket, its backlog full) | `late` |
| `NotListening` while a server is starting (D3) | `starting` |
| `NotListening` otherwise, `KeptDown`, `NoServer`, 503 `server stopping`, a connection that ended before the answer, `no time left in the hook` | `unreachable` |

Why the last attempt: a call that found nothing listening and then got no answer in time met
a server that came up and was slow; the server was there when the hook gave up. `no time
left in the hook` takes the cause of the attempt before it when there was one, else
`unreachable`. The `hooks.log` line's end says it: `; queued (late)`, `; queued
(starting)`, `; queued` for `unreachable`, so the existing lines of an outage read as
before.

### D2. One optional field of the entry, the format unchanged

`cause` is a string of the three words, optional in every kind (event, printed, error);
`agent_queue` checks it when present and refuses another value, as any field of the wrong
type. A missing `cause` is `unreachable`: an entry an earlier LADO wrote keeps its notice.
`FORMAT` stays 1. An earlier server refuses an entry with the field; that happens only on a
way back to an earlier release, which stops the sessions first, and a resumed launch's
server removes the earlier launch's queue unread, so no entry meets an earlier server in
practice. No header or route of the Agent API changes.

### D3. A server is starting while its lock is held or this process's server runs

`server_start.starting(folder) -> bool`: the server's lock (`server.lock`) is held and
LADO does not keep the server down (`kept_down`), read with a shared lock as `_locked`
does, never taking the exclusive one and never making the file. In `agent_client`: a
`NotListening` is `starting` when `_ask_for_server` started a server in this process and
that pid still runs (`os.kill(pid, 0)`), or when `server_start.starting` says so for the
process's LADO_HOME. A client without LADO_HOME (an agent in a container) cannot tell and
reads it as `unreachable`, as now. The throttle's stamp alone is no sign of a start: a
server that died before it came up leaves it for 10 s.

### D4. A hook tries again while a server is starting, within its own budget

`_attempts` retries a `NotListening` that D3 calls `starting` even for a budget of one
attempt (`retry_until` None), with the same backoff (0.1 s doubling to 1 s), until the
budget's `end` less `NO_TIME`. No budget grows: a notification still ends within 2 s (or
its CLI's limit less the reserves), a hook that needs an answer within its 10 s. The stop
hook, which starts no server, retries too when another process's server is starting,
within the same budget. The front of `lado mcp` already retries for 10 s and is unchanged.

### D5. The notice counts only `unreachable` entries and dropped ones

`_apply_folder` applies every entry as now. The spans it hands `_notice` are those of the
applied entries whose cause is `unreachable` (missing included) and of the dropped ones;
with none of them, no notice, and `_noticed` is not moved, so a later outage's notice is
not swallowed as "the same outage". The notice's text, its `n` and `k` are unchanged, counted
over those entries. A late answer or a server starting gives no `server_unreachable` event
in the feed or in `lado log`.

The human's condition at the design gate (2026-12-17): an entry of the cause `late` or
`starting` that waited in the queue longer than a minute counts too, so a short load stays
quiet and a server hung or never up does not. "Waited" is the server's `time.time()` at the
read less the entry's `written` (`agent_socket.WAITED_LONG`, 60 s, `_told`): the one
comparison of the client's clock with the server's, both the same machine's clock; a
client whose clock is off by more misjudges this alone, never the batch's dating.

### D6. A late answer gets no notice of its own

The human's choice (2026-12-17): nothing in the feed for `late`. Its events arrive, the
human has nothing to do about it, and a notice at every short load would be noise;
`hooks.log` keeps the hook's line. No text the user sees is added.

### D7. The test layers

- Unit (`tests/test_agent_client.py`, `tests/test_agent_queue.py`,
  `tests/test_agent_socket.py` or the file that tests the queue's reader): each row of D1's
  table; D3 with a held lock, a kept-down server, a dead started pid; D4's retry within a
  notification's 2 s and its end at the budget; the optional field read and refused; D5's
  batches (late only, starting only, mixed, an old entry, dropped).
- Integration with the fake agent (`-m integration`, both modes where the case runs in
  `server` mode only it is marked so), the negative tests red first on main:
  1. the server's database locked for 3 s (an exclusive transaction on `lado.db`, the way of
     the container check of the measured numbers) while a notification hook makes its
     attempt: the event is applied once, no `server_unreachable` event (red on main);
  2. the server stopped, a notification hook starts it: the event is answered live,
     nothing is queued, no notice (red on main);
  3. another process holds the server's lock as a starting server and opens the socket
     1 s later: the hook is answered live (red on main);
  4. nothing listens and no server can start (the start throttled, the lock free): the
     notice is there with its text (green on main and on the branch, the regression).
- The hook's timing: median of 20 successful runs against main in both modes; a slowdown
  over 10 % stops the build.
- Live on four CLIs (`make test-live-local`), OpenRouter's balance checked first; the
  manual checklist on Linux (Kilo, OpenCode), then macOS (Claude Code).

### D8. A patch

No schema change, MCP tool, CLI command or option: a fix under 0.52.0's Fixed, one line.

## Risks

- A server that is starting for good (stuck before it listens with its lock held) gives
  hooks `starting` until their budgets end: their events wait without a notice until they
  are read a minute or more after their write (D5), or the server dies and the next hooks
  find nothing listening.
- A `late` that is really a hung server: its hooks' events wait without a notice until the
  server answers or dies; read over a minute after their write, they are noticed (D5).
- The server's lock alone is held by a running server too: a running server whose socket
  is gone (a cleaner of `/tmp`; its check makes it again within 2 s) reads as starting, and
  so does the integration tests' `server_down` (`agent_helpers.take_down`), which holds that
  lock alone. Two existing tests now expect `queued (starting)` and no notice there.
