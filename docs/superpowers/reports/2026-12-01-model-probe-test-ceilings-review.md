# LAD-337 model-probe-test-ceilings: review report

Pull request #387 `hotfix/lad-337-model-probe-test-ceilings` → `main`. Scale: hotfix, review
precision. Head reviewed: `eba66097`. Four unit flakes in 300 CI runs were tests that cut the
model probe's ceilings to 0.3 s and 0.6 s (fixture `short_ceilings`, four copies): the
ceilings cut every request of the probe, including those the test needs answered, and a
loaded runner sometimes took longer than 0.3 s. One shared fixture in `tests/conftest.py` now
sets `TIMEOUT` and `LATE_TIMEOUT` to 1.5 s; the integration test takes it too. Users keep
5 s and 15 s; nothing in `src/` changed.

## Rounds

1. Local, precision, `origin/main..eba66097`: the fake server's `Held` delay counts requests,
   not time (`tests/fake_model_server.py:350-352`), so equal ceilings of 1.5 s keep the
   meaning of `late-once`, `late-control` and `late-always`; no assertion of the fixture's
   12 tests depends on 0.3 s or on `LATE_TIMEOUT > TIMEOUT`; the users' values stay pinned by
   `test_the_limit_is_five_seconds` and
   `test_a_late_post_is_asked_once_more_with_a_longer_ceiling`. The tests outside the fixture
   that patch the ceilings (0.5 s, 0.3 s, 0.2 s; git servers and doctor at 1-2 s) need no
   answer within the ceiling and rightly stay. No other copy of the fixture; all tasks of
   `tasks.md` checked; `hooks.py`, `mcp_server.py`, `mcp_stdio.py`, `providers/` untouched.
   No finding.

External 1, Claude Code GitHub Action (request 20:50:58Z, "Claude finished" 20:51:49Z): no
defects; two notes without a defect (+34 s of test time, the re-ask path tested on an equal
ceiling), both decisions of the design. `model_servers.py` only grepped and openspec files
not read by it; the openspec files were checked locally.

External rounds used: 1 of 1.

## Findings

None.

Metrics: 1 local round, 1 external, 0 substitute; 0 findings confirmed (0 local, 0
external), 0 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `eba66097`

- `make lint`: exit 0
- `make test`: 6502 passed, 14 skipped
- the fixture's three unit files, `-n auto`: 314 passed
- `uv run pytest -m integration -n0 tests/integration/test_model_server_probe.py`: 6 passed
- `openspec validate model-probe-test-ceilings --strict`: valid
- CI: 27/27 pass, `ci-ok` pass, `mergeStateStatus` CLEAN

## Not checked, residual risk

- AC-2 (a 0.4 s stall in the fake server fails the old ceilings and passes the new) was not
  repeated by the reviewer: it rests on the build report.
- The integration, UI, smoke and container layers in full ran only in CI.
- A CI runner's real load cannot be reproduced; the ×5 margin over the failed ceiling rests
  on the analyst's measurements.
- The external reviewer is the same model family; its "nothing found" weighs accordingly.
