A probe is a temporary edit, never committed. Smoke tests need the real CLIs: run them where Kilo
and OpenCode are installed at their pins (`scripts/smoke_ci.py` PINS) or rely on CI's cells, and
say which in the build report.

## 1. tmux

- [x] 1.1 `src/lado/tmux.py`: `kill_server` lets `SERVER_ENDED` pass like "no server running"
  (D7), docstring updated. `tests/test_tmux.py`: that message returns quietly; another
  `TmuxError` still raises (AC-6). `make test`.

## 2. The smoke's records

- [x] 2.1 `tests/smoke/test_hook_waits.py`: the wrapper plugin written into `tmp_path` and
  `OpenCodeFamily.plugin` patched to it for the two `dispose` tests (D1); its marks file read by a
  helper like `SlowHooks._marks` (whole lines only).
- [x] 2.2 The CLI's processes taken at the agent's idle and watched (D2): polled every 50 ms in
  the test's one observation loop rather than a thread of their own, until the CLI's end too.
- [x] 2.3 `ended_by`: the deadline unchanged, observation up to `LATE_WAIT` after it, one verdict
  per failure and the timings printed (D3, D4); `record_property("dispose_timings", ...)` in
  `finally` (D5) (AC-1, AC-2, AC-3).
- [x] 2.4 The second Enter at `/exit` on the seen cause (D6, AC-5).
- [x] 2.5 Probes for each verdict (AC-2): no `/exit` sent; a wrapper whose `dispose` does not call
  the real one; one that never runs the hook; the `dispose` hook sleeping past the deadline
  (`slow_hooks.slow["dispose"]`). Quote each failure message in the build report.

## 3. CI

- [x] 3.1 `scripts/smoke_ci.py run`: `--junitxml <out>/smoke-<provider>.xml` (D5);
  `tests/test_smoke_ci.py` covers it (AC-4). `make test`.

## 4. Docs

- [x] 4.1 docs/design/agents.md, row `dispose` and its note: the lost Enter at OpenCode's
  `/exit`, what the tests record now. docs/testing.md, the hook waits' paragraph: the wrapper, the
  process watch, the verdicts, the JUnit timings.
- [x] 4.2 CHANGELOG.md, 0.52.0 (unreleased), Fixed: `lado uninstall` no longer fails when LADO's
  tmux server is ending by itself.

## 5. Data and checks

- [ ] 5.1 `make lint`, `make test`; push; CI green (`ci-ok`, smoke included).
- [ ] 5.2 Rerun the ubuntu kilo and opencode smoke jobs until each has five green runs (AC-7);
  collect `dispose_timings` from the uploaded JUnit reports; give the spread per CLI and test in
  the build report and apply D8 (a "slow" verdict changes `DISPOSE_WAIT`; a "never called" one
  becomes a proposed task).
