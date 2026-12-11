## 1. One way to hold the server down

- [x] 1.1 Move `take_down` and `held_down` from `tests/integration/conftest.py` to
  `tests/agent_helpers.py`; `tests/integration/conftest.py` imports them, its behaviour
  unchanged. Check: the files that use them (`test_agent_api_client.py`, `test_mcp_start.py`,
  `test_mcp_tool_calls.py`, `test_server_passes.py`, `test_server_outage.py`) pass under
  `uv run pytest -m integration -n auto` (AC-2).

## 2. The shared server_mode

- [x] 2.1 `tests/real_clis.py`: a fixture `server_mode` (the smoke's and the live's, one
  copy): starts the test's `lado server` as before; at teardown `take_down()` (stops it and
  any server a hook started, holds the lock), reaps its own process, and leaves the lock
  for `isolated` to close after `kill_tmux_server` and `leftovers.sweep` (a list of held
  locks as `tests/integration/conftest.py`'s `_held_locks`, closed in a `finally`).
  Remove the copies in `tests/smoke/test_smoke.py` and `tests/live/test_live.py` (AC-2).
- [x] 2.2 An integration test (marker `integration`, the fake agent, `own_server`) of the
  order: a server of the test's home started, taken down with the lock held as the shared
  teardown does, then the fake agent's needs-answer hook run in `server` mode; the sweep
  finds no `lado server` and `hooks.log`'s line ends "; queued"; with the lock released
  before the hook (the old order) the same test sees a server started (shown red, not
  committed). Check: the new test under `-m integration -n0` (AC-1).

## 3. Evidence of a teardown that left processes

- [x] 3.1 `tests/agent_helpers.py` `_copy_evidence`: also `server.log` of the home when it
  exists. Unit test in `tests/test_agent_helpers.py` (AC-3).
- [x] 3.2 `tests/real_clis.py` `isolated`: when the sweep killed a process, keep the
  evidence (`keep_evidence`'s folder naming, the session of the test's module) before
  `leftovers.fail_if`, and name the folder in the failure; nothing kept when it killed
  none. Unit test in `tests/test_real_clis.py` with a fake sweep result (AC-3).

## 4. Documents and checks

- [x] 4.1 docs/testing.md: the `server_mode` sentence (one shared fixture, the lock held to
  the sweep) and the evidence paragraph (also a teardown that left processes, `server.log`).
- [x] 4.2 `make lint`, `make test`, the integration files changed or added under
  `-m integration -n auto`; `uv run pytest -m smoke --collect-only -q` and
  `uv run pytest -m live --collect-only -q` collect the server-mode tests (AC-4).
- [x] 4.3 `openspec validate server-mode-smoke-kept-down --strict` and the trial archive
  pass (AC-4).
- [ ] 4.4 The pull request's CI green without reruns of failed jobs, smoke macOS kilo
  included; then `gh workflow run ci.yml --ref <branch>` twice, each run's smoke kilo
  cells on macOS and Linux green; the build report gives the run ids (AC-4).
  Not checked: the smoke kilo cells on macOS and Linux were green on the first attempt in
  all three runs (PR 48732139622, dispatch 48735278296 and 48735293416), but the PR's CI was
  green only after a rerun of two flaky integration jobs (LAD-386, LAD-391), and dispatch
  48735293416 stayed red after two reruns on `test_server_process` (LAD-381) and
  `test_container_sessions` (like LAD-384), tests outside this change; the supervisor took
  the AC as met in substance, the deviation left open for the merge gate.
