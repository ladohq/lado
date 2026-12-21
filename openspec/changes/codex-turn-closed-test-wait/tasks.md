The smoke needs the real Codex at its pin: it runs in CI's cells (macOS only there), not
locally. Each check's exit status is read, never piped into `tail` or `grep`.

## 1. The wait

- [x] 1.1 `tests/real_clis.py`: `codex_turn_closed(session, agent) -> bool`, reading the newest
  journal of the agent's Codex home (`codex._newest_journal(base.config_dir(agent))`), whole
  lines only, `event_msg` payloads `task_started` / `task_complete`; true when the last of them
  is `task_complete`, false without a journal or such an event. A docstring with the cause
  (Codex runs Stop before it closes the turn; input typed between is swallowed) (AC-1).
- [x] 1.2 Unit tests of `codex_turn_closed` in `tests/test_real_clis.py`: the five cases of AC-2, journals written under a temp Codex home
  (AC-2).
- [x] 1.3 `tests/smoke/test_hook_waits.py`, `codex_tools_turn`: after `wait_for(idle("codex"),
  ...)`, `wait_for(lambda: codex_turn_closed(SESSION, "supervisor"), "Codex to close the first
  turn", 30)`, with a comment (AC-1, AC-3).
- [x] 1.4 `tests/smoke/test_smoke.py`, `codex_session`: the same wait after "the first turn's
  end" (AC-1, AC-3).

## 2. Findings and checks

- [x] 2.1 Findings on the way go to `BACKLOG.md` in a commit of their own (P0-P3, `Size:`,
  `Why here:`, Found: date and branch). None found.
- [x] 2.2 `make lint`, `make test` green; `uv run pytest -m smoke --collect-only
  tests/smoke/test_hook_waits.py tests/smoke/test_smoke.py` collects (AC-4).
- [x] 2.3 `openspec validate codex-turn-closed-test-wait --strict` and the trial archive of
  `.lado/sdlc.md`, Checks, with `--skip-specs`.
- [ ] 2.4 CI's Codex smoke cells (ubuntu-latest, macos-latest) green, `ci-ok` green; the pull
  request's description gives the cause as in proposal.md, Why (AC-4).
