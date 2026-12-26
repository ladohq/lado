## 0. Baseline

- [x] 0.1 On `main`, before any code change: the record of Claude Code's and
  `FakeProvider`'s launches for D10's cases into `tests/data/launch_bundle/` by a script
  kept beside it, committed alone; `main`'s three integration runs of the day noted (the
  longest shard each). Check: the record's files in the commit, the run ids and times in
  the build report.

## 1. The types and the base (D2, D3, D5, D7)

- [x] 1.1 `providers/base.py`: `LADO`, `Text`, `Json`, `Bundle`, `write`, `prepare`,
  `renders`, `Provider.render` (default `None`), `Provider.materialize`,
  `launch_command` no longer abstract. Check: `tests/test_launch_bundle.py` (the
  placeholder's forms, a path with a space and a quote, a variable refused, `..`
  refused, nothing written on a refusal, a provider with neither half refused).
- [x] 1.2 The interpreter parameter: `interpreter.run_module`, `hook_argv`,
  `hook_command`, `mcp_server`, `mcp_exec.wrap`, `kits.ResolvedAgent.mcp_servers`.
  Check: `make test` green, no test touched.

## 2. Claude Code (D4, D8)

- [x] 2.1 `ClaudeProvider.render` from `launch_command`; `launch_command` removed from
  `claude.py`. Check: the purity test, the golden comparison and the
  "again without skills" test of `tests/test_launch_bundle.py`.
- [x] 2.2 The trust at materialize. Check: the unit test of D10 (no config after render,
  the trust after materialize).

## 3. The runtime (D6)

- [x] 3.1 `_spec` asks for `${LADO}` for a rendering provider; `_launch_command` returns
  the bundle from `base.prepare`; `_before_window` calls `materialize`; `_start_session`
  and `spawn_worker` use the returned `Launch`. Check: `make test`;
  `uv run pytest -m integration -n auto tests/integration/test_agents.py`.

## 4. The fake providers (D9)

- [x] 4.1 `FakeProvider.render`, `FakeClaudeProvider.render`, `FakeCodexProvider.render`
  (and every other fake provider of the file); the fake agent makes its log folder.
  Check: the purity and golden tests for `FakeProvider`; CI's whole integration suite.
  Built otherwise for one fake: `FakeCodexProvider` keeps `launch_command` (on the fake
  agent's rendered files, `base.write`), as its config is Codex's own code, which runs
  Codex for its model list and writes as it goes; it moves with Codex. The fake agent
  also reads a missing skills folder as none (render makes no empty folder).

## 5. Tests' names (D10)

- [x] 5.1 The helper `launched` (named `provider_launch`: `agent_helpers.launched` already
  reads a window's command) in `tests/agent_helpers.py`; the calls of
  `tests/test_providers.py` and `tests/test_project_variables_core.py`; the patch in
  `tests/test_runtime.py`; `with_model` in `tests/real_clis.py`. Check: `git diff
  origin/main -- tests/` shows names only outside the new files; each line in the build
  report; the live helper "written, not run".
- [x] 5.2 The list of rendering providers in `tests/test_launch_bundle.py`. Check: red
  when `claude` is taken out of it.

## 6. Docs, measurements, manual check (D12, D13)

- [x] 6.1 `docs/design/agents.md` "An agent's launch: render and materialize";
  `docs/design/modules.md` entries. Check: no step numbers or `docs/epics/` links
  (grep).
- [x] 6.2 The pull request's manual check for `lado-check` and the Mac, by the rules of
  the step (two `send-keys` calls, `${TMUX_TMPDIR:-/tmp}`, macOS `mktemp`, `ps ax`, one
  env file, cleanup), with the Markdown report path. Check: the Linux run's report, the
  checklist fixed from it, then the Mac run's report.
  Done: the Linux run (`lado-check`) and the Mac run (a real Claude Code session) both
  passed; their checklist fixes go to the next change's brief.
- [x] 6.3 The integration shard (median of three against `main`'s), the launch time on
  both machines, the size (added, removed, net). Check: the numbers in the build report
  against +5 %, +20 % and ~600.
  Done: the shard's median 462 s against main's 478 s (main's two runs of that day, main
  having had no third); the launch time −0.9 % on the Mac and +1.3 % on lado-check.
- [x] 6.4 Smoke for Claude Code green in the pull request's CI. Check: the run id.
