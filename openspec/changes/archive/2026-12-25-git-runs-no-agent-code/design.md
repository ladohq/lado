## Context

The code at `05eff24f` (main after LAD-436):

- `runtime._run_git(repo, *args, env=None)` runs `git -C <repo> <args>` on the bound
  environment (`git_environment`, the agents' layers in `lado server`) or the process's;
  `runtime.git` raises on a failure; `runtime.worktree_git` holds the repository's
  worktree lock around `git worktree <args>`. Through them run: the work state and the
  finish preview (`work_of`: `rev-parse --verify`, `rev-list --left-right --count`,
  `log -1 --format`, `status --porcelain`, `rev-parse --abbrev-ref`), the leftover check
  (`_clear_leftover`: `rev-list --count`, `status --porcelain --ignored`, `worktree
  remove`, `worktree prune`, `branch -D`), a worker's worktree (`worktree add -b <branch>
  <path> HEAD`), its removal (`remove_work`: `worktree remove [--force]`, `worktree
  prune`, `branch -D`), `exclude_worktrees` (`rev-parse --git-common-dir`), `branch`,
  `remote`, `repo_root`, `check_repo`, the worktree lock's `rev-parse --git-common-dir`;
  `runs.py` (a run's worktree made again: `branch --list`, `worktree prune`, `worktree
  add <path> <branch>`; a run's worktree at start: `worktree add -b`; the close check:
  `merge-base --is-ancestor`, `rev-parse --abbrev-ref`, `status --porcelain`; the close:
  `remove_work`); `uninstall.py` (`worktree list`, `for-each-ref`, `worktree prune`,
  `remove_work`); `commit_authors.py` (`config --get`, `config --get-regexp`);
  `scratch.py` (`rev-parse --show-toplevel`). The UI server's git reads are
  `runtime.work_state` (an agent's details, `server/models.py`) and
  `runtime.finish_preview` (`server/app.py`).
- `projects._git` runs its own `subprocess.run(["git", "-C", ...])` for the unpushed scan
  (`status --porcelain --untracked-files=normal` in the checkout and in each worktree,
  `rev-list --count ... --not --branches --remotes`, `symbolic-ref`, `stash list`,
  `for-each-ref`, `worktree list --porcelain`).
- `providers/gitpaths.rev_parse` runs `git -C <cwd> rev-parse --path-format=absolute` for
  the providers (Codex's trust and sandbox folders).
- None of them sets anything against the repository's configuration, hooks or attributes.
- The experiment (`docs/superpowers/reports/2026-12-24-git-vectors-experiment.md`, its
  script beside it) planted 25 vectors and ran each of these operations on git 2.31.8 and
  2.39.5 (LADO's container), 2.34.1 (`lado-check`) and Apple's 2.54.0 (the human's Mac): `core.fsmonitor` (direct, through `include.path`,
  `includeIf onbranch`, `config.worktree`, a submodule's config) runs on every `status`
  and `worktree add`/`remove`; hooks run on `worktree add` (`post-checkout`,
  `reference-transaction`), `branch -D` and `status` (`post-index-change`); filter
  drivers run on `status` (clean, process), `worktree add` (smudge) and `worktree remove`
  (clean); `gpg.program` runs on `log -1` of a signed commit. The network's vectors run
  only on `fetch`, which LADO never runs in a session's repository; `diff.external`,
  textconv, diff and merge drivers, the pager and editors run on none of LADO's
  operations.

## Goals / Non-Goals

Goals: none of LADO's git in a session's repository or its worktrees runs a program named
by files agents can write, on git 2.31 and newer, race-free; the same results as before
for repositories without planted settings; one place every caller goes through, which a
later `GitWorkspace` can take over unchanged.

Non-goals: the human's own git in their checkout (same OS user); the fingerprint on the
agent's side; the git of kits and packs; folders before a session (clone, setup, scratch);
any network operation.

## Decisions

### D1. Fixed overrides everywhere, and a replaced common folder for content commands

Taken: option C of the proposal. Every command gets fixed `-c` overrides and, but
`status`, `--no-optional-locks` (D3); `status`, `worktree remove` and the checkout of a new worktree also run
with `GIT_COMMON_DIR` on a folder LADO makes (D4).

Why: the fixed overrides close every vector whose key is fixed, on both gits, and cost
nothing. A filter driver's name is the agent's choice, so no fixed key reaches it; reading
the names first (option B) loses a race an agent can run on purpose (37-74 of 200 in the
experiment, Linux and Mac) and misses a worktree's own config and submodules. Replacing the common folder
makes git read a config LADO wrote from an allowlist: what is not on the list does not
exist for that command, whatever the agent writes and whenever. It ran nothing on 2.31 and
2.39, raced 0 of 200, and gave the same outputs.

Long-term cost: a module of ~220 lines and an allowlist of keys. A key git adds later is
off the list until someone adds it: git then ignores it (or refuses an unknown
`extensions.*` with its own error, which LADO shows); never a program run.

Against ROADMAP and AGENTS.md: the isolation plan's rule "the trusted side never opens a
repository directory a sandbox has written to" is the target of the stage "its own OS
user"; this is the step that makes today's server git safe where it still opens one, and
`GitWorkspace` (a later change of this epic) takes `trusted_git` behind its interface.
Neutral core: git only, no provider; it holds for every provider's agents alike. One
source of truth: one module builds every such git command (D2), with a grep-style test.
No silent drops: a filter only the repository names is reported (D9); the hooks that no
longer run are named in the CHANGELOG. Only what is used: no setting, no option.

Declined: B (racy, misses), D (refuse when a driver is named: as racy, and blocks
git-crypt users), A alone (filters stay open).

### D2. One module: `lado/trusted_git.py`

A module of the standard library only (no import of `lado.state`, `lado.runtime`), so
`providers/gitpaths.py` may use it too:

- `FIXED`: the overrides of D3; `argv(folder, *args, store_index=False) -> list[str]`:
  `["git", "--no-optional-locks", "-c", ..., "-C", folder, *args]`, without
  `--no-optional-locks` for `store_index` (a `status` on a replaced folder).
- `run(folder, *args, env=None, timeout=None) -> CompletedProcess`: picks the way by the
  command (D5): a content command runs on a replaced folder (D4), any other with `argv`
  alone. `FileNotFoundError` and `OSError` pass up for the caller's own message, as today.
- `status(folder, *flags, env=None, timeout=None) -> CompletedProcess`: D8.
- `add_worktree(repo, path, *branch_args, env=None)`: D6.

`runtime._run_git` calls `trusted_git.run` (its error handling, `git`, `worktree_git` and
every caller unchanged); `runtime.worktree_git` sends `add` to `add_worktree`;
`work_of`, `_clear_leftover` and `runs._unfinished` (the close check) ask
`trusted_git.status` through `_run_git`; `projects._git` calls `trusted_git.run` with its
timeout and `gitcache.NO_PROMPT`; `providers/gitpaths.rev_parse` builds its command with
`trusted_git.argv`. `commit_authors`, `uninstall` and `scratch` already go through
`runtime._run_git`.

### D3. The fixed overrides

`--no-optional-locks` on every command but `status`, and `-c` (the hooks git 2.54
reads from its config are out of their reach: D5):
`core.fsmonitor=` (empty: off on 2.31 and newer, measured), `core.hooksPath=/dev/null`
(no hook is found), `core.pager=cat`, `core.editor=:`, `sequence.editor=:`,
`diff.external=`, `log.showSignature=false` (no `gpg.program` on `log`),
`core.sshCommand=ssh`, `core.askPass=`, `credential.helper=` (empty resets the list),
`protocol.ext.allow=never`.

Found in review: a partial clone (`extensions.partialClone`, a promisor remote) fetches a
missing object on any command that reads one (`rev-list`, `log` of the work state), by the
remote's `uploadpack`, a program the config names, over the `file` transport without ssh.
So every transport is refused too: `protocol.allow=never`, and
`protocol.<file|git|ssh|http|https|ext>.allow=never`, since a protocol's own key in the
repository's config beats `protocol.allow` (checked on 2.31.8 and 2.54.0: "transport 'file'
not allowed", nothing run). In a human's real partial clone LADO's git then reads only the
objects there: a worker's new worktree whose files were never fetched fails with git's
error, named in docs/install.md.

Found in the Mac's manual check: with `--no-optional-locks` a `status` never stores the
index it refreshed, so the files that look racy (written about when the index was) are
read again on every request; the work view took 153 ms against main's 73 ms (git 2.54).
`status` runs on the replaced folder (D4), where no hook, no config hook and no fsmonitor
runs, so it stores the index as git's own (and main's) did; the index is the worktree's
own (`GIT_DIR` is not replaced), and git skips the store when the agent holds its lock.

On the command line, not in `GIT_CONFIG_COUNT`: the agents' environment may carry
`GIT_CONFIG_COUNT` already (the git servers' credential helper, `git_servers.py`); `-c`
is read after it and wins, and git passes it on to the git processes it starts itself
(`worktree remove`'s own `status`, a submodule's) in `GIT_CONFIG_PARAMETERS`. The network
keys guard nothing LADO runs today (no fetch); they cost nothing and keep a future fetch
from running a planted program.

### D4. The replaced common folder

Per call, in a new private temporary folder (`tempfile.mkdtemp(prefix="lado-git-")`,
mode 0700, outside the repository), removed in a `finally`, built without starting git
(on the Mac a git process costs ~12 ms; two of them made `status` +93 %, see below):

- the real common folder from files: the folder's `.git` is a file `gitdir: <dir>` (a
  linked worktree) whose `<dir>/commondir` names the common folder relative to `<dir>`,
  or a folder that is itself the common folder (with its own `commondir` when it is a
  linked worktree's). They are the agent's data and may point anywhere: LADO then reads
  other data, never runs anything. A folder with no `.git` entry (a subfolder; no caller
  passes one today) falls back to `rev-parse --path-format=absolute --git-common-dir`
  (an `argv` command; `rev-parse` ran nothing in the experiment);
- a link to every entry of it but `config`, `config.worktree`, `hooks` and `info`; an
  empty `hooks/`; `info/` with a link to `info/exclude` when it exists (LADO writes its own
  ignore lines there, `exclude_worktrees`), never `info/attributes`;
- `config`: the keys of `ALLOW`, read by a small reader of the real config file in Python:
  only the plain sections `[core]`, `[index]`, `[feature]`, `[extensions]` (no
  subsection, case-insensitive), `name = value` lines, a bare `name` as true, a value's
  quotes and its `\` escapes, comments after `#` or `;` outside quotes; a line it cannot
  read is skipped (fails closed: the key is left out, git uses its default). Includes are
  never followed. Written back quoted. `ALLOW`: `core.repositoryformatversion`,
  `core.bare`, `core.filemode`, `core.symlinks`, `core.ignorecase`,
  `core.precomposeunicode`, `core.protecthfs`, `core.protectntfs`, `core.autocrlf`,
  `core.eol`, `core.safecrlf`, `core.checkstat`, `core.trustctime`, `core.quotepath`,
  `core.logallrefupdates`, `core.untrackedcache`, `core.splitindex`,
  `core.sparsecheckout`, `core.sparsecheckoutcone`, `core.commitgraph`,
  `core.multipackindex`, `index.version`, `index.skiphash`, `feature.manyfiles`,
  `extensions.objectformat`, `extensions.refstorage`. Left out on purpose:
  `extensions.worktreeconfig` (it would make git read the worktree's own
  `config.worktree`, which the agent writes), every `include*`, `core.attributesfile`,
  `core.worktree`, `core.excludesfile`.

Found in the build: sparse checkout keeps `core.sparsecheckout` and
`core.sparsecheckoutcone` in the worktree's own `config.worktree`, and `worktree add`
copies them to the new worktree; without them `reset --hard` checked out every file where
git's own `worktree add` gives a sparse worktree. So with `extensions.worktreeconfig` true
in the real config, the `ALLOW` keys of the worktree's own `config.worktree` (the folder's
git folder, read from its `.git` as the common folder is) are added after the common ones;
the extension itself stays out, so nothing else of that file is read.

