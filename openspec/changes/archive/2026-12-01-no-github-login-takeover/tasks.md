## 1. Red first

- [x] 1.1 Integration test in `tests/integration/test_github_entry.py` (D5, D6), written
  before the code and seen red on main: a real `lado server` on a new `LADO_HOME` with
  `GH_TOKEN` in its environment, `GH_TOKEN` in its outside folder and a stub `gh` logged in;
  after ready: no github.com in `lado git-server list`, no token under `git-servers/`, no
  GitHub line in server.log (AC-1). Check: `uv run pytest -m integration -n0
  tests/integration/test_github_entry.py -k fresh`, red, recorded in the build report.
- [x] 1.2 Unit tests, red on main: `runtime.agent_layers` with a stub `gh` logged in saves no
  github.com (AC-2); the server's background thread calls the resume only (AC-1); a fresh
  lado.db has no `github_takeover` and schema 44 → 45 drops it, keeping github.com and its
  token (AC-4); doctor prints no `GitHub login:` line and the `gh` line's hint while
  github.com is not saved (AC-5). Check: `uv run pytest -n0 <files>`, red.

## 2. Remove the takeover

- [x] 2.1 D1: delete `run` and its callers in `cli.py`, `server/run.py`, `runtime.py`; D2:
  move doctor's helpers into `doctor.py`, remove `src/lado/github_takeover.py`. Check: 1.1
  and 1.2's AC-1, AC-2 green; `make lint`.
- [x] 2.2 D3: schema 45, `MIGRATIONS[44]`, no table in a new lado.db, the state functions
  gone; `tests/agent_helpers.schema_before`/`previous_schema` undo step 44. Check: 1.2's
  AC-4 green; `tests/test_state.py`.
- [x] 2.3 D4: doctor's GitHub lines. Check: 1.2's AC-5 green; `tests/test_doctor.py`.

## 3. Tests that relied on the takeover

- [x] 3.1 D5: `tests/conftest.py` (`_no_gh_login` on doctor's lookup, `real_gh_token`
  removed, the comment), `tests/test_github_takeover.py` removed, `tests/test_state.py`,
  `tests/test_doctor.py`, `tests/test_server_container.py`; the integration file renamed to
  `test_github_entry.py`, github.com saved by `lado git-server add` in its kept scenarios
  (AC-3); `tests/integration/test_update_process.py` (a schema-44 database with a takeover
  record and github.com migrates and keeps it, AC-3, AC-4);
  `tests/container/test_access.py` without the wait for the record. Check: `make test`;
  `uv run pytest -m integration -n auto tests/integration/test_github_entry.py
  tests/integration/test_update_process.py`; the container cell in CI.

- [x] 3.2 Found in CI (the supervisor's decision, #9631): the container's server start made
  lado.db only through the takeover; the container spec's "A new container" scenario now
  runs `lado ls` before `stat` (a MODIFIED delta of capability container), and so does
  `tests/container/test_image.py`. Check: the container cells in CI.

## 4. Documents

- [x] 4.1 docs/cli.md (the takeover's paragraph, doctor's GitHub lines, `lado git-server
  add`'s schema note), docs/install.md (the Docker upgrade paragraph: from before 0.48.0 add
  github.com in Settings → Git servers; the rollback paragraph), docs/design/modules.md,
  docs/design/ui.md (the github.com row's paragraph), docs/testing.md (the isolation
  paragraph), AGENTS.md's layout line. Check: `grep -rn -i "takeover\|took your GitHub"
  docs/cli.md docs/install.md docs/design docs/testing.md AGENTS.md src/` finds only the
  migration's history.
- [x] 4.2 CHANGELOG.md: the heading `## 0.49.1 (unreleased)` becomes `## 0.50.0
  (unreleased)` (a schema migration); under `### Changed`: "**LADO no longer copies your
  GitHub login.** A new LADO folder gets no github.com git server on its own: add it in
  Settings → Git servers. A github.com taken over before stays." Check: docs/release.md's
  rules.
- [x] 4.3 `openspec validate no-github-login-takeover --strict`, the trial archive in a
  copy, `openspec validate --specs --strict`; grep `openspec/specs/` for "takeover" outside
  the removed requirements. Check: all green.
