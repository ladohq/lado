# LAD-317 smoke-login-status-time: review report

Pull request #384 `hotfix/lad-317-smoke-login-status-time` → `main`. Scale: hotfix, review
precision. Head reviewed: `5cbc7f35` (base `5471b367`). The flake of
`test_each_clis_login_is_read_from_its_own_command[kilo]` on `smoke macos-latest kilo` was
`kilo auth list` exceeding the users' 10 s login status limit on a runner shared by three
workers; the fixture `smoke_provider` now gives a CLI's login status command 60 s
(`base.LOGIN_TIMEOUT`), as the list command has, and the test keeps its strict assertion.
Users keep 10 s; nothing in `src/` changed.

## Rounds

1. Local, precision, `5471b367..5cbc7f35`: the patch reaches the code (`base.run_status`
   reads the module global `LOGIN_TIMEOUT` at call time, `base.py:438`; no
   `from … import LOGIN_TIMEOUT` copy in `src/` or `tests/`; the login test calls
   `login_status` in pytest's own process). AC-1 met, assertions unchanged, the users'
   limit is still 10 s (`base.py:334`), all tasks of `tasks.md` checked, `hooks.py`,
   `mcp_server.py`, `mcp_stdio.py` untouched. Worst case 3×60 s against the smoke job's
   20 min limit. No finding.

External 1, Claude Code GitHub Action (request 19:23:27Z, "Claude finished" 19:24:19Z): no
defects, one nit; openspec files not read (documents, checked locally).

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | A very long line before "One test, per installed provider…" in `docs/testing.md` | minor | declined: the line was long before this pull request; the external reviewer advised not to reflow it here |

Metrics: 1 local round, 1 external, 0 substitute; 0 local findings; 1 external confirmed
(minor, declined), 0 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `5cbc7f35`

- `make lint`: exit 0
- `openspec validate smoke-login-status-time --strict`: valid
- `uv run pytest -n0 tests/test_login_status.py`: 69 passed
- CI run 46494498722: 27/27 pass, `ci-ok` pass; `smoke macos-latest kilo` (4m58s) and
  `smoke macos-latest opencode` (5m57s) green on their first attempt; the earlier run
  46492563876 on `d25ea846` also 27/27

## Not checked, residual risk

- AC-2 and AC-3 (the 0.5 s probe, `make test-smoke` for kilo and opencode) were not rerun
  by the reviewer: they rest on the build report and the green smoke cells of CI.
- `make test` as a whole was not run by the reviewer: `src/` is unchanged, and CI ran the
  unit tests on two Python versions.
- The failure was seen about once in 900 runs, so two green CI runs do not prove it gone; a
  login status command hanging past 60 s still fails the test, as designed.
- The external reviewer is the same model family; its "nothing found" weighs accordingly.
