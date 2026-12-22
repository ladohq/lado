# LAD-394 cli-closed-output: review report

Pull request #478 `hotfix/lad-394-closed-output-quiet` → `main`. Scale: hotfix.
Head reviewed: `602d9ff9`. `cli.main` treats a closed reader of stdout (`lado log … |
head`, `lado ls | grep -q x`) as a normal end: it flushes stdout inside its `try`, and on a
`BrokenPipeError` whose stdout is the broken stream (`poll` reports `POLLERR`/`POLLHUP`,
else a flush retry raises again) points stdout at `/dev/null`, journals nothing, prints
nothing and exits 141. argparse's own output (`--help`, `--version`) is covered; a
`BrokenPipeError` while stdout is open stays journaled with its traceback.

## Rounds

1. Local, precision, over `origin/main..ca42ad32`: spec scenarios against code and tests,
   tasks 5/5, D1-D5 kept, nothing out of scope; F1-F3.
2. Local precision on the delta `ca42ad32..602d9ff9` (the merge of main and a
   docstring/design.md fix) and external round 1 (Claude Code GitHub Action; read
   `src/lado/cli.py`, `tests/test_cli_closed_output.py`, `docs/cli.md`, `CHANGELOG.md`;
   not the openspec files, checked locally): no blockers; E1-E3 minor.

External rounds used: 1 of 1. Result: converged; CI on `602d9ff9` green.

## Findings

- F1 (local, important, fixed in `ea5e07b6`): the pull request conflicted with main in
  CHANGELOG.md and no CI ran; main merged in, both Fixed lines kept.
- F2 (local, minor, fixed in `602d9ff9`): the flush-retry fallback cannot tell a closed
  stdout for a write over the 8 KiB buffer; the docstring and design.md D2 now say so, and
  the pull request's manual check probes macOS's `poll` flags.
- F3 (local, minor, fixed in the PR body): the manual check's expected 141 from
  `lado log … | head -1` was racy; now `(sleep 1; lado …) | true`.
- E1 (external, minor, declined): `--help` over 8 KiB raises inside `print_help` on Python
  3.10 only (3.11+ swallows it); the longest help is 3557 bytes.
- E2 (external, minor, declined): `os.open`/`dup2` failing in the quiet exit (fd
  exhaustion at that moment) gives a traceback instead of the journal line.
- E3 (external, minor, declined): the fallback and the "cannot tell" branch have no test;
  the primary `poll` path and the real-error path are tested and shown able to fail.

## Checks

`make lint` green; `make test` 7536 passed, 14 skipped (developer, after the merge of
main); the closed-pipe tests red on main, green after. `openspec validate
cli-closed-output --strict` and the trial archive green. PR CI: `ci-ok` green.

## Residual risk

- macOS `poll` reporting `POLLHUP` for a reader-less pipe was not run by the review; the
  PR's manual probe on a Mac settles it. If it fails, outputs over the buffer on macOS are
  journaled again (short ones stay quiet through the fallback).
- The external reviewer is of the same model family as the kit's agents; its "nothing
  found" weighs less.
- Live tests not needed: no change under `providers/`, `hooks.py`, `mcp_server.py`,
  `runtime.py`, `agent_env.py` or `tests/live/`.

## Found on the way

None.
