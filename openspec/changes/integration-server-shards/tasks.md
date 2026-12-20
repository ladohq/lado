## 1. The workflow and its test

- [x] 1.1 `tests/test_ci_workflow.py`: rename the integration test for six `server` and
  three `inprocess` shards; it pins the matrix (`shard: [1..6]`, an `exclude` of
  `inprocess` shards 4-6, an `include` giving each mode its `shards`: 6 or 3) and the
  command `--shard ${{ matrix.shard }}/${{ matrix.shards }}`. Run it against main's ci.yml
  and quote the red result in the build report (AC-2).
- [x] 1.2 `.github/workflows/ci.yml`, job `integration`: the matrix and command of 1.1, the
  job's comment (six shards for `server`, whose tests each start a lado server, three for
  `inprocess`); `timeout-minutes: 15` unchanged; no epic or step numbers in the comment.
  The test of 1.1 and the rest of `tests/test_ci_workflow.py` pass (AC-1, AC-2).

## 2. Docs

- [x] 2.1 `docs/testing.md`, CI's job list: `integration (<python>, <mode>, <k>)` in six
  shards for `server` and three for `inprocess` per Python (`--shard K/6`, `K/3`).

## 3. Checks and the measurement

- [x] 3.1 `make lint`, `make test`, `openspec validate integration-server-shards --strict`
  and the trial archive (settings, Checks) pass (AC-6).
- [ ] 3.2 Two full CI runs of the pull request, on two commits of its branch (or the
  second by `workflow_dispatch` on the branch): every `integration` job's time from `gh run view <id> --json
  jobs`, with main's run before (50613904695 and the latest main run), as a table with run
  links in the pull request's description, plus the sum of the integration jobs for the
  record; every job at most 700 s, `ci-ok` green (AC-3, AC-4). A job over 700 s: stop and
  tell the supervisor.
- [ ] 3.3 After the merge, main's next CI run against the same bar (the integrator) (AC-5).
