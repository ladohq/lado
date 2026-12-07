# The sessions' passes in lado server: implementation plan

**Goal:** in `server` mode a session's passes run in `lado server`, a thread per session
under the session's lock file, on the session's recorded socket and timings, isolated from
every other session; no `lado loop` process per session; the default mode unchanged.

**Architecture:**
- `loop.py`: the pass body as one function shared by `lado loop` and the server (D2).
- `runtime.py`: the session's record (mode, timings) at its start; the delays read through
  a per-context binding; `_hold_until` by the server's own start (D4, D6, D10).
- `server/run.py`: the keeper and the sessions' threads (D3, D7, D11).
- `agent_api.py`: a hook's server half binds the session's environment (D6).
- `cli.py`: `lado ls`, `lado attach` (D9).

**Tech stack:** Python 3.10+ standard library (`threading`, `contextvars`, `fcntl`),
pytest, the integration tests' fake agent, a real `lado server`.

**Spec:** `openspec/changes/session-passes-in-server/` and
`docs/superpowers/specs/2026-12-07-session-passes-in-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema change (one needed: ask the lead).
- The default mode's hook and `lado loop` do no new work but reading the bound timings.
- Hook time, median of 20 runs on the same machine, against `main`: default mode over 10 %
  slower → stop and ask the human; `server` mode over 20 % → a finding for the lead. A pass
  in the server over 20 % slower than in `lado loop` → a finding for the lead.
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders; never the working
  `lado` tmux socket or the human's `LADO_HOME`.
- A scope that grows: ask the human "still this task, or a new one?".

## Review focus

1. A `lado stop` in the UI (the server's own process) while that session's thread is mid
   pass: the stop must return within three intervals and the thread must let go of the
   lock (Task 4's stop test runs the stop through the server's API too).
2. `loop.running()` called by the UI's feed in the server's process while the keeper is
   about to take that lock: the feed's probe holds the lock for a moment; the keeper must
   retry at its next look, never give the session up (Task 4: a unit test with a held
   probe).
3. Two `lado server` processes racing at start (one exits on the server lock): only the
   holder of `server.lock` may start the keeper (Task 4: the keeper starts after the lock,
   inside `_serve`).
4. A session resumed on another tmux socket while its old thread still runs: the old thread
   ends on the stop of the resume (`why_stop`) and the keeper starts a new one bound to the
   new socket (Task 4: a resume test in `server` mode).
5. LADO_HOME deleted under a running server: the threads end before their next pass and
   write no `loop.log` line (Task 2: the `home_gone` check before each pass in the server's
   caller).

---

### Task 1: The red tests

**Files:**
- Modify: `tests/integration/test_session_loop.py`, `tests/integration/test_hook_events_server.py`,
  `tests/integration/test_server_outage.py`

- [ ] **Step 1:** Measure the baseline (tasks.md 1.1): the hook's time, 20 runs per mode,
  and a pass's time in `lado loop` (time `loop`'s pass with `time.perf_counter` in a
  throwaway script, not committed). Write the numbers into the build report.
- [ ] **Step 2:** Write the integration tests of tasks.md 1.2, each marked
  `pytest.mark.xfail(strict=True, reason="passes in the server: not built")` in `server`
  mode only. Shapes:

```python
def test_a_server_mode_session_has_no_loop_process_and_its_passes_run(repo, session):
    if agent_api_mode.mode(...) != agent_client.SERVER:
        pytest.skip("server mode only")
    start(repo, session)
    wait_for(lambda: loop.running(session), "the session's lock", session)
    assert loops(session) == []  # no `lado loop` process
    # a swallowed message is typed again by the server's pass
    ...


def test_a_lado_loop_and_the_server_never_pass_one_session_at_once(repo, session):
    # hold the lock with a `lado loop` started by hand, then start the server:
    # loop.log shows no server pass while the process runs; kill it: the server's
    # "loop started ... in lado server" line within 1 s + interval
    ...


def test_a_hung_pass_of_one_session_does_not_hold_up_another(repo, tmp_path):
    # session A: its recorded tmux socket points to a tmux wrapper that blocks
    # (a fake `tmux` on PATH for A's socket name only), B normal;
    # B's loop.log pass marks every interval + 1 s; B's hook times under the
    # existing isolation test's threshold
    ...
```

- [ ] **Step 3:** Run each red: `uv run pytest -m integration -n0 <node id>` with
  `AGENT_API=server`; paste the red output into the build report.
- [ ] **Step 4:** Commit: `Red tests: the sessions' passes in the server (LAD-378)`.

### Task 2: The shared pass body

**Files:** Modify `src/lado/loop.py`; Test `tests/test_loop.py`.

**Interfaces:**
- Produces: `loop.passes(session: str, interval: float, stop: threading.Event | None = None,
  where: str = "") -> int` — takes the lock (`LOCK_WAIT`), runs the passes, lets go of it;
  returns 0; `where` is appended to the start line (`" in lado server"`). `lado loop`'s
  `run()` wraps it in `state.home_not_made()` and keeps the telemetry kick through a
  callback `between: Callable[[], None] | None`.

- [ ] **Step 1:** A unit test: `passes` with a set `stop` ends after one pass and lets go of
  the lock; `run` still writes `loop started, pid N, a pass every X s`.
- [ ] **Step 2:** Move the body of `run` into `passes`; `stop.wait(interval)` replaces
  `time.sleep(interval)` when a stop event is given.
- [ ] **Step 3:** `uv run pytest -n auto tests/test_loop.py`; integration
  `test_session_loop.py` in the default mode green.
