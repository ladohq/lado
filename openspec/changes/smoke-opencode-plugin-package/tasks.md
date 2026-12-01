## 1. The smoke's package

- [x] 1.1 By hand, before the fix: run
  `uv run pytest -m smoke -n0 -k "opencode and test_a_session_starts_takes_messages_and_stops"`
  and note from the failed or kept evidence, or from `lado-log.txt` / the test's output, the
  time from `spawned` to the supervisor's first sign (about a minute here) (AC-2). Quote it in
  the build report.
- [x] 1.2 `tests/smoke/conftest.py`: a session-scoped fixture (`tmp_path_factory`) reads the
  installed OpenCode's version (`opencode --version`), runs
  `npm install --no-audit --no-fund @opencode-ai/plugin@<version>` in a folder of its own with
  `npm_config_cache` inside its temporary folder, and fails (`pytest.fail`) with npm's output
  when npm exits non-zero (AC-3). `smoke_provider`, for `opencode` only, copies the folder's
  `package.json`, `package-lock.json` and `node_modules` into `<home>/.config/opencode`
  beside the `opencode.json` it writes, with a comment naming why (LAD-343) (AC-1). The
  command of 1.1 passes; quote the time to the first sign (AC-2).
- [x] 1.3 `make test-smoke PROVIDER=opencode` and
  `uv run pytest -m smoke -n 3 --dist worksteal -v -k opencode`, each exit status read (not
  piped) (AC-4).

## 2. Docs and backlog

- [x] 2.1 `src/lado/providers/opencode.py`: the comment over `NPM_SWITCHES` adds the online
  cost measured in LAD-343 (about 60 s to the first screen in a fresh home, mostly CPU after
  the downloads; 2 s once the package is in the folder). Comment only. Check: read it.
- [x] 2.2 `docs/testing.md`, the smoke paragraph (after the login status's 60 s): the fixture
  gives OpenCode's config folder `@opencode-ai/plugin` of the installed version ahead, made by
  plain npm once per worker, as OpenCode 1.18.35 otherwise installs it at every first start in
  a fresh home for about a minute, three tests at once on a runner (LAD-343); the first start
  in a fresh home stays covered only by the live tests. Check: read it.
- [x] 2.3 `BACKLOG.md`, in a commit of its own: an entry (P2, `Size:`, `Why here:`, `Found:`
  2026-12-01, the branch, LAD-343): the first OpenCode agent on a machine takes about a minute
  and is shown `blocked` ("no sign 45 s") while OpenCode installs `@opencode-ai/plugin` into
  the user's config folder; the measurements of the proposal; the options left (LADO prepares
  the package, a longer first wait or another status) with the principle option one touches.

## 3. Regression run

- [x] 3.1 `make lint`, `make test`, `openspec validate smoke-opencode-plugin-package --strict`,
  the trial archive; pull `origin/main` and check conflicts before the pull request; CI of the
  pull request green, `smoke ubuntu-latest opencode` and `smoke macos-latest opencode` on their
  first attempt, `ci-ok` green, the result in the pull request (AC-5).
