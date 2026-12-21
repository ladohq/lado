# LAD-384 container-resume-older-sessions: review report

Pull request #462 `hotfix/lad-384-container-resume-race` → `main`. Scale: hotfix. Head
reviewed: `8c0299e9`. The container's start resumes a not-stopped session whose tmux
session is gone only when its latest take (its creation or its latest `session_resume`)
was before the UI server's start (`server_run.STARTED`), compared as instants to the
millisecond; `state.add_session` writes `created_at` with milliseconds. A resume refused
because the server's process is starting that session (`SessionStarting`) is "runs
already", not a failed resume. The integration test holds the real order (server start,
then the session stored, then the pass deciding on it before its tmux) with a test-only
gate in `tests/integration/fake_provider.py`; seen red on main in both modes.

## Rounds

1. Local, precision (widened over `runtime.py` and `state.py`) over
   `origin/main...8c0299e9`, checked against the spec: L1, L2, R1. External round 1
   (Claude Code GitHub Action, read `runtime.py`, `state.py`, `server/run.py`,
   `fake_provider.py`, `test_container_sessions.py`): E1-E3.

External rounds used: 1 of 1. Result: converged; CI on `8c0299e9` green (one smoke flake
rerun, below).

## Findings

- Confirmed, declined:
  - L1 (minor): the MODIFIED requirement "The container's start resumes its sessions
    after the migration" shortens its list of crashes to stay under the 500-character
    limit of a requirement; the meaning is the same.
  - L2 (minor): when the undo of a failed resume itself fails (`state.fail_resume` in
    `_undo`), the pass says "runs already" instead of "could not resume"; needs two
    failures in a row, and the undo's error is already in the notes and `loop.log`.
  - E1 (minor): `STARTED` is read at call time and reset to `None` at exit; the reset
    runs after the lifespan set `stopping`, which the pass checks before each session.
  - E2 (minor): SQLite's `%f` keeps milliseconds while `STARTED` is a full float; no
    start through the server can fall in the same millisecond as its start.
- Refuted: E3 (the test's gate failing silently: the test fails with "the pass never
  decided; the server said: …").

## Checks

`make lint` green; unit `tests/test_runtime.py tests/test_state.py
tests/test_server_container.py` 616 passed; `-m integration`
`test_container_sessions.py` 6 passed in each mode; the new test red on main's code in
both modes with CI's text; `openspec validate --strict` and the trial archive green; the
developer's `make test` 7507 passed. CI run 50752514283: `smoke ubuntu-latest codex`
(`test_the_session_s_model_reaches_the_cli[codex]`, `Address already in use`) failed on
attempt 1 and passed on the rerun: a flake.

## Residual risk

- R1: a container clock that ran ahead before a restart makes a killed container's
  session read as taken after the start; it is then not resumed and `docker logs` says
  nothing. Not checked.
- `make test-container` not run locally (no Docker); CI's container cells on amd64 and
  arm64 green.
- Task 3.3: the manual check (lado-check, the optional Mac block) was still open at the
  merge.
- Live tests not run; the change does not touch how LADO talks to agent CLIs.
