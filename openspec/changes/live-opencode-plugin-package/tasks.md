## 1. One fixture for the smoke and the live tests

- [ ] 1.1 `tests/real_clis.py`: move the session-scoped fixture `opencode_plugin_package` from
  `tests/smoke/conftest.py` unchanged (docstring, npm cache in its temp folder, `pytest.fail`
  with npm's output), and add a helper that copies its `package.json`, `package-lock.json`
  and `node_modules` (symlinks kept) into a given OpenCode config folder.
  `tests/smoke/conftest.py` imports the fixture (`# noqa: F401 (a fixture)`, as `isolated`)
  and calls the helper in place of its own copy, its comment kept (AC-2). Check:
  `make test-smoke PROVIDER=opencode`, exit status read (not piped).
- [ ] 1.2 `tests/live/conftest.py`: imports the fixture the same way; `live_provider`, for
  `opencode` only, after `real_clis.own_home`, makes `<home>/.config/opencode` and gives it
  the package through the helper, with a comment naming why (LAD-346) (AC-1, AC-3). Check:
  `uv run pytest -m live -n0 -k opencode --collect-only` collects the 5 tests.

## 2. Docs and backlog

- [ ] 2.1 `docs/testing.md`: in the live paragraph on each CLI's own home, the OpenCode
  config folder gets `@opencode-ai/plugin` ahead from the smoke's fixture (LAD-346); in the
  smoke paragraph, "That first start stays covered only by the live tests" becomes: no test
  meets that first start, task LAD-347 holds it. Check: read it.
- [ ] 2.2 `BACKLOG.md`, in a commit of its own: remove the P2 entry "The first OpenCode agent
  on a machine is `blocked` for a minute while OpenCode installs its plugin package", now
  tracker task LAD-347. Check: `grep -n "opencode-ai/plugin" BACKLOG.md` finds nothing.

## 3. Regression run

- [ ] 3.1 `make lint`, `make test`, `openspec validate live-opencode-plugin-package --strict`
  and the trial archive, each exit status read (AC-5).
- [ ] 3.2 `make test-live-local PROVIDER=opencode` on the branch (paid, OpenRouter; the task
  asks for it): 5 passed, no skip; quote its report (result, time, cost) in the build report
  (AC-4).
- [ ] 3.3 Pull `origin/main` and check conflicts before the pull request; CI of the pull
  request green, `ci-ok` green (AC-5).
