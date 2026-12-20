# Server mode by default: implementation plan

**Goal:** a LADO started without `LADO_AGENT_API` runs its agents in `server` mode;
`inprocess` stays as the explicit way back; a rollback to a release before the default
resumes `inprocess`; doctor, texts, tests, CI and docs follow.

**Architecture:**
- `agent_env.py` (or next to `setting`): the launch's mode, `setting(LADO_AGENT_API)` or
  `server` (D1).
- `providers/base.py`: `agent_api_env` and `tool_timeout` on it; `inprocess` written out
  (D2).
- `runtime.py`: `recorded_environment`, `start_session`'s server check, `resume_command`
  on it (D1, D3).
- `self_update.py`: `SERVER_DEFAULT_SINCE = "0.52.0rc1"`; `_resume`, `_server_first`, the
  plan's lines by the rollback rule (D4).
- `doctor.py`: the `LADO server` check (D6); `server/run.py`: the refusal's text (D7).
- `tests/conftest.py`, `tests/agent_api_mode.py`, `tests/integration/conftest.py`,
  `Makefile`, `.github/workflows/ci.yml` (D8).

**Tech stack:** Python 3.10+ standard library; pytest with the fake agent, real tmux, git
and a real `lado server`.

**Spec:** `openspec/changes/server-mode-by-default/` (proposal, design.md D1-D12, the delta
specs agent-api, doctor, server-stop) and
`docs/superpowers/specs/2026-12-19-server-mode-by-default-design.md`.

## Global Constraints

- `agent_client.py` imports nothing of LADO's state; its `mode()` is unchanged.
- doctor's lines: `[FAIL] LADO server: not running; agents in server mode need it` (hint
  `an agent's hook or lado start starts it; by hand: lado ui`), `[info] LADO server: not
  running (a session's start starts it)`.
- The refusal of `lado server stop`: `(started in server mode)` in place of `(started with
  LADO_AGENT_API=server)`, the rest as now.
- Nothing names the epic's numbering, steps or `docs/epics/` in code, docs, specs or UI.
- Each red test is shown red on `main`'s code first (the command and output in the pull
  request, or an `xfail(strict=True)` commit first).
- Timings: `LC_ALL=C`, median of 20 successful calls; a hook or a simple call more than
  10 % slower than `main` with `LADO_AGENT_API=server` stops the build to ask the human.
- A live run or check over $1 asks the human first.

## Review Focus

