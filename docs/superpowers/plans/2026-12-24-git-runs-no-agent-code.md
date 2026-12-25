# LADO's own git runs no code an agent left: implementation plan

**Goal:** every git command LADO runs in a session's repository, an agent's worktree or a
run's worktree goes through `lado/trusted_git.py`, runs no program named by the
repository's settings, hooks or attributes, gives the same results as before for an
ordinary repository, and a filter only the repository names is reported at start.

**Architecture:**
- `src/lado/trusted_git.py` (new, standard library only): `FIXED`, `argv`, the replaced
  common folder, `run` with its command table, `status` with submodules, `add_worktree`
  (D2-D8).
- `runtime.py`: `_run_git` through `trusted_git.run`; `worktree_git` `add` through
  `add_worktree`; `work_of`, `_clear_leftover` through `status`; the start warning (D9).
- `runs.py`: `_unfinished` through `status`; a run's worktree made through `worktree_git`.
- `projects.py`: `_git` through `trusted_git.run`.
- `providers/gitpaths.py`: `rev_parse` through `trusted_git.argv`.
- Docs: `docs/design/agents.md`, `docs/design/modules.md`, AGENTS.md, 
  `docs/research/isolation-threats.md`, `docs/install.md`, CHANGELOG (D12).

**Tech stack:** Python 3.10+ standard library; pytest with real git; the fake agent, real
tmux and a real `lado server` for the integration tests.

**Spec:** `openspec/changes/git-runs-no-agent-code/` (proposal, design.md D1-D12, the
delta `trusted-git`) and `docs/superpowers/specs/2026-12-24-git-runs-no-agent-code-design.md`.

## Global Constraints

- `trusted_git.py` imports nothing of `lado` (providers use it).
- No caller builds a git command for a session's repository itself (the grep-style test).
- The replaced folder is made per call in a private temporary folder and removed in a
  `finally`; nothing of it is left after a call or a failure.
- The epic's numbering stays out of the product: no step numbers, no links to
  `docs/epics/` in code, docs, specs or the UI.
- Size: past ~600 added non-test lines, ask the human whether to split.

## Review Focus

- The allowlist: no key that names a program, a file to run or a file to include.
- `worktree add --no-checkout` + `reset --hard`: the same worktree as before (index, files,
  branch, reflog), and a failed checkout leaves nothing.
- Submodules: no git recursion into a submodule's own config; ` M <path>` exactly as git's.
- The work view's request time and the longest integration shard against the thresholds.

### Task 0: The baseline and the red tests

- Note `main`'s three integration runs of the day (longest shard each) and time the work
  view's request (on Linux here; the Mac's numbers come with its manual check) (`GET` of an agent's details through the server's API) on a repository of
  ~3000 files, median of 15.
- Write `tests/integration/test_git_vectors.py`, marker `integration`, one test per vector
  of the final list: `core.fsmonitor`, hooks folder (`post-checkout`,
  `reference-transaction`, `post-index-change`), `core.hooksPath`, filter clean, filter
  smudge, filter process, `include.path`, `includeIf onbranch`, `config.worktree`,
  submodule `core.fsmonitor`, submodule filter, `gpg.program` (a signed commit,
  `log.showSignature`). Each: a session with the fake agent, a worker; the test plants the
  vector in the worker's worktree as the agent would (so the common config, hooks folder
  or `info/attributes` when that is where git writes it); then runs the UI's agent details
  and finish preview through the server's API, a second `spawn_worker`, a flow run started
  and closed, the projects' unpushed scan and `finish_worker`; asserts the marker file
  never exists. Run red on `main`'s code; commit with `xfail(strict=True)`.

Tests: `uv run pytest -m integration tests/integration/test_git_vectors.py` (red output in
the build report).

### Task 1: `trusted_git.py` (D2-D5, D8)

- `FIXED`, `argv`, `ALLOW`, the replaced folder built without a git process (the common
  folder from `.git`/`commondir`, the allowed keys by a small Python reader; D4), `run` with the command table (content
  commands on the replaced folder, the known others with `argv`, anything else
  `ValueError`).
- `status(folder, *flags)`: `--ignore-submodules=dirty`, then each checked-out submodule's
  own `status` on its own replaced folder, recursively; ` M <path>` for a dirty one, none
  doubled.
- `add_worktree(repo, path, *branch_args)`: `worktree add --no-checkout`, then `reset
  --hard -q` on a replaced folder; on failure the worktree removed and a branch the call
  made deleted.

