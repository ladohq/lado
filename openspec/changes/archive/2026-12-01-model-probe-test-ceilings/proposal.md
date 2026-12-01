Task: LAD-337

## Why

Symptom: `tests/test_server_model_settings.py::test_a_saved_server_s_probe_says_its_api_is_late_not_missing`
failed in CI, `unit (3.10)` of PR #384 (run 46496453081, attempt 2, job 142131781386,
2026-11-30): saving the server was refused with "http://127.0.0.1:42095 does not answer (no
answer in 0.3 s)". The rerun passed; the pull request did not touch the probe.

It is not the only one. In the failed unit jobs of the last 300 CI runs (2026-11-15 to
2026-11-30, read by the analyst from the jobs' logs), four of fourteen failures are tests that
cut the probe's ceilings to 0.3 s and 0.6 s, each a different test:

- job 142131781386: the test above, "does not answer (no answer in 0.3 s)";
- job 136266629443: `test_model_servers.py::test_a_post_that_answers_the_second_time_proves_its_api`,
  "does not answer (no answer in 0.3 s)";
- job 135770201813: `test_server_model_settings.py::test_a_probe_s_own_reason_stays_before_a_late_api`,
  `TypeError: 'NoneType' object is not subscriptable` (the check gave no probe: the server
  was found not answering);
- job 135128551143: `test_model_servers.py::test_a_late_control_is_asked_again_and_still_proves_nothing`,
  `assert 1 == 2` (the control POST counted once: a request reached the fake server after
  the probe stopped waiting).

Cause: the test's ceilings, not LADO. The probe (`model_servers.probe`) cuts every request at
`TIMEOUT` (users: 5 s) and asks a POST with no answer once more, cut at `LATE_TIMEOUT` (users:
15 s). To test a POST that never answers (`fake_model_server.Held`) without waiting 20 s, the
fixture `short_ceilings` sets them to 0.3 s and 0.6 s, a copy of it in each of three test
files (`test_model_servers.py`, `test_model_settings.py`, `test_server_model_settings.py`) and
the same two lines in the integration test `test_a_late_api_is_named_so_by_the_probe_and_by_model_add`.
But the ceilings cut every request of the probe, not only the held ones: the first
`GET /v1/models`, which must answer or the server "does not answer"; the GETs beside the held
POST, which tell the server's kind; and the POST asked again, which `late-once` and
`late-control` answer the second time. On a loaded runner a request to the fake server on
`127.0.0.1` sometimes takes longer than 0.3 s, and the test fails on a request it needs
answered. Measured by the analyst in LADO's container (16 CPUs), 300 GETs to the fake server
in a row: 0.3 ms median and 2 ms at most idle; 3 ms median, 16 ms p99 and 50 ms at most with
256 processes spinning on the CPUs. So 0.3 s is exceeded only by a stall of the runner (CI's
shared machines; BACKLOG.md's "`make check` fails on timeouts" names load averages of
150-420 on the agents' machine), and the margin belongs in the test's ceilings. It is the class
of LAD-317 and LAD-295.

For users nothing changes: the product's 5 s and 15 s stay, and nothing says they are wrong.

Options weighed:

- A (taken): one fixture `short_ceilings` in `tests/conftest.py`, used by the three unit
  files and the integration test, sets both ceilings to 1.5 s. A request that must answer has
  five times the ceiling that failed and thirty times the slowest answer measured under
  load; a held POST still runs into the ceiling, so every test keeps its assertions. Long-term
  cost: the tests that hold a POST wait 3 s a probe instead of 0.9 s, about 25 s more over
  the suite's workers (11 s of such waits today, by `--durations`); one place to change the
  numbers instead of four.
- B: cut the ceiling only for the held requests (the test patches `model_servers.ask` to
  give a POST a short ceiling and a GET a long one). It does not work without a product
  change: `ask_all` waits for a whole batch until one deadline, so a GET beside a held POST
  is cut at the POST's ceiling anyway. Changing `ask_all` for the tests' sake would change
  how users' probes wait. Long-term cost: a product change for a test.
- C: give a fake server's held request an instant "timeout" (patch the probe's request to
  raise `TimeoutError` for a held path). No waiting at all, but the tests would no longer
  prove that a real silent POST runs into the ceiling and is asked again; it mocks the thing
  tested. Long-term cost: the late path's timing proven nowhere but in the slow resolver's
  test.

## What Changes

- `tests/conftest.py`: the fixture `short_ceilings` sets `model_servers.TIMEOUT` and
  `model_servers.LATE_TIMEOUT` to 1.5 s, its docstring saying why the ceilings are short and
  why not shorter (LAD-337).
- `tests/test_model_servers.py`, `tests/test_model_settings.py`,
  `tests/test_server_model_settings.py`: their own `short_ceilings` removed; the tests take
  the shared one, unchanged.
- `tests/integration/test_model_server_probe.py`: `test_a_late_api_is_named_so_by_the_probe_and_by_model_add`
  takes the fixture instead of its two `monkeypatch.setattr` lines.
- `docs/testing.md`: the paragraph on `tests/fake_model_server.py` names the fixture, its
  1.5 s and why.
- Neither a minor nor a patch of its own: tests and docs only, users see nothing, so no
  CHANGELOG.md line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/conftest.py`, the three unit test files and the integration test above,
  `docs/testing.md`. Nothing in `src/` or `web/`.

## Out of scope

- `src/lado/model_servers.py` (`TIMEOUT` 5 s, `LATE_TIMEOUT` 15 s, `ask_all`): the product
  behaves as its spec says; options B and C above.
- The other tests that patch `model_servers.TIMEOUT` (`test_hanging_server_does_not_answer`
  0.5 s, `test_a_slow_resolver_is_cut_at_the_limit` 0.3 s, `test_a_silent_server_costs_one_ceiling`
  `LIMIT_TIMEOUT` 0.2 s, and the git servers' and doctor's tests at 1-2 s): checked. The
  first three need no request answered within the ceiling, they test that a silent one is
  cut; the git servers' and doctor's ceilings are 1 s or more and none failed in the 300 runs.
- A delta spec: no rule of LADO changes, only how its tests wait; the change is archived with
  `--skip-specs`.
- A rerun inside pytest: the settings forbid automatic retries in pytest.
- `src/lado/hooks.py`, `mcp_server.py`, `mcp_stdio.py` and the hook events of `providers/`
  (the neighbouring session's epic M1): untouched.

## Acceptance criteria

- AC-1: One fixture `short_ceilings`, in `tests/conftest.py`, sets `TIMEOUT` and
  `LATE_TIMEOUT` to 1.5 s; no test file defines its own; the integration test
  `test_a_late_api_is_named_so_by_the_probe_and_by_model_add` uses it; no assertion of these
  tests changes.
- AC-2: The margin is shown to reach the failure: with a stall of 0.4 s put by hand before
  every answer of the fake server (`fake_model_server.py`), the CI failure comes back under
  the old ceilings ("does not answer (no answer in 0.3 s)" for
  `test_a_saved_server_s_probe_says_its_api_is_late_not_missing`) and the test passes under
  the new; the build report quotes both; the stall is not committed.
- AC-3: The tests of the fixture run ten times in a row with `-n auto`, each run's exit
  status read, all pass; the build report gives their summed time before and after
  (`--durations`).
- AC-4: `make lint`, `make test`, `uv run pytest -m integration -n0 tests/integration/test_model_server_probe.py`
  and `openspec validate model-probe-test-ceilings --strict` pass; the pull request's CI is
  green.

## Impact

- `tests/conftest.py`, `tests/test_model_servers.py`, `tests/test_model_settings.py`,
  `tests/test_server_model_settings.py`, `tests/integration/test_model_server_probe.py`,
  `docs/testing.md`.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a defect of a test with a clear symptom; review by precision.
- 1.5 s for both ceilings: five times the 0.3 s that failed four times in 300 runs, thirty
  times the slowest answer measured with 256 processes on 16 CPUs, still below the users' 5 s
  so the late path is tested on a shorter clock; `LATE_TIMEOUT` equal to `TIMEOUT`, not
  longer as for users, because what the re-asked POST must beat in the tests is the same
  stall and a longer one would only add wait.
- One shared fixture instead of four copies: one source of truth for the numbers (AGENTS.md),
  so the next margin is changed once.
- No new test: the existing tests are the ones at risk, and AC-2 proves the margin by hand;
  `test_the_limit_is_five_seconds` and `test_a_late_post_is_asked_once_more_with_a_longer_ceiling`
  keep proving the users' values.
- Neutral core: the probe is the same for every CLI; nothing provider-specific is touched.
