## Context

The code at `601605b6` (main after the core's refusal reasons):

- `loop.run(session, interval)` is `lado loop <session>`: it returns at once when
  LADO_HOME holds no `lado.db`; takes `LADO_HOME/loop/<session>.lock` (`take_lock`, `flock`
  exclusive, non-blocking, retried for `LOCK_WAIT`), else exits; then, inside
  `state.home_not_made()` (a process-wide flag), every `interval` s: `why_stop`, then
  `runtime.check_windows`, `check_starts`, `check_turns`, `sweep`; ends on a stop reason,
  `state.SchemaError`, `tmux_gone`, or a deleted home; errors through `RepeatedErrors`
  (`loop.log`, the journal as `where="loop"`); kicks the statistics sender every
  `telemetry.KICK_EVERY`.
- `loop.start` `Popen`s `lado loop` detached; `loop.ensure` starts one when `running()` is
  false. Callers: `runtime.start_session` (after the launch, also from the supervisor's
  `lado mcp`), its already-running branch, `lado attach`; `resume_at_start` goes through
  `start_session`. `runtime.session_status` is `LOOP_DOWN` when the lock is free;
  `stop_session`, `stop_all`, `_kill_for_migration`, `self_update` and `uninstall` wait for
  the lock to be let go (`loop.wait_stopped`).
- `loop.INTERVAL`, `runtime.RETRY_DELAYS`, `HOOK_OUTPUT_WAIT`, `HOOK_OUTPUT_BACKSTOP`,
  `RESUME_DELAYS`, `START_HOLD` are read from the environment at import; only the tests
  set them (`tests/integration/conftest.py`), and unit tests monkeypatch the module
  attributes.
- `runtime.start_session` records `sessions.environment = {LADO_TMUX_SOCKET: ...}` at each
  start and resume; the hook's server half binds it (`agent_api._socket`, `tmux.using`, a
  context variable). `tmux.NoSocket` is a `TmuxError`: under a binding to `None`,
  `tmux.has_session` and `loop.tmux_gone` would read it as "the session is gone".
- `runtime._hold_until` reads the server's `started` through `server/run.running()` (the
  lock probe and `server.json`) for each held agent, also in the server's own process.
- `lado server` (`server/run._serve`) runs `housekeeping`, `agent_socket.watch` and
  `resume_sessions` threads beside uvicorn; `resume_sessions` resumes a container's
  sessions through `runtime.resume_at_start`.
- `flock` locks belong to an open file: a second `open` + `flock` in the same process
  conflicts with the first on Linux and macOS, so `loop.running()` in the server's process
  sees the server's own threads' locks as held.

## Goals / Non-Goals

Goals: in `server` mode no `lado loop` process per session; the session's passes run in the
server under the same lock, one thread per session, isolated from every other session's
passes and hooks; on the session's own socket and timings; back after a restart without a
duplicate; the default mode unchanged.

Non-goals: the proposal's Out of scope.

## Decisions

- **D1. A thread per session in the server, under the lock file.** Options: (a) **a thread
  per session in `lado server`**, the lock file shared with `lado loop` (the record's
  decision 4); (b) the server starts `lado loop` processes; (c) one thread for every
  session. Reason: (a) removes the process and keeps the one rule that two holders never
  pass one session; (b) keeps the process and the starter's environment; (c) breaks the
  isolation the human decided (2026-12-02).

- **D2. One pass body for both.** `loop.py` gets the body of a session's loop as a function
  (the lock taken, the stop reasons, `RepeatedErrors`, the lines in `loop.log`), called by
  `lado loop` with the process's settings and by the server's thread with the session's and
  a stop event; `lado loop` keeps `state.home_not_made` and the telemetry kick around it
  (the server's housekeeping kicks already). Reason: one source of truth for what a pass
  does and why it ends; the two callers differ only in what is around it. The thread's
  start line in `loop.log` keeps `loop started, pid <n>, a pass every <s> s` and adds `in
  lado server`, so readers and tests of the log keep working.

- **D3. The keeper.** A thread of `lado server` (`server/run`, started with `housekeeping`,
  stopped by the same event) looks every second (a constant, `KEEP_EVERY = 1.0`) at the
  running sessions of the database recorded in `server` mode with a socket, and starts a
  thread for each that has none alive; the thread takes the lock or ends at once, and the
  keeper tries again at its next look. A start in the server's own process (the UI's)
  wakes it at once. Options: (a) **a look every second**; (b) the starting process tells
  the server (a request over the socket); (c) only at the server's start. Reason: (a) has
  one source of truth, the database, and covers a start from any process, a `lado loop`
  that ends, and a thread that died; its cost is one indexed query a second; (b) is a new
  route for what the look gives within a second; (c) misses every later start.

- **D4. The session's mode recorded.** `start_session` writes `LADO_AGENT_API` (`server` or
  `inprocess`) into `sessions.environment` beside the socket, at each start and resume; the
  server takes the sessions recorded `server` with a socket; `loop.ensure`, `lado attach`
  and `start_session` start a `lado loop` only for the others. Options: (a) **the mode in
  the session's record**; (b) the server's own mode decides for every session; (c) derived
  from the agents' launches (their queue folders). Reason: the agents' launches take their
  mode from the same process at the same start, so the record says what they run in; (b)
  takes the default-mode sessions of a server started in `server` mode (and leaves the
  `server`-mode ones of a default-mode `lado ui`); (c) is not there before the first
  launch and is mixed after a later spawn from another process. No schema change: the
  record is JSON.

