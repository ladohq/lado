# LAD-350 cli-hook-wait-facts: review report

Pull request #408 `fix/lad-350-cli-hook-wait-facts` → `main`. Scale: tweak, review
precision. Head reviewed: `9d7678e9`. The change checks on the real CLIs what each does when
a hook or plugin handler runs long: Claude Code and Codex past a hook's limit, whether Kilo
and OpenCode wait for the plugin's `chat.message` and `event` handlers, and whether they run
`dispose` at their exit. New smoke tests in `tests/smoke/test_hook_waits.py`, the facts in
the table "Hook events by CLI" of `docs/design/agents.md`, `docs/testing.md`. `src/lado/`
is unchanged; no spec delta.

## Rounds

1. Local, precision, `origin/main...b8f7b313`, against the change's spec: 1 important,
   3 minor. No external round requested.
2. Local, precision, `b8f7b313..0a8f699a`, and external 1, Claude Code GitHub Action
   (request comment 7360755841, answer 7360764216, 51 s). The external reviewer did not
   read `openspec/changes/*`; they were checked locally. 0 blocker, 0 important; 6 minor
   (F5 local, F6–F10 external), 1 refuted.
3. Local, precision, `0a8f699a..9d7678e9`: F5–F10 closed, no new findings.

External rounds used: 1 of 1. Result: converged.

## Findings

- F1 (important), fixed in `0a8f699a`: `design.md` (D1, D2, D8, D9) and `tasks.md` 1.1
  disagreed with the code (the wrapper of every hook, LADO's limits for `Interrupt` and
  `SessionEnd`, `.mcp.json`).
- F2 (minor), fixed in `0a8f699a`: `chat.message` was said to be awaited "however long it
  runs"; only 15 s were seen.
- F3 (minor), fixed in `0a8f699a`: `chat_requests -> list[float]`.
- F4 (minor), fixed in `0a8f699a`: an ambiguous "no row's hook outlived its limit" in the
  Codex section.
- F5 (minor): the pull request's description still said "wait for `chat.message` with no
  limit"; the description was updated.
- F6 (minor), fixed in `9d7678e9`: the `SessionEnd` test's window of 1.0–4.5 s did not
  guard the bound under 2 s its finding stands on; it now holds 1.0–1.9 s, and the row says
  so.
- F7 (minor, not verifiable), fixed in `9d7678e9`: `_marks` could fail on a half-written
  log line; it counts only lines of four fields.
- F8 (minor), fixed in `9d7678e9`: fixed `nth` of `UserPromptSubmit` in the `StopFailure`
  and `Interrupt` tests; the index is counted from the starts before the input.
- F9 (minor), fixed in `9d7678e9`: no baseline of requests in the `chat.message` test.
- F10 (minor), fixed in `9d7678e9`: a line in the Notes of `agents.md` over the width.
- Refuted: F11, "`_watch_pid` or `wait_for` swallow an error silently":
  `killed_at_the_limit` prints its evidence through `observed` before the asserts.
- Declined: nothing. Found on the way: nothing.

Metrics: 3 local rounds, 1 external, 0 substitute; local findings 5 confirmed, 0 refuted;
external 5 confirmed (one of them, F7, not verifiable), 1 refuted; 0 findings in code
changed by the developer's clean-up.

## Checks at `9d7678e9`

- `make lint`: exit 0
- `openspec validate cli-hook-wait-facts --strict`: valid
- trial archive `--skip-specs`, then `openspec validate --specs --strict`: 99 passed
- CI: 27/27 pass, `ci-ok` pass, the eight smoke cells (Linux and macOS × four CLIs)
  included; `mergeStateStatus` CLEAN
- `make test-live-local` of the four CLIs (developer, at `977da650`): 4/4, about $0.117

## Not checked, residual risk

- The reviewer ran neither the smoke, the unit tests nor live: CI ran the first two; live
  ran by the developer.
- Codex's race of the shell result against a slow `PostToolUse` is printed, not asserted.
- Claude Code's `SessionEnd` at `/clear` and `/resume`, and its default path of 600 s, are
  taken from the binary of 2.1.295, not shown by a test.
- Whether Kilo and OpenCode have a limit of their own on `chat.message` beyond 15 s is not
  checked; the documents say so.
- The tests lean on timings; the `SessionEnd` window of 1.0–1.9 s may flake on a slow
  runner (not seen in CI yet).
- The external reviewer is of the same model family and did not read the openspec files.

## For the next steps

Two findings against the Agent API's design are in the Notes of `docs/design/agents.md`:
Claude Code's `SessionEnd` gets about 1.5 s against the 600 s `hook_limit` gives, and a
turn's end may arrive after the next turn's start.
