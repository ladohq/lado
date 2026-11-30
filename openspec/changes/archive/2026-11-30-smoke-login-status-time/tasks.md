## 1. The smoke's limit

- [x] 1.1 By hand, before the fix: in `tests/smoke/conftest.py`'s `smoke_provider`, set
  `monkeypatch.setattr(base, "LOGIN_TIMEOUT", 0.5)` and run
  `uv run pytest -m smoke -n0 -k "login_is_read_from_its_own_command and kilo"`: it fails with
  `` `kilo auth list` timed out after 0.5 s `` (AC-2). Quote the failure in the build report;
  do not commit the probe.
- [x] 1.2 `tests/smoke/conftest.py`: `smoke_provider` sets `base.LOGIN_TIMEOUT` to 60 for every
  provider, beside `MODEL_LIST_TIMEOUT`, with a one-line comment (the users' 10 s is too tight
  for `kilo auth list` beside two other workers on a CI runner, LAD-317) (AC-1). The same
  command as 1.1 passes; quote it.
- [x] 1.3 `make test-smoke PROVIDER=kilo` and `make test-smoke PROVIDER=opencode`, each exit
  status read (not piped) (AC-3).

## 2. Docs

- [x] 2.1 `docs/testing.md`, the smoke paragraph (after the list command's 60 s): the fixture
  gives a CLI's login status command 60 s too (`base.LOGIN_TIMEOUT`), not the users' 10 s, as
  `kilo auth list` reaches the network on every call on a runner shared by three workers
  (LAD-317); a status command that never answers still fails the test with `unknown`. Check:
  read it.

## 3. Regression run

- [x] 3.1 `make lint`, `make test`, `openspec validate smoke-login-status-time --strict`, the
  trial archive; pull `origin/main` and check conflicts before the pull request; CI of the pull
  request green, `smoke macos-latest kilo` and `smoke macos-latest opencode` on their first
  attempt, the result in the pull request (AC-4).
