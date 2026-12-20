Task: LAD-416

## Why

`lado update`, `lado server stop`, `lado uninstall` and the tests' teardown stop the UI
server with SIGTERM and wait `STOP_TIMEOUT` (10 s) for its process to end; past that they
refuse: `the LADO server (pid <n>) did not end in 10s`. Two flakes come from this stop:

- LAD-416: on main (run 50649675673, `integration (3.10, server, 5)`, tests run with
  `-n0`, so no load), the teardown of
  `test_update_to_an_older_schema_restores_the_migrations_copy_and_the_old_lado_sees_its_session`
  got that refusal. The server (started on demand by an agent's hook) did not end at all:
  16 s after the refusal, 26 s after SIGTERM, the run's leftover check still found its
  process and killed it. A rerun passed.
- LAD-413: `test_event_stream.py::test_the_server_stops_with_a_stream_open` measures the
  whole stop, process exit included, against 0.8 s (`SHUTDOWN_GRACE * 0.8`) and took
  0.80–0.95 s five times in two weeks.

A user meets the first as a refused `lado update` or `lado server stop` (nothing lost, the
command says to run `lado server stop --force` or try again).

Root causes:

- Nothing bounds the server's own stop. Its planned waits are bounded (open UI requests
  `SHUTDOWN_GRACE` 1 s, the sessions' passes `KEEP_EVERY + KEEP_JOIN` 4 s, the socket's
  watcher `agent_socket.CHECK_EVERY` 2 s, one after another: 7 s), but the rest of the
  stop is not: uvicorn's cancelled tasks and lifespan, `asyncio.run`'s end, which waits for
  every task and the default executor, and the interpreter's exit, which joins every
  non-daemon thread (a `ThreadPoolExecutor`'s workers among them). One of these hung in
  LAD-416; the logs CI keeps hold no `server.log`, so which one is not known.
- The stoppers' 10 s and the server's 7 s are two numbers set apart, with 3 s between
  them and no rule that keeps a margin when either changes.
- LAD-413's test times what it does not mean to check: the promise is that an open event
  stream ends at once and does not hold the stop for `SHUTDOWN_GRACE`, yet the time it
  takes includes the sessions' join, the watcher and the process's exit.

Options weighed (the human chose A):

- A (taken): the server bounds its own stop. From its stop signal it allows itself
  `SHUTDOWN_LIMIT`, its planned waits plus a margin; past it, it writes what each thread
  is doing to `server.log` and the error journal and ends its process at once. The
  stoppers wait `STOP_TIMEOUT`, derived from `SHUTDOWN_LIMIT` with a margin of its own.
  The planned waits are cut from 7 s to 5 s by joining the sessions' threads and the
  watcher against one deadline. Long-term cost: one timer thread per stop and a forced
  exit path to keep correct; any hang of a later change is bounded and named in the log.
- B: only raise `STOP_TIMEOUT` (20–30 s). Rejected: a hung stop still refuses, later.
- C: only dump the threads on overrun and fix the hang in a later task. Rejected: the
  flake and the refused `lado update` stay until then.

## What Changes

- The server's stop has a deadline of its own, `SHUTDOWN_LIMIT` (8 s), counted from its
  first stop signal (SIGTERM or SIGINT). Past it, the server writes one line and the
  stacks of all its threads to its stderr (`server.log` for a server in the background),
  records `server:stop` in the error journal, and ends its process with exit status 1.
- The sessions' threads and the socket's watcher are joined against one deadline,
  `KEEP_EVERY + KEEP_JOIN` (4 s): the planned waits become `SHUTDOWN_GRACE` +
  `KEEP_EVERY + KEEP_JOIN` = 5 s (`SHUTDOWN_WAITS`).
- `STOP_TIMEOUT` = `SHUTDOWN_LIMIT` + 4 s = 12 s, computed in `server/run.py` from the
  constants above, the one place every stopper (`stop`, `keep_down`, `stop_starting`, so
  `lado server stop`, `lado update`, `lado uninstall`, `lado ui`'s restart and the tests)
  takes it from.
- `test_the_server_stops_with_a_stream_open` measures the time from the stop to the
  stream's end, which must stay under `SHUTDOWN_GRACE * 0.8`.
- The tests' teardown that cannot stop a server shows the end of `server.log` in its
  failure, and warns when a server of the test had to end itself.

What the user sees: an ordinary stop is as fast as before (under a second). A stop that
hangs no longer makes `lado update` or `lado server stop` refuse: the command waits up to
about 8 s and goes on. The command says nothing about it (the human's choice); `server.log`
and the error journal (so `lado bug-report`) name the hang.

## Scope

- `src/lado/server/run.py`: the constants, the deadline's timer, the joint join.
- `src/lado/server/app.py`: `Server` arms the deadline at the stop signal.
- Tests: unit, integration in both modes (a server whose stop hangs), LAD-413's test.
- Docs: `docs/cli.md` (what a stop waits for), `docs/design/modules.md` (`server/run.py`),
  CHANGELOG.md (Fixed).

## Out of scope

- Finding and fixing the hang itself: the logs CI keeps do not show it; the stacks this
  change writes will. A later task, from the first overrun seen.
- A warning in the stoppers' output after a forced end (the human chose a silent stop): it
  would need a mark the server leaves for the command, and the human can do nothing about
  it.
- The container's stop (`stop_for_container`) gets no deadline of its own: it runs inside
  the same `SHUTDOWN_LIMIT`, and Docker bounds the container's stop anyway.
- An Agent API request under way: as before, not waited for; its client retries it on the
  next server.
- The other flakes of the review (LAD-384, LAD-382, …): their own tasks.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change).
- Providers: none; the server's stop is provider-neutral.
- Live tests: not needed; nothing changes in how LADO talks to agent CLIs.
