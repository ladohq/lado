## Context

`lado server` in a container runs `runtime.resume_at_start` in a thread once it serves
(`server/run.resume_sessions`). It reads `state.resumable()` once and, for each session,
reads it again and resumes it when `_to_resume` holds: stopped with `resume_at_start`, or
not stopped with `SessionStatus.TMUX_GONE`. A session being started is stored as running
(`state.add_session`, or `state.resume_session` for a resume) before `tmux.new_session`
makes its tmux session, so for that moment it is `TMUX_GONE` too. The proposal has the
symptom, the reproduction and the options; option A is taken.

## Decisions

### D1. "Ran before the server" is the session's latest take against `server_run.STARTED`

`resume_at_start(report, stopping=None, since=None)`: `since` is an epoch time;
`resume_sessions` passes `server_run.STARTED` (set in `serve` before the socket listens,
so before any start through this server). A session not stopped is resumed only when its
latest take is earlier than `since`: the later of `sessions.created_at` and the
`created_at` of its latest `session_resume` event (both UTC text of SQLite with
milliseconds, `strftime('%Y-%m-%d %H:%M:%f', 'now')`, read with `runtime._utc`).
The comparison is between instants, to the millisecond: the take is turned into an epoch
time (`_utc(...).timestamp()`) and compared with `since` as floats, never rounded to whole
seconds, and never compared as text against a formatted `since`. A take less than a second
after the server's start counts as after it; the unit tests pin such a case (a take 0.2 s
after `since` is not resumed, one 0.2 s before it is).

`sessions.created_at` today has whole seconds only: its column default is
`datetime('now')` (events have milliseconds). Seen in the prototype of D4's test: the take
`2026-12-21 06:36:24` against `STARTED` 06:36:24.388 read as before the start, and the
session was resumed in server mode, green in inprocess only by luck of the fraction. So
`state.add_session` writes `created_at` itself, `strftime('%Y-%m-%d %H:%M:%f', 'now')`, as
the other tables' defaults do. No schema change and no migration: the column and its default stay as they are,
as no other INSERT writes it; rows written before keep whole seconds,
which only makes them read earlier, and they are older than any server start of this
LADO. Ordering by `created_at` stays right (`…:24` sorts before `…:24.388`); the session's
`created_at` is not in the UI's API, and `runtime._utc` (`datetime.fromisoformat`) reads
both forms (`session_time`, the only other reader).

`since=None` keeps today's
behaviour (the unit tests and any caller outside the server). A stopped session with the
mark is not filtered: no start since the server's makes that mark (only
`stop_for_container` does, at the server's end).

Why not the supervisor row's `created_at`: `_add_agent` writes it after the take, so a
resume read between the take and the row still shows the old row.

### D2. The latest take is read where `_to_resume` reads the session

`_to_resume(sess, since)` applies D1 to the session as read just before its resume, the
same place that already lets the human's resume win. The latest `session_resume` comes
from one state read (`state.span_events` filtered, or a small `state` function returning
the latest take); the developer picks the one with the fewest queries, and a unit test
pins its result for a created, a resumed and a resumed-then-gone session.

### D3. A start under way in this process is "runs already", not a failure

`_claim_session` raises a subclass of `LadoError` (`SessionStarting`, text unchanged:
`SESSION_STARTING`). `resume_at_start` catches it before its generic failure branch,
reports `lado: session "<name>" runs already at the container's start` and goes on:
no `give_up_resume`, no mark changed. Its other callers see the same `LadoError` as today.

### D4. Tests

- Unit (`tests/test_runtime.py`, the layer of the existing `resume_at_start` tests): with
  `since` set, a not-stopped session with no tmux created after `since` is not resumed and
  not named; one created before it is resumed; one created before but resumed after it is
  not; a marked stopped session is resumed whatever `since`; a `SessionStarting` refusal
  gives the "runs already" line and leaves the session not stopped, with no
  `session_gone` event. A new session's `created_at` has milliseconds
  (`tests/test_state.py`). The constant passing: `resume_sessions` hands
  `server_run.STARTED` on (`tests/test_server_container.py`, whose two fakes of
  `resume_at_start` with two parameters,
  `test_in_a_container_the_start_resumes_in_the_background` and
  `test_a_resume_that_breaks_off_is_one_line`, take the third).
- Integration (`tests/integration/test_container_sessions.py`, both modes): the order of
  the real case, held by two handshakes over files in the test's `tmp_path`, with no
  sleep:
  1. The container's server starts first (`server()`), so `server_run.STARTED` is
     written before the session exists. Its environment carries
     `LADO_TEST_RESUME_GATE=<dir>`: `tests/integration/fake_provider.py`, which is that
     server's `lado` (as `LADO_TEST_HANG_AT_EXIT` is), then wraps, in the server's
     process only, `state.resumable` so that the pass waits (bounded, e.g. 30 s) for
     `<dir>/go` before it lists, and `runtime._to_resume` so that it writes
     `<dir>/decided-<name>` with its result after each call. Nothing in `src/` changes
     for the test.
  2. The test starts the session in its own process with `tmux.new_session` wrapped: the
     wrapper, called when the session is stored as running and has no tmux session yet,
     creates `<dir>/go`, waits (bounded) for `<dir>/decided-<session>`, then makes the
     tmux session. So the pass lists and decides on the session exactly inside the window,
     after the server's start.
  3. Assertions: the start returns, the supervisor gets to idle, `decided-<session>`
     holds false, the session has no `session_gone` event and no `session resumed`
     message, and the server's stderr does not name it.

  On main `_to_resume` returns true there, the server resumes the session while the
  test's start goes on, and the start fails or ends with `agents: none`: red in both
  modes. With D1 it is green. In server mode the test's start finds the container's
  server running (started first) and starts none of its own.

  Checked by the analyst with a prototype (not committed): on main red in both modes
  with CI's very text (`timed out after 30s waiting for supervisor idle; agents: none;
  messages: lado → supervisor [dropped] 'session resumed: 0 open runs'`, events
  `session_gone`, `session_stop`, `session_resume at the container's start`); with D1 but
  `created_at` in whole seconds still red in server mode; with D1 and the milliseconds,
  green in both modes together with the five tests of the file.
- The three flaky tests stay as they are: their sessions are started after the server's
  start, so D1 keeps them out of the pass; their own regression runs show it.
