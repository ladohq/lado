## 1. Baseline and the red tests

- [x] 1.1 The hook's time on `main` before any change, median and p95 of 20 runs, both
  modes, and a pass's time in `lado loop` (median of 20 passes of a session with three
  agents), on Linux in LADO's container. Check: the numbers in the build report.
- [x] 1.2 The integration tests, red on `main`'s code (`server` mode): no `lado loop`
  process of a `server`-mode session while a message is typed again and a closed window is
  noticed; a `start_session` from the supervisor starts no process of its tree; `lado loop`
  and the server never pass one session at once (a `lado loop` first, then the server; the
  server first, then a `lado loop`); a hung pass of A (a tmux call that does not return)
  leaves B's passes within interval + 1 s and B's hooks within the isolation test's
  threshold; the server killed and started by a hook: passes back within a second, no
  message twice; a server started by a hook keeps the session's short retry delays.
  Check: red output in the build report; committed with `xfail(strict=True)`, removed as
  each is fixed. Done so: run red on `main`'s code in a copy, then committed green with
  the code, no `xfail` commit (the build report has the red run); the hung pass's test is
  green on `main` too (each session has its own `lado loop` there) and was shown able to
  fail by a mutant that serializes the sessions' passes.

## 2. The shared pass body

- [x] 2.1 `loop.py`: the body of a session's loop as one function shared by `lado loop`
  and the server, with a stop event and the session's interval; `lado loop` keeps
  `home_not_made` and the telemetry kick around it (D2, D11). Check: `tests/test_loop.py`
  green; `test_session_loop.py` green in the default mode, unchanged.

## 3. The session's record

- [x] 3.1 `start_session` records the mode and the set timing variables beside the socket
  (D4, D6). Check: unit tests in `tests/test_runtime.py`: the record in both modes, none of
  the timings when unset.
- [x] 3.2 The five runtime delays and the loop's interval read through one function bound
  per context; `agent_api` binds the session's environment (socket and timings) for a
  hook's server half (D6). Check: unit tests: a bound value wins, unbound falls back to the
  module attribute at call time; `tests/test_agent_api.py` green (no such file: the hook
  halves' tests, `tests/test_hook_halves.py` and `tests/test_agent_socket.py`).
- [x] 3.3 `_hold_until` in the server's process reads the server's own start (D10). Check:
  a unit test; `test_server_outage.py` green in `server` mode.

## 4. The keeper in the server

- [x] 4.1 `server/run`: the keeper thread, its look every second, a thread per session
  bound to the session's socket and timings, the lock, the stop with the server, the
  wake-up from a start in the server's process, `server:loop` for a crash outside a pass
  (D3, D7, D11, D12). Check: unit tests in `tests/test_server_runs.py` (`server/run`'s are
  in `tests/test_server_run.py`; sessions without a
  socket or recorded default are not taken; a dead thread is replaced); the red tests of
  1.2 on the lock and on a message and a window go green.
- [x] 4.2 No `lado loop` for a `server`-mode session: `start_session`, its already-running
  branch, `loop.ensure`, `lado attach` (the server started instead), `resume_at_start`
  (D4, D9). Check: the `start_session` test of 1.2 green; a unit test of `loop.ensure` by
  the record.
- [x] 4.3 No write transaction across a tmux call in the passes (D8). Check: the isolation
  test of 1.2 green, run 5 times in a row in `server` mode, none red.

## 5. What the human sees

- [x] 5.1 `lado ls`: the line of a `server`-mode session whose lock is free names the
  server and `lado attach` (D9). Check: a unit test of the line in both modes.

## 6. Tests in both modes

- [x] 6.1 `test_session_loop.py` in both modes: its process helper asserts no `lado loop`
  in `server` mode and the lock held by the server's pid (D13). Check: `uv run pytest -m
  integration -n auto tests/integration/test_session_loop.py` green, and again with
  `AGENT_API=server` (`make test-integration AGENT_API=server` for that file).
- [x] 6.2 The restart and timing tests of 1.2 green; `test_server_outage.py`,
  `test_hook_events_server.py`, `test_update_process.py` and `test_uninstall_process.py`
  green in both modes. Check: the counts in the build report.

## 7. Documents

- [x] 7.1 `docs/design/agent-api.md` (decision 4 built, the keeper, the record, "Not built
  yet"), `docs/design/agents.md` (the session loop in `server` mode), `docs/design/modules.md`
  (`loop.py`, `server/run.py`), `docs/cli.md` (`lado ls`, `lado attach`, `lado loop` in
  `server` mode), `docs/testing.md` (the loop tests in both modes), the docstrings of
  `loop.py` and `server/run.py`. Check: read against the code; no epic numbering.

## 8. The regression run and the checks

- [x] 8.1 The hook's time and a pass's time after the change, as 1.1. Check: default mode
  hook not over 10 % slower (else stop and ask the human); `server` mode hook and the pass
  in the server not over 20 % slower (else a finding for the lead).
- [ ] 8.2 `make lint`, `make test`, the changed integration files in both modes,
  `openspec validate session-passes-in-server --strict`, the trial archive. Check: green,
  counts in the build report; CI's `ci-ok` green.
- [x] 8.3 The live run, `make test-live-local`, the four CLIs in LADO's container, cost
  under $1 (over: stop and ask the human). Check: the result and the cost in the build
  report. The live tests run in the default mode only (tests/conftest.py drops
  `LADO_AGENT_API`): `server` mode is covered by the integration tests and the manual
  checklist.
- [x] 8.4 The manual checklist in the pull request, run word for word by the developer on
  Linux in LADO's container before the review: in `server` mode no `lado loop` of the
  session, a message delivered, a closed window noticed; the server killed mid-work, a hook
  starts it, passes resume (who started it: `server.log`, `lado log`); the default mode
  has its `lado loop` as before. Check: the run's output in the build report; the human's
  run on macOS and the lead's on `lado-check` after the review.
