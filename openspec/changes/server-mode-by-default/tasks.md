## 1. The red tests

- [x] 1.1 On main's code: unit tests of the launch environment without the variable
  (`server`, with the address and the queue), of `inprocess` written out, of the record of a
  start without the variable, of the update to a release before the default (D4), of
  doctor with no server and no session (D6), of `lado server stop`'s text (D7); an
  integration test of a session started without the variable (its passes in the server,
  no `lado loop`). Check: the commands and the red output in the build report and the pull
  request, or `xfail(strict=True)` committed first.
- [x] 1.2 The time of a hook and of a simple tool call on main with
  `LADO_AGENT_API=server` (median of 20, D11). Check: the medians in the build report.

## 2. The default

- [x] 2.1 The launch mode in one function, `server` when unset, used by every reader of a
  start's mode (D1); the client's own fallback kept. Check: the unit tests of 1.1 green.
- [x] 2.2 Every launch writes its mode, `inprocess` too (D2), and the session records the
  launch mode (D3). Check: unit and integration tests of 1.1 green.
- [x] 2.3 The rollback to a release before the default resumes `inprocess` unless the
  updater sets the variable; the plan's lines and the printed command follow (D4). Check:
  its unit tests green.
- [x] 2.4 `lado doctor`'s check (D6) and `lado server stop`'s text (D7). Check: their unit
  tests green.

## 3. Tests and CI

- [x] 3.1 `tests/conftest.py` pins `inprocess` for unit tests; `--agent-api` defaults to
  `server`; the `inprocess` run sets the variable; Makefile and ci.yml comments (D8).
  Check: `make test`, `make test-integration`, `make test-integration AGENT_API=inprocess`
  green, the isolation test (a stuck session A does not slow B) green.

## 4. Docs

- [x] 4.1 docs/install.md, docs/cli.md, docs/design/agent-api.md, docs/design/agents.md,
  docs/design/modules.md, the docstrings touched (D10). Check: each true to the code; no
  step numbers or links to the epic's files.
- [x] 4.2 CHANGELOG.md under 0.52.0 (unreleased): the line the human chose, the "With
  `LADO_AGENT_API=server`" clauses rewritten (D10). Check: docs/release.md's rules for items.

## 5. End to end

- [x] 5.1 `make lint`, `make test`, both integration runs, the UI tests touched,
  `openspec validate server-mode-by-default --strict` and the trial archive. Check: the
  numbers in the build report.
- [x] 5.2 The time of a hook and of a simple tool call on the branch's default, the same
  way as 1.2 (D11). Check: within 10 % of main's.
- [x] 5.3 The live run of the four CLIs on the default (D11). Check: the results and the
  cost in the build report. (Kilo, OpenCode and Codex green; Claude Code's two runs, a
  harness teardown fixed and then a model's misspelt answer, are in the pull request.)
- [ ] 5.4 The manual checklist in the pull request, run by the developer word for word on
  Linux in LADO's container on a real agent before review; then the lead's run on the
  Linux check host, its fixes, the human's Mac, the Docker image (D11). Check: each run's
  result in the pull request. (Open: the developer's run is done; the lead's, the
  human's Mac and the Docker image come after the review, run by others.)
- [ ] 5.5 CI green (`ci-ok`). (Open until the pull request's CI ends.)
