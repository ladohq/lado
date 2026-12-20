# LAD-378 session-passes-in-server: review report

Pull request #423 `feature/lad-378-session-passes-in-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `ac3fb9de`. With `LADO_AGENT_API=server` each session's
regular pass (message delivery and retries, the checks of windows, starts and turns, the
sweep) runs inside `lado server`, one thread per session under the session's own lock, and
no `lado loop` process is started for such a session; the session records the mode of its
last start, `lado ls` says when the passes are not running, and `lado attach` starts the
server for them.

## Rounds

1. Local, breadth, `601605b6..c99ae59c` (spec, tests, silent failures, comments, types,
   architecture against AGENTS.md); external 1 (Claude Code GitHub Action,
   https://github.com/ladohq/lado/pull/423#issuecomment-7482574049); the lead added F7 (CI)
   and F8 (manual check on a real Linux machine): F1-F8.
2. Local, precision, `c99ae59c..ac3fb9de`: no new findings; external 2
   (https://github.com/ladohq/lado/pull/423#issuecomment-7484792285): F9-F11.

External rounds used: 2 of 2; the external reviewer read neither tests nor docs in either
round (the local rounds did). Result: converged.

## Findings

- Fixed: F1 (minor): the keeper started a thread and ran `tmux has-session` every second
  for each server-mode session whose tmux session was gone (`f5d2ff14`).
- Fixed: F2 (important): a session thread's failure outside a pass was journaled and
  counted every second (`f5d2ff14`).
- Fixed: F3 (important): `lado ls` right after `lado start` in server mode said the passes
  were not running; it now waits briefly for the server to take the session (`f5d2ff14`).
- Fixed: F7 (important): the server stop test asked more than `stop()` promises; a zombie
  its parent has not reaped yet counts as ended (`f5d2ff14`).
- Fixed: F8 (important): `lado attach` did not start the server within 10 s of a previous
  start (`6174dffc`).
- Declined: F4 (minor): after a failed `lado stop` and a start in the default mode a
  session may be left without passes; needs a stop that already failed loudly, and
  `lado ls` / `lado attach` cover it.
- Declined: F5 (minor): `wait_stopped` waits by the stopping process's interval; the
  recorded interval differs only in tests.
- Declined: F6 (minor): no journal line for a thread still alive after the keeper's join
  timeout; diagnostics only.
- Declined: F9 (minor): the same failure outside a pass after long normal work is not
  journaled again, and entries of deleted sessions are not cleared.
- Declined: F10 (minor): the forced server start also reaches the supervisor's
  `start_session` of a session already running, past the start throttle.
- Declined: F11 (minor): small costs in the keeper's look and in `lado ls`'s short wait.
- Refuted: none.

On the way, the developer also fixed two red CI runs: a session thread no longer makes a
deleted `LADO_HOME` again (`d9a05e2f`), and the keeper's look opens `lado.db` as any
connection does (`ac3fb9de`).

## Checks at `ac3fb9de`

- `make lint`: clean. `make test`: 7042 passed, 14 skipped.
- Integration (`test_server_process`, `test_project_sessions`, `test_server_passes`,
  `test_session_loop`): server mode 45 passed; default mode 39 passed / 6 skipped.
- `test_project_sessions.py::test_a_session_in_a_project_starts_shows_in_ls_and_resumes_with_it`
  in server mode: 5 of 5.
- `openspec validate session-passes-in-server --strict`, `--specs --strict` and a trial
  archive: green.
- CI: 33/33 pass, `ci-ok` green.

## Residual risk

- `check_starts`, `check_turns` and what they call were not checked line by line for a
  database write held across a tmux call.
- Why the server stop test failed in CI on the pull request (2 of 2) and not on main
  (0 of 30) is not explained; the test now checks the contract.
- The cause of the "disk I/O error" behind `2d1fc079` was derived from the code, not
  reproduced locally.
- `runtime.py`, `agent_api.py` and `state.py` changed; live tests run in the default mode
  only and were not rerun in this review.
- The human's manual check on macOS was not done in review; the lead's check on Linux ran
  on `c99ae59c`.
- The server's idle CPU is about 1.8 times a `lado loop`'s per session with five sessions
  (found on the way, outside this change).
