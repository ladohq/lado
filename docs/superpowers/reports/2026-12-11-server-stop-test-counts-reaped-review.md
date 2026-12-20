# LAD-381 server-stop-test-counts-reaped: review report

Pull request #444 `hotfix/lad-381-server-stop-test-race` → `main`. Scale: hotfix, review
depth precision. Head reviewed: `ce498f81`. The integration test's helper `alive(pid)`
counts an empty `ps -o stat=` answer after a successful signal 0 as ended: init may reap
the stopped server's zombie between the two reads. The `server-stop` spec's first
requirement is restated as the code has it (an unreaped zombie counts as ended). No
product code changed.

## Rounds

1. Local, precision, `657a0bdf..ce498f81` (spec, test helper and its callers, `stop()`,
   `_gone`, `_zombie`, architecture against AGENTS.md): no findings; external 1 (Claude
   Code GitHub Action, comment 7618916386): F1.

External rounds used: 1 of 1 (hotfix cap). Result: converged. No fixing commits.

## Findings

- Declined: F1 (minor): the scenario "The server is gone when stop returns" lists the
  observations the test helper makes rather than a product guarantee; wording only, the
  guarantee is stated in the requirement itself.

## Checks at `ce498f81`

- `make lint`: clean.
- `openspec validate server-stop-test-counts-reaped --strict`, a trial archive and
  `openspec validate --specs --strict`: 100 passed, 0 failed.
- `uv run pytest -m integration -n auto tests/integration/test_server_process.py`: 16
  passed.
- Developer's by-hand probe (not committed): old rule 1 false "alive" in 300 rounds, new
  rule 0 in 300; the test alone 30 times in a row under load: 30 passed.
- CI: 33 checks green on the first attempt, `ci-ok` and `smoke macos-latest kilo`
  included.

## Residual risk

- The empty-`ps` branch has no committed test (it needs a lazy reaper and CPU load); low
  risk, as a living process always prints a state.
- Found on the way: the test's second failure (run 48735293416) is another defect, `lado ui`
  exiting with a traceback on a read-only open of `lado.db` (`state.pending_migration`,
  "attempt to write a readonly database"); not reproduced, no task yet, recorded in the
  proposal's Out of scope.