The command runs with `GIT_COMMON_DIR` set to that folder; the per-worktree files (HEAD,
index) stay in the real worktree folder. Writes go through the links: `worktree remove`
deletes `worktrees/<id>`, `reset --hard` writes the branch's reflog under `logs/`.

Measured (the report's "The work view's git"): built with two git processes, `status` of
3000 files went 8 → 10.5 ms on Linux 2.39, 10.6 → 12.8 ms on `lado-check`'s 2.34 and
17.3 → 33.4 ms on the Mac (2.54); a work state's five git commands 10.5 → 13.2 ms on Linux,
estimated ~65 → ~81 ms (+25 %) on the Mac. Without the git processes the Linux work state
measured 12.5 ms, and what remains (a temporary folder of links, `-c` overrides) is bounded
on the Mac by the fixed mode's 16.8 ms against plain 17.3 ms plus the folder's file work.
No cache: nothing to go stale, to share between threads or for an agent to find on disk.
The build measures the work view's request on Linux and on the Mac (the Mac's manual check
carries it); past +20 %, the fallback is one replaced folder per common folder under
LADO's home, rewritten when the real config's or the common folder's stat changes.

### D5. The content commands are picked by the module

`run` looks at the arguments: `status`, `worktree remove`, `reset` and `branch` (but
`--list`) run on a replaced folder; `rev-parse`, `rev-list`, `log`, `merge-base`, `branch
--list`, `for-each-ref`, `symbolic-ref`, `stash list`, `config` (reading), `remote
get-url`, `worktree list/prune` run with `argv` alone (none of them changes a ref or reads
file contents, and none ran anything with the fixed overrides in the experiment); a
worktree is added only by `add_worktree`. Any other command raises `ValueError` naming
it: a caller that adds `diff`, `checkout`, `merge` or `commit` classifies it in the module
on purpose, with a vector test. The callers cannot forget the rule, and `GitWorkspace`
later moves one table.

