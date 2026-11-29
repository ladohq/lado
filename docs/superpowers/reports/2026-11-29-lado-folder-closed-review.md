# LAD-324 lado-folder-closed: review report

Pull request #372 `fix/lad-324-lado-folder-closed` → `main`. Scale: tweak, review
precision (the first round went breadth-first: the diff changes the modes of the user's
data, seven lock sites and the image's entrypoint). Head reviewed: `7c5a5132`. A new
`LADO_HOME` is made `700`; `lado start` and `lado server` close an open one the user owns,
silently; LADO makes `lado.db` (with its `-wal`/`-shm`), `server.json` and its lock files
`600` through `state.open_lock`, with no process's umask changed; `lado doctor` gets a line
`LADO's folder`; the image's entrypoint closes `$HOME` (`/home/lado`) at every start.

## Rounds

1. Local, breadth-first, `origin/main...98db42d4` (lenses: spec, tests, silent failures,
   comments and description, general and AGENTS.md architecture; no new types): F1
   important, F2 and F3 minor.
2. Local, precision, delta `98db42d4..7c5a5132` (two specs and the PR description only):
   F1-F3 fixed, F4 minor.

External 1, Claude Code GitHub Action (request 14:39:34Z, "Claude finished" 14:39:54Z), on
`origin/main..7c5a5132`: read fragments of the diff in `src/` and `docker/` only, no whole
file, no tests, docs or specs; "Risky code not fully read" (`state.py`, `server/run.py`,
`entrypoint.sh`). No blocker; E1-E4 refuted, E5 declined.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | The entrypoint closes `$HOME`, the container spec said `/home/lado` and a fixed path in the warning | important | fixed in `7c5a5132`: the spec says `$HOME` (`/home/lado` in the image), the warning `<home>` |
| F2 | The manual check's rollback ran `lado start … --name a` while `a` was still running (`already running`) | minor | fixed in the PR description: `lado stop --all` before the rollback |
| F3 | The spec said "before anything else of theirs writes", yet `migrate_if_safe` runs before `close_home` | minor | fixed in `7c5a5132`: "first in their own work (after the upgrade of lado.db every command makes)" |
| F4 | One requirement line of the lado-folder spec about 170 characters, not wrapped | minor | declined: Markdown looks only; lint and validation green |
| E1 | On a restart `HOME` may be unset and `set -u` stop the entrypoint | — | refuted: `USER lado` makes Docker set `HOME` from `/etc/passwd`; phase 3 used it before |
| E2 | `close_home` inside `home_not_made` would journal `home:close` | — | refuted: only `cli.cmd_start` and `server.run.serve` call it |
| E3 | `lado start` with bad arguments now makes `~/.lado` | — | refuted: `migrate_if_safe` in `cli.main` made it before |
| E4 | A fd leak in `open_lock` when `os.fdopen` fails | — | refuted: `"a"`/`"a+"` on an open fd cannot fail there |
| E5 | A hard link or open fd another account got before the folder was closed keeps working | minor | declined: a Unix property, outside the scope (existing files are left); residual risk |

Metrics: 2 local rounds, 1 external, 0 substitute; 4 local findings confirmed (1 important,
3 minor); 1 external confirmed (minor), 4 refuted; 0 findings in code changed by the
developer's clean-up.

## Checks at `7c5a5132`

- `make lint`: clean
- `make test`: 6329 passed, 14 skipped (round 1, at `98db42d4`; round 2's delta touched no
  code or test)
- `uv run pytest -m integration tests/integration/test_server_process.py`: 12 passed; the
  umask guard (an agent's file is `644` under `022`) shown able to fail in the build report
- `openspec validate lado-folder-closed --strict`: valid; the trial archive: 93 passed
- CI: `ci-ok` pass (27/27), the container tests on amd64 and arm64 included

## Not checked, residual risk

- `make test-container` was not run locally (no Docker); CI ran it.
- The human's manual check on native macOS and in Docker, the update and the rollback
  included.
- The external reviewer read fragments of the diff only, not the risky files whole.
- E5: an open fd or hard link another account held before the folder was closed.
- No live run: `providers/claude.py` changed one line (LADO's own `claude-config.lock`
  made through `open_lock`), the agent's environment and umask are unchanged, so the
  brief's threshold for it did not trip.
