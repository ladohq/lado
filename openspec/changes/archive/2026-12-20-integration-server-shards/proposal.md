Task: LAD-405

## Why

Symptom: the CI job `integration (3.10, server, 3)` is cancelled by its 15-minute
`timeout-minutes` with no test failed: PR #448 (run 49345518284), #449, #452, #454, three
times on #456 (runs 50546223638, 50551974891, 50556049742) and on main (runs 50272559081,
50613904695 attempt 1). A rerun of the job alone passes, so `ci-ok` on a commit depends on
the runner's speed.

Cause: in `server` mode each integration test starts a `lado server` of its own, so the
mode's tests take about twice as long as in `inprocess` (Python 3.10: 2450 s of tests
against about 1090 s), but both modes are split into the same three jobs per Python. On
main's last runs the `server` jobs took 630-916 s against 311-467 s for `inprocess`; three
`server` jobs of twelve came within a minute of the limit. The split is by a stable hash of
the node id (`tests/shard.py`), so the jobs are uneven too: the three tests held past 50 s
(about 57 s each, `tests/integration/test_mcp_tool_calls.py`) and other slow ones fall
where their hash puts them.

The bar (agreed with the human): the longest `integration` job of any mode and Python
takes at most 700 s, and each job's `timeout-minutes` is at least the longest job plus
3 minutes.

Measured from each test's duration in main's run 50613904695 (the junit reports;
the reconstructed node ids give back the three shards' sums exactly), with about 40 s of
setup per job added and up to 10 % between runs of main:

| Server split per Python | Longest job, tests + setup (3.10) | Holds 700 s? |
|---|---|---|
| 3, by hash (now) | 852 + 40 | no |
| 4, by hash | 700 + 40 | no |
| 5, by hash | 639 + 40 ≈ 680 | not on a slow runner |
| 4, by measured duration | 614 + 40 ≈ 655 | barely |
| 5, by measured duration | 491 + 40 ≈ 530 | yes |
| 6, by hash | 452 + 40 ≈ 490 | yes, ~30 % margin |

Options weighed:

- A (taken): six `server` jobs per Python, split by hash as now; `inprocess` keeps three.
  Only ci.yml's matrix, its test, the living spec and docs/testing.md change; no code,
  nothing that goes stale. Long-term cost: six more jobs per run (about 4 runner-minutes
  of setup); CI's wall time does not grow, every job of a run starts at once (main's run
  50613904695 queued none). A new slow test lands by hash and may make one job uneven;
  the 30 % margin absorbs that until the test audit's durations show otherwise. When
  `inprocess` is removed later its six jobs go with it.
- B: five `server` jobs, split by measured duration (a committed file of test durations,
  `tests/shard.py` assigning the slowest first). Fits with ~25 % margin, but adds code and
  a second list of the tests that drifts from the suite (new tests unknown, old durations
  stale) and needs refreshing from CI's junit reports. Rejected for its upkeep.
- C: five `server` jobs by hash and a higher bar. Rejected: the bar is the human's.
- D: speed up the slow tests. Out of this change (below).

## What Changes

- `.github/workflows/ci.yml`, job `integration`: the matrix gives `server` six shards and
  `inprocess` three, each cell's command `--shard <k>/<shards of its mode>`; the job's
  comment says so. `timeout-minutes` stays 15: with the longest job about 490 s it keeps
  more than 3 minutes above it (the docs' "about twice its p90" holds too).
- `tests/test_ci_workflow.py`: the integration test pins the new matrix and command; seen
  red before ci.yml changes.
- `openspec/specs/continuous-integration`: the requirement "Integration and UI tests run
  in shards" says six `server` and three `inprocess` jobs per Python.
- `docs/testing.md`: CI's job list says the same.
- `tests/shard.py` is unchanged: `--shard K/N` already takes any N.

## Scope

- The integration job's matrix and command, its test, the living spec, docs/testing.md.
- The pull request carries the table of every `integration` job's time: main before
  (run 50613904695 and the latest main run at build time) and two full CI runs of the pull
  request, with run links; main's next run after the merge is checked against the same bar.

## Out of scope

- Splitting by measured duration (option B): upkeep of a durations list for a margin the
  hash split already gives at six jobs.
- Speeding up a slow test (e.g. `test_server_outage.py`, 83 s, or the three 57 s tests held
  past 50 s): the human's call, not needed for the bar.
- Removing `inprocess` mode and its jobs: it leaves with the old path, later.
- The flakes LAD-413, LAD-414, LAD-415: separate tasks; none is the cause of the slow jobs.
- The UI and container shards: within their limits.
- `.lado/sdlc.md` says "three shards per Python" under Checks: the human's file, named for
  them to update.
- No product code, so no CHANGELOG.md line and no version bump of its own (CI and docs only:
  a patch at most).

## Acceptance criteria

- AC-1: CI runs `integration (<python>, server, <k>)` for k = 1..6 and
  `integration (<python>, inprocess, <k>)` for k = 1..3 on both Pythons, each with
  `--shard <k>/6` or `--shard <k>/3`; `ci-ok` needs them all (it needs the job).
- AC-2: `tests/test_ci_workflow.py` pins that matrix and command; it fails on main's ci.yml
  before the change (seen red) and passes after.
- AC-3: on two full CI runs of the pull request, every `integration` job takes at most
  700 s and `ci-ok` is green; the table with run links (and main's run before) is in the
  pull request's description.
- AC-4: each integration job's `timeout-minutes` (15) is at least the longest measured
  job plus 3 minutes.
- AC-5: main's next CI run after the merge holds the same bar; the integrator records it.
- AC-6: `make lint`, `make test`, `openspec validate integration-server-shards --strict` and
  the trial archive pass.

## Impact

- `.github/workflows/ci.yml`, `tests/test_ci_workflow.py`,
  `openspec/specs/continuous-integration/spec.md` (by the delta), `docs/testing.md`.
- Users: nothing changes.
