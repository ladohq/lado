# LAD-440 git-workspace: review report

Pull request #497 `feature/lad-440-git-workspace` → `main`. Scale: full.
Head reviewed: `46a83ac7`. All of LADO's own git in a session's repository and its
workers' worktrees goes through one interface, `GitWorkspace` (`git_workspace.py`), on
`trusted_git.py` unchanged; a grep-style test keeps git from being run around it. The git
commands, their order and their environments match `main`: the work view and the finish
preview stay on the server's environment, finishing and a run's close on the session's.
The protection of LAD-437 (LADO's git runs no program an agent left) stays.

## Rounds

1. Local, breadth, over `origin/main...53621167`: F1, F2.
2. Local precision on `53621167..be05bb1c`: F1, F2 resolved; nothing new.
3. External 1 of 2 (Claude Code GitHub Action) on `71723cba..be05bb1c`: F3, F4, F5. It
   did not fully read the `runtime.py` diff; the reviewer read those hunks by hand.
4. Local precision on `be05bb1c..7763a829`: docstrings and the PR body; nothing new.
5. Local precision after convergence, at the supervisor's request, on
   `7763a829..46a83ac7` (docs only, the submodule cost figure): F6.

External rounds used: 1 of 2; no code changed after it. Result: converged; CI on
`46a83ac7` green (`ci-ok`), PR CLEAN. Longest integration shard 529 s on `be05bb1c`
(threshold 531 s).

## Findings

- F1 (local, important, fixed in `be05bb1c`): `_worktree_lock`'s `rev-parse
  --git-common-dir` ignored the workspace's environment and timeout, and the projects
  page's unpushed scan newly took the worktree lock (up to a 60 s wait, a lock file per
  scanned repository). Tests added for both.
- F2 (local, minor, fixed in `be05bb1c`): `docs/design/agent-api.md` named the removed
  `providers.gitpaths.GIT_ENV`.
- F3 (external and local, minor, fixed): the PR description claimed "the same git
  commands" while four deliberate replacements were unnamed; it names them now.
- F4 (external, minor, fixed in the description): in `detached_commits` a timed-out
  `symbolic-ref` now fails the scan item instead of counting as detached.
- F5 (external, minor, fixed in `7763a829`): the docstrings of `local()` (timeout) and
  `merged` (failure) said more than the code does.
- F6 (local, minor, declined): `docs/design/agents.md` explains the submodule cost
  difference "by git version", a cause not measured (the figures come from different
  machines). Docs only; no decision depends on it.

## Checks

`make lint` green; `make test` 7658 passed, 16 skipped; the new and projects tests 140
passed; `openspec validate git-workspace --strict` and the trial archive green; CI ran
every integration and UI shard green. `openspec validate --specs --strict` 106 passed
after the archive.

Manual checks (task 5.3):
- Linux (`lado-check`, Ubuntu 22.04, git 2.34.1): passed; its submodule figures are in
  BACKLOG.md and `docs/design/agents.md`.
- Mac (macOS 27.2.1, Apple M2, git 2.54.0, tmux 3.7c, provider claude), head
  `46a83ac7`: passed. No planted program (`core.fsmonitor`, a filter, the config hook
  `reference-transaction`, `post-checkout`) ran from LADO across the spawn, the work view,
  the finish preview, finish merged and discarded, a run's start and close, stop and
  resume; a plain `git worktree add` fired them, so the plants were live. Timing against
  `main` (medians): work view −11.0 % / +11.0 %, finish preview +0.3 % / +0.4 %, work
  state 0.0 % / −0.6 %; all within +20 %. Nested submodules: a chain of 10 ≈ 28 ms each,
  100 side by side ≈ 15–16 ms each; `trusted_git.py` is unchanged from `main`, so not a
  regression.

## Residual risk

- Closing a run that still has a live worker was not run by hand on either machine;
  covered by the integration tests (`test_flow_runs.py`, green in CI).
- The BACKLOG submodule entry carries Linux figures only; the Mac's (15–28 ms each,
  3–5× Linux, as on `main`) are carried in the epic's plan.
- Live tests (`make test-live`, paid) were not run, though the change touches
  `runtime.py`, `mcp_server.py` (names only) and `providers/gitpaths.py`.

## Found on the way

- The Finish dialog: a long worktree path overflows the red refusal box and is cut at the
  dialog's edge (Mac report; not from this PR). For BACKLOG.md (P3) or a task on the
  human's yes.
