## 1. Red tests first (on main's code)

- [x] 1.1 `tests/test_error_journal.py`, next to the server's journal tests (unit, the API,
  written first, red): `POST /api/sessions` and `POST /api/sessions/{name}/resume` with
  `tmux.new_session` raising `tmux.TmuxMissing` answer 400 with its message, and
  `errors.jsonl` (`telemetry.record`) gets no line; a `LadoError` with two notes gives a 400
  whose detail holds the message and both notes, one per line. Check: red on main (500, or
  no notes), output in the build report.
- [x] 1.2 `tests/test_runtime.py` (unit, red): with `tmux.send_text` raising `TmuxError("can't
  find window: w1")` and `tmux.list_windows` not listing `w1` in a running session,
  `write_as_human` to `w1` raises `LadoError` with the sentence of `WINDOW_CLOSED`; with `w1`
  listed, the `TmuxError` goes on; `TmuxMissing` goes on unchanged; the LAD-227 cases
  (session stopped, tmux session gone) keep their sentence.
- [x] 1.3 `tests/test_error_journal.py` (unit, the API, red): `POST .../messages` in the
  case of 1.2 answers 400 with the sentence naming the agent, and no journal line.

## 2. The rule

- [x] 2.1 `src/lado/runtime.py`: `REFUSALS` and `refusal_reason` (design.md D1, D4).
  Check: `tests/test_runtime.py` unit: each class of `REFUSALS` is one (`ModelRefused` too),
  `KeyError`, plain `TmuxError` and `NoSocket` are not; the reason with and without notes.
- [x] 2.2 `src/lado/runtime.py`: `WINDOW_CLOSED` and the check in `_deliver` (D5).
  Check: 1.2 green.
- [x] 2.3 `src/lado/server/app.py`: the handler for `REFUSALS`, `core()` removed and its calls
  made direct, the `except runtime.LadoError` of start and resume removed (D3). Check: 1.1
  and 1.3 green; a route raising `KeyError` and one raising a plain `TmuxError` still answer
  500 and journal a line (the existing `unexpected` tests, one added for `TmuxError`); the
  whole `make test` green.
- [x] 2.4 `src/lado/mcp_server.py` `_reasons` and `src/lado/cli.py` `main` take
  `runtime.REFUSALS`, the MCP tools `refusal_reason` too (D2). Check: the existing tests of both green with
  no change to their expected texts.

## 3. End to end

- [x] 3.1 `tests/integration/test_core_refusals.py` (real tmux, `lado server`, `-m
  integration`, both Agent API modes): the UI server started with a `PATH` whose tmux goes
  once it is up (`lado server` does not start without tmux: BACKLOG.md); `POST /api/sessions`
  answers 400 naming tmux, and `errors.jsonl` has no line. Red first on main.
- [x] 3.2 `tests/integration/test_human_messages.py` (fake agent, `-m integration`, both
  modes): a running session, a worker's window killed with `tmux kill-window`, the human's
  message to it through the UI server is 400 with the sentence; an agent's `send_message` to
  it (fake agent through `lado mcp`) ends with the same sentence, after the MCP SDK's "Error
  executing tool send_message: "; after the window check, the sender is told the message
  was dropped. One sender per run: the first failed typing leaves the agent busy, so a
  second message only waits in its queue. Red first on main.
- [x] 3.3 The regression run: `make lint`, `make test`, the changed integration files with
  `-m integration` in both modes, `openspec validate core-refusal-reasons --strict` and the
  trial archive of `.lado/sdlc.md`, Checks. No `web/` change, so no `make web` or UI run;
  say so in the build report.
- [x] 3.4 The manual checklist in the pull request, run by the developer on Linux in LADO's
  container before review, in server mode and the default mode: the UI started with a
  `PATH` whose tmux is taken away once it is up, a start shows the reason and `errors.jsonl`
  gets no line (on main: 500 and a line); an agent's window closed with no session-end hook
  (its process group killed, the tmux session kept by a window of its own: a `kill-window`
  makes Claude Code run its session-end hook), a message to it from the UI shows the
  sentence naming it, and after the window check the human is told it was not delivered.
- [x] 3.5 A live run of the agents' messages (`make test-live-local`, all four CLIs, about
  $0.12): the usual `send_message` is unchanged. No live test can close an agent's window: the integration test
  of 3.2 covers that case.

- [x] 3.6 After the manual check on macOS (the gate before merge): the change feed's pass
  that meets a missing tmux does not journal it (design.md D5a), `loop.RepeatedErrors`
  `quiet`, the core's other refusals journaled (review R2-1). Check: `tests/test_feed.py` unit, red first: a pass failing with `TmuxMissing`
  writes the server's log and no line to `errors.jsonl`; one failing with a plain `TmuxError`,
  and one with a `LadoError` (red first too), still journal `server:feed`. Then part A of the checklist again in LADO's container, a
  browser open on the UI (its feed), both modes; on macOS and lado-check by the supervisor.
- [x] 3.7 The checklist counts every line of `errors.jsonl` in part A, and in part B every
  line but the session loop's `TmuxError` of BACKLOG.md.

## 4. Documents

- [x] 4.1 `docs/design/ui.md`: the server answers a refusal of the core 400 with its reason
  and notes from one handler; other exceptions 500 and journaled.
- [x] 4.2 `docs/design/agents.md`, where messages are delivered: the closed window's refusal
  next to the session's end.
- [x] 4.3 CHANGELOG.md, `## 0.51.0 (unreleased)`, `### Fixed`: one item, the UI names the
  reason (no tmux, a closed agent window) instead of "Internal Server Error". BACKLOG.md:
  take out the entries this change closes, if any remain (the API's refusals, the window gone
  in a running session): none remained.
