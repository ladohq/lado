Task: LAD-419

## Why

A supervisor that starts two workers at once (two `spawn_worker` calls in one turn, both
without a name, or a `spawn_worker` next to a `flow_start`) can get one of them refused
with git's words `fatal: failed to read .git/worktrees/<other worker>/commondir: Success`,
and that worker does not start.

Symptom: CI, unit (3.10), run 50664391341,
`tests/test_runtime.py::test_a_spawn_without_a_name_never_takes_one_being_started` failed
with `AttributeError: 'LadoError' object has no attribute 'name'`: the test collects each
start's result or error and reads `.name` of each, so the error of a start shows only as
that `AttributeError`. LAD-419's other two tests were fixed by LAD-393
(`tests/test_agent_socket.py::test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`,
change `reliable-test-waits`) and LAD-384
(`tests/integration/test_container_sessions.py::test_the_containers_stop_closes_a_question_and_its_start_tells_the_new_supervisor`,
change `container-resume-older-sessions`); this change ends the task.

Cause, confirmed: two `git worktree add` in one repository at the same moment race inside
git. Each add lists the repository's worktrees (`.git/worktrees/*`) and reads each one's
`commondir`; the other add has made its folder there but not yet written that file, so the
read finds nothing and git stops. LADO runs every `git worktree` command of a session's
repository as it comes: `lado server` runs each `spawn_worker` and `flow_start` in its own
thread, and processes of other sessions on the same repository run theirs too. The test
holds both starts just before their `git worktree add` and lets them go together, which
meets the race now and then.

Reproduced: the test parametrized 400 times, `pytest -n 64` on a 16-CPU machine, its
error printed: `Preparing worktree (new branch 'lado/s/worker')` /
`fatal: failed to read .git/worktrees/worker-2/commondir: Success`; 1 of 400 failed on the
second run, 2 of 400 on another (git 2.39.5). A list of worktrees (`git worktree list`)
during an add reads the same files and can fail so too; `runtime.session_worktrees` then
takes the repository as gone and returns no worktrees.

Options weighed:

- A (taken): every `git worktree` command LADO's core runs on a repository goes through
  one helper that holds an exclusive lock of that repository first: a file under
  `LADO_HOME/locks/worktrees/`, named by the repository's git common directory, `flock`ed
  for the one git call. It serializes threads of one process and processes alike, and a
  process that dies lets go of it. Long-term cost: one helper and one lock file per
  repository; every worktree change waits for another one in flight, which takes well
  under a second unless a git hook of the user's runs long (bounded by the wait below).
- B: retry `git worktree add` when git's error names `commondir`. Rejected: matches git's
  wording, which changes between versions and locales; leaves `worktree list` racing; a
  retry may meet the race again.
- C: fix only the test (let its two starts go one after the other). Rejected: the race is
  the product's; a supervisor spawning two workers in parallel meets it.

## What Changes

- `runtime`: a helper `worktree_git(repo, *args)` runs `git worktree <args>` holding the
  repository's worktree lock; it waits up to `WORKTREE_WAIT` (60 s) for it and then fails
  with `another change of the worktrees of <repo> still runs; try again`. Every
  `git worktree` call of `runtime.py`, `runs.py` and `uninstall.py` goes through it:
  add, remove, prune and list.
- Tests (unit), red first: a second worktree change waits while the first one's git runs;
  a lock held by another descriptor (as another process) makes a change wait, and past
  the wait fails naming the repository; a worktree of the repository and the repository
  itself share one lock. The existing test is kept, its hold moved before the lock so its
  two starts are still in flight together, and its errors named in its assertion.
- Docs: `docs/design/agent-api.md` (spawn_worker and flow_start: worktree changes of one
  repository one at a time), `docs/design/modules.md` (`runtime.py`), CHANGELOG.md (Fixed).

What the user sees: a supervisor that starts several workers or runs at once gets them all
started, instead of one refused with "failed to read .git/worktrees/…/commondir".

## Scope

- `src/lado/runtime.py` (`worktree_git`, its lock; `_spawn_worker`, `_clear_leftover`,
  `_checked_out`, `remove_work`, `session_worktrees` and the other `git worktree` calls),
  `src/lado/runs.py` (`start`, the worktree restore), `src/lado/uninstall.py`.
- Tests: `tests/test_runtime.py`.
- Docs: `docs/design/agent-api.md`, `docs/design/modules.md`, CHANGELOG.md.

## Out of scope

- `projects.py`'s `git worktree list` (the unpushed-work check before a project's folder
  is removed): it has its own git runner with a timeout, and a failure there is shown
  loudly as a failed check, never taken as no worktrees; not part of a start.
- A `git worktree` command the user runs by hand, or another LADO with another `LADO_HOME`
  on the same repository: they do not take LADO's lock. A lock inside `.git` would cover
  the second, but writes a file into the user's repository for a case no one has met.
- `exclude_worktrees`: two writers write the same lines; no harm, not locked.
- Options B and C: see Why.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change).
- Providers: none; worktrees are provider-neutral (the same for Claude Code, Codex, Kilo,
  OpenCode workers).
- Live tests: not needed.
- Specs: `agent-api` gets a requirement on worktree changes of one repository.
