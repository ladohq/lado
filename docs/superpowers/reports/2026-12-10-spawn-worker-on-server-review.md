# LAD-389 spawn-worker-on-server: review report

Pull request #439 `feature/lad-389-spawn-worker-on-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `d688f07c` (then `7cdd6bda`, a line of `tasks.md`).
With `LADO_AGENT_API=server`, `spawn_worker` (plain and with `run`) runs in `lado server`
as a long operation (120 s) on the session's recorded environment: the layers are
resolved once per call, all its git runs on them, the window opens on the session's tmux
socket; one name is spawned by one call at a time, and a retry with the name of a broken
spawn clears its empty leftover (in both modes).

## Rounds

1. Local, breadth, `origin/main...8c46c7b8` (all lenses, architecture against
   AGENTS.md): F1-F4.
2. Local, precision, `8c46c7b8..d688f07c`: F1-F4 closed, no new findings.
3. External 1 (Claude Code GitHub Action, request 19:34:15Z, finished 19:35:40Z):
   E1-E4, no blockers; it read the risky files (`runtime.py`, `agent_env.py`,
   `providers/*`) only as diff fragments.

External rounds used: 1 of 2. Result: converged.

## Findings

- Fixed in `cd00eecf`: F1 (important): a leftover was judged empty by `git status
  --porcelain` without `--ignored`, so `git worktree remove` silently deleted ignored
  files (`.env`); a leftover with an ignored file is now work and the spawn is refused,
  test `test_a_spawn_refuses_a_leftover_of_its_name_that_holds_work[ignored]`.
- Fixed in `cd00eecf`: F2 (important): `docs/cli.md` said a given name "wins and is
  checked as before"; it now says what a given name takes over.
- Fixed in `cd00eecf`: F3 (minor): "refused before anything is read" was untrue in
  server mode; the wording fixed in code, agent-api.md, modules.md and design D4.
- Fixed in the PR description: F4 (minor): a second spawn with the same name was said to
  start it again; on main `git worktree add -b` refused it.
- Refuted: E1 (the `--ignored` check is meant; a spawn broken before its row holds no
  LADO files).
- Declined: E2 (a race of two processes spawning one name; one process spawns a
  session's workers in each mode), E3, E4 (style).

## Checks

- `make lint`: clean. `make test`: 7273 passed, 14 skipped.
- Integration, server mode: 81 passed, 6 skipped; default mode: 51 passed, 36 skipped.
- `openspec validate --specs --strict`: 100 of 100.
- CI on `d688f07c`: 33 of 33 green, `ci-ok` included.
- Live: the new case on Codex, Kilo and OpenCode; Claude Code skipped (BACKLOG: the live
  Claude token's spawn).
- Manual: the checklist in LADO's container (Kilo), on `lado-check` (Kilo 7.8.40 and
  OpenCode 1.19.6, 7 of 7) and on the human's macOS (Claude Code 2.1.341, head
  `7cdd6bda`, 7 of 7 with no deviation, the keychain read by a worker included).

## Residual risk

- The checklist's optional login window and its write to the keychain (step 6b) were not
  checked, by the human's choice.
- `spawn_worker` in server mode is about 35 ms (+74 %) slower than the default mode,
  above the brief's 20 %; accepted by the human at the merge.
- E2's race of two processes spawning one name.
- Found on the way, in BACKLOG.md: the live Claude token's spawn; `finish_worker` does
  not count ignored files as work either.