- [ ] **Step 4:** Commit: `The session loop's passes as one body for lado loop and the server (LAD-378)`.

### Task 3: The session's record and the bound timings

**Files:** Modify `src/lado/runtime.py`, `src/lado/agent_api.py`, `src/lado/loop.py`;
Test `tests/test_runtime.py`, `tests/test_agent_api.py`.

**Interfaces:**
- Produces: `runtime.TIMING_VARIABLES = ("LADO_LOOP_INTERVAL", "LADO_RETRY_DELAYS",
  "LADO_HOOK_OUTPUT_WAIT", "LADO_HOOK_OUTPUT_BACKSTOP", "LADO_RESUME_DELAYS",
  "LADO_START_HOLD")`; `runtime.session_environment(session: str) -> ContextManager`
  binding the record's socket (`tmux.using`) and timings; `runtime.timing(name: str)`
  returning the bound value parsed, else the module attribute at call time
  (`RETRY_DELAYS`, ...); `runtime.recorded_mode(sess: state.Session) -> str | None`.

- [ ] **Step 1:** Unit tests: `start_session` records `LADO_AGENT_API` and only the set
  timing variables; `timing("RETRY_DELAYS")` returns the bound value inside
  `session_environment`, the monkeypatched attribute outside it.
- [ ] **Step 2:** Implement; replace each read of the five delays in `runtime.py` (and
  `loop.INTERVAL` for the server's thread) by `timing(...)`. `agent_api._socket` calls
  `session_environment`.
- [ ] **Step 3:** `_hold_until` in the server's process: `server/run` keeps its `started` in
  a module variable set in `_serve`; `_hold_until` uses it when set, else `running()`.
  A unit test for both.
- [ ] **Step 4:** `uv run pytest -n auto tests/test_runtime.py tests/test_agent_api.py
  tests/test_liveness.py`; commit `A session records its Agent API mode and its timings (LAD-378)`.

### Task 4: The keeper

**Files:** Modify `src/lado/server/run.py`, `src/lado/runtime.py`, `src/lado/loop.py`,
`src/lado/cli.py`; Test `tests/test_server_runs.py`, integration files of Task 1.

**Interfaces:**
- Consumes: `loop.passes`, `runtime.session_environment`, `runtime.recorded_mode`.
- Produces: `server/run.Keeper(stop: threading.Event)` with `run()`, `wake()`;
  `KEEP_EVERY = 1.0`; `loop.ensure(session)` by the record (server mode →
  `server_start.start("cli:attach", folder=state.home())`).

```python
class Keeper:
    """The sessions' passes in this server: a thread per running `server`-mode session
    with a recorded socket, its lock taken by the thread (lado.loop.passes)."""

    def __init__(self, stop: threading.Event):
        self.stop, self.woken = stop, threading.Event()
        self.threads: dict[str, threading.Thread] = {}

    def look(self) -> None:
        for sess in state.list_sessions():
            if sess.stopped_at or runtime.recorded_mode(sess) != agent_client.SERVER:
                continue
            if not sess.environment.get(tmux.VARIABLE):
                continue
            alive = self.threads.get(sess.name)
            if alive is None or not alive.is_alive():
                thread = threading.Thread(target=self._passes, args=(sess.name,), daemon=True)
                self.threads[sess.name] = thread
                thread.start()
```

- [ ] **Step 1:** Unit tests: `look` skips stopped, default-mode, unrecorded and socketless
  sessions; replaces a dead thread; a lock held by a probe makes the thread end and the
  next look start another.
- [ ] **Step 2:** Implement `Keeper`; start it in `_serve` after the server's lock beside
  `housekeeping`, stop it with the same event and join the threads within one interval.
  `start_session` calls `wake()` when it runs in the server's process. A thread's crash
  outside a pass: `telemetry.record("server:loop", error, session=...)`.
- [ ] **Step 3:** `start_session`, its already-running branch, `lado attach` and
  `resume_at_start`: no `loop.start`/`loop.ensure` for a `server`-mode record.
- [ ] **Step 4:** Check the passes' functions for a tmux call inside `state.transaction()`
  (`grep -n "transaction" src/lado/runtime.py` and read each one the pass reaches); move any
  after the commit.
- [ ] **Step 5:** Task 1's tests: remove their `xfail` one by one as they pass; run the
  isolation test 5 times in a row in `server` mode.
- [ ] **Step 6:** Commit: `The server runs the passes of its server-mode sessions (LAD-378)`.

### Task 5: lado ls

**Files:** Modify `src/lado/cli.py`; Test `tests/test_cli.py`.

- [ ] **Step 1:** A unit test: a `server`-mode session with its lock free prints
  `(the LADO server does not run this session's passes: unconfirmed messages are not
  retried; run \`lado attach <s>\` to start it; see <LADO_HOME>/server.log)`; the default
  mode's line unchanged.
- [ ] **Step 2:** Implement; run; commit `lado ls names the server for a server-mode session without passes (LAD-378)`.

### Task 6: Both modes, documents, regression

- [ ] **Step 1:** `test_session_loop.py`'s `loops()` helper by mode; the whole file green in
  both modes; `test_server_outage.py`, `test_hook_events_server.py`,
  `test_update_process.py`, `test_uninstall_process.py` green in both modes.
- [ ] **Step 2:** The documents of tasks.md 7.1.
- [ ] **Step 3:** The measurements of tasks.md 8.1, the checks of 8.2, the live run of 8.3,
  the manual checklist of 8.4 (in the pull request from its start).
- [ ] **Step 4:** Commit each as its own commit.
