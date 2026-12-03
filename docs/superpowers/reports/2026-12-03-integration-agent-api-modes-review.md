# LAD-357 integration-agent-api-modes: review report

Pull request #414 `fix/lad-357-integration-agent-api-modes` → `main`. Scale: tweak, review
depth precision. Head reviewed: `0048176d`, base `9076617e`. The integration tests run in
either Agent API mode, chosen by the pytest option `--agent-api inprocess|server`; in
`server` mode the `isolated` fixture starts a real `lado server` on each test's own
`LADO_HOME` and stops it after the tmux server and before the leftover check. Tests of the
server process itself are marked `own_server`; tests that only mean something in one mode
are pinned with `agent_api(mode, reason=...)` and show as skipped with the reason in the
other. CI's `integration` job gains the axis `agent-api`: 12 cells (2 Pythons × 2 modes × 3
shards). Tests, CI and docs only; no product code.

## Rounds

1. Local, precision, `9076617e..0048176d`: the whole diff read by hand against the spec and
   `tasks.md` (all tasks checked); the class "a test changes its environment after the
   fixture's server started" checked separately. External 1, Claude Code GitHub Action
   (request 20:16 UTC, finished 20:18 UTC): X1-X5; read the harness (`conftest.py`,
   `agent_api_mode.py`, `test_agent_api_modes.py`), `ci.yml`, the Makefile and
   `test_ci_workflow.py` closely, only grepped the changed integration tests, docs and
   openspec (read by the local round).

External rounds used: 1 of 1. Result: converged.

## Findings

- Declined: R1 (minor): four `own_server` tests call `lado_server` in both modes, so in
  `inprocess` they start a server they do not need (about 0.8 s each); the in-process path
  behaves the same.
- Declined: R2 (minor): the spec says every test runs with `LADO_AGENT_API` set to the
  mode; in `inprocess` the variable is left unset (LADO's default), by design; the scenario
  "The default mode starts no server" states the behaviour.
- Agreed with the lead: R3: `agent_api` pins in 6 files against the threshold of 5; the
  lead allowed up to 30 tests, the pull request pins 26.
- Declined: X1 (minor): `stop_server` does not kill a server that ignores SIGTERM;
  `server_run.stop()` raises first and the test fails loudly on teardown.
- Residual risk: X2: a test that changes a setting after the fixture's server started is
  not seen by that server; both such tests pass in `server` mode, and the hooks' server half
  reads none of those settings today. Documented in docs/testing.md.
- Refuted: X3 (the fixture's own test already fails when `server` mode stops reaching the
  agents), X4 (the only required check is `ci-ok`). Note: X5 (longest `server` shard 449 s
  against the 900 s limit).

Metrics: 1 local round, 1 external, 0 substitute; confirmed locally 2 (minor) and 1
deviation agreed with the lead, externally 1 (minor); refuted externally 2; 1 residual
risk; 0 findings in code changed by the developer's clean-up.

## Found on the way

Gaps of the product in `server` mode, outside this change: a hook's SchemaError answers 500
with no cause in hooks.log; the server does not start on demand (17 update/uninstall tests
pinned to `inprocess`); the hook's server half reads the server's environment, not the
agent's (the model server's key is not scrubbed, Claude's 402 is lost; to fix before
`server` becomes the default); `lado mcp` in `server` mode does not check the token's
claims against `LADO_SESSION`/`LADO_AGENT`.

## Checks at `0048176d`

- CI: all checks pass, `ci-ok` green; the pull request `CLEAN`. Longest `integration` shard
  449 s (+2 %), the sum of shards +88…116 %.
- `make lint`: green; `make test`: 6733 passed, 14 skipped; four environment-sensitive
  integration files in `server` mode: 12 passed.
- `openspec validate integration-agent-api-modes --strict` valid; `openspec validate
  --specs --strict` and the trial archive: green.

## Not checked

- `make test-integration` as a whole in either mode locally: CI's 12 cells and the
  developer's runs only.
- UI, smoke, container and live: not run by the review; CI runs all but live. No product
  file changed, no live run needed.
