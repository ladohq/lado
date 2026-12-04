# The server started on demand, and lado doctor's server line: implementation plan

**Goal:** in `server` mode `lado start`, `lado attach`, an agent's hook and the front of its
`lado mcp` start `lado server` of their own `LADO_HOME` when it is down, once and within
their budget; a message typed while the server was down is confirmed once; `lado doctor`
shows the server in both modes; a dead server and a refused background start are
journaled; LAD-373's test is stable.

**Architecture:**
- `lado.server_start` (new, light): the starter (D2–D5).
- `agent_env` → a light module: `without_launch` and its names (D4).
- `agent_client`: the one start in `_attempts` (D3).
- `server/run`: `start_background` through the starter, `--started-by`, the quiet loser,
  the rotation after the lock, `server:start`, `server:died` (D5, D9).
- `runtime.start_session`, `cli` (`lado start`'s line, `lado attach`, `lado server`'s hidden
  option) (D7); `self_update`, `uninstall` (D6); `doctor` (D8).
- `tests/integration/conftest.py`: `server_down`, the teardown (D11).

**Tech stack:** Python 3.10+ standard library, pytest, the integration tests' fake agent, a
real `lado server`, Docker for the container test.

**Spec:** `openspec/changes/server-start-on-demand/` and
`docs/superpowers/specs/2026-12-04-server-start-on-demand-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema change (one needed: ask the lead; a second:
  ask the human "a step or a new task?").
- `agent_client` and `lado.server_start` import no `lado.state`, `lado.runtime`,
  `lado.tmux` (a unit test).
- The default mode starts nothing and its hook does no new work.
- Hook time, median of 20 runs on the same machine, against `main`: default mode over 10 %
  slower → stop and ask the human; `server` mode over 20 % → a finding for the lead. The
  time from a hook's start of the server to its answer over the hook's budget → explain and
  ask the human.
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders; never the working
  `lado` tmux socket or the human's `LADO_HOME`.

## Review focus

1. **Never a second server and never the wrong home** (D3, D5): the lock's probe, the quiet
   loser, the client's `LADO_HOME` only, a missing home never made.
2. **The environment of a started server** (D4): no token, no agent folders, no agent
   `TMPDIR`; the settings kept.
3. **The budget**: the start never extends a hook's retries or a notification's one attempt.
4. **LADO's own stops** (D6): no window between the server's stop and the lock's hold.
5. **The tests that keep a server down** hold its lock; none relies on nobody starting it.

---

## Task 1: the baseline and the red tests

**Files:** a timing script in `$TMPDIR`; `tests/integration/test_server_start.py` (new);
`src/lado/server/agent_socket.py` (a local, uncommitted delay).

- [ ] **Step 1:** time 20 runs of the hook command on `main`'s commit, both modes, Linux in
  LADO's container; median and p95 into the build report.
- [ ] **Step 2: LAD-373's cause.** Patch a 0.5 s sleep before `_notice` locally; run
  `test_a_queue_is_read_when_the_socket_is_made_again` in `server` mode 3 times: red each
  time with `assert 0 == 1`. Drop the patch; the output goes to the build report.
- [ ] **Step 3: red, the start** (integration):
  - `test_lado_start_brings_up_the_server` (`server`): no server; `runtime.start_session`;
    a server runs, the supervisor's session-start hook answered live (no queue entry).
  - `test_a_hook_starts_a_stopped_server` (`server`): a busy worker; `server_run.stop()`
    with nothing held; the turn ends; a server runs again, `server.log` names `hook:`, the
    worker idle, `agent_requests` one row for the event, no `server_unreachable` notice.
  - `test_a_hook_without_lado_home_starts_nothing` (`server`): the hook entry run with the
    agent's environment less `LADO_HOME`, the server stopped; no server afterwards; the
    event queued.
  - `test_two_hooks_start_one_server` (`server`): two workers' turns end at once with the
    server stopped; one `lado server` process for the home afterwards (by its lock and the
    process list, `LADO_TEST_ID`), both events processed once.
  - `test_a_message_typed_while_the_server_was_down_is_confirmed_once` (`server`): the
    server stopped; a message sent to an idle worker and typed; the hook starts the
    server; delivered once (counted in the fake's inputs after twice the retry delays), its
    answer reaches the supervisor.
  - `test_the_default_mode_starts_no_server` (default only): `start_session` with no
    server; none afterwards.
- [ ] **Step 4:** each red for the reason it names; commit with `xfail(strict=True)`.

## Task 2: keeping a server down in tests; LAD-373

**Files:** `tests/integration/conftest.py`, `tests/integration/test_server_outage.py`,
`tests/integration/test_refused_launch.py`, others found by `grep -rn "server_run.stop()"
tests/integration`; `docs/testing.md`.

- [ ] **Step 1:** `server_down`: `server_run.stop()`, then `server_run.take_lock()` held;
  `server_again` releases it before it starts the server; the teardown releases it and
  stops any server of the test's home (`server_run.stop()`).
- [ ] **Step 2:** every test that stops the server to keep it down uses `server_down`.
- [ ] **Step 3:** LAD-373: `wait_for(lambda: len(notices("w1")) == 1, ...)`, then after one
  check interval (`agent_socket.CHECK_EVERY`) still exactly one.
- [ ] **Step 4:** 20 runs of the test in `server` mode in a row (`-n0 --count` or a shell
  loop), none red; the count in the build report.

## Task 3: the starter

**Files:** a light module for `without_launch` (or `lado_home`'s neighbour; the code
decides), `src/lado/agent_env.py`, `src/lado/providers/base.py`,
`src/lado/server_start.py` (new), `src/lado/server/run.py`, `src/lado/cli.py`; tests
`tests/test_agent_env.py`, `tests/test_server_start.py` (new), `tests/test_server_runs.py`.

- [ ] **Step 1 (red):** `without_launch` from the light module removes the launch's names;
  `server_env(env)` keeps `LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_AGENT_API`, `LADO_REPOS`,
  `LADO_ENV_DIR`, `LADO_TEST_ID`, drops `TMUX`, `TMUX_PANE` and the agent's variables; the
  kept names are one list next to `providers.base.agent_env`.
- [ ] **Step 2 (red):** `server_start.start(who, force=False, host=None, port=None)`:
  nothing without `LADO_HOME` or with the folder missing (and the folder not made); nothing
  with the lock held (a test holds it); nothing within 10 s of `server-start` unless
  `force`; else the stamp (600) and one `Popen` with the argv, env, cwd, output and new
  session; returns the process or None. An import test: no `lado.state` loaded.
- [ ] **Step 3 (red):** `lado server --started-by <who>`: hidden from `--help`; the start
  line ends `, started by <who>`; with the lock held exits 0 and writes nothing; the
  rotation of `server.log` after the lock; a `LadoError` at the start journaled
  `server:start` (but "already runs"). `run.start_background` calls the starter
  (`who="ui"`, `force=True`) and keeps `Started`.
- [ ] **Step 4 (red):** `run.running()` with `server.json` and a free lock journals one
  `server:died` (pid, version, started) and removes the file; a second call adds none.

## Task 4: the clients

**Files:** `src/lado/agent_client.py`; `tests/test_agent_client.py`.

- [ ] **Step 1 (red):** a fake socket path that does not exist: the first attempt calls the
  starter once with `hook:<session>/<agent>`; the retries go on within the budget; a second
  call in the same process does not start again; a refused connect does the same; a timeout,
  a 503 and `NoServer` start nothing; the `lado mcp` front's call starts with
  `mcp:<session>/<agent>`; a `hooks.log` line `started lado server` once.
- [ ] **Step 2 (red):** the in-process mode never imports `lado.server_start`.
- [ ] **Step 3:** implement; Task 1's hook tests pass; remove their `xfail`; both modes.

## Task 5: the commands

**Files:** `src/lado/runtime.py`, `src/lado/cli.py`, `src/lado/self_update.py`,
`src/lado/uninstall.py`; tests `tests/test_runtime.py` (or the CLI's), `tests/test_self_update.py`,
`tests/test_uninstall.py`, `tests/integration/test_update_process.py`,
`tests/integration/test_uninstall_process.py`.

- [ ] **Step 1 (red):** `start_session` in `server` mode: a running healthy server → no
  start; none → forced start and `wait_ready`, then the launch; a `LadoError` from
  `wait_ready` refuses before the session is made; the started server reported to the
  caller, and `lado start` prints the line; the default mode calls nothing.
- [ ] **Step 2 (red):** `lado attach` in `server` mode calls the starter (`cli:attach`),
  waits for nothing.
- [ ] **Step 3 (red):** `self_update` holds the server's lock from `server_run.stop()` until
  before `_resume` (on success and on failure); `uninstall._stop` holds it from the server's
  stop to the end.
- [ ] **Step 4:** remove the pins of `test_update_process.py` and
  `test_uninstall_process.py`; both green in both modes. Task 1's start tests pass; remove
  their `xfail`.

## Task 6: lado doctor

**Files:** `src/lado/doctor.py`; `tests/test_doctor.py`.

- [ ] **Step 1 (red):** the check `LADO server` after `LADO's folder`: the four texts of the
  spec (server mode ok, not running with its hint, not answering with the path and the
  reason; default mode info both ways); the socket asked with one `GET /` of 2 s at most
  (a fake Unix socket server in the test); doctor's exit 1 only in `server` mode; no start
  (the starter never called).

