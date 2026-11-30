## 1. The test

- [ ] 1.1 By hand, before the fix: in `test_an_outside_token_is_taken_over_once_and_then_not_used`,
  just before the second `run_in_agent`, type into the supervisor's window
  `tmux.send_text(SESSION, "supervisor", "sleep 3\nagents")` (as `test_mid_turn_messages.py`
  does) and wait for it to be busy, so the script arrives during a turn that makes a LADO tool call; run it alone,
  `uv run pytest -m integration -n0 "tests/integration/test_github_login_takeover.py::test_an_outside_token_is_taken_over_once_and_then_not_used"`:
  it fails with "timed out after 30s waiting for supervisor's script" and the supervisor's
  terminal shows `Messages that came during your turn` with the script (AC-2). Quote the failure
  in the build report.
- [ ] 1.2 `tests/integration/test_github_login_takeover.py`: `run_in_agent` waits for
  `agent_helpers.settled(SESSION, agent)` (with `agent_helpers.wait_for`) before
  `runtime.send_message`, and its docstring says it starts the script only once the agent's
  earlier turn and its reminder are over (AC-1). With the probe of 1.1 the test passes; remove
  the probe.
- [ ] 1.3 The test alone 20 times in a row (the command of 1.1), and
  `uv run pytest -m integration -n auto tests/integration/test_github_login_takeover.py tests/integration/test_git_server_access.py tests/integration/test_git_server_certificate.py`
  3 times in a row, each run's exit status read (not piped); all pass (AC-3). The build report
  gives the counts.

## 2. The backlog

- [ ] 2.1 `BACKLOG.md`, a commit of its own: the entry "Integration tests send a human command
  before the agent's turn and its reminder are over" names the third case,
  `test_github_login_takeover.py`'s `run_in_agent` after `spawn sleep 0` (CI run 46287627704,
  LAD-326); the entry stays open, nothing else changes (AC-4).

## 3. Checks

- [ ] 3.1 `make lint` and `make test` pass (AC-5).
- [ ] 3.2 `openspec validate takeover-test-waits-for-spawn --strict` passes.
- [ ] 3.3 Before the pull request: `git fetch origin` and check the branch against `origin/main`
  for conflicts in `tests/agent_helpers.py` and the fake agent (the session isolation work of
  lad-321 changes them); the pull request's description explains the cause (AC-5).
