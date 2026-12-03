Task: LAD-357

## Why

With `LADO_AGENT_API=server` an agent's hooks reach `lado server` over the Agent API's
socket instead of calling the server half in their own process. The mode is meant to become
the default, and every later part of the move (the sessions' passes, the MCP front, the
tools) changes what runs in the server. Yet the integration suite, the layer that catches
behaviour across processes, runs only the in-process path: `tests/conftest.py` clears
`LADO_AGENT_API`, and no test home has a server unless the test starts one itself. Only
`tests/integration/test_hook_events_server.py` and `test_agent_api_client.py` exercise
`server` mode, each with a server of its own. A regression of the server path in any other
scenario (worker spawn, flow runs, messages, read-only roles) goes unseen.

Root cause: the suite has no notion of a mode, and a test home has a server only by a
test's own fixture (`test_server_launch_process.server`, copied in several files), so
running the suite "in server mode" is not possible without editing each test.

Options weighed for how a run picks its mode:

- A (taken): a pytest option `--agent-api inprocess|server` (default `inprocess`), read in
  `tests/integration/conftest.py`, which sets `LADO_AGENT_API` for each test. It shows in
  the command, CI passes it from its matrix, and `tests/test_ci_workflow.py` checks it.
  Long-term cost: one option to drop when `inprocess` goes (the old mode's removal).
- B: `LADO_AGENT_API` itself, kept for the run. `tests/conftest.py` clears it on purpose
  so an agent's shell does not leak its mode into the tests; keeping it would undo that
  isolation for every layer.
- C: a separate variable (`LADO_TEST_AGENT_API`). Works, but it hides the mode outside the
  pytest command that CI and the build report show; nothing gained over A.

Options weighed for which tests get a server:

- A (taken): in `server` mode every integration test gets one, started by the `isolated`
  fixture and stopped there, except a test marked as starting its own (it tests the server
  process itself). Simple and uniform; costs a server start and stop per test (about 0.8 s
  here) also for tests that launch no agent.
- B: a server only for tests that launch agents (detected through a fixture or a wrapper
  of `runtime.start_session`). Saves time, but a test that reaches the server half another
  way (a `lado` CLI call, a flow command) would silently run in-process: a silent drop.
- C: one server per pytest worker, shared by its tests. Faster, but tests would share a
  `LADO_HOME`-bound process and its state, against the suite's isolation rule.

## What Changes

- **The suite's mode.** `pytest -m integration --agent-api server` runs every integration
  test with `LADO_AGENT_API=server` and `LADO_AGENT_API_ADDRESS` set for the test and the
  processes it starts; `--agent-api inprocess` (the default) runs them as today. The header
  of the run names the mode. `make test-integration AGENT_API=server` passes it.
- **A server per test.** In `server` mode the integration `isolated` fixture starts a real
  `lado server` (`--port 0`, knowing the fake providers) on the test's own `LADO_HOME`
  after its environment is set, waits until it is ready, and stops it after the test's tmux
  server is killed and before the leftover check, so the server is never a leftover and
  never outlives its test. The socket path comes from `agent_socket.socket_path` (fixed
  length under `/tmp/lado-<uid>/`, one per home), so parallel workers share no path or port.
- **Tests that start a server themselves.** A test that exists to run the server process
  (its start, stop, a second start, its socket, its launch) is marked `own_server`; the
  fixture starts none for it, and it runs in both modes. A test that started a server only
  to get `server` mode (`test_hook_events_server.py`) uses the fixture instead: its tests
  run in the suite's mode, and those that only mean something through the server are
  pinned to it.
- **Pinned tests.** A test that only means something in one mode is marked
  `agent_api("<mode>", reason="...")`; in the other mode's run it is reported as skipped
  with "agent API <mode> only: <reason>", never dropped silently. The pull request lists
  every pinned test.
- **CI.** The job `integration` gains the matrix axis `agent-api: [inprocess, server]`
  beside Python and shard; each cell runs `--agent-api ${{ matrix.agent-api }}`; its name
  and junit report carry the mode. `ci-ok` already needs the job `integration`, so it
  requires every cell of both modes. `tests/test_ci_workflow.py` checks the new matrix.
- **The time.** The job's time before (main) and after (this branch), each shard and the
  sum, goes into the tracker task and the pull request; the human decides the budget (Q-3)
  by it. The growth is judged by the longest shard, the time a pull request waits (the
  human's answer, 2026-12-03): a second mode is a second full run, so the sum of the
  shards grows by at least 100 % whatever the layout, and is recorded for information
  (public repository, free standard runners). Both modes run on both Pythons.
- **docs/testing.md:** the two modes, the fixture, the markers, the local run.

## Scope

In: `tests/integration/conftest.py` (the option, the server in `isolated`, the markers),
`tests/conftest.py` or `tests/shard.py` where the option is registered, `pyproject.toml`
(the markers), the integration tests that start a server (marked or moved to the fixture),
`.github/workflows/ci.yml`, `tests/test_ci_workflow.py`, the `Makefile`
(`AGENT_API`), docs/testing.md, a new integration test of the fixture itself.

## Out of scope

- **Product code.** `server` mode today changes only the hooks' path, so the whole suite
  must pass in both modes. A test red only in `server` mode is a finding about the product:
  the build stops and asks the lead whether it is this task or a new one.
- **The spec's numbers** (timeouts, retention): measured by a later part of the move.
- **Growing the isolation test** (the sessions' passes and tools in the server): later
  parts, each with the tests of its own behaviour.
- **`make check` in both modes.** It stays in the default mode: a full local run already
  takes the machine lock for many minutes; CI runs both.
- **CHANGELOG.** Users see nothing; no line.
- **Deciding the CI budget (Q-3).** The human decides it by the measured number.

## Acceptance

- AC-1. `uv run pytest -m integration --agent-api server` runs each test with its own
  `lado server` on its own `LADO_HOME`; a fake agent's hooks reach that server (rows of kind
  `hook` in `agent_requests`); the server is gone at the test's end.
- AC-2. Without `--agent-api`, or with `inprocess`, the suite runs as before: no server is
  started by the fixture and `agent_requests` stays empty for the hooks.
- AC-3. The fixture's own test is shown red first (before the fixture exists).
- AC-4. The whole integration suite passes in both modes locally (`-n auto`) and on CI.
- AC-5. CI's `integration` runs both modes on both Pythons in three shards each; `ci-ok`
  fails when any cell fails; `tests/test_ci_workflow.py` checks the matrix, the command and
  the junit report's name.
- AC-6. Every test pinned to one mode carries its reason, shows as skipped with it in the
  other mode, and is listed in the pull request; at most 5 files carry a pin without asking
  the lead.
- AC-7. The job's time before and after, each shard and the sum, is in the tracker task and
  the pull request.
- AC-8. docs/testing.md says how to run either mode locally and what the fixture does.

## Impact

Tests, CI and docs only; no product code, no schema, no CLI change: a patch-level change.
The CI run grows by a second full integration run (see the time in the pull request).
