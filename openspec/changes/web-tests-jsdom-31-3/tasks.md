Every check's exit status is read, never piped into `tail` or `grep`. A drag or an upload
found broken in a browser stops the work: say so to the supervisor.

## 1. Reproduction

- [x] 1.1 In `web/`, `npm install jsdom@^31.3.0` (31.3.0 in the lock) and `npx vitest run`:
  the 10 failures of proposal.md, Why (8 `NotFoundError: No active pointer with the given
  id (0)`, 2 "Vitest cannot read the bytes of a jsdom Blob"). Quote the counts in the build
  report.

## 2. The fix

- [x] 2.1 `Splitter.test.tsx`, `ArtifactPanel.test.tsx`, `WaitingCard.test.tsx`:
  `pointerId: 1` on each separator press without one; the capture test's comment says the
  test replaces jsdom's capture to see the id (AC-2).
- [x] 2.2 `Splitter.tsx`: plain `setPointerCapture`, the comment "jsdom has none" gone
  (AC-2).
- [x] 2.3 `testSetup.ts`: the default `URL.createObjectURL` (`blob:` by a counter) and
  `URL.revokeObjectURL` (no-op) under "what jsdom lacks", naming vitest-dev/vitest#12288
  (AC-3).
- [x] 2.4 `make web` green with jsdom 31.3.0; the test count in the build report (AC-1).

## 3. Checks and Dependabot

- [x] 3.1 `uv run pytest -m ui tests/ui/test_layout.py tests/ui/test_artifacts_tab.py
  tests/ui/test_chat.py` green (AC-4).
- [x] 3.2 Findings on the way go to `BACKLOG.md` in a commit of their own. (None found.)
- [x] 3.3 `openspec validate web-tests-jsdom-31-3 --strict` and the trial archive of
  `.lado/sdlc.md`, Checks, with `--skip-specs`.
- [ ] 3.4 Once the pull request's `ci-ok` is green (AC-6), comment
  `@dependabot unignore jsdom` on #460 with `gh pr comment 460`; quote Dependabot's answer
  in the build report; if it gives none in 10 minutes, comment
  `@dependabot show jsdom ignore conditions` and quote that (AC-5).
  Not checked: both comments were posted on #460 after `ci-ok` was green, but #460 is
  closed and Dependabot answered neither (nor the original `ignore` there), so the lift is
  not confirmed; left to the human's decision.
