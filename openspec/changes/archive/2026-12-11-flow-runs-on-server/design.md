## Context

The code at `62de0f6e` (main after `spawn_worker` on the server):

- `mcp_server`'s `flow_start(flow, task, name, human_language)` calls `runs.start`:
  `runtime.running_session`, `kits.resolve`, the checks, `_new_name` (unique among the
  session's run rows only), `_enter`, `runtime.exclude_worktrees` (git `rev-parse
  --git-common-dir`, a write of `info/exclude`), `git worktree add -b <branch> <worktree>
  HEAD`, then `state.add_run`, then `_arrived` (the first step posted, or the supervisor's
  notice, or a gate's popup). `flow_cancel(run, reason)` calls `runs.cancel`: the run marked
  cancelled (`state.update_run`, conditional on the run as read), then `runtime.close_worker`
  for each worker (row forgotten, `tmux kill-window`, config folders removed); no git. Both
  are in `COMMAND_TOOLS`, not in `agent_client.SERVER_TOOLS`: in `server` mode the front
  loads the SDK and runs them in the agent's process.
- `flow_advance` runs in the server (a simple tool). A move into an end state runs
  `runs._close` from `_arrived`, after the move is stored: `runtime.gone`, `_unfinished`
  (git `merge-base`, `rev-parse`, `status`), `runtime.remove_work` (`worktree remove`,
  `branch -D`), `close_worker`. Its git is not bound: `runtime.git_environment` is used by
  `finish_worker` and `runtime.spawning` only. The same `_close` runs from `runs.answer`
  (a gate's answer: `lado answer`, the popup, the UI's `POST .../gates/{gate}/answer`) and
  `runs.force` (`lado flow-set`).
- The UI's `POST .../agents/{agent}/finish` calls `runtime.finish_worker` in `lado server`
  outside any agent's call: `agent_env.acting()` is false, so `git_environment` binds
  nothing and git takes the server's environment; `close_worker`'s tmux takes the server's
  socket (`tmux.socket()`), not the session's recorded one. The same for the gate's answer.
- `runtime.finish_worker` guards a finish with `_finishing`, a set in the process's memory.
  `lado finish` (CLI), the UI (in `lado server`) and a default-mode `lado mcp` are three
  different processes.
- `runtime._clear_leftover(session, repo, worker, branch)` (LAD-389) removes an empty
  leftover of a cut `spawn_worker` or refuses one with work.
- Every session start records its environment (`runtime.recorded_environment`, in both
  modes): the tmux socket, the mode, the timings, the layers' sources.

## Goals / Non-Goals

Goals: in `server` mode `flow_start` and `flow_cancel` run in the server as long
operations; every git `lado server` runs for a session (an agent's call, a run's end, the
UI's Finish and gate answer) runs on the session's recorded environment and socket, resolved
before anything is stored; a cut start or cancel is made once and its retry completes it; a
run name is started by one call at a time; a worker is finished by one finish at a time
across processes. Non-goals: `start_session`, the UI's reads of git, the default mode's
process for the agents' calls.

## Decisions

### D1. flow_start and flow_cancel join the call route as long operations

`agent_client.SERVER_TOOLS` gains both; `LONG_TOOLS` gains both at 120.0; `WHERE_SEEN`
gains both as `flow_status` (a started run, a cancelled run show there). `ENVIRONMENT_TOOLS`
gains `flow_start` (an `inherit` session's git takes the front's environment, as for
`spawn_worker`) and `flow_advance`, whose move may end its run (D6: without the front's
environment an `inherit` session's end would be refused); `flow_cancel` resolves no
environment. The rest is the mechanism as built:
`started` recorded before the call acts, 200 within 2 s or 202 with the call's id, the poll
to 120 s, "still running", "restarted during", "no longer knows", the kept failure of a
500. `TOOL_TIMEOUT` stays 150 s; no provider's config changes. A read-only supervisor's
call and a worker's are refused by the server's tool set as in one process. The front's
test of "a tool the server does not run yet" moves to `start_session`.

Why long for `flow_cancel`, which runs no git: a cancel closes one window per worker, each
a tmux call that can hang on a busy tmux server; the long route gives it the same "check
flow_status" after a restart, and costs nothing when it is quick (one request, no poll).

### D2. flow_start: one resolve, every git on it

`mcp_server`'s `flow_start` opens `runtime.git_environment(session)` around `runs.start`:
in `lado server`, acting for the session, the layers are resolved once at the start, before
anything is read or made, and every git of the call (`exclude_worktrees`, the leftover's
check of D4, `git worktree add`) runs on them; a session without the record meets
`agent_env.NotRecorded` there and the `LadoError` names `flow_start`. Outside the server
nothing is bound, as today. `runs.start` itself does not change its signature.

`flow_cancel` binds nothing: `close_worker`'s tmux runs on the session's socket, which
every call in the server binds already (`agent_api._environment`).

### D3. One start per run name, one cancel per run, at a time

`runs` keeps a process-wide set of (session, run name) being started or cancelled, under a
lock held only to look up and change it (as `runtime._starting`). `flow_start` chooses the
name and adds it under that lock: `_new_name` counts the names in the set as taken, so two
starts of one task without a name get `<base>` and `<base>-2`; a given name already in the
set is refused before anything is read or made: `flow_start of <run> is still running; check
flow_status`. `flow_cancel` adds its run and is refused the same way while it is there:
`flow_cancel of <run> is still running; check flow_status`. The pair leaves the set when the
call ends, by result or exception. A restart empties the set: the call it cut is over. In
`server` mode the server is the one process that starts and cancels runs; in the default
mode the supervisor's one `lado mcp` does.

### D4. The leftover of a cut start, cleared by the spawn's rule

A start cut between `git worktree add` and `state.add_run` leaves the run's branch
`lado/<session>/<folder>` and its worktree, and no run row. Before `git worktree add`,
`runs.start` checks whether that branch exists (only then: a normal start pays one `git
rev-parse --verify`); with no row of the name (D3's `_new_name`) and no start of it running
(D3's set), it calls the leftover rule of `spawn_worker`, made general: `runtime.
_clear_leftover(session, repo, what, branch)` where `what` names the owner (`run task/x`,
or the worker). No work (no commit `HEAD` lacks, no file but the branch's, ignored ones
counted) → removed, the line in `loop.log` and in the call's `notices` ("removed the empty
worktree and branch of an earlier start of run task/x"); work → refused before anything
changes, naming the branch, the worktree and the two git commands. Both modes, named and
unnamed starts alike: a retry with the same task meets its own leftover.

Rejected: skipping to `<base>-2` for an unnamed start (the leftover would stay forever);
storing the row before `git worktree add` (the run would be visible with no worktree and its
first step delivered before its worktree exists).

### D5. A repeated cancel closes the workers a cut cancel left

`runs.cancel` of a run already `cancelled` closes the windows of the run's workers still
there (`close_worker`, "run cancelled") and returns them, with the same result shape
(`finished_workers`, `kept`); no new event of the run's cancel. With none left it is
refused as today (`run "<run>" is cancelled already`). Both modes. No other status
changes: an ended run's leftover workers are the human's (its end tells how).

### D6. A run's end acts on the session's environment, resolved before the move is stored

`runs._commit` binds `runtime.git_environment(session)` around `state.update_run` and
`_arrived` when the move ends the run (`after.status == ENDED`), so the layers are resolved,
or the session refused, before the move is stored: a refusal leaves the run in its step,
open, its worktree, branch and workers there. A move that does not end the run resolves
nothing (no login shell per step). Outside acting (`lado answer` in a terminal, the popup,
`lado flow-set`, a default-mode `lado mcp`) nothing is bound, as today. `_close`'s
`close_worker` runs on the session's socket, bound by the call (agent) or by D7 (UI).

### D7. The UI acts for a session

A new context manager in `runtime`, `acting_for_session(session, what)`, binds
`session_environment` (the recorded socket and timings) and `agent_env.acting_for(session,
record, os.environ, what)`: the record's layers, or, for an `inherit` session, `lado
server`'s own environment with the record's settings over it (the UI's process is the one
acting; nothing is sent from a browser). `server/app.py`'s `finish` and `answer_gate` run
inside it, in both modes (the UI is always `lado server`). The finish then resolves its
layers (`git_environment` in `finish_worker`) and the gate's answer only when it ends the
run (D6). A session without the record is refused with `NotRecorded`'s text naming `what`
("Finish", "a gate's answer"), shown by the UI as the error of the action, before anything
changes.

The reads (`finish-preview`, `details`) stay outside it: a login shell on each open of a
panel is too slow, and the finish checks again on the session's environment.

Rejected: binding only in `server` mode (the UI's Finish would still run on the
environment of whoever started the server in the default mode, the defect found).

### D8. One finish per worker across processes

`runtime.finish_worker`'s in-memory `_finishing` gives way to a lock file per worker,
`LADO_HOME/locks/finish/<session>/<worker>` (`fcntl.flock`, non-blocking, held for the
finish, the file kept): any process that finishes (a default-mode `lado mcp`, `lado
server` for an agent or the UI, `lado finish`) takes it first and is refused with the same
text while it is held: `finish_worker of <worker> is still running; check list_agents`. A
process that dies lets go of it, so a killed finish never blocks the next. Made only when
the finish runs; `lado forget` of the session removes its folder.

Rejected: polling the agent's operation from the UI (the UI's Finish is no agent call and
the CLI has none); a row in `lado.db` (a schema step, and a stale row after a crash).

### D9. Isolation, shown red once

A thread per connection and per operation; no lock is held while git, a login shell or tmux
runs; D3's lock only around a set's look-up. The isolation test holds A's `git worktree
add` in a `post-checkout` hook of A's repository that writes a mark when its hold begins
(not a sleep before the measure), and measures B's turn-end hook, `list_agents` and a
`flow_cancel` of B's run against B's baseline: within 2× and under 1 s. Shown red once: a
temporary commit holds D3's lock for the whole start (B's `flow_cancel` needs it); the
command and its red output go into the pull request, then the commit is reverted.

### D10. What runs where, tested

The negative tests run in `server` mode with a `git` wrapper first on the session's `PATH`
that records its process's ancestry and environment: `flow_start`'s git has no ancestor
`lado mcp` of the supervisor and has the session's mark (a variable of the record's outside
folder), none of the server's (`SERVER_ONLY`); the same mark on the git of a run's end by
`flow_advance` and of the UI's Finish and gate answer (an HTTP call to the real `lado
server`, in the default mode too); `flow_cancel`'s front loads no SDK module. Each is red
on `main`'s code first.

### D11. Layers

Unit (`tests/test_agent_client.py`, `tests/test_runs.py`, `tests/test_runtime.py`) for the
tables, the guard, the leftover, the repeated cancel, the end's binding (a refusal before
the store) and the lock file; integration with the fake agent for everything that crosses
processes (`tests/integration/test_flow_runs.py`, `test_mcp_tool_calls.py`, the UI's
routes against a real `lado server`) in both modes; no browser test (no screen changes);
live: a `server`-mode case per CLI where the supervisor starts a run, its worker reports
and the run ends.

### D12. No schema step, a CHANGELOG line, the version

No column, no record key. A CHANGELOG line under 0.52.0 (Fixed): the UI's Finish and a
gate's answer run git with the session's environment, and a second finish of the same
worker is refused. Rides the open 0.52.0 (a minor).

## Risks / Trade-offs

- The UI's Finish and a gate's answer that ends a run start a login shell (10 s at most) in
  both modes; a slow shell makes the button slow. Measured in the timings.
- A start longer than 120 s ends with "still running … check flow_status" and the server
  finishes it; measured with a real start per CLI.
- A restart between the run's row and its first step's delivery loses that delivery; the
  run is in `flow_status` with its acting agent, and the supervisor acts from there.
- A cancel in a session with no recorded tmux socket (an earlier LADO's) marks the run and
  then fails to close windows; after the session's restart, D5's repeat closes them.
- The lock files of D8 stay under `LADO_HOME/locks/finish/` until the session is forgotten:
  empty files, one per worker ever finished.

## Migration Plan

None. A session started before the record is refused by `flow_start`, a run's end and the
UI's Finish until it is started again (`lado update` starts every session again).
