# LAD-392 abandoned-clone-test-waits-for-git: review report

Pull request #443 `hotfix/lad-392-abandoned-clone-test-race` → `main`. Scale: hotfix,
review depth precision. Head reviewed: `e22f139e`. The flaky
`tests/test_server_clones.py::test_a_window_that_went_away` sets `clone.ABANDONED` to 0.5 s
only after the fake git has logged its call, so the sweeper can no longer cancel the job
before git runs (the CI failure: a 10 s wait for a log line that never came). Test only;
no product code changed.

## Rounds

1. Local, precision, `353a98c7..e22f139e`: no findings.
2. External 1 (Claude Code GitHub Action, finished 2026-12-11T09:33Z): no findings; it
   read the test diff, BACKLOG.md, tasks.md and the sweeper's lines, not `proposal.md` or
   `.openspec.yaml` (documents, no risk).

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

None confirmed, none refuted, none declined.

Checked with no finding: the sweeper reads `clone.ABANDONED` on every look
(`src/lado/server/clones.py`), so the late patch takes effect; the fake git logs its line
after starting its `sleep` child, so the child is known when the wait ends; `git --version`
goes to real git and logs nothing, so the single logged call still holds; the test's
assertions are unchanged; scope kept (nothing in `src/` or `web/`).

## Checks

- Reviewer: probe without editing the tree (a pytest plugin forcing the sweeper's sleep to
  0.001 s): the fixed test 10/10 passed; with `clone.ABANDONED = 0.0` from setup (the old
  order) 0/5, `AssertionError: timed out` at the first wait after 10.38 s, the CI failure.
  `uv run pytest -n auto tests/test_server_clones.py` 3 times: 31 passed each. `ruff`
  clean; `openspec validate` of the change valid.
- Developer: the old test red 3/3 with the probe, the fixed one 20/20; see the build
  report.
- CI: run 48754604912 on `e22f139e`, 33/33 including `ci-ok`.
- Not run locally: integration, UI, smoke, container (nothing in their scope changed; CI
  ran them green). No live tests needed: no change to `providers/`, `hooks.py`,
  `mcp_server.py`, `runtime.py`, `agent_env.py` or `tests/live/`.

## Residual risk

Low. The related race in `test_a_finished_job_is_kept_a_while` stays (BACKLOG.md, P3).
Found on the way, not filed: the fake git writes its JSON log line in one buffered write,
which `fake_git_calls` could in theory read half-written; never seen, older than this
change.