Found in review: git 2.54 runs hooks its config names (`hook.<name>.event` and
`hook.<name>.command`), which `core.hooksPath=/dev/null` does not switch off, and no fixed
key turns off a whole event on 2.54; on the real config `worktree add -b` and `branch -D`
ran a `reference-transaction` hook planted in the common config (or in `config.worktree`
with the extension on). Switching them off by the names read first would race as option B
did. So every command that changes a ref runs on a replaced folder too, whose config holds
no `hook.*` key; the commands left on the real config change no ref and run no hook.

What git's branch commands write to the repository's config then lands in the replaced
config and goes with it (found in review): `branch -D` no longer removed the branch's
`[branch "<name>"]` section, so a branch made again under the name (a worker's name used
again) took the old upstream, and `worktree add -b` lost the upstream
`branch.autoSetupMerge` sets. So after a successful `branch -d`/`-D` LADO removes the
section of each name it gave from the real config (`config --remove-section`, when the
file holds it), and after `worktree add -b` it writes the new branch's keys from the
replaced config to the real one (`config --add`, only when the replaced config holds the
section: no process otherwise). `branch.autosetupmerge` and `branch.autosetuprebase` join
`ALLOW`: they name no program.

### D6. A new worktree is added and checked out on the replaced folder

`add_worktree` runs `worktree add --no-checkout <branch args> <path> <start>` on a
replaced folder (inside the worktree lock as today), then `reset --hard -q` in the new
worktree on one. git writes the new worktree's entry through the linked `worktrees/` (made
first when the repository has none, so it is linked), but its `.git` names the entry by
the temporary folder's path: LADO writes `.git` again with the real entry's path, and the
entry's `gitdir` (the worktree's real `.git`) and `commondir` (`../..`) as git's own
`worktree add` writes them. git copies the source worktree's `config.worktree` only with
`extensions.worktreeConfig` in force, which the replaced config leaves out, so LADO copies
that file's `ALLOW` keys itself (sparse checkout). The repository's filters do not run on
the checkout, a global filter does (git-lfs), and no hook runs. When a step fails, the new
worktree is removed and its branch deleted when the call made it, so a failed start leaves
what a failed `worktree add` leaves today; the error is git's line.