## Task 7: the container

**Files:** `tests/container/test_image.py` (or a new file there).

- [ ] **Step 1:** the image's server answers on its Agent API socket: `docker exec` a
  Python one-liner that connects to the path in `server.json` and reads an HTTP status line.
  `make test-container` on it.

## Task 8: docs and CHANGELOG

- [ ] `docs/design/agent-api.md`: decision 2 built (the starter, its conditions, the
  environment, the lock as the way to keep it down); "Not built yet" without the start; the
  hold's last line (D13).
- [ ] `docs/design/agents.md`: the hook's start of the server.
- [ ] `docs/design/modules.md`: `server_start.py`.
- [ ] `docs/cli.md`: `lado start` and `lado attach` in `server` mode, `lado doctor`'s line,
  `lado server stop` while sessions run in `server` mode (a hook starts it again), the
  start line of `server.log`, `server-start`.
- [ ] `docs/testing.md`: `server_down`.
- [ ] CHANGELOG `### Improved`: the line approved at the design.

## Task 9: the regression run and the checks

- [ ] `make lint`, `make test`; each changed integration file with `-m integration` in both
  modes (`AGENT_API=server`); `openspec validate server-start-on-demand --strict` and the
  trial archive.
- [ ] The hook's timing again, both modes, against Task 1; the time from a hook's start of
  the server to its answer.
- [ ] A live run, `make test-live-local`, the four CLIs, in LADO's container; its cost to
  the lead.
- [ ] The manual checklist in the pull request (macOS with Claude Code by the human;
  `lado-check` with Kilo and OpenCode by the lead; the Docker image), both modes: no server,
  `lado start` brings it up; the server stopped mid-turn, the hook brings it up (who: the
  start line in `server.log`), the message delivered once (`tool_result` path for Claude
  Code); `lado doctor` with and without a server in both modes; the default mode starts
  none. A long turn checks itself that it was long. Keeping a server down: hold its lock
  with a Python one-liner (no `flock` on macOS). Cleanup by exact paths in `/tmp/lado-<uid>/`
  and on macOS `$TMPDIR/lado-<uid>/`. The developer runs it word for word on Linux in LADO's
  container first and names what `main` shows the same.
- [ ] CI's `ci-ok` green.
