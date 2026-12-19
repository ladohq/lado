## 1. The red tests

- [ ] 1.1 On main's code: the unit tests of the hint (D1), the integration test of the
  start line's order (D2), the update's mode and order (D3), and the update's label (D5).
  Check: the commands and the red output in the build report and the pull request, or
  `xfail(strict=True)` committed first.
- [ ] 1.2 The cold start on main in LADO's container (D6), before any change of code.
  Check: the medians in the build report.

## 2. The fixes

- [ ] 2.1 The hint of `lado server` over a running server (D1). Check: its unit tests and
  integration test green.
- [ ] 2.2 The start line before the warnings (D2). Check: the integration test of 1.1
  green.
- [ ] 2.3 Each session's recorded mode at the update, the server first when one recorded
  `server` (D3), and the mode in `resume_command` (D4). Check: the unit and integration
  tests of D7 green.
- [ ] 2.4 The label `started by update` (D5). Check: its unit tests and integration test
  green.

## 3. Docs

- [ ] 3.1 docs/cli.md (`lado server` over a running server, `lado update`'s resume mode,
  `server.log`'s labels), docs/design/agent-api.md (The numbers, measured: the cold
  start), docs/design/modules.md where it describes these modules, the docstrings touched.
  Check: each doc true to the code.
- [ ] 3.2 CHANGELOG.md under 0.52.0 (unreleased) `### Fixed`: the blank line inside it
  removed; one line each for the hint, the update's mode with the printed command, and the
  label with the start line's order. Check: `make lint`; docs/release.md's rules for items.

## 4. End to end

- [ ] 4.1 `make lint`, `make test`, `make test-integration` and
  `make test-integration AGENT_API=server` (the isolation test green),
  `openspec validate server-hints-and-resume-mode --strict` and the trial archive.
  Check: the numbers in the build report.
- [ ] 4.2 The cold start on the branch in LADO's container, the same way as 1.2 (D6).
  Check: the medians against main's, within 10 %.
- [ ] 4.3 CI green (`ci-ok`).
- [ ] 4.4 The manual checklist in the pull request from the start, following the brief's
  standing rules (macOS zsh and Linux bash, a real agent, isolation, clean-up, CLI
  versions). The developer runs it word for word in LADO's container before the review;
  then the lead on the slower Linux machine (Kilo, OpenCode), the checklist corrected,
  then the human on macOS (Claude Code, `--model haiku`). Each run checks: the hint of
  `lado server` over a running server, with and without a `server`-mode session; the order
  of `server.log`'s lines after `lado ui --host 0.0.0.0`; `lado update` of a trial install
  with sessions running in both modes (the label in `server.log`, each resumed session's
  mode in `lado.db`, no `lado loop` for the `server` one); the cold start (a hook starts
  the server, its event arrives, `hooks.log`'s lines, the medians main and branch); and
  `cat errors.jsonl` whole. In the default mode, as before. Check: each run's result in
  the pull request.
