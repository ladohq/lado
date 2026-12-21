## 1. Red first

- [x] 1.1 Integration test with "fake-codex" (`tests/integration/`, marker `integration`):
  "fake-codex" takes `turn_open` from `codex.CodexProvider` (`fake_provider.py`, as
  `failed_turn`); the supervisor idle after a turn; the test writes the turn's
  `task_started` to its journal (as `test_codex_model_server.journal` does), sends a
  message; after more than two loop passes the fake agent's inputs are unchanged and the
  message is pending; the test appends `task_complete`; the message is typed once (one
  input with its line) and `delivered`. Check: red on `main`'s code (typed at once); command
  and output in the build report.

## 2. The provider fact

- [x] 2.1 `providers/base.py`: `Provider.turn_open(agent) -> bool`, False, docstring: the
  CLI still holds its latest turn open though its turn-end hook ran. Check: unit test that
  the default is False.
- [x] 2.2 `providers/codex.py`: `CodexProvider.turn_open` per design D2 (newest journal,
  read backwards in 64 KiB reads to the last turn event, whole lines, last of `task_started` / `task_complete` /
  `turn_aborted`; fails open). Check: the unit tests of D6 in `tests/test_codex.py`.
- [x] 2.3 By hand on Codex 0.162.0: an Esc in a turn writes `turn_aborted` (or
  `task_complete`) after its `task_started`. Check: the journal's lines in the build report.

## 3. The check in the hand-over

- [x] 3.1 `runtime.hand_over`, channel `typed`: per design D3 and D5 (cheap pending check
  first, `become` still set, backstop `HOOK_OUTPUT_WAIT` after `seen_at` with one
  `hooks.log` line). Check: the unit tests of D6 for `hand_over`; 1.1 green.

## 4. Docs and the regression run

- [x] 4.1 `docs/design/agents.md`: the hand-over paragraph (a typed hand-over waits while
  the provider says the turn is open, the sweep types it in, the backstop); Hook events by
  CLI, Codex CLI, the `Stop` row: Codex writes `task_complete` after the hook's process
  exits, input typed meanwhile is lost, so LADO holds it (with the source: the evidence of
  LAD-430 and the new test); `docs/design/modules.md` if its `providers/codex.py` or
  `runtime.py` line needs it; CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: a message
  to a Codex agent that arrives just as it ends its turn is no longer lost with the agent
  stuck busy. Check: read against the code.
- [x] 4.2 The regression run: `make lint`, `make test`, `uv run pytest -m integration -n auto`
  on the new test file, `tests/integration/test_codex_model_server.py`,
  `tests/integration/test_session_loop.py`, `tests/integration/test_mid_turn_messages.py`,
  `tests/integration/test_hook_events_server.py`; `openspec validate
  codex-input-after-turn-close --strict` and the trial archive. Check: the numbers in the
  build report.
