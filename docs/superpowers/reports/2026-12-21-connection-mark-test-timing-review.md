# LAD-426 connection-mark-test-timing: review report

Pull request #473 `fix/lad-426-lost-mark-test-timing` → `main`. Scale: tweak, test only.
Head reviewed: `8d96ccd3`. `tests/ui/test_connection.py::test_the_mark_says_it_after_2_s_and_goes_when_the_server_is_back`
failed once in CI (run 50834973797, ui 4): its "a shorter drop shows nothing" check came
1 s after `server_run.stop()` returned, while the server ends the event stream at the
stop's start, so on a slow stop the UI's 2 s had already passed. The test now runs the
stop in a one-worker `ThreadPoolExecutor`, counts its 1 s from just before it, then waits
for the stop (`STOP_TIMEOUT + 5`) and re-raises its error. The UI is not at fault: its 2 s
run from the drop (`web/src/live.ts`), as `connection-loss` requires.

## Rounds

1. Local, precision, over `origin/main..8d96ccd3`, with the spec check: two minor
   findings, both declined (below). External round 1 (Claude Code GitHub Action, read
   `tests/ui/test_connection.py`; not the openspec files, nor `app.py`/`run.py`, whose
   hub-close order was verified locally): no blocker, one minor remark, one residual risk,
   one nit merged into a local finding.

External rounds used: 1 of 1. Result: converged; CI on `8d96ccd3` green (`ci-ok`), smoke
skipped (diff within ci.yml's skip list).

## Findings

- Confirmed and fixed: none needed.
- Declined, minor: the "nothing yet" check can be vacuous when the SIGTERM and the hub's
  close come over 1 s after `start` (inherent to counting from before the stop; seeing the
  drop would need a browser hook into `EventSource`); the proposal says the streams end
  "first", while in a container `stop_for_container` runs before `hub.close()` (a later
  drop only moves the check earlier, wording only); when an `expect` inside the executor's
  `with` fails, the stop's own error is hidden behind it (the test still fails, the `again`
  fixture stops the server in teardown).
- Refuted: none.

## Checks

`make lint` green; `uv run pytest -m ui -n0 <node id>` 1 passed; `uv run pytest -m ui -n
auto tests/ui/test_connection.py` 16 passed; `openspec validate connection-mark-test-timing
--strict` valid. By the developer's report: red at the "nothing yet" check with a 1.5 s
sleep after the stop on the old test, green on the new; 10 of 10 runs under load. PR CI on
`8d96ccd3` all green (ui 1-4 included).

## Residual risk

- A machine stall over ~1 s (the main thread's wait or the browser late) together with an
  early drop can still fail the test falsely; far rarer than the fixed cause, and no test
  can remove it.
- `make test`, integration, smoke and live tests not run locally (no code under `src/`
  changed); CI ran the unit, integration and UI tests green.
