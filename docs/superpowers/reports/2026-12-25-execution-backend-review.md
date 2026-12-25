# LAD-438 execution-backend: review report

Pull request #496 `feature/lad-438-execution-backend` → `main`. Scale: full.
Head reviewed: `0753c062`. Every action LADO takes on an agent's process (start a
session's host, launch, alive, kill, type, open a terminal, close viewers, popup, the
attach command) goes through one interface, `ExecutionBackend` in `lado/execution.py`,
whose local implementation calls tmux. A session's backend acts on the tmux socket the
session recorded, so the UI's composer, answers to questions and an agent's terminal reach
a session started on another socket than the server's. A popup a backend lacks is
refused by name, never skipped. A grep-style test keeps `lado.tmux` imported only by
`execution.py`, `tmux.py` and `gui_session.py`, with a named allow-list.

## Rounds

1. Local, breadth, over `origin/main...015ba76a` (spec, tests, silent failures, comments,
   types, general, architecture against AGENTS.md); external 1 of 2 (Claude Code GitHub
   Action): F1, F3, F4, F5 confirmed, F2 refuted.
2. Local precision on `015ba76a..88190286`; external 2 of 2: no findings.
3. Local precision on `88190286..0753c062` (one commit after convergence: the terminal
   reads the session's row once): no findings; no external round (cap reached, a
   five-line mechanical change).

External rounds used: 2 of 2. Result: converged; CI on `0753c062` green (run
51778930411: 33 checks, `ci-ok`, smoke 8 cells), PR CLEAN.

## Findings

- F1 (external, important, fixed in `fec4234f`): `terminal.close_viewers()` without a
  session walked every recorded socket unguarded; a `TmuxError` other than "no server
  running" (e.g. `protocol version mismatch`) stopped `lado server`'s start and
  `lado uninstall`. Each recorded socket now runs in its own `try` with a journal line
  (`terminal:close_viewers`); the process's own socket stays strict. Shown red first.
- F2 (external, refuted): `state.recorded_sockets()` errors escaping uninstall's `_stop`
  predate this change (`_stop` already reads `lado.db`); noted in BACKLOG (P3,
  `39aab576`).
- F3 (local, minor, fixed in `fec4234f`): the spec said "for that session" where the code
  does not compare the session's name; now "for a session".
- F4 (local, minor, fixed in `fec4234f`): `runtime.session_status`'s docstring named
  `on_its_socket`.
- F5 (local, minor, declined): the import test does not catch `execution.tmux.<fn>`
  (tmux reachable as an attribute of `execution`); nobody writes it so, the risk is named
  in design.md.

## Checks

On `0753c062`: `make lint` exit 0; `make test` 7644 passed, 16 skipped; `-m integration`
`test_session_sockets.py` + `test_agent_terminal.py` + `test_agent_terminal_socket.py`
28 passed. The four other-socket tests failed on `main`'s code for the expected reason
(round 1). The longest integration shard: the pull request's 488, 509, 498 s (median
498 s) against `main`'s 518 s, within +5 %. `openspec validate --specs --strict` 105
passed after the archive.

## Residual risk

- The Mac's manual check and the end-to-end timings of the terminal and delivery
  (threshold +20 %) on both machines were not finished at the review's close; Linux
  showed +4-5 ms on the terminal's open, addressed by `0753c062`, not re-measured in the
  review.
- Live tests not run, though the PR changes `runtime.py`, `agent_env.py` and
  `providers/base.py`.
- UI, smoke and container tests not run locally; green in CI.
- Declined: F5.

## Found on the way

- `lado uninstall`'s traceback on a damaged or locked `lado.db` (BACKLOG P3,
  `39aab576`).