Tests (`tests/test_trusted_git.py`, unit, real git): `argv` holds `--no-optional-locks` and
every `FIXED` pair before `-C`; the table and `ValueError`; the replaced folder holds links
to the real entries but `config`, `config.worktree`, `hooks`, `info`, an empty `hooks/`,
`info/exclude` linked and no `info/attributes`, a config of `ALLOW` keys only (a value with
a quote, a backslash and a newline quoted; an `include.path` key not followed); the common
folder from a worktree's `.git` file, a checkout's `.git` folder, the fallback; the reader's
cases (any case, a bare key, quotes, escapes, comments, a subsection and an unreadable line
skipped); no git process started while building (a recorder on `subprocess`); no folder
left after a call and after a failing command; a planted fsmonitor, hook and filter do not
run through `run`, `status`, `add_worktree` (requirement "LADO's own git runs no program
an agent left in a repository"); `core.ignorecase`/`core.autocrlf` keep their effect, an
off-list key does not ("content commands read only settings that name no program");
submodule dirty, clean, nested ("Changes inside a submodule still count as work"); the
race with a flipping thread, 100 tries, 0 runs; `add_worktree`'s cleanup.

### Task 2: The callers (D2, D6, D7)

- `runtime._run_git` → `trusted_git.run`, error handling unchanged; `worktree_git` sends
  `add` to `add_worktree` inside the lock; `work_of`, `_clear_leftover`,
  `runs._unfinished` ask `trusted_git.status`.
- `projects._git` → `trusted_git.run` (its timeout, `gitcache.NO_PROMPT`);
  `providers/gitpaths.rev_parse` → `trusted_git.argv`.
- The grep-style test: an AST walk over `src/lado` for a `subprocess.run`/`Popen` call
  whose argument list starts with `"git"`, outside the allowed modules and `git
  --version` ("LADO's git in a session's repository goes through one place").

Tests: `make test` (`tests/test_runtime.py`, `tests/test_runs.py`, `tests/test_projects.py`,
`tests/test_providers.py`, `tests/test_trusted_git.py`); the vector tests of Task 0 turn
green with `xfail` removed: `uv run pytest -m integration tests/integration/test_git_vectors.py`.

### Task 3: The start warning (D9)

- In `start_session` (new and resumed, beside `outside_workspace`): one warning per filter
  name with a key in the local/worktree scope and none in global/system, the text of D9.

Tests (`tests/test_runtime.py`, unit): a local `filter.git-crypt.*` gives the warning with
the name and the repository's path; a global-only `filter.lfs` gives none; a name in both
gives none ("A filter only the repository's own config names is reported at start").

### Task 4: Ordinary settings and the numbers (D11)

- An integration test in `tests/integration/test_git_vectors.py`: the user's global config
  (in the test's `HOME`) defines a filter `lfs`-like that marks a second file; the
  repository's attributes name it; `spawn_worker` checks out through it (the mark exists),
  and the work state, the finish preview and the merge check give what they gave on `main`
  for the same repository (alias, `core.autocrlf=input`, a local author)
  ("Ordinary git settings keep their effect on LADO's git").
- Time the work view's request again on Linux (threshold +20 %), and have the Mac's manual
  check time it before and after on the human's Mac; the longest `integration` shard,
  median of three CI runs against three of `main` the same day (threshold `main` + 5 %).

Tests: `uv run pytest -m integration tests/integration/test_git_vectors.py`; the numbers in
the build report.

### Task 5: Docs and CHANGELOG (D12)

- `docs/design/agents.md` "LADO's own git"; `docs/design/modules.md`; AGENTS.md's layout
  line for `trusted_git.py`; `docs/research/isolation-threats.md` T4's M2b cell;
  `docs/install.md` troubleshooting entry; CHANGELOG line of D12.

Tests: `uv run pytest tests/test_agents_md.py`; read through.

### Task 6: End to end

- The regression run: `make lint`, `make test`, every changed or added file under
  `tests/integration/` with `-m integration`, `openspec validate git-runs-no-agent-code
  --strict`, the trial archive in a copy.
- The pull request's manual checklist (D11), written for a checker agent on `lado-check`
  and a fresh Claude Code session on the Mac: the branch, the folder, the commands, the
  expected result, `env | grep LADO_` and `unset`, a local git author in every test
  repository, one env file to source, `tmux send-keys` text and `Enter` as two calls with
  `sleep 1`, tmux sockets under `${TMUX_TMPDIR:-/tmp}/tmux-$(id -u)/`, `ps ax -o
  pid,command | grep "[p]attern"`, the report in
  `"${TMPDIR:-/tmp}/lad-437-report-$(date +%s).md"`; the Mac's run also times the work
  view's request (`GET` of an agent's details, median of 15) on `main` and on the branch,
  in a repository of ~3000 files. Linux first, the checklist fixed from it, then the Mac.

Tests: the reports of both runs linked in the pull request.
