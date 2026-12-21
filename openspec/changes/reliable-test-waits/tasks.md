"Under load" below: busy loops on twice the CPUs in the background (`nproc` × 2 of
`while :; do :; done &`), killed after the runs, or a pytest run with `-n` twice the CPUs. Each
repeat is a shell loop with every run's exit status read, never piped into `tail` or `grep`. The
build report gives each count and load. A probe is a temporary edit, never committed. A cause
found in `src/` or in a component of `web/src/` stops that item: say so in the build report and to
the supervisor, leave its test as it is, and go on with the others.

## 1. Reproductions first

- [x] 1.1 LAD-396: a probe in `tests/test_agent_socket.py` that holds back `Connection.send` of
  a body-only write (e.g. 0.2 s) makes
  `test_a_call_takes_a_body_over_the_other_routes_cap_up_to_a_file_s` fail with BrokenPipeError
  at its over-cap request, every run. Also run the file with `-n` twice the CPUs under load until
  it fails or 10 runs pass. Quote the failure and the counts (AC-7).
- [x] 1.2 LAD-415: run "Check again of a list that reads now hands the focus to the field" under
  load, up to about 100 runs (`npx vitest run src/ModelCards.test.tsx -t '<name>'` in a loop, then
  the whole file, then `make web`'s vitest under `-n` load). When it fails, find where the
  hand-off of the focus is lost (`CliDefault`: `checkedList`, `handOn`; whether the card
  re-mounts). Report the result whatever it is (AC-8).

## 2. The fixes

- [x] 2.1 LAD-401 (`tests/integration/test_mcp_tool_calls.py`): in
  `test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same`, after the wait
  for the row, `wait_for(lambda: _windows() == ["supervisor"], ...)` with a comment that the
  product forgets the worker before it closes the window (`runtime.close_worker`); `_w1_gone`
  unchanged. 20 runs with `--agent-api server -m integration` under load, green (AC-1).
- [x] 2.2 LAD-393 (`tests/test_agent_socket.py`): wrap `hooks._wait_for_mcp` (monkeypatch) to
  record the `until` it gets and the moment it returns. Assert that `until` minus
  (1.5 − `WAIT_MARGIN`) lies between the request's start and its answer, and that it returned
  at `until` or later. Keep the lower bound and the log line; bound the round trip far below
  `MCP_READY_TIMEOUT` (e.g. under 5 s) with a comment that it catches a wait not cut. The probe
  of AC-2 (ignore `until` in `_wait_for_mcp`) turns it red; 50 runs under load, green (AC-2).
- [x] 2.3 LAD-407 (`tests/integration/test_server_process.py`): in
  `test_a_request_without_a_token_reads_nothing`, before the first measurement wait (bounded)
  until `lado.db` exists and the size and mtime of `lado.db` and `lado.db-wal` are the same
  across a quiet window longer than `server_run.KEEP_EVERY`. Measure both files before and
  after; replace the comment that a server opens lado.db only when it needs it. The probe of
  AC-3 turns it red; 20 runs in server mode under load, green (AC-3).
- [x] 2.4 LAD-409 (`tests/integration/test_mcp_tool_calls.py`): in
  `test_no_tmux_is_told_as_its_reason`, after `_start` and before tmux is removed, wait for
  `agent_helpers.settled` of the supervisor and of w1. Right before `send_message`, assert the
  supervisor's status is idle, with its status in the message. 20 runs in each mode (`--agent-api
  inprocess`, `--agent-api server`) under load, green (AC-4).
- [x] 2.5 LAD-410 (`tests/js/opencode_tui_plugin.test.mjs`, `tests/js/opencode_plugin.test.mjs`):
  `calls()` parses only complete lines (the text up to its last newline), with a comment that the
  recorder creates the file before it writes. The probe of AC-5 shows the old helper fail and the
  new one pass; `make test-js` 20 times under load, green (AC-5).
- [x] 2.6 LAD-414 (`tests/ui/test_first_run_guide.py`): in
  `test_by_keyboard_esc_closes_the_step_after_its_target_is_pressed`, `expect(card(page)).to_be_focused()`
  before Escape, with a comment that the card closes on Esc only while it holds the focus. 20 runs
  of the test with `-m ui` under load, green; a failure at the new expectation is a product
  finding (stop rule above) (AC-6).
  Also: the CI failure (old line 366) is at the check after the reload, not after Esc. The close
  is kept by a mark the guide posts after the card goes, so the test waits for its answer
  before the reload; a server-side probe (the mark held 1 s) fails the old test there.
- [x] 2.7 LAD-396 (`tests/test_agent_socket.py`): the over-cap request goes out as one write of
  headers and its one-byte body through the file's `raw()` helper (headers from `_headers`), its
  answer still `(413, {"error": f"body over {CALL_MAX_BODY} bytes"})`, with a comment why one
  write. With the probe of 1.1 it passes; 50 runs under load, green (AC-7).
- [ ] 2.8 LAD-415 (`web/src/ModelCards.test.tsx`), only when 1.2 found the cause in the test: fix
  it at that cause, no wider timeout; 50 runs under load, green. Otherwise leave it unchecked with
  the line that says why (AC-8).
  Not done: 1.2 found the cause in the component (`CliDefault`'s `Picker`: a click before the
  warning's render ran its passive effect lets that stale effect clear `checkedList`, so the
  focus is never handed on), so the item stopped; the test is unchanged, a task of its own.

## 3. Findings and checks

- [x] 3.1 Findings on the way go to `BACKLOG.md` in a commit of their own (P0-P3, `Size:`,
  `Why here:`, Found: date and branch).
- [x] 3.2 `make lint`, `make test`, `make test-js`, and `uv run pytest -m integration -n auto` on
  `tests/integration/test_mcp_tool_calls.py` and `tests/integration/test_server_process.py`, and
  `uv run pytest -m ui tests/ui/test_first_run_guide.py`, each exit status read, green (AC-10).
- [x] 3.3 `openspec validate reliable-test-waits --strict` and the trial archive of `.lado/sdlc.md`,
  Checks, with `--skip-specs`.
- [ ] 3.4 The pull request's description gives each test's cause as in proposal.md, Why, and what
  became of LAD-415 and LAD-396; CI's `ci-ok` green (AC-9, AC-10).
