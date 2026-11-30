Task: LAD-336

## Why

Symptom: the unit test
`tests/test_tmux.py::test_pane_pids_are_the_processes_of_every_window_and_none_for_a_gone_session`
failed in the cell `unit (3.14)` on the merge commit d547caa8 of PR #384 (run 46496453081, job
142125890612, 2026-11-30); the rerun passed. The test expected the commands of the session's two
panes to read `['sleep', 'sleep']`; `ps -o comm=` gave `['sleep', 'tmux:', 'server']`
(`tests/test_tmux.py:322`): the second window's process was still named `tmux: server`.

Cause: a race in the test, not a defect of LADO. tmux starts a pane's command by forking its
server and then executing the command in the child. `new-window` returns, and `#{pane_pid}`
names the child, as soon as the fork is done; until the child's `exec`, that process still
carries the server's name, `tmux: server`. The test reads the pids right after `new_window`
and runs `ps` at once, so on a loaded runner it can see the child before its `exec`. The pid
itself is already the right one: after the `exec` the same process is `sleep`. A probe of 200
sessions on an idle machine (tmux 3.3a) never hit the window; it is a rare, load-bound race.

`tmux.pane_pids` is right as it is: its one caller, `lado uninstall` (`uninstall._agents`),
waits for those processes to end, and a pid taken before the `exec` is the same process that
ends later. So the fix belongs in the test.

Options weighed:

- A (taken): the test waits, up to 5 s, until `ps` names both pids `sleep`, polling the same
  pids `pane_pids` gave (not reading them again), and fails with what `ps` last showed. It
  still proves what it claims: the pids `pane_pids` gives are the processes of the panes'
  commands. Long-term cost: one small helper beside `_screen` in the same file.
- B: assert only that the pids are alive (`os.kill(pid, 0)`), not which command they run. No
  race, but the test would no longer prove that the pid is the pane's command and not, e.g.,
  the tmux server's own pid. Long-term cost: a weaker test, against "No silent drops".
- C: make `tmux.new_window` / `new_session` wait until the pane's command has started. Costs
  every agent start a poll for a property no caller needs; the uninstall works with the pid
  before the `exec`. Long-term cost: product code and time for a test's sake.
- A longer `sleep` before `ps`: hides the race on a slower runner, does not close it.

## What Changes

- `tests/test_tmux.py`: a helper that waits until `ps -o comm=` of the given pids equals the
  wanted list (timeout 5 s, polled every 0.05 s as `_screen` does) and otherwise fails naming
  what `ps` last showed; the test uses it instead of its one-shot `ps`. The other assertions
  (two pids; none after the session is gone) are unchanged.
- Neither a minor nor a patch of its own: tests only, users see nothing, so no CHANGELOG.md
  line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/test_tmux.py`. Nothing in `src/` or `web/`.

## Out of scope

- `src/lado/tmux.py` (`pane_pids`, `new_window`, `new_session`): not at fault, see option C.
- Other tests of `tests/test_tmux.py`: no other test reads a pane's process name (`comm=` occurs
  only here); those that wait for a pane's output already poll (`_screen` and others).
- `tests/test_uninstall.py`: it fakes `pane_pids`, so it has no such race.
- `src/lado/hooks.py`, `mcp_server.py`, `mcp_stdio.py` and the hook events of `providers/` (the
  neighbouring session's epic M1): untouched.
- A rerun inside pytest: the settings forbid automatic retries in pytest.

## Acceptance criteria

- AC-1: the test waits (up to 5 s) for `ps` to name both pane pids `sleep` and fails, when they
  do not, with what `ps` last showed; it reads the pids once, from `tmux.pane_pids`.
- AC-2: the race is shown to be closed by hand once: with a probe that makes the second pane's
  command start late (the window's command `sh -c 'sleep 0.3; exec sleep 60'`, read as `sh`
  until its `exec`, wanted `sleep`), the old one-shot `ps` fails and the new wait passes. The
  build report quotes both; the probe is not committed.
- AC-3: the test passes 50 times in a row alone (`-n0`, `--count` is not available, so a shell
  loop), and `tests/test_tmux.py` passes 3 times under `-n auto`, each exit status read. The
  build report gives the counts.
- AC-4: `make lint`, `make test` and `openspec validate pane-pids-test-waits-for-exec --strict`
  pass; the pull request's CI is green.

## Impact

- `tests/test_tmux.py`.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a test defect with a clear symptom; review by precision.
- The fix is in the test, not in `tmux.py`: the pid is right before the `exec`, and the one
  caller needs nothing more.
- Wait on the same pids, not re-read `pane_pids`: the test proves the pids it was given become
  the commands, which is the claim of `pane_pids`' docstring.
- 5 s and 0.05 s: the same as the file's other waits (`_screen`); a pass costs one or two polls.
- A helper in `tests/test_tmux.py`, not a shared one in `tests/`: no other file needs it
  ("Only what is used").
- Unit layer stays: the test already runs real tmux in the unit suite, as the rest of the file.
- Neutral core: no provider involved.
