# The run tools on the server: implementation plan

**Goal:** in `server` mode `flow_start` and `flow_cancel` run in `lado server` as long
operations (deadline 120 s); every git `lado server` runs for a session (`flow_start`, a
run's end, the UI's Finish and a gate's answer that ends a run) runs on the session's
recorded environment and socket, resolved before anything is stored; a cut start or cancel
is made once and its retry completes it; a run name is started by one call at a time; a
worker is finished by one finish at a time across processes. The default mode keeps its
process for the agents' calls.

**Architecture:**
- `agent_client.py`: `flow_start`, `flow_cancel` in `SERVER_TOOLS`, `WHERE_SEEN`
  (`flow_status`), `LONG_TOOLS` (120.0); `flow_start` in `ENVIRONMENT_TOOLS` (D1).
- `mcp_server.py`: `flow_start` opens `runtime.git_environment` for the call (D2).
- `runs.py`: the set of runs being started or cancelled and its lock (D3); the leftover's
  check before `git worktree add` (D4); the repeated cancel (D5); `_commit` binds git when
  the move ends the run (D6).
- `runtime.py`: `_clear_leftover` made general (D4); `acting_for_session` (D7); the finish's
  lock file in place of `_finishing` (D8); `forget_session` removes the session's lock
  folder.
- `server/app.py`: `finish` and `answer_gate` inside `runtime.acting_for_session` (D7).

**Tech stack:** Python 3.10+ standard library (`fcntl`); pytest with the fake agent, real
tmux, real git and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/flow-runs-on-server/` and
`docs/superpowers/specs/2026-12-11-flow-runs-on-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead; more than
  one: ask the human).
- A hook or a simple call in the default mode over 10 % slower than on `main` (median of
  20): stop and ask the human. `flow_start` in `server` mode over 20 % slower than in the
  default mode: a finding for the lead with the timings. A `flow_start` or `flow_cancel`
  that may pass 120 s: stop and ask the human, with the measurement and the options.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run, and report each run's cost.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red on `main`'s code before its fix, and the build report (or
  the pull request) shows the command and the output, or an `xfail(strict=True)` commit
  comes first.
- Tests and manual checks write only under their own temporary folders and use their own
  `LADO_HOME` and `LADO_TMUX_SOCKET`; never the working `lado` socket.

## Review focus

1. A move that ends a run, refused for a session without the record: the run is still
   open in its step, its worktree, branch and workers there (task 3, unit).
2. An `inherit` session's Finish from the UI: git on `lado server`'s environment with the
   record's settings over it, nothing of it written to a row, log or journal (task 4).
3. The leftover's check runs only when the run's branch exists, and never for a branch of
   a run that has a row (a cancelled run keeps its branch) (task 3, unit).
4. The finish's lock file: a holder killed with `kill -9` blocks nothing; two finishes in
   two processes, one refused (task 4, unit with a child process).
5. `flow_cancel` of a cancelled run with workers left closes them once, and its event of
   the cancel is not written twice (task 3, unit).

## Task 1. Timings and the red tests

- Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only, median
  of 20: `flow_start` (fake agent) in the default and in `server` mode; the turn-end hook
  and `list_agents` in the default mode; the UI's Finish (`POST .../finish`) with the
  session's login shell; one real `flow_start` per CLI to hold against 120 s.
- Red on `main` (integration, a `git` wrapper first on the session's `PATH` that writes its
  process's ancestry and whether `MARK` and `SERVER_ONLY` are set; the session started with
  `LADO_ENV_DIR` naming a folder that holds `MARK`; `lado server` started from a shell with
  `SERVER_ONLY=1`, another `PATH` and `HOME`):
  1. `server` mode: `flow_start`'s git has the supervisor's `lado mcp` among its ancestors
     (red: every one does); `flow_cancel` loads an SDK module in the front (red);
  2. `server` mode: the git of a run's end by `flow_advance` has `SERVER_ONLY` and no
     `MARK` (red);
  3. both modes: the UI's Finish and a gate's approval that ends a run, as HTTP calls to
     the real `lado server`: their git has `SERVER_ONLY` and no `MARK` (red);
  4. `server` mode: the server killed while the poll waits on a `flow_start` held in
     `post-checkout` (its mark written when the hold begins), and started again: "LADO
     server restarted during flow_start; check flow_status before calling it again", one
     run, no second `git worktree add` (red on main: the start is in the front, so the
     kill does not cut it and the call gets the default result; the test asserts the call
     reached the server).

## Task 2. The call route

**Files:** `src/lado/agent_client.py`, `src/lado/mcp_server.py`; tests
`tests/test_agent_client.py`, `tests/test_agent_socket.py`, `tests/test_mcp_stdio.py`.

- `SERVER_TOOLS += ("flow_start", "flow_cancel")`, `ENVIRONMENT_TOOLS += ("flow_start",)`,
  `WHERE_SEEN` and `LONG_TOOLS` for both.
- Unit: `cut(STILL_RUNNING, "flow_start")` reads "LADO server is still running flow_start
  after 120 s; check flow_status before calling it again"; the front sends its environment
  with `flow_start` and not with `flow_cancel`; `TOOL_TIMEOUT` still 150.
- The "tool the server does not run yet" test moves to `start_session`.
- `mcp_server.flow_start` opens `runtime.git_environment(state.get_session(session))`
  around `runs.start`. Unit: in the server, a session without the record is refused naming
  `flow_start`, and the git wrapper's log is empty.

## Task 3. The run rules

**Files:** `src/lado/runs.py`, `src/lado/runtime.py`; tests `tests/test_runs.py`,
`tests/test_runtime.py`.

