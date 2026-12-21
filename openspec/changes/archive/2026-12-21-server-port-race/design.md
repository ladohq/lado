## Context

`server_run.bind` (`src/lado/server/run.py`) picks the UI server's port: exactly `--port`,
or the first free one from 8000 to 8020. `_bound` binds with `SO_REUSEADDR` and returns
None on EADDRINUSE; `bind` then calls `sock.listen(128)` unguarded. On Linux two sockets
with `SO_REUSEADDR` both bind one port while neither listens; the second `listen` raises
EADDRINUSE (reproduced, see the proposal).

## Decisions

### D1. EADDRINUSE from `listen` is a busy port, handled in `bind`

`bind` wraps `listen`: on `OSError` with `errno.EADDRINUSE` it closes the socket and goes
on exactly as when `_bound` returns None (next candidate; with an exact port the loop ends
and the existing `port N is busy` error follows). Any other error of `listen` propagates
as today. Kept in `bind`, not in `_bound`: `_busy_locally` uses `_bound` as a probe of
127.0.0.1 and must not listen there, or it would itself look busy to a concurrent start.

### D2. `SO_REUSEADDR` stays

It lets a restarted server take its port back while the old connections are in
TIME_WAIT. The race is handled by reading the kernel's answer at `listen` (option B
rejected in the proposal).

### D3. A unit test is enough, with the order made on purpose

The loser is the server whose `listen` comes after the other's: both bind, the other
listens, then ours listens and gets EADDRINUSE (a socket that is only bound does not stop
ours from listening). The test makes that order deterministic without a second process:
it wraps `server_run._bound` so that, right after `bind`'s own bind of `first`, a plain
socket bound to `first` with `SO_REUSEADDR` starts listening. On Linux the test is red on
`main` (the `listen` raises); on macOS the holder's bind already fails, so the test
skips there (`sys.platform != "linux"`) rather than pass without testing anything. The
port comes from the kernel (`bind(("127.0.0.1", 0))`, then closed and taken again by the
holder with `SO_REUSEADDR`), as the neighbouring tests do, so parallel workers never
share one. No integration test: nothing crosses processes beyond what the kernel does to
two sockets.
