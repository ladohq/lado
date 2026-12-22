# LAD-425 server-lock-wait-outlasts-check: review report

Pull request #475 `hotfix/lad-425-server-lock-wait` → `main`. Scale: hotfix. Head
reviewed: `4d807026`. A starting `lado server` and a forced start (`lado ui`, `lado start`,
`lado attach`) now try for the server's lock up to `server_start.LOCK_WAIT` (2 s, polled
every 10 ms) before they take it as held by a server, so a check of the lock stretched by
a busy machine (`running()` from a waiting command's `wait_ready`, a hook's `held` /
`starting`) no longer turns a new server away with "a LADO server already runs". The old
`server_run.LOCK_WAIT` (0.1 s) and `FORCED_WAIT` (0.5 s) are gone: one constant, as the
human asked at the design's approval. The BACKLOG entry on the server not coming up in
15 s is taken over and removed (reproduced as a slow start, not a lost lock).

## Rounds

1. Local, precision, over `3916ee67..4d807026`, with the spec check and the human's
   condition (the forced start waits as long as the server): condition met, one constant,
   tested with a lock held 0.8 s.
   External round 1 (Claude Code GitHub Action; no `Files read` lists, its text covers
   `server_start.py`, `server/run.py` and the three test files): no blocker, three
   remarks.

External rounds used: 1 of 1. Result: converged; CI on `4d807026` green (39/39, `ci-ok`).

## Findings

- Confirmed and fixed: none.
- Declined, minor: on a runner where the import takes longer than 1.5 s the integration
  test can pass without exercising the wait; it can only get weaker, never red, and the
  unit tests with real `flock` check the wait deterministically.
- Refuted: a second `lado server` by hand refused after 2 s instead of at once (the
  designed cost, documented in the spec, `docs/cli.md` and CHANGELOG).
- Found on the way: `loop.LOCK_WAIT` and `self_update.LOCK_WAIT` (0.1 s, poll `wait / 10`)
  follow the same pattern; no failure seen; P3, for BACKLOG.md.

## Checks

`make lint` green; `make test` 7531 passed, 14 skipped;
`test_server_process.py` + `test_server_on_demand.py` + `test_server_stop_sessions.py`
(`-m integration`) 37 passed, 2 skipped; the new integration test run against
`origin/main`'s sources failed with "a LADO server already runs" (the CI symptom);
`openspec validate server-lock-wait-outlasts-check --strict` valid; trial archive 101
passed.

## Residual risk

- The new unit tests were not rerun red by the reviewer on the old code (`main` lacks
  `server_start.LOCK_WAIT`); the developer showed them red; the integration red was
  confirmed by the reviewer.
- Full `make test-integration`, UI, smoke and container tests not run locally; CI ran
  them green.
