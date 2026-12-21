# LAD-427 live-checks-lado-not-model-words: review report

Pull request #480 `hotfix/lad-427-live-tests-green` → `main`. Scale: hotfix. Head
reviewed: `191d2d2c`. The weekly `live.yml` was red for two causes in the live tests. The
claude cell skipped the server-mode spawn_worker and start_session tests for Claude Code
always, though their cause (Claude Code removes `CLAUDE_CODE_OAUTH_TOKEN` from its MCP
servers' environment) holds only on the subscription; they now run on the endpoint and
are strict expected failures on the subscription. The kilo spawn test demanded the first
reply be exactly `w1`; reply checks now wait among all replies for the fact asked (`w1`
as a word, a word starting `discar`), while LADO's state stays checked exactly.

## Rounds

1. Local, precision, over `3916ee67..191d2d2c`: spec, tests, silent-failure and comments
   lenses; architecture against AGENTS.md (no provider detail above `providers/`, no
   second list of allowed skips, no silent drop). One unverifiable finding (L1, below).
   External round 1 (Claude Code GitHub Action, read the four changed code and doc files
   plus `live_models.subscription`, `agent_helpers.wait_for`, `smoke_ci.passed`; not the
   openspec files, checked locally): four notes, two confirmed minor and declined, two
   refuted.

External rounds used: 1 of 1. Result: converged; CI on `191d2d2c` green.

## Findings

- Confirmed, declined: E1, the strict expected failure covers any failure of the two
  tests on the subscription, not only the login refusal (kept by design D1; the cause was
  verified once with `--runxfail`). E3, `\bw1\b` would also match a reply that names `w1`
  without spawning it (the server's start of `w1`, its `READY` and environment are
  checked exactly first; tightening it would judge the model's wording again).
- Refuted: E2 (a setup error stays an error, which is right), E4 (`took` printed, shown
  by pytest on failure; ruff forbade the unused variable).
- Unverifiable: L1, the same token defect may reach a user who logs in to Claude Code by
  `CLAUDE_CODE_OAUTH_TOKEN`; not provable without a live run, outside the scope.

## Checks

`make lint` green; `make test` 7528 passed, 14 skipped; `tests/test_smoke_ci.py` and
`tests/test_live_models.py` 103 passed; the live collection lists claude for both
server-mode tests; `openspec validate live-checks-lado-not-model-words --strict` green.
The four live.yml cells run here on OpenRouter (`scripts/smoke_ci.py live <provider>`),
each exit 0 with no skip, $0.52; `make test-live-local PROVIDER=claude` on the
subscription `11 passed, 2 xfailed`. PR CI: 39 checks pass, `ci-ok` green.

## Residual risk

- `live.yml` itself was not run on the branch (the `live` environment admits only main
  and tags); it is dispatched on main after the merge.
- L1 above.