**Interfaces:**
- `runs._busy: set[tuple[str, str]]`, `runs._busy_lock`; `runs._claim(session, name)`
  context manager refusing with "<tool> of <run> is still running; check flow_status".
- `runtime._clear_leftover(session, repo, what: str, branch: str) -> str`, `what` the owner
  as written in its lines ("developer", "run task/x").

Steps, each red first:
- `_new_name` under the lock, names in `_busy` taken; a held name refused; two unnamed
  starts `<base>`, `<base>-2`; the pair released after an exception.
- `runs.start`: when `refs/heads/<branch>` exists, `_clear_leftover`; its line in
  `notices`. With a real repository: an empty leftover cleared (worktree there, worktree
  folder gone), a commit, an uncommitted and an ignored file refused with the two git
  commands; the spawn's wording unchanged.
- `runs.cancel` of a cancelled run with workers: they are closed, the result lists them, no
  second `flow_cancel` event; without workers: "is cancelled already".
- `flow_cancel` while one runs: refused; each worker closed once.
- `_commit`: `runtime.git_environment(session)` around `update_run` and `_arrived` when
  `after.status == ENDED`; a refusal (`NotRecorded` under `acting_for` with an empty
  record) leaves the run as it was; a move to a work step starts no login shell (a counting
  fake `from_shell`).

## Task 4. The UI and the finish

**Files:** `src/lado/runtime.py`, `src/lado/server/app.py`; tests `tests/test_runtime.py`,
`tests/test_server_*.py` (the file that tests the finish and gate routes).

**Interfaces:**
- `runtime.acting_for_session(session: str, what: str) -> ContextManager[None]`:
  `session_environment(sess)` and `agent_env.acting_for(session, sess.environment,
  dict(os.environ), what)`.
- The finish lock: `LADO_HOME/locks/finish/<session>/<worker>`, `fcntl.flock(LOCK_EX |
  LOCK_NB)` held for `_finish_worker`; `BlockingIOError` → the refusal.

Steps, each red first:
- The finish route and the gate's answer route run inside `acting_for_session`; a session
  without the record answers the action's error naming `lado stop` and `lado start`, and
  nothing changes; the preview and details routes bind nothing.
- The lock: a child process holding it makes `finish_worker` refused; the child killed, the
  finish runs; `forget_session` removes `locks/finish/<session>/`.

## Task 5. End to end

**Files:** `tests/integration/test_mcp_tool_calls.py`, `tests/integration/test_flow_runs.py`,
the integration file of the UI's routes against a real server.

- Task 1's tests green, in both modes where they apply.
- `server` mode: a `flow_start` held 55 s gets the run; with the deadline shortened (the
  tests' `short_deadline_mcp.py`), "still running" and the run started; the same name
  refused while held; the server killed after `git worktree add` and before the row (a
  `post-checkout` hold and `kill -9`), restarted, the same `flow_start` again: the empty
  leftover cleared, one run; a cancel cut after the mark (the state a cut leaves, made by
  the test: the run marked cancelled in `lado.db` with its worker's window open), then
  `flow_cancel` again through the server: the worker's window closed.
- The isolation case (D9): A's `flow_start` held in `post-checkout` with its mark; B's
  turn-end hook, `list_agents` and a `flow_cancel` of B's run against B's baseline: within
  2× and under 1 s. Shown red once: a temporary commit holds `runs._busy_lock` for A's
  whole start; the command and the red output go into the pull request; the commit is
  reverted.
- `lado finish` refused while a supervisor's `finish_worker` of the same worker is held in
  a git hook, in the default mode.
- `tests/integration/test_flow_runs.py` whole with and without `--agent-api server`.
- Regression: `make lint`, `make test`, `openspec validate --specs --strict`; CI's
  `make test-integration` and `make test-integration AGENT_API=server`; `ci-ok` green.

## Task 6. Live and timings

- `tests/live/`: a `server`-mode case per CLI where the supervisor starts a run, its worker
  reports with `flow_advance`, and the run ends with its worktree and branch removed. Run
  with `make test-live-local` on the new case, OpenRouter's balance checked first, the cost
  reported; Claude Code if the live token allows its supervisor's calls, else named.
- Timings after, as in task 1, on the branch, against the thresholds.

## Task 7. Docs

- `docs/design/agent-api.md`: decision 8's row, the long tools, "Not built yet" left with
  `start_session` only, a run's end and the UI acting for a session.
- `docs/design/agents.md`, `docs/design/modules.md` (`runs.py`, `runtime.py`), `docs/design/
  ui.md` (Finish and a gate's answer on the session's environment, refused for a session
  from an earlier LADO), `docs/cli.md` (`lado finish` refused while another finish runs).
- CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: the UI's Finish and a gate's answer
  run git with the session's environment; a second finish of a worker is refused.

## Task 8. Manual checklist

In the pull request from the start, by the brief's standing rules (zsh and bash, `find -H
/tmp`, one-OS lines under `uname`, own `LADO_HOME` and `LADO_TMUX_SOCKET`, own commit author
per trial repository, the server killed by the hook's mark, never by `sleep`). Run word for
word on Linux in LADO's container with a real agent before the review; then the lead on
`lado-check` (Kilo and OpenCode), the checklist fixed; then the human on macOS (Claude
Code). Each time: a real supervisor starts a run and takes it to its end; the end's git with
the session's mark; a `flow_start` held over 50 s reaches its result; the server killed
during `flow_start` once git's hold began, three times in a row: "check flow_status", one
run, a round counted only when the hold was there; the UI's Finish with the session's mark;
the default mode as before; `cat errors.jsonl` whole.
