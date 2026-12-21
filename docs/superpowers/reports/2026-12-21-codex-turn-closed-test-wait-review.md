# LAD-430 codex-turn-closed-test-wait: review report

Pull request #477 `fix/lad-430-codex-turn-closed-wait` → `main`. Scale: tweak. Head
reviewed: `6333b390`. Test-only: the Codex smoke helpers (`test_hook_waits.codex_tools_turn`,
`test_smoke.codex_session`) wait until Codex's own journal shows the turn closed
(`task_complete` after the last `task_started`, helper `real_clis.codex_turn_closed`)
before they type. Cause, from CI run 50811748975: Codex 0.162.0 runs its Stop hook before
it closes the turn, LADO marks the agent idle during that hook, and a prompt typed in that
window is swallowed by the ending turn. LADO's own delivery has the same window; it is a
task of its own, LAD-431. Nothing in `src/` changed.

## Rounds

1. Local, precision over `origin/main..6333b390`: `tests/real_clis.py`,
   `tests/test_real_clis.py`, `codex_tools_turn` and its callers, `codex_session` and its
   callers, read against the reused `codex._newest_journal`, `_whole_lines` and
   `base.config_path`; the spec check against proposal and tasks. No findings. External
   round 1 (Claude Code GitHub Action, read every risky file, not the openspec files): F1.

External rounds used: 1 of 1. Result: converged; CI on `6333b390` green (38 checks,
`ci-ok`, `smoke macos-latest codex` and `smoke ubuntu-latest codex`).

## Findings

- Confirmed, declined:
  - F1 (minor): `codex_turn_closed` raises on a non-JSON line or an `event_msg` without
    `payload`, where `codex._last_error` skips such lines. By design: a journal format
    change of a new Codex pin should fail at once with a traceback, not as a 30 s timeout
    that looks like the flake; whole-line reading already keeps half-written lines out.
- Refuted: none.

## Checks

By the reviewer on `6333b390`: `uv run pytest -n0 tests/test_real_clis.py` 13 passed;
`make lint` green; `openspec validate codex-turn-closed-test-wait --strict` green, and the
trial archive with `--skip-specs` then `openspec validate --specs --strict` green. The full
`make test` by the developer (7531 passed, 14 skipped) and CI's unit jobs. The smoke runs
only in CI (real Codex at its pin).

## Residual risk

- One green macOS Codex smoke run cannot prove a rare flake gone; later main runs will
  show it.
- Not checked: whether Codex's TUI could still drop input after `task_complete`; nothing
  in the evidence suggests it.
- LADO's own delivery race into a Codex agent inside that window stays open as LAD-431.
