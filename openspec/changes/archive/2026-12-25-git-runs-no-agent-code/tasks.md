## 0. Baseline and the red tests

- [x] 0.1 `main`'s three integration runs of the day noted, the longest shard each, and
  the work view's request timed on a repository of ~3000 files (D11). Check: the run ids,
  times and the request's median in the build report.
- [x] 0.2 The vector tests of `tests/integration/test_git_vectors.py` written and run red
  on `main`'s code, committed with `xfail(strict=True)` (plan Task 0). Check: their red
  output in the build report.

## 1. The module (D2-D5, D8)

- [x] 1.1 `src/lado/trusted_git.py`: `FIXED`, `argv`, the replaced folder built without a
  git process (D4), `run` with the command table and `ValueError`. Check:
  `tests/test_trusted_git.py` (argv, table, folder content and removal, the common folder
  from files, the config reader, quoting, includes not followed, no git process while
  building, race, ordinary settings).
- [x] 1.2 `trusted_git.status` with submodules. Check: `tests/test_trusted_git.py`
  (a dirty submodule gives ` M sub`, a clean one nothing, a nested one).
- [x] 1.3 `trusted_git.add_worktree` and its cleanup after a failed checkout (D6). Check:
  `tests/test_trusted_git.py`, `tests/test_runtime.py`.

## 2. The callers (D2, D6, D7)

- [x] 2.1 `runtime._run_git` through `trusted_git.run`; `worktree_git`'s `add` through
  `add_worktree`; `work_of`, `_clear_leftover` and `runs._unfinished` through
  `trusted_git.status`. Check: `make test`; `uv run pytest -m integration
  tests/integration/test_git_vectors.py` turns green (xfail removed).
- [x] 2.2 `projects._git` and `providers/gitpaths.rev_parse` through the module. Check:
  `tests/test_projects.py`, `tests/test_providers.py`.
- [x] 2.3 The grep-style test of the one place. Check: `tests/test_trusted_git.py`.

## 3. The start warning (D9)

- [x] 3.1 A filter only the repository's config names becomes a start warning (new and
  resumed sessions). Check: `tests/test_runtime.py` (git-crypt-like local filter warned,
  a global one not).

## 4. Ordinary settings, measured (D11)

- [x] 4.1 The integration test of ordinary settings (global filter on a new worker's
  checkout, the same work state). Check: `uv run pytest -m integration
  tests/integration/test_git_vectors.py`.
- [ ] 4.2 The work view's request timed again on Linux and, in the Mac's manual check, on
  the Mac (threshold +20 % on each), and the longest
  `integration` shard by medians of three runs (threshold `main` + 5 %). Check: the
  numbers in the build report; past a threshold, the cause and the human told.
  Not checked yet: the CI shard is within (520 s against 521.5 s); `lado-check` +5.3 %;
  the Mac +109 %, from `--no-optional-locks` on `status` (design D3), fixed; the request
  is timed again on both machines in the pull request's timing re-check.

## 5. Docs and release (D12)

- [x] 5.1 `docs/design/agents.md` "LADO's own git"; `docs/design/modules.md` and
  AGENTS.md's layout line; `docs/research/isolation-threats.md` T4; `docs/install.md`
  troubleshooting. Check: `uv run pytest tests/test_agents_md.py`, read through.
- [x] 5.2 CHANGELOG line under `## 0.53.0 (unreleased)` / `### Fixed`. Check: read
  through against docs/release.md's rules.

## 6. Checks and the manual run

- [x] 6.1 `make lint`, `make test`, the changed integration files with `-m integration`,
  `openspec validate git-runs-no-agent-code --strict`, the trial archive. Check: green,
  counts in the build report.
- [ ] 6.2 The pull request's manual checklist (D11), run on `lado-check` first, fixed from
  it, then on the Mac by the human's Claude Code session with a Markdown report. Check:
  both reports linked in the pull request.
  Not checked yet: the checklist is in the pull request; the runs are the lead's
  (`lado-check`) and the human's (the Mac).
