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
`created_at` of its latest `session_resume` event (both UTC text of SQLite, read with
`runtime._utc`). Both are written in the transaction that takes the session
(`add_session`'s insert, `resume_session`'s update with its event), so there is no moment
when a session is taken but its take is not recorded. `since=None` keeps today's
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
  `session_gone` event. The constant passing: `resume_sessions` hands
  `server_run.STARTED` on (`tests/test_server_container.py`).
- Integration (`tests/integration/test_container_sessions.py`, both modes): a session
  whose start overlaps the container server's start. The test wraps `state.add_session`
  in its own process so that right after the row is stored it starts the container's
  server (`server()`), stopping first any server the start brought up (server mode); the
  start then goes on. Red on main (the start fails, `agents: none`, as in CI), green with
  D1. Its assertions: the start returns, the supervisor gets to idle, no `session_gone`
  event, no `session resumed` message, the server's stderr does not name the session.
- The three flaky tests stay as they are: their sessions are started after the server's
  start, so D1 keeps them out of the pass; their own regression runs show it.
