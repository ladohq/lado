## 1. docs/release.md

- [x] 1.1 `git cherry-pick 49ad8cf4 a2291375` (#432's commits, `git fetch origin
  docs/release-agent-checks` first), their author and messages kept. Check: `git log
  --format='%an %s' -2` names Alexey Kolesnikov on both; `git diff origin/main --stat`
  touches docs/release.md only.
- [x] 1.2 Revise 4.8 to the proposal's text, in a commit of its own. Check: every section
  number it names exists in section 4 (`grep -n '^### 4\.' docs/release.md`); `uv run
  pytest -n0 tests/test_rc_check.py tests/test_release_check.py tests/test_agents_md.py`
  passes (the release checks read docs/release.md).

## 2. docs/releases/0.52.0.md

- [x] 2.1 The five loop lines as the proposal says. Check: `grep -n 'lado loop'
  docs/releases/0.52.0.md` finds nothing; `grep -c 'lado.cli loop <session>'` finds five;
  the one-off, uncommitted `checklist` call of `scripts/rc_check.py` for `0.52.0rc1` (as
  `tests/test_rc_check.py::test_the_repositorys_own_checklists_have_no_warning` does it)
  prints no line that does not start with `[ ] `.

## 3. Before and after the pull request

- [x] 3.1 `make lint`; `openspec validate rc-checks-on-another-machine --strict`; the trial
  archive with `--skip-specs` in a copy of `openspec/`, then `openspec validate --specs
  --strict`. All green, the numbers in the build report.
- [x] 3.2 After the pull request is open and its CI is green (`ci-ok`): close #432 and #433,
  each with the comment the proposal describes, in English, linking the new pull request.
  Check: `gh pr view 432 --json state` and `gh pr view 433 --json state` say `CLOSED`.
