# LAD-404 older-openspec-trust-exclusion: review report

Pull request #448 `hotfix/lad-404-older-openspec-trust-exclusion` → `main`. Scale: hotfix,
review depth precision. Head reviewed: `c808f595`. The container test that installs an
older openspec through mise excludes `fastq@1.20.4` (published without provenance after
trusted releases, checked by hand against its tag `v1.20.4`) from mise's trust check, for
that one install alone. LADO's image and its mise settings are unchanged.

## Rounds

1. Local, precision, `5f641766..c808f595`: the diff against the proposal and tasks, the
   quoting through the test's login shell (the brackets reach bash quoted, not globbed),
   AC-1 to AC-4, `docker/` untouched. No findings. External 1 (Claude Code GitHub Action):
   E1-E3; it read all 4 files of the diff.

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

- Declined: E1 (minor; no trigger to remove the exclusion once a trusted `fastq` release
  exists: out of scope by design, harmless while it stays; left as BACKLOG material), E2
  (minor; the comment's "checked by hand against tag v1.20.4" records why the exclusion is
  there and stays true for that release).
- Refuted: E3 (task 2.3's "CI green" rested on the run for `760b2c3b`: CI run 49352316190
  on the head `c808f595` is green, `ci-ok` and all 4 container cells included).

## Checks

- Negative: CI run 49335773655, `container (amd64, 1)`, `container (arm64, 1)` and `ci-ok`
  red with mise's trust-downgrade refusal for `fastq@1.20.4`; reproduced by hand with mise
  2026.11.9 on a clean home.
- Positive: run 49345518284 (`760b2c3b`), the test passed in both cell-1 logs (30 passed
  each); run 49352316190 (`c808f595`) green with no reruns.
- `make lint` and `openspec validate older-openspec-trust-exclusion --strict` passed.
- Not run: `make test-container` locally (no Docker in the agent's container); the CI
  container cells on amd64 and arm64 cover it.

## Residual risk

Another package of openspec 1.14.0's tree may publish a release without provenance after
trusted ones; the test then goes red again and gets the same narrow exclusion after the
same check of the release.
