## 0. Baseline

- [x] 0.1 On `main`'s code, before any change: `record.py` with the OpenCode and Kilo cases
  of D7, the agent's state folder in their snapshot only, the plugins' folder as
  `<PLUGINS>`; the records written and committed alone; `main`'s three integration runs of
  the day noted (the longest shard each). Check: the new records in the commit, the Claude
  Code, Codex and fake records unchanged; the run ids and times in the build report.

## 1. The base (D3)

- [x] 1.1 `Bundle.file_env` in `base.write`. Check: unit tests of the variable equal to the
  written file (an interpreter path with a space), and of a name also in the variables or a
  missing file refused with nothing written.

## 2. OpenCode and Kilo (D2, D4)

- [x] 2.1 `OpenCodeBundle` and `OpenCodeFamily.render` (role, config, TUI config, skills as
  clear, folder and links, listed places, argv, variables, `file_env`). Check: the purity
  test with `kilo` and `opencode`.
- [x] 2.2 `OpenCodeFamily.write_launch` (the state folder seeded, today's warnings);
  `launch_command` and `own_state`'s call in it removed. Check: the record test with every
  family case; the state folder absent after render, seeded after `write_launch`; an
  OpenCode and a Kilo bundle at a test place refused at `materialize`.
- [x] 2.3 The family's tests in `tests/test_providers.py` through
  `agent_helpers.provider_launch`. Check: `make test` green, each renamed call listed in the
  build report.

## 3. The old path removed (D5)

- [x] 3.1 `Provider.render` abstract; `Provider.launch_command`, `base.renders`,
  `base.link_skills` and `prepare`'s fallback removed; `runtime._spec` on `base.LADO`; the
  stand-ins of `tests/test_runtime.py` rendering; `real_clis.with_model`; the old path's
  tests removed; `test_the_providers_that_render_are_named` naming the four; F1's test on
  `render` only. Check: `make test` green, each removed or rewritten test named in the
  build report; `grep -rn launch_command src tests` finds only runtime's `_launch_command`.

## 4. Docs and the pull request (D8, D9)

- [x] 4.1 `docs/design/agents.md`, `docs/design/modules.md`, the family's docstring.
  Check: `tests/test_agents_md.py`; no `launch_command` of a provider left in `docs/design`.
- [x] 4.2 The pull request with the manual check for two runners (Linux first). Check: CI
  green, smoke for Kilo and OpenCode and the boundary cell included; three runs for the
  shard's median.
- [x] 4.3 The Linux run, the checklist fixed, the Mac run; the launch time of each CLI on
  both machines; the size. Check: the reports and numbers in the build report.
  OpenCode's end to end and launch time ran on the Mac only: OpenCode's own start hangs on
  the Linux host with any plugin, `main` too.
