## 1. Baseline and the red tests

- [x] 1.1 The hook's time on `main` before any change, median and p95 of 20 runs, in both
  modes, on Linux (plan Task 1). Check: the numbers in the build report.
- [x] 1.2 The integration test of a late turn's end in the default mode (D7, D11), run red
  on `main`'s code. Check: the red run's output in the build report.

## 2. The schema and the transaction

- [x] 2.1 Schema 46: `agent_requests`, `agents.turn_at`, `MIGRATIONS[45]`,
  `tests/agent_helpers.schema_before` (D1, D9). Check: `tests/test_state.py`'s migration
  tests, red first.
- [x] 2.2 `state.transaction()`, the ambient connection, savepoints and `after_commit`
  (D2). Check: unit tests in `tests/test_state.py` (commit, rollback on a `BaseException`,
  an inner `ROLLBACK`, `after_commit` order and drop, one connection per thread, a second
  thread unaffected), red first.
- [x] 2.3 tmux typing and the agent's files through `after_commit` (`runtime.hand_over`,
  `runtime._sweep_sent`, `runtime.agent_ended`'s config folder, `hooks._write_baseline`)
  (D2). Check: the existing runtime and hook tests green; a unit test that typing happens
  after the commit.

## 3. The server half

- [x] 3.1 `hooks.handle` split into its preparation (the MCP wait, a fingerprint without the
  client's snapshot) and the transaction's part; `agent_api.hook_event` runs the latter in
  `state.transaction()` (D2, D3). Check: `tests/test_hook_halves.py` and
  `tests/test_read_only_hooks.py` green; a guard test that no second connection opens in
  the thread during `handle` for each neutral event; G4 unit tests (D11), red first.
- [x] 3.2 The late turn's end: `turn_at` at `prompt_submit`, a late `turn_end` ignored with
  one log line, `handle`'s `at` argument (D7). Check: unit tests, red first; the
  integration test of 1.2 green.

## 4. The server's entry

- [x] 4.1 `Lado-Wait` and `Lado-Event-Id` parsed and required on the hook's routes; the
  deadline in `HookCall.wait_until`; the MCP wait bounded by it (D4, D5). Check:
  `tests/test_agent_socket.py`: 400 for each missing or malformed header; `Lado-Wait: 8.5`
  answered within 8.5 s; an MCP ready 15 s in answered.
- [x] 4.2 The in-flight registry, the stored answer and the row in the event's transaction
  (D4, D6). Check: `tests/test_agent_socket.py`: a repeat gets the stored answer and
  applies nothing; a repeat while processing gets the first answer or 503 past its
  `Lado-Wait`; another launch's same id is its own; a client gone before the answer still
  commits the row; `HOOK_OUTPUT_WAIT` > `ANSWER_WITHIN`.
- [x] 4.3 Pruning at the server's start and in its chores (D8). Check: a unit test of
  `prune_requests` and of `housekeeping` calling it; a failure journaled.

## 5. End to end

- [x] 5.1 `tests/integration/test_hook_events_server.py`: a lost answer re-sent hands
  nothing over twice; a late turn's end in `server` mode (D11). Check: `uv run pytest -m
  integration -n auto tests/integration/test_hook_events_server.py`.
- [x] 5.2 The isolation test (D10). Check: the same file, its numbers printed in the test's
  output and copied into the build report.
- [x] 5.3 The hook's time after, both modes, Linux; compared with 1.1 (the brief's
  thresholds). Check: the numbers in the build report and the pull request.

## 6. Documents and release

- [x] 6.1 `docs/design/agent-api.md` (the event store, `Lado-Wait`, the transaction; "Not
  built yet" without them; `server` mode no longer only a test switch for hooks),
  `docs/design/agents.md` (finding 2 resolved; hooks in one transaction),
  `docs/design/modules.md` (`state.transaction`, `agent_requests`), `docs/testing.md` (the
  isolation test). Check: read against the code.
- [x] 6.2 CHANGELOG.md: the Fixed line the human approved under `## 0.51.0 (unreleased)`
  (D12). Check: the heading and the line.
- [x] 6.3 The way back on a trial home: a 0.50.x home migrated to 46, then
  `lado update 0.50.x` restores `backups/lado.db.schema-45`. Check: the commands and their
  output in the build report.
- [x] 6.4 The pull request's manual checklist, run word for word by the developer on Linux
  before the review (plan, "The pull request's manual check"). Check: the run's output in
  the build report.
