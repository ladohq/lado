## 0. Baseline and the red tests

- [x] 0.1 `main`'s three integration runs of the day noted, the longest shard each (D12).
  Check: the run ids and times in the build report.
- [x] 0.2 The new tests of 1–4 written and run red on `main`'s code, committed with
  `xfail(strict=True)` (plan Task 0). Check: their red output in the build report.

## 1. The client without a mode (D2, D3, D6)

- [x] 1.1 `agent_client` loses `mode`, `MODE_VARIABLE`, `INPROCESS`, `MODES` and every
  in-process branch; `OlderLaunch` for a missing address; one `hooks.log` line per hook
  event, nothing queued; `report_error` silent without an address. Check:
  `tests/test_agent_client.py`, `tests/test_lazy_imports.py`.
- [x] 1.2 The old launch's hooks end cleanly and a restarted session works. Check:
  `uv run pytest -m integration tests/integration/test_older_launch.py`.

## 2. The front (D4, D5)

- [x] 2.1 The notice front for a missing address. Check: `tests/test_mcp_stdio.py`, the
  front case of `tests/integration/test_older_launch.py`.
- [x] 2.2 `Front` relays always; the cache and the in-thread backend removed with their
  tests. Check: `tests/test_mcp_stdio.py`, `uv run pytest -m integration
  tests/integration/test_mcp_start.py`.

## 3. Launch, record, passes, `lado loop` (D7, D9)

- [x] 3.1 `agent_env.agent_api_mode` removed; `agent_api_env`, `tool_timeout`,
  `agent_env`, `make_queue_dir`, `launch_env.SERVER_SETTINGS` without a mode. Check:
  `tests/test_providers.py`, `tests/test_agent_env.py`, `tests/test_launch_env.py`.
- [x] 3.2 `recorded_environment` without a mode; `passes_in_server` removed, the keeper
  runs every running session; `start_session`, `loop.ensure`, `_taken_soon`, `cli ls`,
  `cli attach`, `sessions_needing`, `resume_command` follow. Check: `tests/test_runtime.py`,
  `tests/test_loop.py`, `tests/test_server_run.py`, `uv run pytest -m integration
  tests/integration/test_server_passes.py`.
- [x] 3.3 `lado loop`, `loop.run`, `loop.start` removed. Check: `tests/test_cli.py`
  (`lado loop x` exits 2).
- [x] 3.4 `doctor.check_server` without the mode. Check: `tests/test_doctor_server.py`.
- [x] 3.5 `LADO_AGENT_API` in LADO's environment changes nothing and prints nothing.
  Check: `uv run pytest -m integration tests/integration/test_outside_variables.py` (or
  the file the test lands in).
- [x] 3.6 Docstrings and comments of `runs.py`, `telemetry.py`, `model_lists.py`,
  `interpreter.py`, `console.py`, `server/run.py`. Check: the grep of 7.3.

## 4. `lado update` (D8)

- [x] 4.1 `_resume_mode`, `keeps_modes` and the plan's mode line removed; `_resume` sets no
  mode; `_server_first` by version. Check: `tests/test_self_update.py`.
- [x] 4.2 Sessions recorded `inprocess` and with no mode resume through the update's
  process, nothing printed about modes. Check: `uv run pytest -m integration
  tests/integration/test_update_process.py`.

## 5. Tests and CI (D10)

- [x] 5.1 `tests/agent_api_mode.py`, `tests/test_agent_api_mode.py`,
  `tests/integration/test_agent_api_modes.py` removed; conftests without the mode;
  `agent_api(` marks gone (in-process tests removed or rewritten, listed in the build
  report). Check: `make test`; `uv run pytest -m integration -n auto <changed files>`.
- [x] 5.2 ci.yml without the `agent-api` axis (six shards per Python, the artifact name
  kept), Makefile without `AGENT_API`. Check: `tests/test_ci_workflow.py`,
  `tests/test_check_groups.py`.

## 6. Docs, CHANGELOG, BACKLOG

- [x] 6.1 docs/cli.md, docs/design/agents.md, docs/design/agent-api.md,
  docs/design/modules.md, docs/testing.md, docs/install.md, AGENTS.md, ROADMAP.md true to
  the code. Check: `tests/test_agents_md.py`, the grep of 7.3.
- [x] 6.2 CHANGELOG `## 0.53.0 (unreleased)` / `### Upgrade` line. Check: by eye against
  docs/release.md's rules.
- [x] 6.4 The `## Purpose` of `openspec/specs/agent-api`, `mcp-front-halves` and
  `mcp-server-start` edited by hand to name no mode and no cache (a delta cannot change a
  Purpose). Check: the grep of 7.3 over `openspec/specs` after a trial archive.
- [x] 6.3 BACKLOG: the stop/loop entry removed, the lock-wait entry reworded to
  `lado update`. Check: by eye.

## 8. After the Linux check (the human's choice: option A)

- [x] 8.1 `lado start` and `lado attach` restart a running server of another LADO version
  on its address (`server/run.ensure`, `loop.ensure(force=True)`), refuse or warn when it
  does not stop; no hook stops a server. Check: `tests/test_server_ensure.py`,
  `tests/integration/test_server_passes.py::test_a_start_restarts_a_server_of_another_lado_and_it_passes_the_session`.
- [x] 8.2 `lado doctor` warns about a server of another version. Check:
  `tests/test_doctor_server.py::test_a_server_of_another_version_warns`.
- [x] 8.3 The pull request's checklist fixed by the Linux check's report (ten points).
  Check: by eye against `task/lad-436/linux-check-1`.

## 7. End to end

- [x] 7.1 `make lint`, `make test`, the changed integration files with `-m integration`.
- [x] 7.2 `openspec validate agent-api-server-only --strict`, `openspec validate --specs
  --strict`, the trial archive in a copy.
- [x] 7.3 The grep of the plan's Global Constraints: only CHANGELOG's released sections and
  the new Upgrade line. Check: its output in the build report.
- [x] 7.4 Non-test lines added counted, under ~600 or the human asked (D1).
- [x] 7.5 The manual checklist in the pull request from its first push (D14).
- [x] 7.6 CI green; the longest integration shard's medians in the pull request (D12).
