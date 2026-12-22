# LAD-432 release-checklist-0-52-0-rc1: review report

Pull request #484 `fix/lad-432-rc-0-52-0-documents` → `main`. Scale: tweak.
Head reviewed: `88bffa22`. Documents only: `docs/releases/0.52.0.md` gets a true first
paragraph on `docker/`, two hand checks and the map of every 0.52.0 CHANGELOG item to what
covers it; CHANGELOG.md's 0.52.0 section merges three pairs of duplicate items and moves two
speed-ups to Improved; `.lado/sdlc.md`'s timeout trap names the current BACKLOG group;
BACKLOG.md merges two entries of one flaky test and records four findings of the day.

## Rounds

1. Local, precision, over `092bc6dc...e768e646`, then external round 1 (Claude Code GitHub
   Action): F1-F3 minor, declined at convergence; F4 unverifiable; F5 refuted.
2. The human sent F1-F3 back at the merge gate; local precision on the delta
   `e768e646..88bffa22` (2 files, 5 lines): no new finding. No external round: the cap for a
   tweak is 1, already used, and the delta is the external reviewer's own wording.

External rounds used: 1 of 1. Result: converged; CI on `88bffa22` green, 39 of 39.

## Findings

- F1 (external, minor, fixed in `88bffa22`): map entry 4 said "Python 3.13 in CI"; the unit
  job runs 3.10 and 3.14.
- F2 (external, minor, fixed in `88bffa22`): the merged tmux-socket item lost the `lado stop`
  detail; it now says `lado stop` stops its agents and `lado start` refuses a second copy.
- F3 (external, minor, fixed in `88bffa22`): the merged "No false … could not be reached"
  item tied its start cost to both causes; now to a session's start only.
- F4 (external, unverifiable): LAD-399's timings (entry 5) and LAD-394's Mac sightings
  (entry 11) rest on run reports, not on the repository.
- F5 (external, refuted): the Mac check's `[(4, 16)]` matches `src/lado/cli.py`'s
  POLLERR/POLLHUP check (macOS reports POLLHUP=16).

## Checks

`make lint` green; `openspec validate release-checklist-0-52-0-rc1 --strict` valid; trial
archive 103/103; `rc_check` for 0.52.0rc1 prints 15 `[ ] ` lines and no warning. Unit,
integration and UI tests not run locally (no code changed); PR CI green, 39 of 39.

## Residual risk

- Entry 5's timings and entry 11's Mac sightings rest on run reports.
- Safari, Firefox and a real proxy are covered by no test, as the checklist says.
- Live tests not needed: no change under `providers/`, `hooks.py`, `mcp_server.py`,
  `runtime.py`, `agent_env.py` or `tests/live/`.

## Found on the way

None.
