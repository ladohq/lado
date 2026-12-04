## 1. Baseline and the red tests

- [x] 1.1 The hook's time on `main` before any change, median and p95 of 20 runs, both
  modes, on Linux in LADO's container (plan Task 1). Check: the numbers in the build report.
- [x] 1.2 The hold's integration tests (a message taken while the server was down not typed
  again; one sent through `lado mcp` while it is down typed once, its answer too; no receipt
  after the start's hold retypes) in `server` mode, and the mark's (a removed key fails the
  launch's messages, both modes; a forged key id and an earlier launch mark nothing), run
  red on `main`'s code. Check: their red output in the build report; committed with
  `xfail(strict=True)`, removed by 2.4 and 5.3.

## 2. The hold

- [x] 2.1 `_plan` takes `hold_until`: retype and fail count from `max(sent_at,
  hold_until)`; a requeue and the hook-output waits are not held (D1). Check:
  `tests/test_runtime.py`, red first.
- [x] 2.2 `_sweep_sent` computes `hold_until` from the launch's queue folder and
  `server.json` (`inf` with no server, `started + START_HOLD` while `seen_at < started`),
  read lazily; `LADO_START_HOLD` for tests (D2, D11). Check: `tests/test_runtime.py`, red
  first.
- [x] 2.3 `server.json` records `started`, taken after the lock and before the start's queue
  read (D2). Check: the server's record test.
- [x] 2.4 1.2's hold tests pass; their `xfail` removed. Check: `uv run pytest -m
  integration tests/integration/test_server_outage.py` in both modes.

## 3. The launch's key id

- [x] 3.1 The launch writes `<config folder>/token-key` (600) with its token's key id; a
  refusal marks only for "unknown key" with that id, never for an invented id, a missing
  file or another reason (D4). Check: `tests/test_agent_token.py`, `tests/test_providers.py`,
  red first.

## 4. The mark in state and delivery

- [x] 4.1 `state.HOOKS_REFUSED`, the mark's query and its transaction: once per launch, the
  event, `waiting`, `pending` and `sent` messages failed (D3). Check: `tests/test_state.py`,
  red first.
- [x] 4.2 Nothing taken or typed for a marked launch (`take_pending`, `sweep`); a message
  posted to it fails at once with the reason in `send_message`'s result, LADO's own reported
  to the supervisor; the `waiting` reason is the mark's text (D6). Check:
  `tests/test_runtime.py`, red first.
- [x] 4.3 Every launch path writes `spawned`, or the finding and its fix in the build report
  (D3). Check: a unit test per path that relaunches an agent.

## 5. Marking from the hooks

- [x] 5.1 One process: `agent_api` marks through `mark_refused`, tells the senders after the
  commit, journals once per launch and reason (D5, D8). Check: `tests/test_hook_halves.py`,
  red first.
- [x] 5.2 The entry: the token's 401 for the current launch with the recorded key id, the
  version's 409 with a valid token of the current launch, a queued entry of the current
  launch refused for "unknown key" mark; an invented id and "another launch" do not (D4,
  D5). Check: `tests/test_agent_socket.py`, red first.
- [x] 5.3 1.2's mark tests pass in both modes; their `xfail` removed. Check: `uv run pytest
  -m integration tests/integration/test_refused_launch.py` in both modes.

## 6. Error reports and the dating boundary

- [x] 6.1 `telemetry.record_client` writes the journal only (D9). Check:
  `tests/test_telemetry.py`, red first.
- [x] 6.2 The boundary of a queued batch's dating pinned by a unit test (D7). Check:
  `tests/test_agent_socket.py`.

## 7. Docs and CHANGELOG

- [x] 7.1 `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`,
  `docs/cli.md` describe the hold, the mark and its notice, `server.json`'s `started` and
  `/errors` in the journal only. Check: read against the code.
- [x] 7.2 CHANGELOG `### Fixed` under 0.51.0 (unreleased), the wording approved at the
  design. Check: the line as approved.

## 8. The regression run

- [x] 8.1 `make lint`, `make test`; the changed integration files with `-m integration` in
  both modes; `openspec validate agent-api-retype-hold-refused-launch --strict` and the
  trial archive. Check: the build report.
- [x] 8.2 The hook's time again, both modes, against 1.1, within the thresholds. Check: the
  build report.
- [x] 8.3 A live run of the four CLIs in LADO's container (`make test-live-local`), its cost
  to the lead. Check: the build report.
- [x] 8.4 The manual checklist in the pull request, run word for word on Linux in LADO's
  container before the review; `ci-ok` green. Check: the pull request.
