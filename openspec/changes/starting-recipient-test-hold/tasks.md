"Under load" below: busy loops on twice the CPUs in the background (`nproc` × 2 of
`while :; do :; done &`), killed after the runs. Each repeat is a shell loop with every run's
exit status read, never piped into `tail` or `grep`. A probe is a temporary edit, never
committed. A held test that still gets `sent` stops the work: say so to the supervisor.

## 1. Reproduction

- [x] 1.1 Probe: in the test as it is, between `runtime.start_session` and
  `runtime.send_message`, wait (`wait_status("supervisor", state.IDLE)`) and drop the
  `starting` assert. Run it with `-m integration -n0` in both `--agent-api` modes: it fails
  at the reply with `sent`. Quote the failure (AC-2).

## 2. The fix

- [x] 2.1 `tests/integration/test_agents.py`,
  `test_a_message_sent_while_the_supervisor_starts_is_delivered`: takes `monkeypatch` and
  `tmp_path`; sets `FAKE_AGENT_START_HOLD` to `tmp_path / "ready"` before the start;
  asserts `starting` and the reply `queued; supervisor is starting`; touches the file; the
  waits that follow stay. The docstring says the start is held so the message is sent
  while the supervisor is starting for certain. Probe: a `time.sleep(2)` between the start
  and the send (the held supervisor stays `starting`); the test passes in both modes;
  remove the probe (AC-1, AC-2).
- [ ] 2.2 20 runs in each mode under load, green; counts in the build report (AC-3).
  Not met in full: 37 of 40 green (inprocess 18, server 19); none of the other 3 failed at
  the reply or the hold: a retyped message ran out of attempts, a `lado loop` process was
  left at teardown, the fixture's server did not come up; each is in `BACKLOG.md`.

## 3. Findings and checks

- [x] 3.1 Findings on the way go to `BACKLOG.md` in a commit of their own (P0-P3, `Size:`,
  `Why here:`, Found: date and branch).
- [x] 3.2 `make lint`, `make test`, `uv run pytest -m integration -n auto
  tests/integration/test_agents.py`, each exit status read, green (AC-4).
- [x] 3.3 `openspec validate starting-recipient-test-hold --strict` and the trial archive
  of `.lado/sdlc.md`, Checks, with `--skip-specs`.
- [ ] 3.4 The pull request's description gives the cause as in proposal.md, Why; `ci-ok`
  green (AC-4).
