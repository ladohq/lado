Task: LAD-385

## Why

Symptom: the smoke test
`tests/smoke/test_smoke.py::test_each_cli_lists_and_calls_lado_s_tools_in_server_mode[kilo]`
fails now and then on macOS at its teardown with "processes left after the test, killed:
… lado.cli server --started-by hook:smoke/supervisor"; a rerun passes (PR #434, run
48403034861, job "smoke macos-latest kilo", first attempt).

Cause: the test's fixture `server_mode` stops the test's `lado server` with
`server_run.stop()` and lets its lock go before the agents' processes have ended. In
`server` mode an agent's hook that finds no server listening starts one
(`agent_client._ask_for_server`, lado.server_start), on purpose; only the agent's end hook
(`--stop`) starts none. The order of the teardown is: the test's `runtime.stop_session`
kills the session's tmux windows, `server_mode` stops the server, then `isolated`
(`tests/real_clis.py`) kills the tmux server and sweeps the test's processes for 10 s. A
Kilo hook other than its end hook ran after the server's stop, found the lock free, and
started the server named `--started-by hook:smoke/supervisor` (the fixture's own server
has no `--started-by`); the sweep killed it and failed the test. The integration tests
had the same hole and closed it: their `isolated` holds the server's lock
(`server_run.keep_down`, `held_down`) from the tmux kill to the end of the sweep, and the
spec `test-processes` says so for them ("A test keeps a server down by holding its
lock"). The smoke and live tests' `server_mode` fixtures were written later without it;
the live one is a copy of the smoke one.

Which Kilo event came late is not known, and the change does not depend on it: a failed
smoke keeps its evidence (`hooks.log`, `lado log`, the agents' folders) only for a failure
in the test's body (`real_clis.keep_evidence` skips the teardown report), so this failure
uploaded only `smoke-kilo.log`; and the evidence has no `server.log`, where the server
writes who started it.

Not LAD-381's cause: that one was the integration test's own `alive()` racing with init's
reaping; here the leftover is a new server started after the stop (artifact
`task/lad-381/design`).

Options weighed:

- A (taken): the smoke and live tests keep the server down by its lock from its stop to
  the end of the leftover sweep, as the integration tests do, through one shared fixture in
  `tests/real_clis.py`. A late hook then starts nothing; what it carries goes to the
  launch's queue and a line of `hooks.log`. Long-term cost: one fixture instead of two
  copies, the same rule as the integration tests.
- B: wait a while after the session's stop before stopping the server, or stop it again in
  the sweep. Timing-based: a hook later than the wait leaves the server again. Rejected.
- C: LADO itself refuses a start of the server from the hooks of a stopped session. The
  hook client reads no state (lado.agent_client), so it would need a mark of each launch
  that the stop removes: hooks, providers and the session's stop change for a case where a
  started server is harmless (in `server` mode the server is meant to run all the time;
  `lado update` and `lado uninstall` already keep it down by its lock), and it would not
  cover a test whose body failed before its stop. Rejected; asked the human whether the
  product's behaviour should change (Questions for the human in `design`).

## What Changes

- `tests/real_clis.py`: one fixture `server_mode` for the smoke and the live tests (the two
  copies in `tests/smoke/test_smoke.py` and `tests/live/test_live.py` removed). It starts
  the test's `lado server` as before; at its teardown it stops the server and holds its
  lock (`server_run.keep_down`) and hands the lock to `isolated`, which closes it only
  after its tmux kill and its leftover sweep. A server a hook started meanwhile is stopped by
  `keep_down`.
- The test helpers that hold a server down (`take_down`, `held_down` of
  `tests/integration/conftest.py`) move where both conftests reach them
  (`tests/agent_helpers.py`), so the integration and the real-CLI tests share one.
- A smoke or live test whose teardown finds processes left keeps its evidence before it
  fails, as a failure in its body does, and names the folder in the failure; the CI cell
  then uploads it (`scripts/smoke_ci.py` copies the evidence folder on red). The evidence
  of every agent test gains `server.log` of the test's LADO home.
- docs/testing.md: the live/smoke evidence paragraph and the `server_mode` sentence.
- Neither a minor nor a patch of its own: tests and their documents only, users see
  nothing; no CHANGELOG.md line, no API, schema, MCP, CLI or UI change.

## Scope

- `tests/real_clis.py` (`isolated`, the shared `server_mode`), `tests/smoke/test_smoke.py`,
  `tests/live/test_live.py`, `tests/integration/conftest.py`, `tests/agent_helpers.py`
  (the held-down helpers, `server.log` in the evidence), their unit tests, docs/testing.md.
- The spec `test-processes` through the delta.

## Out of scope

- A change of LADO's behaviour for the hooks of a stopped session (option C): see Why;
  the human's answer decides whether it becomes a task of its own.
- `src/lado/agent_client.py`, `server_start.py`, `server/run.py`: not at fault.
- Which Kilo event comes late: the kept `hooks.log` names it next time; no by-hand hunt on
  macOS for it.
- A retry inside pytest: the settings forbid it.

## Acceptance criteria

- AC-1: with the lock held by the shared fixture's teardown, a hook of an agent of the
  test's home that needs an answer starts no server: the sweep finds no `lado server`, and
  `hooks.log` has the hook's line ending "; queued".
- AC-2: the smoke and live tests have one `server_mode` (in `tests/real_clis.py`); the
  integration and real-CLI tests one pair of held-down helpers.
- AC-3: a smoke or live test whose teardown sweep kills a process keeps its evidence
  (`hooks.log`, `server.log`, `lado log`) in a folder under `real_clis.EVIDENCE` named in
  the failure; a teardown that kills nothing keeps nothing.
- AC-4: `make lint`, `make test`, the changed integration files under `-m integration`,
  `openspec validate server-mode-smoke-kept-down --strict` and the trial archive pass; the
  pull request's CI is green without reruns of failed jobs, smoke macOS kilo included, and
  the smoke cells of macOS and Linux for kilo pass on two more runs by `workflow_dispatch`
  on the branch.

## Impact

- Tests and docs/testing.md; `openspec/specs/test-processes/spec.md` at archive.
- Users: nothing changes.
