Task: LAD-425

## Why

A new `lado server` can exit at its start with `lado: a LADO server already runs; to stop
it: lado server stop` although no server runs for its `LADO_HOME`. Whoever waits for it
then waits in vain: `lado ui`, `lado start` and `lado attach` end with `the LADO server
ended as it started` (or `did not come up in 15s` when they did not start it themselves),
and an agent's hook that started it finds no server for its whole budget.

Symptom: CI, integration (3.10, inprocess, 2), run 50836079891 attempt 1, setup of
`tests/integration/test_server_process.py::test_an_agent_the_server_started_keeps_the_users_umask`:
the fixture `lado_server` started `lado server --port 0` and waited for it
(`server_run.wait_ready()`); the server printed `lado: a LADO server already runs; to stop
it: lado server stop` and ended, and the fixture's wait then found no server for 15 s:
nothing else held the lock. Green on rerun.

Cause, confirmed: a starting server tries to take `LADO_HOME/server.lock` for
`server_run.LOCK_WAIT` (0.1 s, polled every `wait / 10`) and takes a lock still held after
that as the lock of a running server. But every check of the lock holds it too, for the
check's span: `server_run.running()` and `_held()` (exclusive), `server_start.held()`
(exclusive) and `starting()` / `kept_down()` (shared). Here the checker was the waiting
fixture itself: `wait_ready()` calls `running()` every 0.1 s, and `running()` holds the lock
while it looks for a `server.json` and a dead socket. `lado ui`'s own `wait_ready`, an
agent's hook (`agent_client`, `held` and `starting` on each attempt) and `lado server stop`
check it the same way. LAD-424 assumed a check holds the lock "for microseconds, so it can
never fill 0.1 s"; measured, that is not so under load:

- `running()`'s span on Linux, 16 CPUs, 48 busy loops and 4 `dd … conv=fsync` writers, six
  checkers polling as `wait_ready` does for 60 s each (3533 checks): median 0.1 ms, p99
  0.9-2.7 ms, maximum 10-49 ms per checker. A CI runner (2-4 shared vCPUs, the tests'
  own processes, I/O and the hypervisor's steal) stretches the tail past 0.1 s; one such
  check, or two that meet the server's few tries when the server's own sleeps run late,
  turns the start away.
- The rule is timing-based by design (flock can be tested only by taking it); what is wrong
  is its margin: a running server holds the lock for its whole life, a check for
  milliseconds, so the wait must outlast the slowest check, not the typical one.

The same loss reaches users: `lado ui` on a busy machine polls the lock while its server
starts, and a lost start ends it with `the LADO server ended as it started: lado: a LADO
server already runs` (the line `wait_ready` takes from `server.log` is empty for a
background start, which exits 0 quietly, so the user sees only "ended as it started").

The BACKLOG entry "Flaky integration tests in server mode: the test's `lado server` does
not come up in 15 s (P2)" is taken over by this task: under its deliberate load (32 busy
loops on 16 CPUs), reproduced with the fixture's own wait of 15 s and a probe that names
the lock's holders when a start gives up: 3 of 30 starts did not come up, each without a
single line of output in the 15 s (no start line yet), a slow start of an overloaded
machine, not a defect; none lost its lock there (60 starts more with a wait of 8 s: 9
slow, none lost).
The entry goes; a fixture wait for an artificial overload is not wanted (Out of scope).

Options weighed:

- A (taken): a starting server tries for its lock up to `LOCK_WAIT` = 2 s, every 10 ms
  (`LOCK_POLL`), before it takes the lock as a server's. 2 s is forty times the slowest
  check measured; a real server never lets go, so the wait only delays the refusal of a
  second `lado server` typed by hand while one runs (2 s instead of 0.1 s) and the quiet
  exit of a background start that lost to another (nobody waits on it: `wait_ready` waits
  for the winner either way). Long-term cost: one constant and the poll; nothing new on
  disk, no new lock protocol, every check stays as it is.
- B: checks mark themselves with a second lock (`server.check`), and a starting server
  that finds `server.lock` held waits only while a check holds the marker. Rejected: no
  timing, but every one of the six check sites must take the marker, and a check added
  later without it brings the loss back silently (one source of truth broken across two
  files).
- C: a starting server waits while the lock is held and no `server.json` of a live server
  is there. Rejected: `server.json` of a server that died stays until a check removes it
  under the lock, so a check that meets it turns the start away as before; and `lado
  update` / `lado uninstall`, which hold the lock with no `server.json`, would make every
  start wait out the whole ceiling.

## What Changes

