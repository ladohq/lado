# LAD-383 list-models-on-server: review report

Pull request #434 `feature/lad-383-list-models-on-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `e2eae1e6`. With `LADO_AGENT_API=server`,
`list_models` runs in `lado server` on the environment the session recorded at its start
(the sources of its environment, not their values); `lado ls` and `lado stop` use the
session's recorded tmux socket.

## Rounds

1. Local, breadth, `origin/main..e2eae1e6` (all lenses, architecture against AGENTS.md):
   F1, F2; external 1 (Claude Code GitHub Action,
   https://github.com/ladohq/lado/pull/434#issuecomment-7565656127): E1-E5.
2. Local, precision, the pull request's description only (after the human asked at
   `merge_ok` for a manual checklist for macOS zsh and Linux bash): F3.
3. Local, precision, the description's delta: F3 resolved; external 2
   (https://github.com/ladohq/lado/pull/434#issuecomment-7566762924): E6-E11 on the
   checklist, no blockers.

External rounds used: 2 of 2. Result: converged. The code did not change after round 1.

## Findings

- Fixed: F3 (important): checklist step 2 grepped `lado.db` for the recorded variable,
  which cannot fail (WAL) and checked the wrong process; the step now prints the session's
  recorded environment.
- Declined: F1 (minor): `state.recorded_sockets` names `"LADO_TMUX_SOCKET"` as a string,
  not `tmux.VARIABLE`; `state` does not import `tmux`, as other low-level modules.
- Declined: F2 (minor): `lado update` run from a shell with another `LADO_TMUX_SOCKET`
  resumes the session on that shell's socket; out of scope by design (a later step of the
  epic).
- Declined: E6 (minor): the checklist's timing (`l383med`) also counts error answers; a
  false speed-up needs a call to fail exactly during the measurement.
- Declined: E7, E8, E9 (minor): checklist steps that fail loudly or have the real check
  next to them.
- Refuted: E1 (threads get their arguments computed), E2 (the database is read before
  `agent_env`), E3 (the column is NOT NULL JSON), E4 (decision D2, the server filters),
  E5, E10, E11 (not defects).

## Checks at `e2eae1e6`

- `make lint`: clean. `make test`: 7206 passed, 14 skipped.
- Integration of the changed files: default mode 15 passed, 18 skipped; server mode 29
  passed, 4 skipped.
- `openspec validate` of the change, of the specs and a trial archive: green.
- CI: 33 of 33 checks green, `ci-ok` SUCCESS (round 1 after one `--failed` rerun of three
  flakes).
- Live: 4 of 4 CLIs, the server-mode case of `list_models` (developer's run).
- Manual: the checklist in the container (bash, Kilo); macOS and `lado-check` runs left to
  the human and the supervisor.

## Residual risk

- F2: after `lado update` from a shell with another socket, the session moves to that
  socket.
- Sessions of an earlier LADO in server mode get a refusal from `list_models` until they
  restart (by the spec).
- CI flakes of round 1: `test_container_sessions`, the Kilo smoke's dispose (LAD-382), a
  `lado server` left by the Kilo smoke.
