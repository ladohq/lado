# LAD-382 plugin-dispose-diagnostics: review report

Pull request #468 `fix/lad-382-plugin-dispose-diagnostics` → `main`. Scale: tweak. Head
reviewed: `f08aaec0`. The two `dispose` smoke tests of `tests/smoke/test_hook_waits.py`
record each step of the agent's end (the CLI's pane process, the plugin's `dispose` call
through a test-written wrapper, the hook's marks, LADO's record), keep observing up to 20 s
past the unchanged 10 s deadline, and fail with one verdict naming the first missing step;
the timings go to a JUnit report in the smoke cell's folder. At `/exit` a second Enter goes
once when the window still shows the command unsent. `tmux.kill_server` reads "server
exited unexpectedly" as a server already gone. The product plugin is untouched.

## Rounds

1. Local, precision with a widened look at `src/lado/tmux.py`, over `559977a9..f08aaec0`,
   checked against the spec: every task checked; D2 differs as the build report says
   (polling in the test's loop, no thread, same records); nothing out of scope.
   External round 1 (Claude Code GitHub Action, read `tmux.py`, `smoke_ci.py`,
   `test_hook_waits.py`, `test_tmux.py`, `test_smoke_ci.py`, `state.py`; not the docs,
   CHANGELOG.md and openspec files, read locally): no blocker, four nits.

External rounds used: 1 of 1. Result: converged; CI on `f08aaec0` green (39/39, `ci-ok`).

## Findings

- Confirmed and fixed: none needed.
- Refuted: the second Enter goes only once — the design's rule (D6, the human's choice).
- Declined, minor: the `dispose` row of the hook table in `docs/design/agents.md` still
  says `no limit` past the limit while the same row says the CLIs wait about 5 s; the
  second Enter's `send-keys` is unguarded against a CLI exiting in the same milliseconds
  (the timings are still recorded); a green test may watch up to 30 s when the pane
  process lingers (not seen: the pane ended 0.26–1.32 s after in 20 CI runs).
- Residual: the "`/exit` unsent" check was probed on OpenCode only; Kilo's input line may
  look different (diagnostic text only).

## Checks

`make lint` green; `make test` 7510 passed, 14 skipped; `tests/test_tmux.py` +
`tests/test_smoke_ci.py` 127 passed; the new `kill_server` test fails on the old code by
reading; `openspec validate plugin-dispose-diagnostics --strict` valid; trial archive with
`--skip-specs`, then `openspec validate --specs --strict` 101 passed. PR CI: 39 checks
pass, smoke on ubuntu and macOS green; the ubuntu kilo and opencode cells five green runs
each.

## Residual risk

- The smoke tests and the verdict probes were not run by the reviewer (real CLIs needed);
  CI's cells and the developer's probes stand for them.
- `make test-js`, integration and UI tests not run locally (no file of theirs changed; CI
  ran them).
