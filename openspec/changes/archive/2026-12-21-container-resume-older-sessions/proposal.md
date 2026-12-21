Task: LAD-384

## Why

In LADO's container a session started in the first moments after the UI server's start
can be "resumed" by that server in the middle of its own start: its supervisor never
starts and the session is left with no agents.

Symptom (8 CI failures in two weeks, three tests of
`tests/integration/test_container_sessions.py`, both Agent API modes): right after
`start_session` the test waits 30 s for `supervisor of s idle; agents: none`, the events
show `session_gone` right after the start, and the supervisor's queue has
`lado → supervisor [dropped] 'session resumed: 0 open runs'`. Runs 47883046196,
48403034861, 48577733812, 49309519322, 49501095847 and reruns.

Cause, confirmed: `lado server` in a container starts `runtime.resume_at_start` in a
thread once it serves. The thread lists the sessions not stopped (`state.resumable`) and
resumes each whose tmux session is gone (`_to_resume`: `SessionStatus.TMUX_GONE`). A new
session is stored as running (`state.add_session`) some time before its tmux session
exists (`tmux.new_session`), so in that window it reads exactly as a session whose
container was killed. The server then runs `start_session(resume=True)` on it: it marks
it gone and stopped (`state.stop_session(gone=True)`), takes it again, queues
`session resumed: 0 open runs` and adds its own supervisor, while the original start goes
on and fails (`UNIQUE constraint failed: agents.session, agents.name`) and undoes what it
made. Reproduced deterministically, without load: the container's server started right
after the new session's row and before its tmux session, the original start fails and
the session ends with `agents: none`. The tests start their session right after
`wait_ready`, while the thread may not have listed yet; on a loaded runner it lists late.

A user meets it so: `docker compose up`, and a session started from the UI or with
`docker exec … lado start` in the first seconds, while the server's resume pass is still
at its start (longer when there are sessions to resume or the machine is slow). Within the
server's own process the same pass also stops a session the UI is starting or resuming at
that moment: the resume is refused (`SESSION_STARTING`), and the refusal is taken for a
failed resume (`state.give_up_resume`), which stops the session while its tmux session is
not there yet.

Options weighed:

- A (taken): the container's start resumes only what ran before it. A session not stopped
  is resumed only when it was last taken (created, or its latest `session_resume`) before
  the server's start (`server_run.STARTED`); a resume refused because this process is
  starting that session is "runs already", not a failure. Long-term cost: one comparison
  of times from `lado.db`, no new state, no threshold; a session started from outside the
  server before the server started and still without its tmux stays exposed, which no
  path of the container takes (the server is the container's first process; `lado start`
  in server mode brings the server up before it takes the name).
- B: a session whose supervisor row is `starting` and younger than N seconds counts as
  starting, not gone. Rejected: a time threshold, which a loaded machine overruns, the
  very cause of this flake; and a really gone session would wait N seconds.
- C: a lock per session across processes, held from taking the name to its tmux session,
  that every reader of "tmux gone" respects. Rejected for now: the general fix for every
  concurrent start (two `lado start` of one name, `lado ls` showing "tmux gone" for a
  moment), with a lock's lifecycle to keep right; more than this defect needs.

## What Changes

- `runtime.resume_at_start` takes the server's start time; a session not stopped whose
  tmux session is gone is resumed only when its latest start (its creation or its latest
  `session_resume` event) is older than that time, compared to the millisecond. Read
  again just before each resume, as now. A new session's `created_at` is written with
  milliseconds (today whole seconds), as the events' already are; no schema change.
- A resume at the container's start refused because this process is starting that very
  session (the UI's start or resume under way) is said as
  `lado: session "<name>" runs already at the container's start` and changes nothing; it
  no longer gives up the resume or stops the session.
- Tests: unit tests of both rules; an integration test, in both modes, in the real
  order: the container's server starts, then a session is stored, and the server's resume
  pass reads it before its tmux session exists (held there by a test-only gate of the
  tests' fake `lado`), red on main first.
- Docs: `docs/design/modules.md` (the resume pass), CHANGELOG.md (Fixed).

What the user sees: a session started right after `docker compose up` starts normally
and is not resumed by the container's start. Sessions that ran before the container
stopped or was killed are resumed as before.

## Scope

- `src/lado/runtime.py` (`resume_at_start`, `_to_resume`, the refusal of a start under
  way), `src/lado/server/run.py` (passes its start time), `src/lado/state.py` (`add_session`'s
  `created_at` with milliseconds; the latest start of a session, if no existing read
  gives it).
- Tests: `tests/test_runtime.py`, `tests/test_server_container.py`,
  `tests/integration/test_container_sessions.py`, `tests/integration/fake_provider.py`.
- Docs: `docs/design/modules.md`, CHANGELOG.md.

## Out of scope

- A lock across processes for every concurrent start (option C): two `lado start` of
  one name from two processes, `lado ls` showing "tmux gone" during a start. No user has
  met it and the container's start no longer races; a BACKLOG entry if the review finds it
  worth one.
- The raw `UNIQUE constraint failed` error that the losing start shows: with this fix the
  container's start no longer makes it; the same entry as above.
- The other flakes of the review (LAD-382, LAD-391, …): their own tasks.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change).
- Providers: none; the resume pass is provider-neutral.
- Live tests: not needed; nothing changes in how LADO talks to agent CLIs.
