## Context

`server/run.py` stops the UI server in `_serve`'s `finally`: `keeping.join(KEEP_EVERY +
KEEP_JOIN)`, then `watching.join(agent_socket.CHECK_EVERY)`, after uvicorn's own shutdown
(`app.Server.shutdown`: the Agent API's 503, the container's stop, the event streams'
end, the clones' cancel, then uvicorn's wait for open requests up to `SHUTDOWN_GRACE`).
After `_serve` returns, `asyncio.run` and the interpreter's exit still wait for tasks,
executor workers and non-daemon threads, with no bound. The stoppers (`stop`,
`keep_down`, `stop_starting`) wait `STOP_TIMEOUT = 10.0`, a literal.

## Decisions

### D1. One chain of constants in `server/run.py`

```
SHUTDOWN_GRACE = 1                                  # as now
KEEP_EVERY, KEEP_JOIN = 1.0, 3.0                    # as now
SHUTDOWN_WAITS = SHUTDOWN_GRACE + KEEP_EVERY + KEEP_JOIN       # 5 s: the planned waits
SHUTDOWN_LIMIT = SHUTDOWN_WAITS + 3.0                          # 8 s: the server's own deadline
STOP_TIMEOUT = SHUTDOWN_LIMIT + 4.0                            # 12 s: what stoppers wait
```

Each with a comment saying why its margin is what it is: 3 s for a slow or loaded
machine inside the server's planned steps, 4 s for the forced end itself (the stack dump,
the journal line, the kernel's reaping) and a stopper that polls every 0.05 s on a loaded
machine. The tests that monkeypatch `STOP_TIMEOUT` keep doing so; nothing else in `src/`
names a stop deadline of its own (`self_update`, `uninstall` and `cli` reach it through
`keep_down`, `stop_by_hand`).

### D2. The sessions' threads and the watcher joined against one deadline

In `_serve`'s `finally`, after `stop.set()` and `_keeper.wake()`, one
`deadline = time.monotonic() + KEEP_EVERY + KEEP_JOIN`, and both `keeping` and `watching`
are joined with what is left of it. Both got `stop` at the same moment, so waiting for one
after the other only adds. A unit test holds `agent_socket.CHECK_EVERY <= KEEP_EVERY +
KEEP_JOIN`, so the watcher's check under way still fits (it is what `run.py` imported
`CHECK_EVERY` for). `SHUTDOWN_WAITS` then needs no import of `agent_socket` at module level.

### D3. The deadline is armed at the first stop signal

`app.Server` overrides uvicorn's `handle_exit(sig, frame)` (the handler uvicorn installs
for SIGTERM and SIGINT while it serves) to call an `on_signal` callback before
`super().handle_exit`; `_serve` passes one that arms the deadline once. `run._exit` (the
SIGTERM handler outside uvicorn's run) arms it too. Arming starts a daemon
`threading.Timer(SHUTDOWN_LIMIT, _overran)`; a second signal does not restart it. It is
armed at the signal, not at `Server.shutdown`, because a hang may keep uvicorn's loop from
ever reaching `shutdown`. The container's `stop_for_container` runs inside the same limit
(a few tmux kills; Docker bounds the container's stop anyway).

### D4. The forced end

`_overran()`: writes to `sys.stderr`
`lado: the LADO server did not finish its stop in {SHUTDOWN_LIMIT:g}s; ending it now; its
threads:`, then `faulthandler.dump_traceback(sys.stderr, all_threads=True)`, flushes;
records `telemetry.record("server:stop", <a LadoError with that first line>)` only when
`state.home_path()` is a directory (the server's exit must not make a `LADO_HOME` an
uninstall deleted: the requirement "A server's exit writes nothing under LADO_HOME");
removes `server.json` (`missing_ok`), as the ordinary end does, so a reader does not
take a dying server for a live one; then `os._exit(1)`. Each step is guarded so that a
failure of one never keeps `os._exit` from running. What an `os._exit` cuts is what a
`kill -9` cuts, which LADO already survives: SQLite in WAL mode rolls back an unfinished
transaction, the server's lock and the sessions' locks are file locks the kernel frees,
the Agent API's socket is removed by the next one who finds the lock free (`running`,
`serve`), and an Agent API request under way is retried by its client.

### D5. Exit status 1 on a forced end

A stop that had to be forced is not a clean end; status 1 tells a foreground `lado server`
run by hand or by a service manager. No stopper reads it.

### D6. Silent for the stoppers

The stoppers learn nothing of a forced end and print nothing (the human's choice): the
server's log and the error journal name it; `lado bug-report` carries the journal.

### D7. LAD-413's test measures the stream's end

`test_the_server_stops_with_a_stream_open` takes the time from just before
`server_run.stop()` to `stream.closed` being set (the client thread's view of the
response's end), and asserts it under `SHUTDOWN_GRACE * 0.8`; `stop()` must still return
the server's info, and `stream.error` stay None. The regression it guards (a stream that
holds the stop until uvicorn's grace runs out) ends the stream at ≥ 1 s, so it stays red;
an ordinary run ends it in milliseconds, far from the threshold, whatever the process's
exit costs. Seen red first by making the hub's `close` a no-op in a local, uncommitted
edit.

### D8. A hang the tests can cause

`tests/integration/fake_provider.py`'s `lado` entry (the tests' `lado server`, through
`server_command`) starts, when `LADO_TEST_HANG_AT_EXIT=1` is in its environment, a
non-daemon thread that sleeps forever: exactly the kind of hang that keeps the interpreter
from exiting. Test code only; nothing in `src/` reads the variable. The integration test
starts a server with it (marker `own_server`), stops it with `server_run.stop()`, and
checks the requirement "A server's stop has a deadline of its own" in both modes. On
`main` it is red: `stop()` raises `did not end in 10s`.

### D9. The tests' teardown says more

`agent_helpers.take_down`, when `keep_down` raises, puts the last 40 lines of
`LADO_HOME/server.log` (when it exists) into its `pytest.fail` text. The integration
conftest's teardown, after `held_down()`, warns (`warnings.warn`, shown in the run's
summary, not a failure) when `server.log` holds the forced-end line, naming the test: a
hang stays visible in CI without turning it red, and its stacks are in the warning's
text.

## Test layers

| Rule | Layer | Test |
|---|---|---|
| D1 chain, D2 bound | unit | `tests/test_server_run.py`: `SHUTDOWN_LIMIT >= SHUTDOWN_WAITS + 3`, `STOP_TIMEOUT >= SHUTDOWN_LIMIT + 4`, `agent_socket.CHECK_EVERY <= KEEP_EVERY + KEEP_JOIN` |
| D3 armed once | unit | `tests/test_server_run.py`: two signals start one timer; `app.Server.handle_exit` calls `on_signal` |
| D4 forced end | unit | `_overran` with `os._exit` monkeypatched: the line and a stack on stderr, `server:stop` in the journal, `server.json` gone; no journal line and no `LADO_HOME` made when it is gone; a failing step still reaches `os._exit` |
| D4 + D8 in a real process | integration, both modes | `tests/integration/test_server_process.py`: a hung server ends within `SHUTDOWN_LIMIT + 2` s, `stop()` returns, `server.log` and the journal as the spec says, a next server starts; an ordinary stop has exit 0 and no line |
| D7 | integration, both modes | `tests/integration/test_event_stream.py::test_the_server_stops_with_a_stream_open` |
| regression | integration | the changed integration files in both modes; CI runs the rest |
