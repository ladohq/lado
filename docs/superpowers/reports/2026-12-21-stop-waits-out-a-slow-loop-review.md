# LAD-429 stop-waits-out-a-slow-loop: review report

Pull request #476 `hotfix/lad-429-stop-loop-wait` → `main`. Scale: hotfix.
Head reviewed: `19252de6`. A stop (`lado stop`, `lado stop --all`, the UI's Stop) waits for
the session's loop up to three loop intervals plus the database's lock wait
(`state.BUSY_TIMEOUT`, 10 s) instead of three intervals, and returns as soon as the loop
has ended; `stop --all` (and its path on an older schema) waits all loops within one
shared deadline. The flaky `test_a_home_deleted_right_after_lado_stop_stays_deleted`
checks the lock at once and waits for the loop's process to be gone. CHANGELOG line under
0.52.0 (unreleased), Fixed.

## Rounds

1. Local, precision, over `origin/main...23f87035`: findings F1-F3, sent to the developer.
2. Local, precision, over the delta `23f87035..19252de6` (`6687a889`, `bb3a758e`, the merge
   of main): no new findings. External round 1 (Claude Code GitHub Action, request
   18:08:14Z, finished 18:09:08Z): no blocking findings, four minor remarks (F4-F7).

External rounds used: 1 of 1. Result: converged; CI on `19252de6` green (`ci-ok`).

## Findings

- F1 (local, important, fixed in `6687a889`): the new integration test could freeze the
  `lado loop` process with SIGSTOP before it took its lock; the test now waits for
  `loops(session) and loop.running(session)` first.
- F2 (local, important, fixed in `19252de6`): the pull request conflicted with main on
  CHANGELOG.md, so CI did not run; main merged, both entries kept.
- F3 (local, minor, fixed in `6687a889`): `_kill_for_migration` (`stop --all` on an older
  schema) waited each loop a full ceiling, against "once for all its sessions"; one
  deadline now, with a unit test.
- F4 (external, minor, declined): the ceiling allows one database lock wait per pass
  though a pass makes several calls; the bound is the design's, chosen by the human, and a
  later loop fails loudly naming `loop.log`.
- F5 (external, minor, declined): `timeout=10` literals outside `state.py`
  (`server/feed.py`, `uninstall.py`, `self_update.py`); outside AC-5, recorded as found on
  the way.
- F6 (external, refuted): the second SIGCONT in `finally` hits a zombie child or the
  running server, never ESRCH.
- F7 (external, refuted): the unit test's 1.5 s bound is enough.

## Checks

`make lint` green; unit `tests/test_runtime.py tests/test_loop.py` 465 passed (round 1 with
`test_state.py`, 673 passed); `make test` 7533 passed (developer). Integration:
`test_session_loop.py` inprocess 17 passed, server 16 passed and 1 flake (green twice
alone); round 2 the new test and the "home deleted" test 2 passed in each mode; 40 target
runs under load without a failure (developer). `openspec validate
stop-waits-out-a-slow-loop --strict` and, at archive, `openspec validate --specs --strict`
green. PR CI: `ci-ok` green.

## Residual risk

- The new test's red on main's code was not reproduced by the reviewer; it rests on the
  mechanism (a 1.5 s freeze against the old 0.75 s ceiling) and the developer's report.
- `runtime.py` changed (`stop_all`, `_kill_for_migration`, `_wait_for_loop`); no provider
  is touched, so no live tests before the merge.
- Found on the way: the busy-timeout literals of F5 (P3, XS); the flake
  `test_the_loop_types_a_swallowed_message_again` is in BACKLOG.md (`bb3a758e`).
