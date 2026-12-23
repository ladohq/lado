# One way for agents to reach LADO: implementation plan

**Goal:** the in-process Agent API mode, `LADO_AGENT_API`, `lado loop`, the front's cache
and the CI dimension are gone; sessions of either old kind resume silently; an agent of an
older in-process launch fails cleanly with one clear line; docs, specs, tests and CI
follow.

**Architecture:**
- `agent_client.py`: no mode; `OlderLaunch` for a missing address (D2, D3, D6).
- `mcp_stdio.py`: the front relays always; no cache, no backend; the notice front (D4, D5).
- `agent_env.py`, `providers/base.py`, `launch_env.py`: the launch without a mode (D7).
- `runtime.py`, `loop.py`, `cli.py`, `server/run.py`, `doctor.py`: passes always in the
  server, no `lado loop`, no mode in records, resume commands, attach, doctor (D7, D9).
- `self_update.py`: no `_resume_mode`, `keeps_modes`, mode line; `_server_first` by
  version (D8).
- `runs.py`, `telemetry.py`, `model_lists.py`, `interpreter.py`, `console.py`: comments
  and docstrings.
- `tests/`, `Makefile`, `.github/workflows/ci.yml` (D10).

**Tech stack:** Python 3.10+ standard library; pytest with the fake agent, real tmux, git
and a real `lado server`.

**Spec:** `openspec/changes/agent-api-server-only/` (proposal, design.md D1–D14, the delta
specs) and `docs/superpowers/specs/2026-12-23-agent-api-server-only-design.md`.

## Global Constraints

- The grep of the brief, outside the allowed history (CHANGELOG's released sections,
  `docs/releases/`, `docs/epics/`, `docs/research/`, `docs/superpowers/`,
  `openspec/changes/archive/`, none of them edited):
  `git grep -nE 'inprocess|\bLADO_AGENT_API\b|InThreadBackend|--agent-api|lado loop' -- src tests .github docs openspec/specs Makefile '*.md' ':!docs/releases' ':!docs/epics' ':!docs/research' ':!docs/superpowers'`
  returns only CHANGELOG's released sections and the new `### Upgrade` line (which names
  the variable to say it is gone); its output goes into the build report. The open change
  folder `openspec/changes/agent-api-server-only/` names them until its archive in
  `merge`.
- `LADO_AGENT_API_ADDRESS` keeps its name and meaning.
- `agent_client.py` and the front of `mcp_stdio.py` import nothing of LADO's state and
  compute no LADO path but `lado_home.path()` for `hooks.log` (as today).
- The notice's sentence is one constant, used by the hook line, the front's `instructions`,
  its tool errors and its `hooks.log` line.
- Nothing names the epic's numbering, steps or `docs/epics/` in code, docs, specs or UI.
- Each new test is shown red on `main`'s code first (its command and output in the build
  report, or an `xfail(strict=True)` commit first).
- Non-test lines added (`git diff --numstat origin/main -- . ':!tests'`, the added column)
  past ~600: stop and ask the human through the supervisor whether to split (D1).
