# LAD-419 worktree-changes-one-at-a-time: review report

Pull request #474 `hotfix/lad-419-worktree-changes-one-at-a-time` → `main`. Scale:
hotfix. Head reviewed: `1740833e`. Two `git worktree add` in one repository at the same
moment raced inside git (`fatal: failed to read .git/worktrees/<other>/commondir`), so a
supervisor starting two workers or a worker and a run at once could get one refused; the
flaky `test_a_spawn_without_a_name_never_takes_one_being_started` showed it as an
`AttributeError`. Every `git worktree` command of `runtime.py`, `runs.py` and
`uninstall.py` now goes through `runtime.worktree_git`, which holds an exclusive `flock`
of the repository (keyed by the sha256 of the realpath of its git common dir, under
`LADO_HOME/locks/worktrees/`) for the one git call, waiting up to `WORKTREE_WAIT` (60 s)
and then refusing with "another change of the worktrees of <repo> still runs; try again".
LAD-419's other two tests were fixed by LAD-393 and LAD-384.

## Rounds

1. Local, precision, over `origin/main...e508d9b5`, widened to the lock's callers, with
   the spec check and the architecture: the lock file named by the quoted realpath went
   past NAME_MAX for a long or Cyrillic repository path, so every worktree command failed
   there (blocker). Sent to the developer.
2. Local, precision, over `e508d9b5..617f9deb`: fixed with the sha256 name and a test.
   External round 1 (Claude Code GitHub Action, read `runtime.py`, `runs.py`,
   `uninstall.py`; not the tests, docs, CHANGELOG.md or openspec files, read locally): no
   blocker, two minor remarks. The pull request conflicted with `main` in CHANGELOG.md, so
   no CI had run (blocker).
3. Local, precision, over the merge `617f9deb..1740833e`: only main's changes and both
   sides' CHANGELOG lines; no new findings.

External rounds used: 1 of 1. Result: converged; CI on `1740833e` green (39/39, `ci-ok`).

## Findings

- Confirmed and fixed: the lock file name past NAME_MAX (`617f9deb`, test
  `test_a_repository_at_a_long_path_of_cyrillic_folders_runs_its_worktree_commands`); the
  CHANGELOG conflict with `main` (`1740833e`, both Fixed lines kept).
- Declined, minor: the spec scenario "a worker and a run started at once" has no test of
  its own (both paths go through `worktree_git`); the held-lock test's 0.1 s timer against
  a 0.2 s wait (1200/1200 under `-n 64`); `session_worktrees` takes a 60 s lock timeout as
  no worktrees (callers are reports and previews only, the catch-all predates the change);
  `git branch -D` outside the lock (400 adds against 1500 `branch -D` and 1500 lists at
  once: 0 failures; the fix, if ever needed, is to route it through the lock); one extra
  `git rev-parse` per worktree call (negligible).
- Supervisor's question: the lock holds up no call or hook of another session;
  `worktree_git` is never on the hook, poll or MCP-call path; 160 runs, the branch no
  slower than main.

## Checks

At `617f9deb`: `make lint` green; `make test` 7530 passed, 14 skipped. At `e508d9b5`:
integration `test_flow_runs.py` and `test_agents.py` 50 passed, 2 skipped; `openspec
validate --strict` and the trial archive 101 passed. At `1740833e`: CI run 50866584727,
39 checks green. A local one-off failure of
`test_agent_socket.py::test_a_call_that_changes_nothing_keeps_nothing_and_is_made_again`
passed twice alone and in CI: a flake unrelated to the change.

## Residual risk

- Live tests not run (worktrees are provider-neutral); the change touches `runtime.py`.
- A `git worktree` command run by hand, or another LADO with another `LADO_HOME` on the
  same repository, does not take the lock (out of scope).
- Not checked on macOS by hand; CI's macOS smoke is green.
