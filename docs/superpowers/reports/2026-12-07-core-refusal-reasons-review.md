# LAD-366 core-refusal-reasons: review report

Pull request #422 `hotfix/lad-366-core-refusal-reasons` → `main`. Scale: hotfix, review
depth precision (round 1 widened to breadth: the change touches message delivery and the
error handler of every server route). Head reviewed: `80256134`. The UI server answers a
refusal of the core (`runtime.REFUSALS`: `LadoError`, `ArtifactError`, `KitError`,
`TmuxMissing`) 400 with its reason and notes from one handler and journals nothing; a
message to an agent whose window is closed in a running session is refused with a sentence
naming the agent, for the human and for an agent's `send_message`; the change feed keeps
only a missing tmux out of the journal.

## Rounds

1. Local, breadth, `origin/main(28004326)...983cc740`; external 1 (Claude Code GitHub
   Action, request 7476785022, answer 7476792342): E1-E6.
2. Local, precision, `983cc740..b0a62cf7` (the feed's `quiet`, after the human's manual
   check on macOS at `merge_ok`): R2-1.
3. Local, precision, `b0a62cf7..80256134`: no new findings; CI run 47803575861 green.

External rounds used: 1 of 1; the changes of rounds 2 and 3 were read by the local rounds
only. Result: converged.

## Findings

- Fixed: R2-1 (minor): the feed kept every class of `runtime.REFUSALS` out of the journal
  though only `TmuxMissing` was found there; now `quiet=(tmux.TmuxMissing,)`, and a
  `LadoError` or plain `TmuxError` of a pass is journaled as `server:feed` (`80256134`,
  `tests/test_feed.py::test_another_error_in_a_pass_is_journaled[lado-error]`, red at
  `b0a62cf7`).
- Fixed outside the review: the manual check on macOS found the feed journaling
  `TmuxMissing` as `server:feed` during a failed start (`56d3653f`).
- Refuted: E1 (every refusal of a route is a 400 without a journal line: the spec's rule,
  D3), E2 (a websocket route's refusal: Starlette denies the handshake, `terminal.open`
  turns its own refusals into `NoTerminal`), E3 (streamed answers: as on main), E4 (a
  respawn race: no such path; a stopped session is refused earlier with `CUT_OFF`), E5
  (`deliver_request` and the lead's closed window: the request stays queued for the window
  check), E6 (`runs._arrived` wraps the sentence: it wrapped tmux's raw words before).

## Checks at `80256134`

- `make lint`: clean. `make test`: 7022 passed, 14 skipped.
- `openspec validate core-refusal-reasons --strict`, `openspec validate --specs --strict`
  and the trial archive: green.
- Integration (round 1): `test_human_messages.py`, `test_core_refusals.py`, 15 passed in
  each Agent API mode.
- CI run 47803575861: green on the first attempt.
- Manual: lado-check (Kilo, OpenCode, both modes) parts A and B at `983cc740`, part A at
  `80256134` with an empty journal; macOS (the human, Claude Code, both modes) parts A and B
  at `983cc740`, part A at `80256134`: 6 of 6 starts, no journal. Live: 4 of 4 CLIs at
  round 1.

## Residual risk

- `make test-ui` and `make check` not run locally: no `web/` change; CI green.
- The feed's race does not reproduce in the container; only the unit test covers it.
- A live CLI's window was closed with `kill -9`, not `kill-window`: the CLI runs its own
  session-end hook on `kill-window`.
- The changes of rounds 2 and 3 were not seen by the external reviewer (cap 1 of 1).
- Found on the way, in BACKLOG.md: `lado server` does not start without tmux; the feed while
  tmux is gone from a running server (P2); the session loop journals a repeated typing into
  a closed window; Claude Code's trust is written before the tmux check. A smoke flake
  (kilo, the plugin's dispose test) passed on a rerun.
