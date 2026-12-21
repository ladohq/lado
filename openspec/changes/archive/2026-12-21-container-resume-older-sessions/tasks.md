## 1. Red first

- [x] 1.1 The gate of the resume pass in `tests/integration/fake_provider.py`
  (`LADO_TEST_RESUME_GATE`, design D4) and the integration test in
  `tests/integration/test_container_sessions.py`: the container's server starts first, then
  the session is stored, and the pass lists and decides on it while its tmux session does
  not exist yet. Run on `main`'s code in both modes (`--agent-api server`,
  `--agent-api inprocess`). Check: red in both (the pass decides to resume the session;
  the start fails or ends with `agents: none`); command and output in the build report.

## 2. The resume pass takes only what ran before it

- [x] 2.1 The latest take of a session (D1, D2) and `resume_at_start(..., since=...)`
  with `_to_resume` applying it, compared as instants to the millisecond, and
  `state.add_session` writing `created_at` with milliseconds (D1);
  `resume_sessions` passes `server_run.STARTED`. Check: the unit tests of D4, a take
  0.2 s on either side of `since` and a new session's `created_at` with milliseconds
  among them, the two fakes of `tests/test_server_container.py` updated, in `tests/test_runtime.py` and `tests/test_server_container.py`; the
  existing `resume_at_start` tests unchanged and green.
- [x] 2.2 `SessionStarting` raised by `_claim_session` and taken as "runs already" by
  `resume_at_start` (D3). Check: its unit test; the existing tests of `SESSION_STARTING`
  green.
- [x] 2.3 1.1 green in both modes, and the whole of
  `tests/integration/test_container_sessions.py` run 10 times in a row in each mode with
  `-n 16` beside a CPU load (e.g. `stress`-like `yes` processes, one per CPU). Check: the
  counts in the build report, no failure.

## 3. Docs and the regression run

- [x] 3.1 `docs/design/modules.md` (the resume pass: only sessions taken before the
  server's start; a start under way is "runs already"), `resume_at_start`'s docstring,
  CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: a session started in the first
  seconds after LADO's container starts no longer loses its supervisor. Check: read
  against the code.
- [x] 3.2 The regression run: `make lint`, `make test`, the changed integration files with
  `-m integration` in both modes, `openspec validate container-resume-older-sessions
  --strict` and the trial archive. Check: the numbers in the build report.
- [ ] 3.3 Manual check. lado-check has no Docker: the lead runs there what needs none (a
  `lado server` with `LADO_CONTAINER=1` started while `lado start` of a new session is
  under way, the session's supervisor idle, `server.log` not naming it); CI's container
  cells cover the image. The human's Mac with Docker Desktop is optional: the pull request
  carries a block (`docker compose up -d`, then at once a new session from the UI; it
  starts, `docker logs` does not name it as resumed). Check: the checklist and its results
  in the build report. Not checked yet: the lead runs it on lado-check; the pull request
  carries both blocks.