### D7. `worktree remove` keeps git's own refusal

`worktree remove [--force]` runs on a replaced folder: git's own check that the worktree
is clean still refuses a worktree with changes (measured), and its inner `status` reads
the replaced config, since git passes `GIT_COMMON_DIR` on to it. `--force` stays where it
is today (a discard, a leftover LADO checked).

### D8. Submodules: their dirty state asked by LADO, each on its own replaced folder

git's recursion into a submodule starts a `git status` there with the submodule's own
common folder (git clears `GIT_COMMON_DIR` for it), whose config the agent writes.
`trusted_git.status` therefore runs `status <flags> --ignore-submodules=dirty` (git still
compares the submodule's commit in its own process, which runs nothing: measured), then
lists the checked-out submodules (`ls-files --stage`, mode 160000, with a `.git` in the
folder) and runs `trusted_git.status` in each, recursively, with the same flags; a
submodule whose result is not empty adds ` M <path>`, as git's porcelain output marks a
submodule with modified or untracked content. A submodule's line from the outer `status`
(a new commit, ` M sub`) is kept, never doubled.

### D9. A filter only the repository names: a start warning

At a session's start (new or resumed: where `start_session` adds `outside_workspace`),
LADO reads `config --show-scope --name-only --get-regexp '^filter\.'` in the repository
(an `argv` command: reading config runs nothing) and warns once per filter name that has a
key in the local or worktree scope and none in the global or system scope:

`This repository's own git config names the filter "<name>": LADO's git does not run it, so a worker's new worktree gets those files as git stores them. To keep it, move its [filter "<name>"] lines from <repo>/.git/config to your global git config (git config --global --edit).`

Racy against an agent like option B, and harmless so: it decides nothing, it only tells.
The human chose this (switch the filter off, warn at start) over switching it off with a
line in the docs only, and over a setting in LADO that trusts a named filter (a task of
its own, if the warning proves too little).

### D10. The environment

`trusted_git` takes the caller's environment as today (the bound agents' environment in
`lado server`, else the process's) and adds only `GIT_COMMON_DIR` for a content command.
The user's global and system git config stay in force: they are the human's own files,
which agents of this stage can write anyway as the same OS user (the stage "its own OS
user" closes that, with the rest of `$HOME`).

### D11. Tests and measurements

- Unit (`tests/test_trusted_git.py`, real git in a temporary folder): `argv`; the
  classification and `ValueError`; the replaced folder's content (links, no hooks, no
  `info/attributes`, `info/exclude` linked, only `ALLOW` keys, an odd value quoted, an
  include not followed) and its removal, also after a failure; the common folder found
  from a linked worktree's `.git` file, a main checkout's `.git` folder and the fallback;
  the config reader (sections and keys in any case, a bare key, quotes, escapes,
  comments, a subsection and an unreadable line skipped); no git process started while
  the folder is built; `status` with submodules;
  the race (an agent's thread flipping a filter in and out, 100 tries, 0 runs); ordinary
  settings give the same outputs; the grep-style test of the one place (an AST walk over
  `src/lado`: a call of `subprocess.run`/`Popen` whose list starts with `"git"`, outside
  `trusted_git.py`, `gitcache.py`, `clone.py`, `setup.py`, `scratch.py`, `fingerprint.py`,
  `git --version`).
- Unit (`tests/test_runtime.py`): the start warning for a repository-only filter, none for
  a global one; `add_worktree`'s cleanup after a failed checkout.
- Integration (`tests/integration/test_git_vectors.py`, fake agent, real session and
  `lado server`): one test per vector of the final list (`core.fsmonitor`, hooks folder,
  `core.hooksPath`, filter clean, filter smudge, filter process, `include.path`,
  `includeIf onbranch`, `config.worktree`, submodule `core.fsmonitor`, submodule filter,
  `gpg.program`), planted in a worker's worktree as the agent would (and so in the common
  config or hooks folder); then the UI's agent details and finish preview through the
  server's API, a second `spawn_worker`, a flow run started and closed, the projects'
  unpushed scan and `finish_worker`; the marker file is never made. Each shown red on
  `main`'s code first (committed `xfail(strict=True)` before the fix, as LAD-436's plan
  Task 0). Plus one test of ordinary settings: a global filter runs on the new worker's
  checkout and the work state is unchanged.