- A launch acting for a session in `lado server` (the UI's resume, an agent's
  `start_session`, the container's resume): the mode is the record's or the server's own,
  never the agent's; unset there means `server` too.
- `resume_command` from a shell without the variable for a session recorded `server`: no
  prefix; recorded `inprocess`: `LADO_AGENT_API=inprocess` prefix.
- The rollback to a release before the default when the updater's shell sets `server`:
  sessions resume `server`, the server first.
- Unit tests that meant the default and now run pinned to `inprocess` by the conftest.

---

### Task 0: Timings and red tests on `main`

- [ ] **Step 1:** On `main`, Linux in LADO's container: median of 20 of a turn-end hook and
  of `list_agents` with `LADO_AGENT_API=server`.
- [ ] **Step 2:** Write the red tests of Tasks 1-4, run each by node id (`-n0`, its marker
  for integration), record the red output.
- [ ] **Step 3:** Commit `Red tests for server mode by default (LAD-412)`.

### Task 1: The launch's mode (D1, D2, D3)

**Files:** `src/lado/agent_env.py`, `src/lado/providers/base.py`, `src/lado/runtime.py`;
tests `tests/test_providers.py`, `tests/test_agent_client.py`, `tests/test_runtime.py`,
`tests/integration/test_agent_api_modes.py`.

- [ ] Unit (agent-api, "The client's mode is chosen at the launch"): `agent_api_env()`
  with the variable deleted gives `server`, the address and nothing else; with `inprocess`
  gives `{LADO_AGENT_API: inprocess}`; `remote` refused before a token is minted.
- [ ] Unit (same requirement, "An agent launched before the default"): `agent_client.mode()`
  without the variable is `inprocess`.
- [ ] Unit (agent-api, "A session's mode is the one of its last start", "lado start brings
  up the server"): `recorded_environment()` without the variable records `server`;
  `start_session` without it calls `server_run.ensure` (recorded), with `inprocess` does
  not; `tool_timeout()` without it is `TOOL_TIMEOUT`.
- [ ] Unit (agent-api, "lado update resumes each session"): `resume_command` of a session
  recorded `server` from a process without the variable has no prefix; recorded
  `inprocess`, the prefix `LADO_AGENT_API=inprocess `.
- [ ] Integration (fake agent, both runs of `--agent-api`, the test itself deletes the
  variable for its `lado start`): a session started without `LADO_AGENT_API` records
  `server`, no `lado loop` process of it exists, its supervisor's turn reaches the server
  (`lado log` busy → idle), its agent's env has `LADO_AGENT_API=server`.
- [ ] Implement; run the tests green; commit `Server mode is the default (LAD-412)`.

### Task 2: The rollback to a release before the default (D4)

**Files:** `src/lado/self_update.py`; tests `tests/test_self_update.py`,
`tests/integration/test_update_process.py`.

- [ ] Unit: `_resume` to `0.51.0` gives each `lado start` `LADO_AGENT_API=inprocess`
  (updater without the variable) or `server` (updater with it), and `_server_first`
  follows; to `0.52.0rc1` and later, the recorded mode as now; the plan names the mode.
- [ ] Integration (the update's fake installer as in `test_update_process.py`): a
  `server`-mode session and an update to a version before `SERVER_DEFAULT_SINCE`: it
  resumes `inprocess` with its `lado loop`.
- [ ] Implement; green; commit `A rollback before the default resumes sessions inprocess
  (LAD-412)`.

### Task 3: doctor and the stop's text (D6, D7)

**Files:** `src/lado/doctor.py`, `src/lado/server/run.py`; tests
`tests/test_doctor_server.py`, `tests/test_server_run.py`.

- [ ] Unit (doctor, "lado doctor shows the LADO server"): no server, no session, variable
  deleted: `info` with the new line, exit of the others; a `server`-mode session running
  and no server: `FAIL` without `(LADO_AGENT_API=server)`; `inprocess`: `info` as before.
- [ ] Unit (server-stop, "lado server stop refuses while sessions need the server"): the
  refusal says `started in server mode` and no `LADO_AGENT_API=server`.
- [ ] Implement; green; commit `doctor and lado server stop speak of server mode (LAD-412)`.

### Task 4: Tests and CI (D8)

**Files:** `tests/conftest.py`, `tests/agent_api_mode.py`, `tests/integration/conftest.py`,
`Makefile`, `.github/workflows/ci.yml`, tests that relied on "unset is inprocess".

- [ ] The unit conftest sets `LADO_AGENT_API=inprocess`; `--agent-api` defaults to
  `server`; the `inprocess` run puts `LADO_AGENT_API=inprocess` into each test's
  environment; the Makefile's and ci.yml's comments.
- [ ] Run `make test`, `make test-integration`, `make test-integration AGENT_API=inprocess`;
  the isolation test (a stuck session A does not slow B) green in both; fix the tests that
  assumed the old default (a test of the old path pins it with `agent_api("inprocess",
  reason=...)`).
- [ ] Commit `Tests run server mode by default (LAD-412)`.

### Task 5: Docs and CHANGELOG (D10)

- [ ] docs/install.md (each platform), docs/cli.md (`lado start`, `lado update`, the
  rollback rule, `lado doctor`, `lado server stop`, the UI server's own mode after an
  update), docs/design/agent-api.md, docs/design/agents.md, docs/design/modules.md; the
  docstrings of the functions touched; agents.md's hook table has no "not checked" in the
  rows of "The protocol leans on no fact of a CLI nobody checked".
- [ ] CHANGELOG.md, 0.52.0 `### Improved` first: the line the human chose; the other 0.52.0
  lines lose "With `LADO_AGENT_API=server`", their meaning kept.
- [ ] Commit `Docs: the LADO server always runs with a session (LAD-412)`.

### Task 6: End to end

- [ ] `make lint`; `make test`; both integration runs; `uv run pytest -m ui` for the UI
  tests that set a mode, if any changed; `openspec validate server-mode-by-default
  --strict`; the trial archive.
- [ ] Timings on the branch's default as in Task 0, within 10 %.
- [ ] `make test-live-local` on the four CLIs, the OpenRouter balance checked first, the
  cost reported (about $0.25).
- [ ] The manual checklist in the pull request from its start (fresh install, the update
  from 0.51.0 with running sessions and the UI on its own port, the way back both ways,
  `hooks.log`, `server.log`, `errors.jsonl` whole), run word for word by the developer in
  LADO's container on a real agent, then by the lead on the Linux check host, fixed, then
  on the human's Mac, then the Docker image (`make docker`, `make test-container`, a trial
  container, a new image over sessions of 0.51.0's image).
- [ ] CI green (`ci-ok`).
