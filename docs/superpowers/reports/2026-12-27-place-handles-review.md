# LAD-442 place-handles: review report

Pull request #499 `feature/lad-442-place-handles` → `main`. Scale: full.
Head reviewed: `78b3143d`. Every path the core keeps for agents and runs (an agent's
folder, a worker's or run's worktree, the session's repository) is a handle, a place and
a path in it, at the three seams the core crosses: `ExecutionBackend`, `GitWorkspace` and
the launch bundle. The only place is this machine, where a handle is the absolute path
used before; tmux, git and the database get the same strings, the launch record is
unchanged and the schema stays. A plain path or a handle of another place is refused
loudly, naming the verb.

## Rounds

1. Local, breadth, over `origin/main...3328df0a`: F1–F4. Lenses: spec, tests, silent
   failures, comments and descriptions, types, general, architecture against AGENTS.md.
2. Local, narrow, over the delta `3328df0a..78b3143d`: nothing new.
3. External 1 of 2 (Claude Code GitHub Action), answered in 74 s: E1–E5, all minor. It
   read every changed file of `src/lado/` and `tests/test_place_handles.py`; docs,
   openspec and the other tests were covered locally.

Result: converged; CI on `78b3143d` green (`ci-ok`, smoke included), PR CLEAN.

## Findings

- F1 (local, important, fixed in `5dc98a98`): `projects._checkout_lines` made a handle
  from a path git printed through `places.local`, bypassing its workspace, which the spec
  forbids; now `workspace.handle(reported)`, and `projects.py` left the AST check's
  allow list, so the check catches a return.
- F2 (local, minor, fixed in `c0a14fea`): `runtime.session_worktrees` swallowed
  `ForeignPlace` as "no repository"; the workspace is now taken before the `try`, with a
  test.
- F3 (local, minor, fixed): the PR description's CI line did not match the runs.
- F4 (local, minor, fixed in `d16d9c28`): the plan named seven tests that do not exist.
- E1 (external, minor, declined): `_restore_worktree` through `gone()` runs one more git
  command per run worker launch; the design's choice, no slowdown measured.
- E2 (external, refuted): `LocalGitWorkspace.handle()` only gets the absolute paths of
  `git worktree list --porcelain`.
- E3 (external, refuted): `PurePosixPath` normalizes as `Path` did; strings are built from
  the same joins.
- E4 (external, minor, declined): the AST check matches verbs by bare name; a false
  match is loud, none today.
- E5 (external, minor, declined): `_before_window` reads the session row once more per
  launch; one SQLite read.

## Checks

`make lint` green; the touched unit tests (`test_place_handles`, `test_runtime`,
`test_projects_core`, `test_runtime_projects`, `test_server_projects`, `test_places`)
674 passed; the developer's `make test` 7746 passed, 16 skipped; integration on projects
and git 34 passed, 1 skipped. `openspec validate --specs --strict` green. CI runs
52149565491 and 52150731852 green: 33 jobs, 8 smoke cells. Longest integration shard:
median 494 s (494/524/492) against `main`'s 508 s the same day, −2.8 %.

Manual checks (branch `78b3143d` against `main` `11dc1a12`):
- Linux (`lado-check`, Kilo): passed. Worker, work view, finish preview, finish merged
  and discarded, a run's close, stop and resume as on `main`; a run's worktree restored;
  a file in its place gives git's "already exists". Launch +6.7 %, work view +5.5 %
  (1.6 ms, within one request's spread).
- Mac (macOS 27.2.1, real Claude Code 2.1.358): passed, the restore and the file case
  included; launch −0.9 %, work view −1.0 %; no tracebacks in the server and loop logs.

## Not checked (residual risk)

- The old behaviour of "a file in place of a run's worktree" was not reproduced on
  `main` on either machine; the new one is seen on both.
- `make test-live` was not run, though the change touches `providers/base.py`,
  `providers/claude.py`, `runtime.py` and `execution.py`; the manual runs with real
  Claude Code and Kilo cover part of it.
- A database row with an unnormalized path (only by hand) would give tmux and git a
  different cwd text.
