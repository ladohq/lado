# LAD-437 git-runs-no-agent-code: review report

Pull request #495 `feature/lad-437-git-runs-no-agent-code` → `main`. Scale: full.
Head reviewed: `861b0419`. LADO's own git in a session's repository and its agents'
worktrees runs no program an agent left there: hooks, programs named by the repository's
or a worktree's config, filters and diff drivers named only by the repository. Content
commands run with fixed `-c` overrides and every transport refused; commands that change
refs run on a replaced common folder with an allowlisted config. Ordinary global settings
(git-lfs) keep their effect; a filter only the repository names is warned at the
session's start (the human's choice). After the human's Mac check (+109 % on the work
view), `status` stores the refreshed index again, as plain git and `main` do.

## Rounds

1. Local, breadth, over `origin/main...38231a7e` (spec, tests, silent failures, comments,
   types/invariants, general/security, architecture): F1, F2.
2. Local precision on `38231a7e..11e6113f`: F3, F4.
3. Local precision on `11e6113f..6cbbf9d8`; external 1 of 2 (Claude Code GitHub
   Action): F5-F9 confirmed, E1, E2 refuted.
4. Local precision on `6cbbf9d8..d81f58d4`; external 2 of 2: F10-F13, all minor.
5. Return from `merge_ok` (the human's Mac check), local precision on
   `d81f58d4..861b0419`: F14.

External rounds used: 2 of 2. Result: converged; CI on `861b0419` green (33 checks,
`ci-ok`), PR CLEAN.

## Findings

- F1 (local, blocker, fixed in `9fa0749f`): hooks set in the config (git ≥ 2.54) ran on
  `worktree add -b` and `branch -D`; `core.hooksPath` does not stop them. Ref changes now
  run on a replaced folder; a probe gives 0 runs.
- F2 (local, minor, declined): the filter warning always names `{repo}/.git/config`; the
  text was approved by the human.
- F3 (local, important, fixed in `6cbbf9d8`): `branch -D` on the replaced folder left the
  `[branch "<name>"]` section, and `worktree add -b` lost the upstream of
  `autoSetupMerge=always`; `_branch_config` carries them.
- F4 (local, minor, fixed in `6cbbf9d8`): two unit tests failed on git 2.31; skipped by
  version with the reason.
- F5 (external, blocker, fixed in `d81f58d4`): a partial clone's lazy fetch ran
  `remote.<name>.uploadpack` on `rev-list`/`log`; every transport is refused in `FIXED`
  (0 runs on 2.31.8, 2.39.5, 2.54.0).
- F6-F9 (external, minor, fixed in `d81f58d4`): duplicate keys from `config --add` on a
  stale branch section; `_content` allowed any `branch`; the module docstring's command
  list; a failed `_branch_config` left a worktree pointing at a temp folder.
- E1, E2 (external, refuted): `worktree remove` without `--force` is refused by git before
  any `status`; tracking keys are always written with a value.
- F10-F13 (external, minor, declined): a cleanup under one `suppress(OSError)`; no test of
  `_branch_config` failing after `worktree add`; a custom remote helper with its own
  `protocol.<x>.allow` (runs only a program on LADO's PATH); a literal match of the stale
  branch section.
- F14 (local, minor, declined): an awkward phrase in design.md D1 and the PR description.

## Checks

`make lint` green on `861b0419`; `tests/test_trusted_git.py` + `tests/test_runtime.py`
484 passed, 2 skipped (git 2.39.5), `tests/test_trusted_git.py` 61 passed on git 2.54.0;
`-m integration` `test_mcp_tool_calls.py` + `test_git_vectors.py` 70 passed, 1 skipped
(reviewer). On `d81f58d4`: `make test` 7614 passed, 16 skipped; `test_git_vectors` on git
2.31.8 13 passed, 2 skipped. Probe on git 2.54: three hooks on index writes (hooks folder,
common config, `config.worktree`) ran 0 times on LADO's `status`, 3 times on plain
`git status`; a sparse index stays sparse after the write (2.39.5, 2.54.0).
`openspec validate --specs --strict` 104 passed after the archive.

## Residual risk

- The work view's timing re-check on `lado-check` and the Mac (threshold +20 %, tasks 4.2
  and 6.2) was not yet run at the archive; the developer's numbers: 7-8 ms against 4-5 ms
  on `main`.
- The tests of hooks set in the config are skipped in CI (git older than 2.54); the live
  check is the Mac's manual run.
- git 2.54 prints "sparse index is expanding" on the replaced folder; text only.
- A custom remote helper with its own `protocol.<x>.allow` (F12); git keeps adding ways to
  name a program in config, closed on the real config only by the fixed `-c` overrides.
- Submodule recursion has no depth limit (a slowdown, not a run); not checked.
- Live tests not run, though the PR changes `runtime.py` and `providers/gitpaths.py`.

## Found on the way

- The work state's stripped first `status` line (BACKLOG, added in `11e6113f`).
