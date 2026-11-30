# LAD-326 takeover-test-waits-for-spawn: review report

Pull request #377 `fix/lad-326-takeover-test-waits-for-spawn` → `main`. Scale: tweak,
review precision. Head reviewed: `1e40500d`. The flake of
`test_an_outside_token_is_taken_over_once_and_then_not_used` was a race in the test: the
second script reached the supervisor inside the result of its still-running `spawn_worker`
call, where the fake agent never runs it. `run_in_agent` now waits for
`agent_helpers.settled` (idle, no message to the agent pending or sent) before it sends a
script; `BACKLOG.md`'s open entry on early human commands names this third case.

## Rounds

1. Local, precision, `origin/main..1e40500d` (test file and `BACKLOG.md`, read whole):
   AC-1 to AC-5 met, all tasks of `tasks.md` checked, nothing in `src/` or `web/`. The
   worker's environment appears only after the supervisor started its `spawn_worker` turn,
   so `settled` cannot be true too early; delivered messages do not block it, and
   `wait_for` fails with a diagnosis after 30 s. No finding.

External 1, Claude Code GitHub Action (request `#issuecomment-7272429898` at 08:03:20Z,
"Claude finished" newer than it): no defects; openspec files not read.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | `wait_idle("supervisor")` before the first `run_in_agent` is now redundant (lines 206, 275, 303) | minor | declined: harmless, kept by the design; `settled` returns at its first poll there |

Metrics: 1 local round, 1 external, 0 substitute; 0 local findings; 1 external confirmed
(minor, declined), 0 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `1e40500d`

- `make lint`: clean
- `uv run pytest -m integration -n auto tests/integration/test_github_login_takeover.py`:
  4 passed
- `openspec validate takeover-test-waits-for-spawn --strict`: valid (skip_specs)
- `make test` (build report): 6406 passed, 14 skipped
- CI run 46378157938: all checks pass or skipped, `ci-ok` pass

## Not checked, residual risk

- The log quote of the failed CI run 46287627704 (`Messages that came during your turn` in
  the supervisor's terminal) was not seen by the reviewer; the mechanism rests on the
  developer's local probe and on the code of `settled`.
- Stability under CI load is shown by one green run of this pull request, no repeats in CI.
- The external reviewer is the same model family; its "nothing found" weighs accordingly.