- Measured before the merge: the work view's request (`GET` of an agent's details) on a
  repository of ~3000 files, median of 15, before and after (threshold +20 %), on Linux
  and, in the Mac's manual check, on the Mac; the longest
  `integration` shard, median of three CI runs against three of `main` the same day
  (threshold `main` + 5 %).
- Manual check (the pull request's checklist): Linux (`lado-check`) then the Mac, a real
  session; an agent plants `core.fsmonitor`, a `post-checkout` hook and a filter in its
  worktree and the common config; the UI's work view, a finish preview, a second worker
  and the finish run, no marker appears; then a normal session works as before.

### D12. Docs and release

- `docs/design/agents.md`: a section "LADO's own git" with the rule, the fixed overrides,
  the replaced folder, the content commands, submodules, the start warning, and that the
  human's own git in their checkout is outside it (same OS user).
- `docs/design/modules.md` and AGENTS.md's layout: `trusted_git.py`, one line.
- `docs/research/isolation-threats.md`: T4's M2b cell: "the server's git hardened against
  worktrees agents wrote; the human's own git in their checkout open (same OS user)".
- `docs/install.md`: "Files of a worker's worktree are encrypted or LFS pointers" (a
  filter of the repository's own config, the warning, the fix).
- CHANGELOG under `## 0.53.0 (unreleased)` / `### Fixed`: **LADO's own git no longer runs
  what an agent left in a repository.** Settings, hooks and filters an agent writes into
  its worktree or the repository's git folder no longer run when LADO shows work, starts
  or finishes a worker or closes a run; the repository's own hooks no longer run on
  LADO's worktree commands, and a filter set only in the repository's config is named at
  the session's start.
- A fix: the patch level; shipped in 0.53.0 with the epic.
