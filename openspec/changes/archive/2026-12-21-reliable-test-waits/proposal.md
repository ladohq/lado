Task: LAD-401

## Why

Group 5 of the flake review after epic LAD-349: eight tests that fail now and then in CI and
pass on a rerun, with the cause in the test: a time threshold too tight, or one look where the
code promises a state only a moment later. The human approved them as one pull request,
"reliable waits in tests": LAD-401, LAD-393, LAD-415, LAD-407, LAD-409, LAD-410, LAD-414 and
LAD-396. For each the cause below was checked against the code; where the code alone could not
settle it (LAD-396, LAD-415, LAD-414), the build reproduces the failure first. A cause found in
the product stops that item: it becomes a task of its own, not part of this change.

### LAD-401: a finish past its deadline, the worker's window still open

`tests/integration/test_mcp_tool_calls.py::test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same`
(server mode), 3 times in CI and once locally: `assert ['supervisor', 'w1'] == ['supervisor']`.
The test waits for the worker's row to go, then checks the windows once (`_w1_gone`). The product
forgets the worker first and closes its window after (`runtime.close_worker`: "Forget the worker,
then close its window", so the dying worker's session-end hook finds no agent). Between the row's
removal and `tmux kill-window` the window is still there by design. Cause: the test.

### LAD-393: the session start's wait for MCP, 1.51-1.74 s against 1.5 s

`tests/test_agent_socket.py::test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`,
unit 3.10, 3 times: `assert 1.5138 < 1.5`. The server ends its wait at the request's arrival plus
`Lado-Wait` less `WAIT_MARGIN` (0.25 s), here 1.25 s, within one 20 ms poll
(`hooks._wait_for_mcp`, `MCP_READY_POLL`). The test measures the whole round trip on the client's
clock and holds it to 1.5 s: everything past 1.25 s (the threads of a loaded runner, SQLite, the
answer's way back) must fit into the 0.25 s that `WAIT_MARGIN` keeps for a real hook's answer.
The overruns were 0.26-0.49 s of scheduling, not a wait that ran too long. Cause: the test holds
the machine's load to the product's margin.

### LAD-415: Check again of a list, the focus not on the field after 10 s

`web/src/ModelCards.test.tsx`, "Check again of a list that reads now hands the focus to the
field", once (PR #456, run 50556049742, job `web`): the `waitFor` timed out after 10 s with
`document.activeElement` the `<body>`. So the Check again button was gone (its chip goes with the
warning) and the hand-off to the field (`CliDefault`, `checkedList` and `handOn`) did not happen
within 10 s, which no slowness explains. Not found by reading the code, and not reproduced locally:
15 runs of the file under CPU load (32 busy loops on 16 CPUs), all green. Cause: unknown, a race in
the test or in the component. The build reproduces it first.

### LAD-407: lado.db grows after the server's start

`tests/integration/test_server_process.py::test_a_request_without_a_token_reads_nothing`, once
(run 49605493438): `assert (212992, …) == (4096, …)`. `lado ui` returns once the server answers,
while the server's own threads (`housekeeping`: `prune`, `drop_built`; the keeper's first look;
`state._open` making the schema) are still writing the new lado.db. The test's first measurement
caught the database half made. The comment "a server opens lado.db only when it needs it" is no
longer true. Found on the way: the test compares only `lado.db`, but with WAL a write goes to
`lado.db-wal` and reaches `lado.db` only at a checkpoint, so a request that wrote a row would pass
it. Cause: the test.

### LAD-409: send_message "sent" with tmux removed

`tests/integration/test_mcp_tool_calls.py::test_no_tmux_is_told_as_its_reason`, inprocess, once
(run 50268694705): the answer was `sent`. `runtime.send_message` queues the message and types it
into the window only when the recipient is idle; a busy recipient gets it from the hook that makes
it idle, so no tmux is called and `sent` is the true answer. `_start` waits for the supervisor's
idle, but idle alone is not settled: `agent_helpers.settled` says why (a reminder or a message
queued at a turn's end makes the agent busy again a moment later). Cause: the test, almost
certainly. The failed run's log does not show the supervisor's status, so the build adds the
assertion that names it.

### LAD-410: the TUI plugin's test reads a JSON line not yet written

`tests/js/opencode_tui_plugin.test.mjs:91`, "an api with no renderer reports at once", once (run
50306250298): `SyntaxError: Unexpected end of JSON input`. The recorder (`record_hook.mjs`) appends
its line with `appendFileSync`, which creates the file before it writes. The test's `calls()` reads
any existing file and parses every line: an empty file gives `JSON.parse("")`, exactly that error.
`hookRan()` stops polling at the first non-empty result. `tests/js/opencode_plugin.test.mjs` has
the same `calls()`. Cause: the test.

### LAD-414: Esc does not close the guide's step

`tests/ui/test_first_run_guide.py::test_by_keyboard_esc_closes_the_step_after_its_target_is_pressed`,
ui (4), once: `Locator expected to have count '0'`. The guiding card closes on Esc only through its
own `onKeyDown`, so only while the focus is inside the card. The card takes the focus in an effect
once placed, and only when the focus is free (`focusIsFree`: on the body, gone, or inert). The test
presses Esc as soon as the card's title shows and its fade ends, never checking where the focus is.
Cause: likely the test, which presses before the card holds the focus. Not settled by the code: if
the card never gets the focus here, that is a defect a keyboard user meets.

### LAD-396: a tool call over the cap, BrokenPipeError under load

`tests/test_agent_socket.py::test_a_call_takes_a_body_over_the_other_routes_cap_up_to_a_file_s`,
unit 3.14 and locally under load, 3 times. Its second request declares `Content-Length` over
`CALL_MAX_BODY` and carries one byte. `http.client` sends the headers and the body in two writes
(`HTTPConnection._send_output`). The server refuses a declared length over the cap from the
headers alone and closes without reading the body. This is by design: `_skip_body` reads a refused
request's body only within the cap, and a client must never send more than the cap. When the
client's second write comes after that close, it fails with `EPIPE`. Cause: the test's client.
Expected to be shown with a probe that holds the body's write back. A local run of the whole file
with `-n 32` on 16 CPUs, 16 busy loops alongside, stayed green 8 of 8 (294 passed each), so
the load alone reproduces it rarely.

### Options weighed (all eight)

- A (taken): in each test, wait for the state the code promises, with a bound, or measure what the
  code itself decides (the deadline it computed, the files it writes), and keep a check that is red
  on a real regression. Long-term cost: none; the tests get no slower when green.
- B: raise each threshold and timeout. The races stay for a slower runner, and a wide time bound
  stops proving what the test is for (LAD-393 would no longer show the wait is cut). Long-term
  cost: the same flakes later, weaker tests.
- C: a rerun plugin or retries inside pytest/vitest. It hides product races together with test
  races, and `.lado/sdlc.md` forbids automatic retries inside pytest. Long-term cost: real defects
  pass CI.

## What Changes

- LAD-401: after the row is gone, the test also waits (bounded, `agent_helpers.TIMEOUT`) for the
  worker's window to close, then checks `_w1_gone` as before.
- LAD-393: the test records the deadline the server passes to `hooks._wait_for_mcp` and checks it
  exactly: the request's arrival plus 1.5 s less `WAIT_MARGIN`. It also checks that the wait
  returned at that deadline, not before, and that the log line says it was cut. The round trip
  keeps its lower bound and gets a bound far below `MCP_READY_TIMEOUT`, so a wait that is not cut
  is still red.
- LAD-407: before its first measurement, the test waits until `lado.db` and `lado.db-wal` stop
  changing (size and mtime the same across a quiet window longer than `KEEP_EVERY`, bounded). It
  measures both files before and after the tokenless request. The wrong comment goes.
- LAD-409: before tmux is removed, the test waits for the supervisor and w1 to be settled
  (`agent_helpers.settled`). Right before the call it asserts the supervisor is idle, so a failure
  names its premise.
- LAD-410: `calls()` in both JS test files parses only complete lines (ending in a newline), so a
  line still being written counts as not there yet.
- LAD-414: before Esc, the test expects the guiding card to have the focus (`to_be_focused`).
- LAD-396: after the reproduction, the over-cap request goes out as one write of headers and body
  through the file's raw socket helper, and its 413 answer is checked as before.
- LAD-415: only after a reproduction shows its cause in the test, the test is fixed at that cause.
  A cause in the component stops this item (see Out of scope).
- Patch-level only, and not a release item of its own: tests only, users see nothing, so no
  CHANGELOG.md line, no API, schema, MCP, CLI or UI change.

## Scope

- `tests/integration/test_mcp_tool_calls.py`, `tests/test_agent_socket.py`,
  `tests/integration/test_server_process.py`, `tests/js/opencode_tui_plugin.test.mjs`,
  `tests/js/opencode_plugin.test.mjs`, `tests/ui/test_first_run_guide.py`,
  `web/src/ModelCards.test.tsx` (only if LAD-415's cause is in the test), and `BACKLOG.md` for
  findings on the way. Nothing in `src/` or in `web/` besides that test file.

## Out of scope

- Any fix in `src/` or in a component of `web/src/`: when a reproduction shows a cause in the
  product (LAD-415's hand-off of the focus, LAD-414's card that never gets the focus, LAD-396's
  server), that item stops, the build report says so, and it becomes a task of its own by the
  human's rule for this pull request.
- LAD-415 without a reproduction: no blind fix. When about 100 runs of the test under load do not
  reproduce it, the test stays as it is and the build report says what was tried.
- The other flake groups of the review (server stop LAD-416 and LAD-413, Docker start LAD-384, new
  lado.db LAD-391, the plugin's exit LAD-382): own tasks, other causes.
- `test_the_server_stops_with_a_stream_open`, recorded in LAD-401's comments: it is LAD-413's.
- Raising thresholds or timeouts, rerun plugins: see Options B and C.
- BACKLOG.md's P3 entry on the vitest timeouts of `ModelCards.test.tsx`: unchanged unless LAD-415's
  fix touches those lines.

## Acceptance criteria

- AC-1 (LAD-401): the test waits, bounded, for the worker's window to close after its row is gone,
  then all of `_w1_gone` holds; 20 runs in server mode under `-n auto` with CPU load, all green.
- AC-2 (LAD-393): the test checks the server's deadline exactly (arrival + 1.5 s − `WAIT_MARGIN`)
  and that the wait returned at it, not before. The round trip is bounded far below
  `MCP_READY_TIMEOUT`. A probe that drops the cut (`until` ignored, a temporary edit) turns the test
  red; 50 runs under load are green.
- AC-3 (LAD-407): the test waits until `lado.db` and `lado.db-wal` are quiet before measuring and
  compares both. A probe that writes a row on the tokenless request (a temporary edit) turns it
  red; 20 runs in server mode under load are green.
- AC-4 (LAD-409): the test waits for the supervisor and w1 to be settled before removing tmux and
  asserts the supervisor idle before the call; 20 runs in each mode under load are green.
- AC-5 (LAD-410): `calls()` in both JS files ignores an incomplete last line. A probe that holds an
  empty log file in place before the recorder writes (a temporary edit) fails the old helper and
  passes the new one; `make test-js` 20 times under load, green.
- AC-6 (LAD-414): the test expects the card focused before Esc; 20 runs of the test under load are
  green. A failure at the new expectation is reported as a product finding, not worked around.
- AC-7 (LAD-396): the build report shows the BrokenPipeError reproduced: with a probe that delays
  the body's write, and with a run of `-n` twice the CPUs under load. After the fix, 50 runs under
  load are green, and the 413 answer is still checked.
- AC-8 (LAD-415): the build report states the result of the reproduction (count of runs, the
  load). Either the test is fixed at the cause found in it and 50 runs under load are green, or the
  item stopped with a product cause, or nothing changed because it did not reproduce.
- AC-9: no item makes a threshold or timeout wider without a reason the code gives, adds a retry,
  or changes `src/`. The build report gives each repeat's count and load.
- AC-10: `make lint`, `make test`, `make test-js`, the changed integration and UI files with their
  markers, and CI (`ci-ok`) are green. The pull request's description gives each test's cause as in
  Why.

## Impact

- Test files only (see Scope); `BACKLOG.md` for findings on the way.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.
- Tracker: LAD-401 is this change's task; at the end, LAD-393, LAD-415, LAD-407, LAD-409, LAD-410,
  LAD-414 and LAD-396 each get a comment with the pull request's link and what became of them.
