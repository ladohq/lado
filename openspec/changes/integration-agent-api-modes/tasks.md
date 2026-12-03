## 1. The baseline and the red test

- [x] 1.1 The job `integration`'s time on `main` before the change: each of the six shards
  and their sum, from the last five green runs of `main` (`gh run view <id> --json jobs`).
  Check: the numbers in the build report (the design's own sample: longest shard 388-459 s,
  sum 2157-2436 s).
- [x] 1.2 The fixture's own integration test (`tests/integration/test_agent_api_modes.py`):
  in `server` mode a fake agent's session reaches the test's server (rows of kind `hook` in
  `agent_requests` for its agents), and the server is gone after the teardown; in the
  default mode no row and no `server.json`. Run red before the fixture: `--agent-api
  server` unknown, then, with the option alone, no server and no rows. Check: the red
  run's output in the build report (AC-3).

## 2. The mode and the server per test

- [x] 2.1 The option `--agent-api inprocess|server` (default `inprocess`), the run's header
  naming it; the markers `own_server` and `agent_api(mode, reason=...)` registered in
  `pyproject.toml`; a pin without a reason or with an unknown mode fails collection, naming
  the test; a pinned test in the other mode is skipped with "agent API <mode> only:
  <reason>". Check: unit tests of the option and the markers (pytester or a small
  conftest test), red first.
- [x] 2.2 In `server` mode the integration `isolated` fixture sets `LADO_AGENT_API=server`
  and `LADO_AGENT_API_ADDRESS` (`agent_socket.socket_path`) for the test, starts
  `fake_provider.LADO server --port 0` on the test's `LADO_HOME` after its environment is
  set (tmux socket, timers, fakes), waits for `server_run.wait_ready()`, and stops it
  (`server_run.stop()`, then the process waited for) after `kill_tmux_server` and before
  `no_loop_left` and the leftover sweep; the server's output kept in the test's tmp folder
  and printed on a failed start. Check: 1.2 green in both modes; the leftover check passes.
- [x] 2.3 `make test-integration AGENT_API=server` passes `--agent-api server`; without it
  the command is as before. Check: `make -n test-integration AGENT_API=server`.

## 3. The tests that start a server

- [x] 3.1 `test_hook_events_server.py` uses the suite's mode and the fixture's server: the
  `mode` parameter and `server_mode` go; the late turn's end test runs in the suite's mode;
  the lost answer and the held session tests are pinned to `server` with their reason.
  Check: the file green in both modes.
- [x] 3.2 Each other integration test that starts `lado server` itself
  (`test_server_process.py`, `test_server_launch_process.py`, `test_agent_api_client.py`,
  `test_agent_terminal_socket.py`, `test_event_stream.py`, `test_human_messages.py`,
  `test_container_sessions.py`, `test_model_settings_canary.py`, `test_github_entry.py`
  and any other the full run finds by "a LADO server already runs"): a test of the server
  process itself is marked `own_server`; a test that needs a server only for its API
  takes the fixture's server in both modes or keeps its own marked `own_server`, whichever
  keeps the test simpler. A test's own server that launches fake agents in `server` mode
  runs `fake_provider.LADO`. Check: each file green in both modes.
- [x] 3.3 The whole suite in both modes locally: `make test-integration` and
  `make test-integration AGENT_API=server` (each its own run, the lock held). A test red
  only in `server` mode: stop and ask the lead (product code is out of scope); more than 5
  files with a pin: ask the lead. Check: both runs' counts (passed, skipped with reason) in
  the build report, every pinned test listed.

## 4. CI

- [x] 4.1 `.github/workflows/ci.yml`, job `integration`: matrix `python-version`,
  `agent-api: [inprocess, server]`, `shard`; name `integration (${{ matrix.python-version
  }}, ${{ matrix.agent-api }}, ${{ matrix.shard }})`; command `uv run pytest -m integration
  -n0 --agent-api ${{ matrix.agent-api }} --shard ${{ matrix.shard }}/3
  --junitxml=junit.xml`; junit artifact `junit-integration-<python>-<mode>-<shard>`; the
  comment above the job says why both modes. Check: `tests/test_ci_workflow.py` updated,
  red first against the old ci.yml.
- [ ] 4.2 The time after: the job's cells on this branch's green CI, each shard and the sum,
  against 1.1. Over +50 % on the longest shard: bring the number and the options (more
  shards; `server` on one Python; accept) to the human, cut nothing. Check: the numbers in
  the tracker task (a comment) and in the pull request.

## 5. Docs

- [x] 5.1 docs/testing.md: the two modes and `--agent-api`, the server per test and its
  place in the teardown, `own_server` and `agent_api(...)`, the local runs, the CI jobs'
  new names; the paragraph on `LADO_AGENT_API` being cleared says the suite sets it. Check:
  read against the code.
- [x] 5.2 The openspec checks: `openspec validate integration-agent-api-modes --strict` and
  the trial archive in a copy. Check: both pass.
