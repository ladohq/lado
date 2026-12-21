## 1. Red first

- [x] 1.1 Unit tests in `tests/test_server_start.py` with real `flock` (no mock of the
  lock): another descriptor of `LADO_HOME/server.lock` holds it, shared (as
  `server_start.starting`) and in a second test exclusive (as `held`), and a timer thread
  lets it go after 50 ms; `server_start.start("ui", force=True, host="0.0.0.0", port=0)`
  launches (one Popen, the stamp written). Check: red on `main`'s code (`start` returns
  None, no Popen); command and output in the build report.
- [x] 1.2 In the same file: the same 50 ms hold with `server_start.start("hook:s/w1")`
  (not forced) returns None at once (well under `FORCED_WAIT`) and launches nothing.
  Check: green before and after the fix.

## 2. A forced start waits out a check of the lock

- [x] 2.1 `server_start`: `FORCED_WAIT = 0.5` (seconds a forced start waits for the
  server's lock), `held(folder, wait=0.0)` polls every 10 ms up to `wait`; `start` calls
  it with `FORCED_WAIT` when `force`, else 0. Docstrings of `held`, `start` and the module
  say a moment's check is no server starting. Check: 1.1 green; 1.2 and
  `test_a_held_lock_starts_nothing` (lock held throughout: None after the wait) green.

## 3. Docs and the regression run

- [x] 3.1 `docs/design/agent-api.md`, The start on demand: a forced start waits up to
  0.5 s for the lock, a client's start tries once; `docs/design/modules.md`,
  `server_start.py`: the same in its line; CHANGELOG.md under `## 0.52.0 (unreleased)`,
  Fixed: `lado ui --host`/`--port` moves the server while agents work, instead of failing
  with "another command started it meanwhile". Check: read against the code.
- [ ] 3.2 The regression run: `make lint`, `make test`,
  `uv run pytest -m integration -n auto tests/integration/test_server_stop_sessions.py
  tests/integration/test_server_on_demand.py`, `openspec validate server-start-lock-check
  --strict` and the trial archive. Check: the numbers in the build report.
