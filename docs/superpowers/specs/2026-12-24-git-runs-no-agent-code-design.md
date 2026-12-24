# LADO's own git runs no code an agent left: design

Task: LAD-437. Change: `openspec/changes/git-runs-no-agent-code/`.

## What the user sees

- Nothing, in a repository without planted settings: the work view, finish previews, new
  workers, finishes and flow runs give the same results as before. A filter of the user's
  global git config (as `git lfs install` writes it) keeps working in workers' new
  worktrees.
- A setting, hook or filter an agent writes into its worktree or into the repository's
  git folder no longer runs as LADO when LADO shows the agent's work, makes or removes a
  worktree, finishes a worker or closes a run.
- The repository's own hooks no longer run on LADO's worktree commands (`post-checkout`
  when LADO makes a worker's worktree, `reference-transaction` when it deletes a branch).
- A filter set only in the repository's own `.git/config` (`git-crypt unlock`, `git lfs
  install --local`) no longer runs for LADO's git: a worker's new worktree gets those files
  as git stores them (encrypted, or LFS pointers). The session's start warns about each
  such filter and says how to move it to the global config, where it works again.
- `git status` in LADO costs a little more per call: the folder LADO makes for it is built
  without starting git, since on the Mac each extra git process cost ~12 ms (measured).

Out: the human's own git in their checkout (same OS user: a planted setting there gains
nothing it could not already do; it matters once agents run as another user), the
fingerprint computed on the agent's side, the git of kits and packs, a setting in LADO to
trust a repository's own filter.

## Root cause

Every git command of LADO's trusted side runs as `git -C <folder> <args>` with the
repository's configuration, hooks and attributes in force. Agents write those: their
worktree, and the common git folder every worktree of the session shares (`git config` in
a worktree writes the common config unless `extensions.worktreeConfig` is on, and the
hooks folder and `info/attributes` are in the common folder). So any program such a file
names runs as LADO, in `lado server` or the `lado` CLI.

## Where LADO runs git in a session's repository

All through `runtime._run_git` (and `git`, `worktree_git` on top of it), but for
`projects._git` and `providers/gitpaths.rev_parse`; the list per operation is in
`design.md`'s Context. The UI server's git reads are `runtime.work_state` and
`runtime.finish_preview`. Not in the frame: `gitcache.py` (LADO's own cache), `clone.py`,
`setup.py`, `scratch.py`'s own `_git` (folders before any session; hooks off already),
`fingerprint.py` (agent side), `git --version` calls.

## The experiment

`docs/superpowers/reports/2026-12-24-git-vectors-experiment.py` (self-contained, Python
3.8+ and git) builds a repository with an agent's linked worktree per vector, plants the
vector (its program only appends to a marker file), runs each of LADO's operations in four
modes, and prints vector × operation → ran or not. Results:
`docs/superpowers/reports/2026-12-24-git-vectors-experiment.md` (LADO's container with git
2.39.5 and 2.31.8; `lado-check` with 2.34.1; the human's Mac with Apple's 2.54.0).

What it showed (the same on every git run so far):

| Vector | Runs on, as LADO runs git today |
|---|---|
| `core.fsmonitor` (direct, `include.path`, `includeIf onbranch`, `config.worktree`, a submodule's config) | every `status`, `worktree add`, `worktree remove` |
| hooks folder, `core.hooksPath` | `status` (`post-index-change`), `worktree add` (`post-checkout`, `reference-transaction`), `worktree remove`, `branch -D` |
| filter clean / process (common config, include, `config.worktree`, submodule) + `info/attributes` | `status`, `worktree remove` |
| filter smudge / process | `worktree add` (both forms) |
| `gpg.program`, `gpg.ssh.program` with `log.showSignature` and a signed commit | `log -1` (ssh signing: git 2.34+) |
| `core.sshCommand`, `protocol.ext`, `credential.helper`, `core.askPass` | `fetch` only, which LADO never runs here |
| `diff.external`, textconv, diff command, merge driver, `core.pager`, editors | none of LADO's operations |

| Mode | What still ran |
|---|---|
| fixed `-c` overrides | every filter vector |
| fixed + drivers switched off by name, read just before | filter in `config.worktree` on `worktree remove`, submodule filter on `status`; the race: 37-74 of 200 (Mac 51) |
| fixed + replaced common folder for content commands | nothing; race 0 of 200; no operation failed; ordinary settings same outputs, a global filter still ran |

## Options

See the proposal's options and `design.md` D1. Taken: fixed overrides for every command,
and a common folder of LADO's own (an allowlisted config, no hooks, no attributes file,
everything else linked) for `status`, `worktree remove` and the checkout of a new
worktree.

## Speed

On the Mac a git process costs ~12 ms (Linux ~1-2 ms). The first build of the replaced
folder used two git processes and made `status` +93 % on the Mac (17.3 → 33.4 ms), about
+25 % on an estimated work state; so the folder is built from files by Python (D4). The
build measures the work view's request on Linux and on the Mac.

## Risks

- A repository setting that matters for reading files and is not on the allowlist is
  ignored by LADO's content commands: the status could differ from the human's. The list
  covers the settings git uses to read a worktree (case, Unicode, line endings, stat,
  sparse checkout, index format, object and ref format); a gap shows as a visible
  difference, never as a program run.
- git-lfs with its `.git/lfs` folder made only by a first checkout: on the replaced folder
  the link exists only when `.git/lfs` did; a clone of an LFS repository has it.
- A future git command class LADO adds (`diff`, `merge`) must be classified in
  `trusted_git` (it raises otherwise) and get a vector test.
