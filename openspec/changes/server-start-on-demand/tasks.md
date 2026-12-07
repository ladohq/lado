## 1. Baseline and the red tests

- [x] 1.1 The hook's time on `main` before any change, median and p95 of 20 runs, both
  modes, on Linux in LADO's container. Check: the numbers in the build report.
- [x] 1.2 LAD-373's cause shown: a delay patched in before `agent_socket._notice` (not
  committed) makes `test_a_queue_is_read_when_the_socket_is_made_again` fail every run in
  `server` mode (D10). Check: its red output in the build report.
- [x] 1.3 The start's integration tests, red on `main`'s code (`server` mode; the last in
  both): `lado start` with no server brings one up; a turn-end hook with the server stopped
  starts it and its event is processed once; a hook without `LADO_HOME` starts nothing; two
  hooks at once leave one server; a message typed while the server was down is confirmed
  once after the hook started it; `lado start` in the default mode starts none. Check: red
  output in the build report; committed with `xfail(strict=True)`, removed by 4.3 and 5.3.

## 2. Keeping a server down in tests

- [x] 2.1 The fixture `server_down` (stop the test's server, hold its lock until
  `server_again` or the teardown); the teardown stops any server of the test's home (D11).
  Check: `tests/integration/conftest.py`, the tests that called `server_run.stop()` to keep
  it down moved to it, green in `server` mode on `main`'s product code.
- [x] 2.2 LAD-373: the test waits for the notice, then asserts exactly one (D10). Check: 20
  runs in a row in `server` mode, none red; the count in the build report.

## 3. The starter

- [x] 3.1 `without_launch` and its names moved to a light module shared by `agent_env` and
  the starter; the list of LADO's settings kept for a server beside
  `providers.base.agent_env` (D4). Check: `tests/test_agent_env.py` green, red first for the
  kept list.
- [x] 3.2 `lado.server_start`: no `LADO_HOME` or a missing folder → nothing; the lock held
  → nothing; the stamp under 10 s → nothing (unless forced); else the stamp, then `Popen`
  with the cleaned environment, cwd `LADO_HOME`, output appended to `server.log`, a new
  session, `--started-by` (D2, D3, D5). Check: `tests/test_server_start.py`, red first; an
  import test that it loads no `lado.state`.
- [x] 3.3 `lado server --started-by <who>` (hidden): the start line names it; with the lock
  held it exits 0 silently; `server.log` rotated only after the lock; a refused start
  journaled `server:start` (D5, D9). `run.start_background` goes through the starter.
  Check: `tests/test_server_runs.py`, red first.
- [x] 3.4 `run.running()` journals `server:died` once for a file left with the lock free
  (D9). Check: `tests/test_server_runs.py`, red first.

## 4. The clients

- [x] 4.1 `agent_client._attempts`: at the first "no socket" or "nothing listens", the
  starter once per process (`hook:<session>/<agent>`, `mcp:<session>/<agent>`); not on a
  timeout, 503 or `NoServer`; the budget unchanged; one line in `hooks.log` when it started
  one (D3). Check: `tests/test_agent_client.py`, red first.
- [x] 4.1a The hook of an agent's stop (SESSION_END) carries `--stop` and starts no server;
  its event waits in the queue (review H2, D3). Check: `tests/test_agent_client.py`,
  `tests/test_hook_halves.py`, `tests/integration/test_server_on_demand.py`, red first.
- [x] 4.2 The default mode's hook does no new work: a unit test that the in-process path
  never imports the starter. Check: `tests/test_agent_client.py`.
- [x] 4.3 1.3's hook tests pass; their `xfail` removed. Check: `uv run pytest -m
  integration` on the changed files, both modes.

## 5. The commands

- [x] 5.1 `runtime.start_session` ensures the server in `server` mode before its first
  launch: running and healthy, else a forced start and `wait_ready`; a failure refuses the
  start before anything is made; `lado start` prints the line when it started one (D7).
  Check: `tests/test_runtime.py` or the CLI's tests, red first.
- [x] 5.2 `lado attach` starts a server that is down, without waiting, in `server` mode
  (D7). Check: a unit test, red first.
- [x] 5.3 1.3's `lado start` tests pass; their `xfail` removed. Check: integration, both
  modes.
- [x] 5.4 `lado update` holds the server's lock from the server's stop (from its start when none
  runs) to its resume;
  `lado uninstall` to its end (D6). Check: `tests/test_self_update.py`,
  `tests/test_uninstall.py`, red first.
- [x] 5.4a `lado server stop` stops a server still starting, and refuses when the lock stays
  held without one (review H1, D6a). Check: `tests/test_server_run.py`, red first.
- [x] 5.5 `test_update_process.py` and `test_uninstall_process.py` lose their pin and run
  green in both modes (D12). Check: `-m integration` on both files, both modes.

## 6. lado doctor

- [x] 6.1 The `LADO server` check after `LADO's folder`, both modes, the spec's texts; one
  request on the socket, 2 s; no start (D8). Check: `tests/test_doctor.py`, red first.

## 7. The container

- [x] 7.1 A container test: the image's server answers on its Agent API socket (a request
  from `docker exec`, any HTTP status line). Check: `make test-container` on the new test.
  No Docker in LADO's container: passed in CI's container cells, amd64 and arm64 (run
  47761470108 on `5ec33ac4`).

## 8. Docs and CHANGELOG

- [x] 8.1 `docs/design/agent-api.md` (decision 2 built, the clients' start, "Not built
  yet" and the hold's last line), `docs/design/agents.md`, `docs/design/modules.md` (the
  starter), `docs/cli.md` (`lado start`, `lado attach`, `lado doctor`, `lado server stop` in
  `server` mode, `server.log`'s start line, `server-start`), `docs/testing.md`
  (`server_down`). Check: read against the code.
- [x] 8.2 CHANGELOG `### Improved` under `## 0.51.0 (unreleased)`: the line the human
  approved at the design. Check: the diff.

## 9. The regression run and the checks

- [x] 9.1 `make lint`, `make test`; each changed integration file with `-m integration` in
  both modes; `openspec validate server-start-on-demand --strict` and the trial archive.
- [ ] 9.2 The hook's timing again, both modes, against 1.1; the time from a hook's start
  of the server to its answer, on Linux and macOS.
  Not yet: Linux done (0.38 s median of 5); macOS is the human's, in the manual check.
- [x] 9.3 A live run, `make test-live-local`, the four CLIs, in LADO's container; its cost
  to the lead.
- [x] 9.4 The manual checklist in the pull request, run word for word on Linux in LADO's
  container before the review.
- [x] 9.5 CI's `ci-ok` green: run 47761470108 on `5ec33ac4`.