- One wait for every start of the server, in `server_start.py` (the light module both
  sides import): `LOCK_WAIT = 2.0` and the existing `LOCK_POLL = 0.01`. A starting server
  (`server/run.serve`, its `take_lock` polling every `LOCK_POLL`, not `wait / 10`, which
  would be 0.2 s) and a forced start (`server_start.start(force=True)`, which waited
  `FORCED_WAIT`, 0.5 s) both use it; `server_run.LOCK_WAIT` and `FORCED_WAIT` go. At
  design_ok the human asked for this: a forced start must wait at least as long as the
  server it starts, else a check the server would wait out still makes the forced start
  start nothing. The constant's comment and `serve`'s docstring say a check holds the lock
  for milliseconds, a server for its life.
- Tests, red first: unit tests in `tests/test_server_run.py` with real `flock` (another
  descriptor holds the lock exclusive and a timer lets it go after 0.3 s): `take_lock`
  with `LOCK_WAIT` takes it; `serve` by hand and started in the background both go on to
  serve (`_serve` replaced by a recorder). The tests with the lock held throughout keep
  their refusal and quiet exit, with `LOCK_WAIT` patched short. In
  `tests/test_server_start.py` a forced start waits out a check that holds the lock 0.8 s
  (past the old 0.5 s). An integration test in `tests/integration/test_server_process.py`:
  a helper process holds `server.lock` for 1.5 s from the spawn of `lado server --port 0`
  (past the server's imports, 0.7-1 s, so that the hold meets its first try), and the
  server comes up.
- BACKLOG.md: the entry "Flaky integration tests in server mode: the test's `lado server`
  does not come up in 15 s (P2)" removed.
- Docs: `docs/design/modules.md` (`server/run.py`: the start's lock wait;
  `server_start.py`: the forced start's), `docs/design/agent-api.md` (The start on demand:
  one wait for a server's own lock and a forced start),
  `docs/cli.md` (`lado server` while one runs is refused within 2 s), CHANGELOG.md (Fixed).

What the user sees: on a busy machine `lado ui`, `lado start` and `lado attach` no longer
fail now and then with "the LADO server ended as it started", nor do agents' hooks find no
server, because the new server took a moment's check of its lock for a running server. A
second `lado server` typed while one runs is refused after up to 2 s instead of at once.

## Scope

- `src/lado/server_start.py` (`LOCK_WAIT`, `LOCK_POLL`, `FORCED_WAIT` gone, `start`),
  `src/lado/server/run.py` (`take_lock`, `serve`'s docstring).
- Tests: `tests/test_server_run.py`, `tests/test_server_start.py`,
  `tests/integration/test_server_process.py`; the tests that bounded a single try by
  `FORCED_WAIT / 2` (`tests/test_loop.py`, `tests/test_cli.py`) bound it by
  `LOCK_WAIT / 2`, and those that hold the lock throughout (`tests/test_server.py`,
  `tests/test_server_start.py`) patch `LOCK_WAIT` short.
- Docs: `docs/design/modules.md`, `docs/design/agent-api.md`, `docs/cli.md`, CHANGELOG.md;
  BACKLOG.md (the entry taken over).

## Out of scope

- `loop.LOCK_WAIT` (0.1 s, the session loop's lock) and `self_update.LOCK_WAIT`: the same
  pattern, but no failure seen; the session loop of `server`-mode sessions runs in the
  server, and `lado loop` goes with `inprocess` mode (ROADMAP). Named for the review's
  "Found on the way", not changed here.
- Options B and C: see Why.
- A longer or own wait in the tests' fixture for a deliberately overloaded machine (the
  BACKLOG entry's wish): a slow start under 32 busy loops on 16 CPUs is the machine, not
  LADO; CI never showed it.
- The fixture's `wait_ready()` waiting 15 s after its server has already ended: it hid the
  cause for 15 s but reported it (the server's output); a faster failure is no fix.

## Impact

- Version: patch (a fix; no CLI option, MCP tool or schema change).
- Providers: none; the server's start is provider-neutral (the same for Claude Code, Codex,
  Kilo and OpenCode, whose hooks only start it).
- Live tests: not needed.
- Specs: `server-stop` gets a requirement on the server's own wait for its lock, and its
  requirement on LADO's forced start (LAD-424) waits the same 2 s instead of 0.5 s.
- What else waits longer: a forced start that finds a server really starting, or
  `lado update` keeping it down, gives up after 2 s instead of 0.5 s; `lado attach` and
  `lado start` ask `running()` first, so a running server costs them no wait (LAD-424).
