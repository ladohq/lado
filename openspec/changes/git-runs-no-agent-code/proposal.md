Task: LAD-437

## Why

LADO runs git of its own in a session's repository and in its agents' worktrees: the work
state and the finish preview of the UI and `finish_worker`, the merge check and the close
of a flow run, the worktree made for a worker or a run and removed after it, the
projects' unpushed scan. Agents write to those folders, and to the repository's common git
folder that every worktree shares (`git config` in a worktree writes the common config).
A setting or a file an agent leaves there runs a program of its choosing as LADO, the next
time LADO's own git touches the repository: `core.fsmonitor` on any `git status`, a hook
on `git worktree add` or `git branch -D`, a filter driver named by an attributes line on
`git status` or a checkout. The experiment of this change showed each of them run on git
2.31 and 2.39 (`docs/superpowers/reports/2026-12-24-git-vectors-experiment.md`).

Root cause: `runtime._run_git` and the other callers run `git -C <folder> <args>` with the
repository's own configuration, hooks and attributes in force, as a human's git would.
Those files are written by agents, so LADO's git trusts code from a sandbox.

Options weighed (`design.md` D1):

- A: fixed `-c` overrides only (`core.fsmonitor=`, `core.hooksPath=/dev/null`, ...).
  Cheap and race-free, but a filter driver has a name of the agent's choosing and cannot
  be switched off by a fixed key: it still runs on `status`, a checkout and `worktree
  remove`.
- B: A, plus each filter/diff/merge driver the repository's config names switched off by
  name, read just before each command. The read and git's own read are two moments: an
  agent flipping a driver on and off won 37-74 of 200 tries in the experiment; a driver in
  a worktree's own config or a submodule's config is missed too.
- C (taken): A for every command, and the commands that read or write file contents
  (`status`, `worktree remove`, the checkout of a new worktree) run with git's common
  folder replaced by one of LADO's own: the repository's objects and refs linked, a
  config of a short list of keys that name no program, no hooks, no attributes file. No
  race (0 of 200), nothing ran on either git, every output the same. Long-term cost: one
  small module and the list of allowed keys to keep, which fails closed (a key left out
  is ignored, never run).
- D: refuse an operation in a repository whose config names a driver. As racy as B, and
  it blocks honest users of git-crypt.

## What Changes

- **LADO's own git runs no program from a session's repository.** Every git command LADO
  runs in a session's repository, an agent's worktree or a run's worktree goes through
  one module, `lado/trusted_git.py`. It adds `--no-optional-locks` and fixed `-c`
  overrides that switch off `core.fsmonitor`, hooks (`core.hooksPath=/dev/null`), the
  pager, editors, `diff.external`, signature checks on `log` (`log.showSignature=false`)
  and the network's programs (`core.sshCommand`, `core.askPass`, `credential.helper`,
  `protocol.ext.allow=never`).
- **Content commands read only safe settings.** `status`, `worktree remove`, a branch's
  change and the add and checkout of a new worktree (now `worktree add --no-checkout`,
  then `reset --hard`) run
  with `GIT_COMMON_DIR` on a folder LADO makes for the call: the real common folder's
  entries linked except `config`, `hooks` and `info/` (`info/exclude` linked), and a
  config holding only the allowed keys of the real one (`core.ignorecase`,
  `core.autocrlf`, `extensions.objectformat`, ...). A filter, a hook or `core.fsmonitor`
  in the repository's config, its includes, a worktree's own config or `info/attributes`
  is not seen. Filters of the user's global git config (as `git lfs install` writes) still
  run.
- **Submodules still count.** A worktree's `status` skips the submodules' dirty state
  (`--ignore-submodules=dirty`, so git starts no `status` in them with their own config)
  and LADO asks each checked-out submodule itself, on its own replaced folder; a submodule
  with changes adds ` M <path>` to the result, as git would.
- **A filter only the repository names is reported.** When a session starts (new or
  resumed), each filter driver that the repository's own git config names and the user's
  global or system config does not becomes a warning among the start's warnings: LADO's
  git does not run it, so a worker's new worktree gets those files as git stores them, and
  the line says how to set it in the global config.
- **Docs.** `docs/design/agents.md` gains the rule "LADO's own git"; `docs/design/modules.md`
  and AGENTS.md's layout the new module; `docs/research/isolation-threats.md` T4's row
  records that the server's git is hardened against worktrees agents wrote, and that the
  human's own git in their checkout is not; `docs/install.md` a troubleshooting entry for a
  filter of the repository's own config. CHANGELOG under `## 0.53.0 (unreleased)` /
  `### Fixed`.

## Scope

In: every git command of LADO's trusted side in a session's repository or an agent's or
run's worktree: `runtime.py` (`_run_git`, `git`, `worktree_git` and their callers: the work
state, the finish preview, the leftover check, the worktree's add and removal,
`branch -D`, `exclude_worktrees`), `runs.py` (a run's worktree made again, its close and
merge check), `projects.py` (the unpushed scan, its worktree listing), `uninstall.py`
(through `runtime`), `commit_authors.py` (through `runtime`), `providers/gitpaths.py`
(the providers' `rev-parse` in an agent's folder) and the UI server's git reads (through
`runtime.work_state` and `runtime.finish_preview`).

## Out of scope

- The human's own git in their checkout: it runs as the same OS user as the agents, so a
  planted setting gains nothing it could not do already; it matters once agents run as
  another user (the stage "its own OS user"). Recorded in the docs.
- The read-only fingerprint (`fingerprint.py`): it runs on the agent's side, in the
  agent's own process; a later stage.
- `GitWorkspace` as an interface: a later change moves `trusted_git` behind it without
  changing the rule.
- The git of kits and packs (`gitcache.py`): LADO's own cache under its home, which no
  agent's worktree is part of.
- `clone.py`, `setup.py`, `scratch.py`: they run git in a folder before any session or
  agent exists there (a clone, `git init` and a first commit with hooks off already).
- Trusting a filter of the repository's own config (a setting in LADO that names it):
  not needed while a global setting does it; a task of its own if the warning proves too
  little.
- A warning for the repository's own hooks: LADO's git runs only `post-checkout`,
  `reference-transaction` and `post-index-change` hooks, none of which a user relies on
  for LADO's worktrees; the CHANGELOG line says they no longer run.

## Impact

- Code: a new `src/lado/trusted_git.py` (~220 lines); `runtime.py`, `runs.py`,
  `projects.py`, `providers/gitpaths.py` call it.
- Behaviour: none for a repository without planted settings; a repository whose own
  config names a filter gets a start warning and raw files in workers' new worktrees;
  repository hooks no longer run on LADO's worktree and branch commands.
- Speed: the replaced folder is built from files, without a git process (on the Mac each
  costs ~12 ms); `git status` a little slower per call;
  measured on the work view's request before the merge (threshold +20 %).
- Release: a fix (patch), shipped in 0.53.0 with the epic.
