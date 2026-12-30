# LAD-446 codex-launch-bundle: review report

Pull request #503 `feature/lad-446-codex-launch-bundle` → `main`. Scale: full.
Head reviewed: `67e15fd3`. Codex's launch is split into `render` (pure: the files,
variables and argv of its `CODEX_HOME`, skills and command line, with `${LADO}` for LADO's
interpreter) and `materialize` (writes them at the place, links included). The golden
record of launches gains Codex, taken on `main` and equal byte for byte on the branch.
Nothing changes for users.

## Rounds

1. Local, breadth, over `origin/main...439dda69`: R1–R4.
2. Local, precision, over `439dda69..67e15fd3`: R5; external 1 (Claude Code GitHub
   Action): E1–E3.
3. Manual check: Linux (`lado-check`, codex-cli 0.162.1, OpenRouter through LADO's model
   servers) and the human's Mac (codex-cli 0.163.0, ChatGPT login) at `67e15fd3` passed,
   no code findings.

Result: converged; CI on `67e15fd3` green (34 checks, `ci-ok`, Codex smoke on Linux and
macOS, `boundary`), PR CLEAN.

## Findings

- R1 (local, blocker, fixed in `f4ce52ea`): a worker spawned outside a run had its git
  folders read before its worktree existed, so a sandboxed Codex worker got no git
  permission profile and could not commit. Now read after the worktree; unit test; a real
  Codex worker committed inside the sandbox on both machines.
- R2 (local, minor, fixed in `67e15fd3`): the sandbox flag's argv index moved when the argv
  grew after render; now counted from the argv's end; unit test.
- R3 (minor, declined): two MODIFIED scenario titles name Codex while their text is about
  OpenCode and Kilo; openspec refuses a renamed scenario in MODIFIED.
- R4 / E2 (minor, declined): Codex's `write_launch` makes the folder and runs `codex debug
  models --bundled` before the bundle is validated; only a renderer's own bug reaches it.
- R5 (minor, declined): an assertion of a neighbouring test now sits at the end of the new
  test; it still runs.
- E1 (minor, declined): `gitpaths.folders` outside git runs four git calls; a rare
  fallback, chosen by the design.
- E3 (refuted): `TypeError` for a bundle of the wrong type is Python's convention.

## Residual risk

- The longest integration shard +6 % over main (bar +5 %), read as runner variance; the
  human accepted it at the merge.
- Launch time: Linux median +18 % (bar +20 %), almost all of it OpenRouter's slow model
  check before the launch; the launch part +2 %. Mac +0.2 % whole, +2.1 % launch. The
  branch drew more slow starts on both hosts, outside this change's code: likely chance.
- Codex's real sandbox probe failing (LADO's container) is covered only by the record
  tests and CI's container test.
- `make test-live` (paid) not run.
- The external reviewer did not read the tests, the records or `toml_text.py` (the last
  checked locally).