- CHANGELOG.md: `## 0.53.0 (unreleased)` on top with `### Upgrade`, by docs/release.md's
  rules (a bold title, at most three lines, the user's words).

## Review Focus

- An old in-process launch: every path of its hooks (event, done, error report, the stop
  hook) ends in at most one `hooks.log` line per event, exit 0, no output, no queue
  entry; the front never imports the SDK and never exits before the end of input.
- `self_update._resume` for a target before 0.52.0rc1, at 0.52.x and at this LADO: the
  environment carries no `LADO_AGENT_API` set by LADO, the UI server's order follows D8.
- The server's keeper now owns every running session: a session with no recorded socket,
  and a session whose old `lado loop` still holds the lock (outside upgrade).
- Tests pinned `inprocess` that tested a rule still true in server mode: rewritten, not
  dropped.

---

### Task 0: The baseline and the red tests

- [ ] **Step 1:** Note `main`'s three integration runs of the day (the longest shard each)
  for D12, or start them (`gh workflow run ci.yml --ref main`).
- [ ] **Step 2:** Write the red tests of Tasks 1, 2, 4 and 5 below; run each by node id
  (`-n0`, `-m integration` for integration); record the red output.
- [ ] **Step 3:** Commit `Red tests for the removal of the in-process mode (LAD-436)` with
  `xfail(strict=True)`, removed as each task makes them pass.

### Task 1: The client without a mode, the old launch's hook notice (D2, D3, D6)

**Files:** `src/lado/agent_client.py`, `src/lado/hook_entry.py` (docstring only);
tests `tests/test_agent_client.py`, `tests/integration/test_older_launch.py` (new).

- [ ] Unit (agent-api, "An agent of an older in-process launch fails cleanly"): with no
  `LADO_AGENT_API_ADDRESS`, `hook_event` returns None, `hooks.log` gains exactly one line
  with the notice, no queue write is attempted, `report_error` writes nothing and raises
  nothing; `LADO_AGENT_API=inprocess` set or unset gives the same.
- [ ] Unit: no `mode`, `MODE_VARIABLE`, `INPROCESS`, `MODES` in `agent_client`
  (`test_lazy_imports` still green: the client imports no LADO state).
- [ ] Integration (fake agent; agent-api, same requirement): a running session's agent;
  its hook (`python -m lado.hook_entry …` with the agent's launch argv) run with the
  launch's environment minus `LADO_AGENT_API_ADDRESS` and `LADO_AGENT_API_QUEUE` plus
  `LADO_AGENT_API=inprocess`: exit 0, empty stdout, the `hooks.log` under that
  environment's `LADO_HOME` gains the notice line once, no traceback, no queue entry; then
  `lado stop` and `lado start` of the session and a message delivered to the agent and a
  tool call of it answered.
- [ ] Implement; green; commit `An agent of an older in-process launch says to restart its
  session (LAD-436)`.

### Task 2: The front relays always; the notice front (D4, D5)

**Files:** `src/lado/mcp_stdio.py`; tests `tests/test_mcp_stdio.py`,
`tests/integration/test_older_launch.py`, `tests/integration/test_mcp_start.py`.

- [ ] Unit (mcp-front-halves / agent-api, "A front without the server's address answers
  with the restart notice"): the notice front answers `initialize` with the client's
  protocol version and the notice as `instructions`, empty lists, `isError` with the notice
  for `tools/call`, `{}` for `ping`, `-32601` with the notice for anything else, nothing
  for a notification; ends at end of input; the SDK not in `sys.modules`.
- [ ] Integration: `lado mcp` under the old launch's environment (Task 1's), over real
  stdio: the same answers; the process lives to the end of input; `hooks.log` has the line
  once.
- [ ] Remove `relay`, the cache and the backend; the tests of the cache and of the
  in-thread backend go (`tests/test_mcp_stdio.py`, `tests/integration/test_mcp_start.py`'s
  in-process cases).
- [ ] Green; commit `lado mcp relays every request to the LADO server (LAD-436)`.

### Task 3: Launch, record, passes and `lado loop` (D7, D9)

**Files:** `src/lado/agent_env.py`, `src/lado/providers/base.py`, `src/lado/launch_env.py`,
`src/lado/runtime.py`, `src/lado/loop.py`, `src/lado/cli.py`, `src/lado/server/run.py`,
`src/lado/doctor.py`, `src/lado/runs.py`, `src/lado/telemetry.py`,
`src/lado/model_lists.py`, `src/lado/interpreter.py`, `src/lado/console.py`;
tests `tests/test_providers.py`, `tests/test_agent_env.py`, `tests/test_launch_env.py`,
`tests/test_runtime.py`, `tests/test_loop.py`, `tests/test_cli.py`,
`tests/test_server_run.py`, `tests/test_doctor_server.py`, `tests/test_doctor.py`,
`tests/integration/test_server_passes.py`, `tests/integration/test_outside_variables.py`.

- [ ] Unit (agent-api, launch): `agent_api_env()` gives the address only, with
  `LADO_AGENT_API` set to anything or unset; `agent_env` always writes the queue folder;
  `make_queue_dir` always makes it; `tool_timeout()` is `TOOL_TIMEOUT`.
- [ ] Unit: `recorded_environment()` has no mode key; `resume_command` never prefixes a
  mode; `sessions_needing` counts every running session; `start_session` wakes the keeper
  and starts no process; `loop.ensure` takes only the server's way.
- [ ] Unit (doctor, "lado doctor shows the LADO server"): no server, a running session:
  `FAIL`; none: `info`; `LADO_AGENT_API=inprocess` set changes neither line.
- [ ] Unit: `lado loop x` exits 2 with argparse's invalid choice.
- [ ] Integration (agent-api, "LADO_AGENT_API set changes nothing"): `lado start` with
  `LADO_AGENT_API=inprocess` in its environment: no warning on stdout/stderr, the agent's
  launch environment has `LADO_AGENT_API_ADDRESS` and no `LADO_AGENT_API`, the server's
  keeper runs its passes (a message retried), no `lado loop` process.
- [ ] Integration (session-stop / agent-api, passes): a running session whose record has
  `LADO_AGENT_API=inprocess` (written into lado.db by the test) has its passes run by the
  server's keeper.
- [ ] Implement; green; commit `The LADO server runs every session's passes; lado loop is
  gone (LAD-436)`.

### Task 4: `lado update` without modes (D8)

**Files:** `src/lado/self_update.py`; tests `tests/test_self_update.py`,
`tests/integration/test_update_process.py`.

- [ ] Unit (agent-api, "Old sessions resume in the one way left"): the plan for a target
  before 0.52.0rc1, at 0.52.0 and at this LADO prints no line about modes; `_resume`
  passes no `LADO_AGENT_API` of its own (the updater's environment as it is, the tmux
  socket); `_server_first` is True for None and for 0.52.0, False for 0.51.0; the failed
  resume's command has no mode prefix.
- [ ] Integration (the update's fake installer as in `test_update_process.py`): two
  running sessions, one recorded `inprocess`, one with no mode; the update resumes both,
  the server's keeper takes their passes, the update's output has no word about modes.
- [ ] Implement; green; commit `lado update resumes every session the one way (LAD-436)`.

### Task 5: Tests and CI (D10)

**Files:** `tests/agent_api_mode.py`, `tests/test_agent_api_mode.py`,
`tests/integration/test_agent_api_modes.py` (removed), `tests/conftest.py`,
`tests/integration/conftest.py`, every test with `agent_api(` marks, `Makefile`,
`.github/workflows/ci.yml`, `tests/test_ci_workflow.py`, `tests/test_check_groups.py`.

- [ ] Remove the plugin and its tests; the conftests without the mode; the `server` pins
  go; each `inprocess` pin: removed with its test when it tests the in-process path,
  rewritten for server mode when its rule still holds (list both in the build report).
- [ ] ci.yml: no `agent-api` axis; six shards per Python; the job's name
  `integration (<python>, <shard>)`; the junit artifact name kept
  `junit-integration-<python>-server-<shard>`; `tests/test_ci_workflow.py` follows.
- [ ] Makefile: no `AGENT_API`.
- [ ] `make test`; `uv run pytest -m integration -n auto <changed files>`; commit `Tests
  and CI run the one Agent API (LAD-436)`.

### Task 6: Docs, specs, CHANGELOG, BACKLOG

- [ ] docs/cli.md (no `lado loop`, no mode in `lado start`, `lado attach`, `lado update`,
  `lado doctor`, `lado server stop`), docs/design/agents.md, docs/design/agent-api.md,
  docs/design/modules.md, docs/testing.md (no `--agent-api`, no mode, the shards),
  docs/install.md, AGENTS.md (`loop.py`'s line, Makefile comment if any), ROADMAP.md; the
  docstrings of the modules touched.
- [ ] CHANGELOG.md: `## 0.53.0 (unreleased)`, `### Upgrade`: `LADO_AGENT_API` is gone and
  can be removed from a profile; update through `lado update` or the UI; after an upgrade
  made otherwise while sessions ran, restart them. The released sections untouched.
- [ ] BACKLOG.md: remove "A stop right after a start can return before the start's loop
  took its lock"; reword "The session loop and `lado update` try their lock for only
  0.1 s" to its `lado update` half.
- [ ] Commit `Docs: one way for agents to reach LADO (LAD-436)`.

### Task 7: End to end

- [ ] `make lint`; `make test`; every changed integration file with `-m integration`;
  `openspec validate agent-api-server-only --strict`; `openspec validate --specs
  --strict`; the trial archive in a copy; the grep of Global Constraints.
- [ ] Non-test lines added counted (D1).
- [ ] The pull request carries the manual checklist from its first push (design.md D14),
  for the checker agent on `lado-check` first, then the human's Mac.
- [ ] CI green (`ci-ok`); the longest integration shard: medians of three runs of the pull
  request and of `main` the same day, in the pull request (D12).
