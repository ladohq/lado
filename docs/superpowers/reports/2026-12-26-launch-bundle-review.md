# LAD-441 launch-bundle: review report

Pull request #498 `feature/lad-441-launch-bundle` → `main`. Scale: full.
Head reviewed: `d504f36f`. Claude Code's launch and the tests' fake providers' are split
into a pure `render` that returns a `Bundle` (files as `Text`/`Json`, links, folders
cleared, the `Launch`, LADO's interpreter as `${LADO}`) and one `materialize` in the base
that writes it and then settles Claude Code's config (trust, first run, key approval).
The materialized launch equals, byte for byte, a record taken on `main` before any code
change, and the test compares against that record. Codex, OpenCode and Kilo still launch
through `launch_command` behind `base.prepare`, said in the docs and by a test.

## Rounds

1. Local, breadth, over `origin/main...d504f36f`: F1, F2, F7, F8. Lenses: correctness,
   `render`'s purity, order and rollback in `_before_window`, the stand-in and refusals,
   architecture against AGENTS.md, spec against code and tests, false green (the record
   in `374b2201` before any code change, unchanged since).
2. External 1 of 2 (Claude Code GitHub Action), answered in 54 s: F2, F3, F4, F5, F6. It
   read every changed file of `src/` and the fakes' tests, `tests/test_launch_bundle.py`
   in part; docs, openspec, the record's data and test helpers were covered locally.

External rounds used: 1 of 2; no code changed after it. Result: converged; CI on
`d504f36f` green (`ci-ok`, smoke included), PR CLEAN.

## Findings

- F1 (local, minor, declined): `test_no_prompt_or_input_on_the_command_line` inspects
  `launch_command`'s signature, which for Claude Code is now the base's stand-in; the
  check is empty for it (its input is `render`).
- F2 (local and external, minor, declined): `_put_lado` resolves the placeholder in every
  JSON string, not only known places, so a kit's MCP server args/env or the fake's prompt
  starting with `${LADO}` would be changed; no kit or role writes that, and Claude Code's
  role is `Text`.
- F3 (external, minor, declined): when `renders()` is true and `render` returns `None`,
  a spec with `${LADO}` would reach `launch_command` unresolved; no provider does that.
  To revisit when the next providers move onto the bundle.
- F4 (external, refuted): the stand-in in `warnings`/`cli_env`/`notice` runs nothing and
  is written to no config.
- F5 (external, refuted): `write` not atomic; a failed write is undone by
  `remove_config_dir` in the same `try` as before.
- F6 (external, minor, declined): uneven docstring wrapping in `runtime.py`.
- F7 (local, minor, closed by the runs): the Mac checklist did not wait for the trust
  line nor name the resume trap; the manual runs found their own checklist fixes, carried
  into the next change's brief.
- F8 (local, minor, declined): `main` had two integration runs that day, not three.

## Checks

`make lint` green; the touched unit tests (`test_launch_bundle`, `test_providers`,
`test_runtime`, `test_project_variables_core`, `test_codex`) 1117 passed;
`openspec validate launch-bundle --strict` and the trial archive green (107 specs).
CI run 51995293470 green: unit, 12 integration shards, web, UI, container, 8 smoke.
Longest integration shard: median 462 s (462/442/503) against `main`'s 478 s (456/500).

Manual checks (branch `d504f36f` against `main` `fd40481d`):
- Linux (`lado-check`): passed. Claude Code's launch files on a test home equal
  `main`'s (184 lines, modes the same), its config byte-equal (trust, first run); no
  `${LADO}` left. A Kilo session end to end: tools, worker, ping/pong, finish,
  stop/resume. Launch time: Kilo +1.3 %, the Claude stand-in +0.8 %.
- Mac (macOS 27.2.1, Claude Code 2.1.358): passed. Files, environment and `.claude.json`
  equal `main`'s, key approval recorded. A real Claude Code session: trust recorded with
  no prompt, 16 `mcp__lado__*` tools, a worker's pong, ping both ways, finish,
  stop/resume. Launch time: median 2.23 s against 2.25 s (−0.9 %).

## Not checked

- `make test-live` not run (paid); `tests/real_clis.py::with_model` changed, written
  but not run.
- The full `make test` and integration suite were run by CI, not locally.
