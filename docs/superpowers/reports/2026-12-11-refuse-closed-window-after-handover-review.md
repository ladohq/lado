# LAD-386 refuse-closed-window-after-handover: review report

Pull request #442 `hotfix/lad-386-closed-window-refusal` → `main`. Scale: hotfix, review
depth precision. Head reviewed: `a418f8e5`. A message to an agent whose window is closed
is refused with `WINDOW_CLOSED` also when the session's pass took the message from the
queue before the sender's own hand-over and the recipient has not confirmed it; before,
`_deliver` answered `sent` (the flaky
`test_a_message_to_a_closed_window_is_refused_with_its_reason` in `server` mode).

## Rounds

1. Local, precision, `origin/main...a418f8e5`: R1.
2. External 1 (Claude Code GitHub Action, request 07:31:29Z, finished 07:31:48Z): E1;
   it read `src/lado/runtime.py` (risky) in full, not the tests or the openspec files.

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

- Declined: R1 (minor): the requirement's "another process typed it" is narrower than the
  code, which also covers a batch handed over for a turn-end hook to print (also `sent`);
  same behaviour, and the code comment and `docs/design/agents.md` already say "a hook or
  the session's pass".
- Refuted: E1: a `sent` message to an agent whose window has not opened yet (mid-spawn)
  would be refused; unreachable, as `state.take_pending` hands a queue over only to an
  agent that is idle or background, so no message reaches `sent` for a starting agent.

Checked with no finding: a worker finished in between keeps `no running agent`
(`close_worker` drops its messages before it kills the window); `delivered`/`read` answer
`sent` with no tmux call; `TmuxError`/`TmuxMissing` on the list leave `sent`; one rule of
a closed window (`_window_missing`), no provider detail, no new field or state, no silent
drop.

## Checks

- Reviewer: `make lint` green; `tests/test_runtime.py` and `tests/test_mcp_server.py`
  505 passed; the new race tests against main's `runtime.py`: 2 failed, on the branch
  10/10 of the related tests pass; `openspec validate` of the change and the trial
  archive green (100/100).
- Developer: `make test` 7281 passed; the integration files server 46, inprocess 19
  passed. The repeated integration run: at `-n 8`, 40 repeats, main did not reproduce the
  fault (40/40), so the design's "fails at least once on main at -n 8" was not met as
  written; at `-n 16`, 200 repeats, main failed 9 times and the branch passed 200/200.
- CI: run 48736770195 on `a418f8e5`, attempt 1, 33/33 including `ci-ok`.
- Not run: live tests (the change touches `runtime.py`; the human may run them).

## Residual risk

Low. One extra `tmux list-windows` only on this rare path. A message typed and then left
unconfirmed by a window closed before it took it is now refused instead of answered
`sent`, which matches the refusal's promise: the window check reports it as not delivered.
