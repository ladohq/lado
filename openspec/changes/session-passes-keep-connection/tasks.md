## 1. The red test

- [x] 1.1 The regression test of D7 (20 passes without events open at most one connection)
  on `main`'s code. Check: the command and the red output in the build report and the pull
  request, or `xfail(strict=True)` committed first.
- [x] 1.2 The CPU at rest on `main` in LADO's container (D8), before any change of code.
  Check: the medians for 0, 1 and 5 sessions in the build report.

## 2. The fix

- [x] 2.1 The kept connection of `state` (D1, D3, D4, D5). Check: the unit tests of the
  rules in D7.
- [x] 2.2 `loop.passes` and `Keeper.run` keep it (D2). Check: the regression test of 1.1
  green; the keeper's unit test.

## 3. Docs

- [x] 3.1 docs/design/agent-api.md (the server's CPU at rest, The numbers, measured),
  docs/design/agents.md (the session loop's connection), docs/design/modules.md where it
  describes `state`, the docstrings of `state`, `loop` and `server/run`, CHANGELOG.md under
  0.52.0 Fixed. Check: `make lint`; each doc true to the code.

## 4. End to end

- [x] 4.1 `make test`, `make test-integration` and `make test-integration AGENT_API=server`
  (the isolation test green), `openspec validate session-passes-keep-connection --strict`
  and the trial archive. Check: the numbers in the build report.
- [x] 4.2 The CPU at rest on the branch in LADO's container, the same way and on the same
  disk as 1.2 (D8). Check: the medians in the build report against the bar.
- [x] 4.3 A message to an idle agent is typed within the interval as on `main`: its delay
  from the send to the typing, median of 20, on `main` and the branch; over 1 s later stops
  the build for the human. Check: the numbers in the build report.
- [ ] 4.4 CI green (`ci-ok`).
- [ ] 4.5 The manual checklist in the pull request from the start, run word for word by
  the developer in LADO's container on a real agent before the review; then on the slower
  Linux machine (Kilo, OpenCode), the checklist corrected, then the human on macOS (Claude
  Code, `--model haiku`, the CLI's version printed at the start, between passes and at the
  end). Each, in `server` mode: the CPU at rest with 0, 1 and 5 sessions on `main` and on
  the branch (D8); a message to an idle agent delivered and the agent's turn seen in `lado
  log` (busy, the answer, idle; `idle after 0 s` of the wait function is normal for a fast
  turn); the `hooks.log` lines of the window printed; `cat errors.jsonl` whole. The default
  mode as before. Check: the reports of the three machines.
  Not yet: run in LADO's container on Kilo and corrected (the pull request); the slower
  Linux machine's and the Mac's runs come after the review, by the lead and the human.
