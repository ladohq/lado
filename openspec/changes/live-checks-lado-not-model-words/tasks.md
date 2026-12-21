## 1. The pass rule's table

- [ ] 1.1 `tests/test_smoke_ci.py`, the pass rule's parametrize: add
  `"====== 11 passed, 2 xfailed in 300.00s ======", 0` → passes, and
  `"====== 1 failed, 10 passed, 1 xfailed in 300.00s ======", 1` → red (a strict
  unexpected pass is reported as failed). No change to `smoke_ci.passed`. Check:
  `uv run pytest -n0 tests/test_smoke_ci.py` green.

## 2. The live tests

- [ ] 2.1 `tests/live/test_live.py`, the spawn and start_session tests in `server` mode
  (design D1): drop the Claude Code skip; on `live_provider == "claude" and
  live_models.subscription()` apply `pytest.mark.xfail(strict=True, reason=...)` through
  `request.applymarker` before the session starts; the reason names BACKLOG's entry and the
  cause (Claude Code 2.1.295 removes `CLAUDE_CODE_OAUTH_TOKEN` from its MCP servers'
  environment, so the supervisor's `lado mcp` has no login to give). Check: collected and
  not skipped for claude (`uv run pytest -m live --collect-only -q -k "spawn_worker_is_made
  or start_session_is_made"`); `make lint`.
- [ ] 2.2 The spawn test (design D2): replace `[(summary, _)] = messages(...)` and the exact
  `== "w1"` by a wait (same 240 s) for any supervisor → human summary matching
  `\bw1\b` case-insensitively; the failure message lists every reply and the start's time.
  The checks of `w1` (started within `SPAWN_WITHIN`, `READY`, its environment, no MCP SDK)
  stay as they are. Check: `make lint`; the run of 3.x.
- [ ] 2.3 The two finish tests (design D2): wait for a supervisor → human summary with a
  word starting `discar`, case aside, among all its replies; the state checks stay exact.
  Check: `make lint`; the run of 3.x.

## 3. The proof (live, paid; at the human's approval of the cost)

- [ ] 3.1 Read OpenRouter's balance first (`GET /api/v1/credits`) and say it with the
  expected cost (≈ $0.4–0.6 for the four cells); over $1.50 for the whole round: ask.
- [ ] 3.2 Run live.yml's four cells here as the workflow does, one after another:
  `LADO_LIVE_ENDPOINT=https://openrouter.ai/api/v1 LADO_LIVE_API_KEY=$OPENROUTER_API_KEY
  LADO_LIVE_MODEL=anthropic/claude-haiku-5.5 LADO_LIVE_IMAGE=1 uv run python
  scripts/smoke_ci.py live <provider> <dir outside the tree>` for claude, codex, kilo and
  opencode (the key only in that command's environment). Check: each exits 0, its summary
  has no `skipped`, and claude's lists both server-mode tests `PASSED`. A claude failure of
  those two on OpenRouter with a cause in LADO is not fixed here: stop and report
  (`redesign`). A model's failure unrelated to this change follows the flaky rule (one
  rerun of that cell).
- [ ] 3.3 `make test-live-local PROVIDER=claude` (the subscription token): Claude Code
  green with the two tests `XFAIL`, no skip. Check: its report.
- [ ] 3.4 Write the cells' summary lines, the times and the OpenRouter cost (before and
  after) in the build report; logs stay outside the tree (they are redacted by the scripts).

## 4. Docs and the regression run

- [ ] 4.1 BACKLOG.md: the entry "A Claude Code supervisor on the live token cannot spawn a
  worker" gains the cause found (Claude Code drops `CLAUDE_CODE_OAUTH_TOKEN` from its MCP
  servers' environment, keeps `ANTHROPIC_AUTH_TOKEN`) and says the two tests are strict
  expected failures on the subscription; the entry "A live test of finish_worker fails on
  the model's spelling of its one-word reply" is removed. docs/testing.md, the live tests'
  section: the expected failures on the subscription and why; a live test checks LADO's
  state exactly and a model's reply only for the fact asked. Check: read against the code.
- [ ] 4.2 The regression run: `make lint`, `make test`, `openspec validate
  live-checks-lado-not-model-words --strict` and the trial archive. Check: numbers in the
  build report. After the merge: a `live.yml` run on `main` (the integrator dispatches it
  and names the run in its note).