- **D5. A session started before the record keeps its `lado loop`.** Its record has no
  mode: the server never takes it, and `lado attach` keeps its `lado loop` up, until its
  next start records the mode. `lado update` stops and resumes every session, so after an
  update every session is recorded. Reason: no hand-over between two processes is needed;
  the lock guards any overlap anyway.

- **D6. The session's timings recorded and bound.** At a start, `start_session` records
  each of `LADO_LOOP_INTERVAL`, `LADO_RETRY_DELAYS`, `LADO_HOOK_OUTPUT_WAIT`,
  `LADO_HOOK_OUTPUT_BACKSTOP`, `LADO_RESUME_DELAYS` and `LADO_START_HOLD` that is set in its
  environment into `sessions.environment` (none in production). The runtime reads the five
  delays through one function that returns the values bound for the current context, else
  the module's attributes at call time (so unit tests' monkeypatching keeps working). The
  server's thread binds the session's record for its whole life; the hook's server half
  binds it with the socket (`agent_api._socket` becomes the binding of the session's
  environment). Options: (a) **recorded per session**; (b) the server's own environment,
  with these names added to `launch_env.SERVER_SETTINGS`; (c) constants in the server.
  Reason: (a) is the record's decision 8 (the session's, never the server's), and holds
  whoever starts the server; (b) gives a server started by a hook, whose environment may
  lack them, LADO's own 15 s delays under a test that expects 2 s (a flaky test); (c) makes
  the integration tests in `server` mode wait LADO's real delays.

- **D7. The socket bound for the thread's life, never `None`.** The thread runs under
  `tmux.using(<recorded socket>, session)`; the keeper takes only sessions with a recorded
  socket (D3, D4), so `tmux.NoSocket` cannot reach `loop.tmux_gone` or the wrappers through
  a pass, and a session's pass never ends as "its tmux session is gone" for want of a
  socket. A unit test keeps a session without a socket out of the keeper's look.

- **D8. No write transaction across a tmux call or a wait.** The passes' functions already
  type after a transaction's commit (`state.after_commit`) or outside one; the build checks
  `check_windows`, `check_starts`, `check_turns` and `sweep` for a tmux call inside
  `state.transaction()` and moves any after the commit. The isolation test proves it: a
  pass of A hung in a tmux call while B's hooks and passes keep their time. The GIL is let
  go by a thread waiting on a process or a socket, so a hung tmux call does not stop the
  others.

- **D9. A server that is down is started on demand.** As the record's decision 2: a hook,
  `lado mcp`, `lado start`, `lado attach`, `lado ui`; no watchdog. `lado attach` on a
  `server`-mode session starts the server (`server_start.start("cli:attach")`, not waited
  for) instead of `loop.ensure`. A silent session loses nothing meanwhile: a typed message
  is held while no server runs (the start hold), and a window closed without a hook is
  noticed at the first action that starts the server. `lado ls` names the server in the
  line of a `server`-mode session whose lock is free. Option weighed: a watchdog in each
  agent's `lado mcp` front that starts the server every 10 s when down; a timer in every
  agent, and it restarts a server the human stopped on purpose, which the decision on
  `lado server stop` (7) has not settled. The human chose on demand (question #10744,
  2026-12-07).

- **D10. The start hold in the server reads the server's own start.** `_hold_until` in the
  server's process takes the `started` the server wrote (kept in memory at its start)
  instead of probing its own lock and reading `server.json` once per held agent and pass.
  Reason: the same value, no file read per pass; the probe stays for every other process.

- **D11. The thread's end.** It ends as `lado loop` ends (D2), when the keeper's stop event
  is set (the server stops: it finishes its pass, lets go of the lock and joins within one
  interval), or on a deleted home (before a pass, writing nothing). The server does not
  use `state.home_not_made` (a process-wide flag): what the server's other threads do with
  a deleted home is theirs. A thread's crash outside a pass (a bug) is journaled
  `server:loop` and the keeper starts a new one at its next look.

- **D12. Errors.** A pass's error in the server goes through the same `RepeatedErrors` to
  `loop.log` and the journal with `where="loop"` and the session: the journal's readers
  see one kind of line whoever ran the pass.

- **D13. Tests in both modes.** `tests/integration/test_session_loop.py` runs in both modes
  (the suite's switch); its helper that counts `lado loop` processes asserts none in
  `server` mode and the lock held by the server's pid. New red-first integration tests: the
  lock between `lado loop` and the server; no `lado loop` process in `server` mode with a
  message typed again and a closed window noticed; the isolation (A's pass hung in a tmux
  call, B's passes within interval + 1 s, B's hooks within the threshold of
  `test_a_session_held_in_the_server_does_not_slow_another_session_s_hooks`); the server
  killed and started by a hook, passes back, no message twice; the timings of a session
  whose server a hook started. Unit tests: the keeper's choice of sessions, the bound
  timings, `lado ls`'s line, `_hold_until` in the server.

## Risks / Trade-offs

- [The keeper's look costs a query a second per server] → one indexed read of `sessions`;
  measured in the build against the pass's own time (threshold: a pass in the server not
  over 20 % slower than in `lado loop`).
- [A stray `lado loop` holds a `server`-mode session's lock] → it runs the passes, as today;
  the server takes over within a second after it ends.
- [Hooks slower in the server under passes' threads] → measured: default mode unchanged
  (over 10 % slower: stop and ask the human), `server` mode over 20 %: a finding for the lead.
- [A pass hung forever] → its session alone is affected; `lado stop` then fails after three
  intervals, naming the lock, as with a hung `lado loop` today.

## Migration Plan

None: no schema step. Sessions recorded before keep `lado loop` until their next start
(D5); `lado update` restarts them all. Rollback: the mode switch (unset `LADO_AGENT_API`
and restart the sessions).
