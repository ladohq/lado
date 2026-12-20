# LAD-405 integration-server-shards: review report

Pull request #457 `fix/lad-405-server-integration-shards` → `main`. Scale: tweak. Head
reviewed: `cb567628`. CI runs server mode's integration tests in six shards per Python
(`--shard <k>/6`), inprocess mode in three (`--shard <k>/3`), so that the longest
`integration` job stays within 700 s; `timeout-minutes` stays 15. No product code.

## Rounds

1. Local, precision over `14a0f11e..cb567628` (the whole diff and the spec): no finding.
   External round 1 (Claude Code GitHub Action, read ci.yml, `tests/test_ci_workflow.py`,
   docs/testing.md): no findings, "Ready to merge".

External rounds used: 1 of 1. Result: converged; CI on `cb567628` green (run
50640385337, `ci-ok` success).

## Findings

- Confirmed: none.
- Refuted: none.
- Declined: none.
- Found on the way (outside the change, older than it):
  - `docs/testing.md` names the unit tests' Pythons as 3.10 and 3.13, while ci.yml's
    `unit` job runs 3.10 and 3.14 (a BACKLOG candidate).
  - `.lado/sdlc.md`, Checks, still says "three shards per Python" (the human's file).

## Checks

Reviewer on `cb567628`: `make lint` green; `make test` 7491 passed, 14 skipped;
`tests/test_ci_workflow.py` and `tests/test_shard.py` 63 passed; the matrix test fails on
main's ci.yml (`1 failed`) and passes on the branch; `openspec validate
integration-server-shards --strict` and a trial archive green (100 passed).

CI: the longest `integration` job took 511 s (run 50638446338), 467 s (50639453860) and
491 s (50640385337) against 890 s on main before; `ci-ok` green on all three, no reruns.
The logs of 50639453860 show each cell's `--shard k/6` or `k/3`; per Python both modes
cover the same 489 tests.

## Not checked

- Integration and UI tests locally: CI runs them, and the change is CI's matrix itself.
- The external reviewer did not read the three openspec files; the reviewer validated
  them and ran a trial archive.
- Residual risk: the hash split is uneven (323-511 s); a new slow test may land in an
  already long shard, about 190 s of margin to the bar.
- Main's next CI run after the merge (task 3.3): the integrator's.
