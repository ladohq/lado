## 1. The ceilings

- [x] 1.1 By hand, before the fix: in `tests/fake_model_server.py`, put `time.sleep(0.4)`
  before every answer of the server, and run
  `uv run pytest -n0 "tests/test_server_model_settings.py::test_a_saved_server_s_probe_says_its_api_is_late_not_missing"`:
  it fails with "does not answer (no answer in 0.3 s)" (AC-2). Quote the failure in the build
  report; keep the stall for 1.3.
- [x] 1.2 Before the fix, the summed time: run the tests that take `short_ceilings` (the unit
  ones by `-k`, and the integration test with `-m integration`) with `-n0 --durations=0` and
  note the sum of their call times (AC-3).
- [x] 1.3 `tests/conftest.py`: the fixture `short_ceilings` sets `model_servers.TIMEOUT` and
  `model_servers.LATE_TIMEOUT` to 1.5, its docstring saying the ceilings are short so a held
  POST does not cost the users' 20 s, and 1.5 s so a request that must answer outlives a
  stall of a loaded runner (LAD-337). Remove the fixture from `tests/test_model_servers.py`,
  `tests/test_model_settings.py` and `tests/test_server_model_settings.py`; in
  `tests/integration/test_model_server_probe.py`, `test_a_late_api_is_named_so_by_the_probe_and_by_model_add`
  takes `short_ceilings` instead of its two `setattr` lines, and its docstring stays true
  (AC-1). With the stall of 1.1 the command of 1.1 passes; quote it; remove the stall.
- [x] 1.4 The tests of the fixture ten times in a row with `-n auto`, each run's exit status
  read (not piped), and the summed time of 1.2 again; the build report gives both sums
  (AC-3).

## 2. Docs

- [x] 2.1 `docs/testing.md`, the paragraph on `tests/fake_model_server.py`: a held POST is
  tested under the fixture `short_ceilings` (`tests/conftest.py`), 1.5 s for both ceilings
  instead of the users' 5 s and 15 s, as a request that must answer missed 0.3 s on loaded CI
  runners (LAD-337). Check: read it.

## 3. Checks

- [x] 3.1 `make lint`, `make test`, `uv run pytest -m integration -n0 tests/integration/test_model_server_probe.py`,
  `openspec validate model-probe-test-ceilings --strict` (AC-4).
- [ ] 3.2 Before the pull request: `git fetch origin` and check the branch against
  `origin/main` for conflicts (the run task/lad-336 changes `tests/test_tmux.py`, the epic M1
  of lad-321 `tests/conftest.py` may change too); the pull request's CI green and its
  description names the cause (AC-4).
