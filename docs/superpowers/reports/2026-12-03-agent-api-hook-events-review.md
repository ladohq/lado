# LAD-356 agent-api-hook-events: review report

Pull request #412 `feature/lad-356-agent-api-hook-events` → `main`. Scale: full, review
breadth first. Head reviewed: `69861eb7`. The change sends hook events through `lado
server` and handles each exactly once: the server keeps each event's id with its answer
for 24 hours (a repeat gets the first answer, a repeat while the first is in flight waits
within its `Lado-Wait` or gets 503, the same id of another launch is that launch's own);
an event's effects and its id commit in one transaction (G4), tmux input and the agent's
files after the commit, the MCP wait and the git fingerprint before it; `Lado-Wait` is
required on the hook routes and bounds every wait of the server; the event's time is the
server's clock minus `Lado-Age`. Schema 45 → 46. A turn's end of a turn that began before
the agent's last turn start no longer makes the agent idle, in both modes. The first
isolation test: a held hook of session A does not slow session B's hooks.

## Rounds

1. Local, breadth, `origin/main...69861eb7` (the whole pull request): spec, tests, the
   transaction and its savepoints, the registry of events in flight, the late turn's end
   rule, docs; no tmux call or subprocess under the write lock but those deferred by
   `after_commit`. No findings. External 1, Claude Code GitHub Action (17:33:53Z →
   17:36:01Z): F1-F6; read the whole of `src/`, not docs, openspec or tests (read by the
   local round).

External rounds used: 1 of 2. Result: converged.

## Findings

- Declined: F1 (minor): `_Nested` passes `COMMIT`/`ROLLBACK` through to the real
  connection without an open savepoint; no function of `state.py` does that today
  without its own `BEGIN IMMEDIATE`, a latent risk.
- Declined: F2 (minor): a failure outside the inner `try` (a lock timeout on `BEGIN
  IMMEDIATE`, a failed `COMMIT`, an error in `prepare`) answers 200 with a null answer and
  keeps no id, so the client does not retry; not a regression against `main`, as the
  spec says (nothing committed), logged in the error journal. A 503 with a client retry
  is a protocol change left to the human.
- Declined: F3 (minor): `prepare` checks `_not_ready` on the agent's row read before the
  MCP wait; `handle` checks again on a fresh row, the window is negligible.
- Refuted: F4 (an event `parse_event` cannot read applies nothing, a repeat does the same
  nothing), F5 (hooks the CLI waits for cannot be overtaken by the turn they start), F6
  (messages left `sent` after a tmux error are typed again by the sweep).

Metrics: 1 local round, 1 external, 0 substitute; confirmed locally 0, externally 3 (all
minor); refuted locally 0, externally 3; 0 findings in code changed by the developer's
clean-up.

## Checks at `69861eb7`

- CI: `ci-ok` pass; the pull request `CLEAN`.
- `make lint`: green; `make test`: 6723 passed, 14 skipped;
  `tests/integration/test_hook_events_server.py`, `test_update_process.py`: 18 passed.
- `openspec validate agent-api-hook-events --strict` valid; `openspec validate --specs
  --strict` and the trial archive: 99 passed.
- Live: `make test-live-local` of all 4 CLIs passed on `4f651582` (the developer); `src/`
  unchanged since.
- Manual check on `69861eb7`, both modes: the human's Mac with Claude Code, all 8 steps
  passed, hook median of the branch −7 % (default) and −11 % (server) against `main`;
  Linux `lado-check` with Kilo (steps 1-8) and OpenCode (steps 3-4), passed, the branch no
  slower than `main`.

## Not checked

- A late turn's end was not caught on the real CLIs, in the manual checks either; it
  rests on unit and integration tests.
- The mutation checks (the second connection guard, G4, isolation, the stored answer)
  rest on the developer's report.
- `make test-integration` as a whole, smoke and container: CI only (green).
