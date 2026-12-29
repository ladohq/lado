# LAD-444 boundary-canaries: review report

Pull request #501 `feature/lad-444-boundary-canaries` → `main`. Scale: full.
Head reviewed: `7423152c`. A required CI job `boundary` runs the fake agent at the tests'
container place with canaries planted where it must not look (a file of the agent's folder
under the host's `LADO_HOME`, another running session's secret, another project's secret,
LADO's tmux socket name). The fake agent's `probe` searches its environment, the process
list, the process environments and the files changed during the run for the canaries'
shape and reports hashes only; findings are compared with `KNOWN_GAPS`, whose entries now
name the findings they explain. Control values in sight of the agent prove the probe every
run. Nothing changes for users.

## Rounds

1. Local, breadth, over `origin/main...1bc594d9`; external 1 (Claude Code GitHub Action):
   F1–F9.
2. A return after the human's reject at the merge gate: local precision pass over
   `1bc594d9..9fd58f25` and the pull request's checklist: F10. No external round.
3. Local, precision, over `9fd58f25..7423152c`; external 2 over `1bc594d9..7423152c`:
   F11–F14. The cap of 2 external rounds was spent.
4. Manual check: Linux (`lado-check`, Docker 27.0.3) and the human's Mac at `7423152c`
   passed.

Result: converged; CI on `7423152c` green (run 52561739761, 34 checks, `ci-ok` and
`boundary` pass), PR CLEAN.

## Findings

- F10 (local, important, fixed in the PR body at `7423152c`): the manual checklist could
  delete `~/.docker` (Docker Desktop's settings on the Mac) without a record of whether it
  existed before. It now records `~/.npm`/`~/.docker` at the start, removes only what was
  absent, and never removes `~/.docker` on the Mac.
- F1, F3, F4 (minor, declined, in BACKLOG at `7423152c`): `tmux_socket_path` repeats
  `leftovers.tmux_folder()`; the leftover-process report is not redacted; the probe skips
  the whole `logs/` folder.
- F2 (minor, declined): `hide_canaries` has no unit test; the red-once CI run is its check
  by the design.
- F11, F12 (external 2, minor, declined, proposed for BACKLOG): the other session's
  temp-folder check is off when an old `p-other-app` folder is left from an earlier run,
  and looks only under `$TMPDIR` or `/tmp`; CI's fresh runners are not affected.
- F5, F6, F9, F13, F14 (refuted); F7, F8 (design decisions D3/D7/D8, not defects).

## Residual risk

- No arm64 cell (D6); the Mac run covered Docker Desktop on arm64 by hand.
- The probe searches one point in time, the plain shape only and not the agent's input.
- The redaction is proved by red runs only for the failure text.
- Integration flakes of the server start, not from this change (LAD-445).
