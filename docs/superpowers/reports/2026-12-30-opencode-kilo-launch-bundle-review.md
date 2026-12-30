# LAD-447 opencode-kilo-launch-bundle: review report

Pull request #504 `feature/lad-447-opencode-kilo-launch-bundle` → `main`. Scale: full.
Head reviewed: `2297b04c`. OpenCode's and Kilo's launch is split into `render` (pure: the
config with its plugins, MCP servers, skills and permissions, the TUI config, the config
variable, argv, with `${LADO}` for LADO's interpreter) and `materialize` (writes them at
the place, links included, and seeds the agent's state folder). With no provider left on
`launch_command`, the base's old launch path is removed. The golden record of launches
gains Kilo and OpenCode, taken on `main` and equal byte for byte on the branch. Nothing
changes for users.

## Rounds

1. Local, breadth, over `origin/main...2756f22a`: F1, F2, F3.
2. Local, precision, over `2756f22a..2297b04c`: nothing new; external 1 (Claude Code
   GitHub Action) on `2297b04c`: F3 again, F4, F5.
3. Manual check: Linux (`lado-check`, kilo 7.8.44, opencode 1.18.35, OpenRouter through
   LADO's model servers) and the human's Mac (kilo 7.8.3, opencode 1.18.34, OpenRouter
   through LADO's model servers) passed, no code findings.

Result: converged; CI on `2297b04c` green (34 checks, `ci-ok`, Kilo and OpenCode smoke on
Linux and macOS, `boundary`).

## Findings

- F1 (local, important, fixed in `804160f4`): the warning that a user's variable named as
  the config's variable (`KILO_CONFIG_CONTENT` / `OPENCODE_CONFIG_CONTENT`, from an
  outside-folder file or a project) is not used was lost, as the runtime read the launch's
  variables before materialize; LADO's value still won. Unit tests for start, spawn and a
  project variable.
- F2 (local, minor, fixed in `2297b04c`): the test of the rendering providers filtered by a
  condition always true once `render` is abstract; it now asserts the four names.
- F3 (local and external, minor, declined): `OpenCodeBundle.state` defaults to `""`; only
  `render` builds one, always with the state folder, and the dataclass forces a default.
- F4 (external, minor, declined): the login wait's environment lacks the config variable;
  unreachable, as neither Kilo nor OpenCode waits for a login. A guard belongs with the
  first provider that has both.
- F5 (external, refuted): the skill links are written after the config file; nothing reads
  them before the CLI starts.

## Residual risk

- Launch time (bar +20 %): Kilo +3.8 % on Linux, +0.5 % on the Mac; OpenCode on the Mac
  +0.9 % over 16 pairs (−5.7 % and +11.8 % in two runs).
- OpenCode end to end and its launch time were not checked on Linux: OpenCode's own start
  hangs on `lado-check` with any plugin, `main` too. Covered by the Mac run and CI's
  OpenCode smoke on Linux.
- `make test-live` (paid) not run; the smoke not run locally (CI ran it).
- The external reviewer did not read the tests, the record or the docs (checked locally).
