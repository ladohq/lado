"Under load" below: busy loops on twice the CPUs in the background (`nproc` × 2 of
`while :; do :; done &`), killed after the runs. Each repeat is a shell loop with every run's
exit status read, never piped into `tail` or `grep`. A probe is a temporary edit, never
committed. A foreign hook found changing state stops the work: say so to the supervisor.

## 1. Reproduction

- [x] 1.1 Probe: a sleep of about 0.5 s between `state.set_status(session, agent, state.BUSY)`
  and `state.confirm_sent(...)` in `hooks.py` (`PROMPT_SUBMIT`). Run the test as it is with
  `-m integration -n0`, in both `--agent-api` modes: it fails at `after == before` on the
  "pause" message's state. Quote the failure (AC-2).

## 2. The fix

- [x] 2.1 `tests/integration/test_hook_events_server.py`, in
  `test_a_hook_with_another_agent_s_token_changes_nothing`: after the busy wait,
  `wait_for` the "pause" message (lado → supervisor) in `state.DELIVERED` and
  `agent_helpers.paused(SESSION, "supervisor", 1)`, with a comment that the turn-start hook
  confirms its messages after it sets the agent busy. With the probe of 1.1 the test passes in
  both modes; remove the probe (AC-1, AC-2).
- [x] 2.2 20 runs in each mode under load, green; counts in the build report (AC-3).

## 3. Findings and checks

- [x] 3.1 Findings on the way go to `BACKLOG.md` in a commit of their own (P0-P3, `Size:`,
  `Why here:`, Found: date and branch).
- [x] 3.2 `make lint`, `make test`, `uv run pytest -m integration -n auto
  tests/integration/test_hook_events_server.py`, each exit status read, green (AC-4).
- [x] 3.3 `openspec validate foreign-token-test-wait --strict` and the trial archive of
  `.lado/sdlc.md`, Checks, with `--skip-specs`.
- [ ] 3.4 The pull request's description gives the cause as in proposal.md, Why; `ci-ok`
  green (AC-4).
