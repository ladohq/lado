# A test-only container backend and a contract test: implementation plan

**Goal:** the fake agent runs in a Docker container through `ExecutionBackend`,
`GitWorkspace` and the launch bundle, reaches `lado server` with no `LADO_HOME` or LADO
tmux socket there, and one contract runs green on the local and the container backend;
what the container lacks is listed as strict expected failures; nothing changes for users.

**Architecture:**
- `src/lado/errors.py`, `src/lado/tmux.py`, `src/lado/execution.py`: `ExecutionError`,
  `ProgramMissing` and tmux's errors under them (D10).
- `tests/container_place.py` (new): `ContainerPlace`, `ContainerBackend`,
  `ContainerGitWorkspace`, `install`, `launch_fake` (D1-D7).
- `tests/integration/fake_provider.py`: render and materialize at the container place;
  `install` at start under `LADO_TEST_PLACES` (D4, D6, D7).
- `tests/backend_contract.py` (new), `tests/integration/test_backend_contract.py` (new),
  `tests/container/test_backend_contract.py` (new): the contract (D8).
- `tests/container/test_agent_in_container.py` (new): the skeleton and `KNOWN_GAPS` (D8,
  D9).
- `tests/test_execution_imports.py`: `execution.tmux` (D11).
- Docs: `docs/testing.md`, `docs/design/agent-api.md` (row 10), `docs/research/
  isolation-threats.md` (T13, T14), `docs/design/agents.md` (one sentence, D12),
  `docs/design/modules.md` (`errors.py`, `execution.py`).

**Tech stack:** Python 3.10+ standard library (`subprocess` for `docker`, `pty` for the
terminal case, `tarfile`/`tar` for the bundle); pytest; Docker; LADO's image.

**Spec:** `openspec/changes/container-test-backend/` (proposal, design.md D1-D13, deltas
`backend-contract`, `execution-backend`) and
`docs/superpowers/specs/2026-12-27-container-test-backend-design.md`.

## Global Constraints

- No user-visible change: the same files, argv, variables, git commands, tmux calls and
  rows for every session; `tests/data/launch_bundle/` untouched and equal.
- No assertion of an existing test changes; no test changed for behaviour.
- No schema change (`SCHEMA_VERSION`, `MIGRATIONS` untouched); no CLI, MCP, UI or API
  change; no TCP listener in `lado server`; no CHANGELOG line.
- No step numbers, no "not built yet (step …)", no links to `docs/epics/` in code, docs,
  specs or test reasons.
- The container backend and its helpers live under `tests/`; nothing under `src/` imports
  them or names Docker.
- Every container, network and image tag the new tests make carries the run's prefix
  (`container_helpers.PREFIX`) and is removed by the existing reaping.
- Size: net non-test growth and the test backend's lines apart in the build report; past
  ~600 net non-test lines ask the human.

## Review Focus

- The container's environment: no image variable (`LADO_CONTAINER`, `LADO_REPOS`,
  `LADO_ENV_DIR`, `CLAUDE_CONFIG_DIR`) reaches the agent's window; the test asserts it.
- A run on Docker Desktop: the group is chosen from the socket's owner as seen inside,
  not from the host's OS; the Mac run proves it.
- A failing container test leaves no container behind (the finalizer registers it before
  anything can fail; the run's end check names any leftover).
- The workspace's git in the container runs the same `-c` neutralisers as the local one
  (the no-agent-code rule); a verb that touches the folder outside git is overridden or
  refused, never run on the host's path.
- Expected failures are strict and each reason names what ends it in words.

## Tests per requirement

| Requirement | Test | Layer |
|---|---|---|
| No module reaches tmux through the execution module | `tests/test_execution_imports.py::test_no_module_reaches_tmux_through_execution`, red once on purpose (a scratch module using `execution.tmux.has_session`) | unit |
| A backend's errors share one neutral base | `tests/test_execution.py::test_tmux_errors_are_neutral_execution_errors`, `::test_a_missing_tmux_is_program_missing`; `tests/container/test_backend_contract.py::test_container_errors_are_neutral` | unit, container |
| The same contract runs against every backend | every case of `tests/backend_contract.py` through `tests/integration/test_backend_contract.py` and `tests/container/test_backend_contract.py` | integration, container |
| An agent at a place without LADO's files reaches the server | `tests/container/test_agent_in_container.py::test_hooks_recorded`, `::test_tools_answered_and_messages_delivered`, `::test_lado_paths_absent` | container |
| What the second place lacks is listed and expected | `tests/container/test_agent_in_container.py::test_gap[...]`, one per `KNOWN_GAPS` entry, strict xfail; one forced XPASS shown red once | container |
| The container agent reaches the Agent API by its mounted socket | `::test_socket_as_seen`, `::test_no_tcp_listener_added` | container |
| (regression) | `make test`, `uv run pytest -m integration -n auto tests/integration/test_backend_contract.py`, the whole integration suite and the container job in CI; the launch record test | unit, integration, container |
| (end to end, by hand) | the manual check on `lado-check` (Linux, Kilo) and the Mac (Docker Desktop, Claude Code): the container tests, and a normal session on the branch | manual |

## Task 1: The neutral errors and the import rule (D10, D11)

**Files:** modify `src/lado/errors.py`, `src/lado/tmux.py:31-50`, `src/lado/execution.py:28-36`;
test `tests/test_execution.py`, `tests/test_execution_imports.py`.

**Produces:** `lado.errors.ExecutionError(LadoError, RuntimeError)`,
`lado.errors.ProgramMissing(ExecutionError)`; `execution.ExecutionError`,
`execution.Missing` naming them; `tmux.TmuxError(ExecutionError)`,
`tmux.TmuxMissing(TmuxError, ProgramMissing)`.

- [ ] Write `test_tmux_errors_are_neutral_execution_errors` (`issubclass(tmux.TmuxError,
  errors.ExecutionError)`, `execution.ExecutionError is errors.ExecutionError`) and
  `test_a_missing_tmux_is_program_missing`; run `uv run pytest tests/test_execution.py -n0
  -k neutral` → FAIL.
- [ ] Add the two classes to `errors.py`; base tmux's on them; point `execution`'s names
  at them. Check the MRO keeps `RuntimeError` (callers catching it unchanged).
- [ ] Write `test_no_module_reaches_tmux_through_execution`: the AST walk notes the
  aliases of `lado.execution` (`import lado.execution as x`, `from lado import
  execution`) and fails on an `Attribute(attr="tmux")` of one of them outside `WHOLE`;
  prove it red with a scratch source string, then green on `src/lado/`.
- [ ] `make test` green (`-n auto`), `make lint`. Commit:
  `Give the backends' errors a neutral base and catch execution.tmux in the import test (LAD-443)`.

## Task 2: The container place and backend (D2, D3, D5, D6)

**Files:** create `tests/container_place.py`; modify `tests/container/container_helpers.py`
only for a shared helper it lacks.

**Consumes:** `places.Place`, `places.Handle`, `places.served`, `execution.ExecutionBackend`,
`execution.Viewer`, `execution.Unsupported`, `errors.ExecutionError`,
`errors.ProgramMissing`, `container_helpers.PREFIX`, `IMAGE`, `docker`.

**Produces:**
- `ContainerPlace(places.Place)`: field `container: str`; `repo() -> Handle`
  (`/work/repo`), `worktree(session, worker) -> Handle`, `agent_folder(session, agent) ->
  Handle`.
- `ContainerBackend(place: ContainerPlace, socket_path: Path, repo: Path)`: the interface's
  verbs; `start_host` runs the container (`docker run -d --init --name <place.container>
  --label <prefix label> --user <uid>:<gid or 0> -v <socket>:/run/lado/api.sock -v
  <tests/integration>:/lado-tests:ro --entrypoint sleep <IMAGE> infinity`), copies the
  repository into `/work/repo` as the agent's user (`tar` through `docker exec -i --user
  <uid>`, so its files are the agent's), then
  `tmux -S /run/agent/tmux.sock new-session -d` under `env -i` with the launch's
  environment.
- `group_for_socket(container) -> int`: the gid to run with, from `stat -c %u:%g
  /run/lado/api.sock` inside (the host's gid when the owner is the host's uid, else 0).
- `ContainerGitWorkspace(place, env)`: `LocalGitWorkspace` with `_here` and `_run`
  overridden (D3, D12).

- [ ] Write the container contract's fixture first (Task 4 uses it) with one case:
  `start_host` then `alive` → FAIL (no backend).
- [ ] Implement `ContainerPlace` and `ContainerBackend`'s `start_host`, `alive`, `agents`,
  `launch`, `kill`, `kill_session`, `type_text` (literal text, then Enter, as
  `tmux.send_text` does), registering the container on the test before anything can fail.
- [ ] Implement `open_terminal`, `terminal_size`, `close_terminal`, `close_viewers`,
  `attach_command` (viewer sessions inside the container's tmux, `docker exec -it` argv).
- [ ] Implement `ContainerGitWorkspace`: the same argv as `LocalGitWorkspace._run` builds,
  run as `docker exec -w <folder> --user <uid> <container> env -i PATH=... HOME=... git
  ...`; the lock and leftover verbs act in the container or raise `ExecutionError`
  naming the verb; a test passes `env={"LADO_CANARY": "x"}` and asserts the container's
  git does not see it.
- [ ] `uv run pytest -m container -n0 tests/container/test_backend_contract.py` green
  after Task 4. Commit: `Add the tests' container place and backend (LAD-443)`.

## Task 3: The fake agent at the container place (D1, D4, D6, D7)

**Files:** modify `tests/integration/fake_provider.py`; add `install` and `launch_fake` to
`tests/container_place.py`.

**Produces:** `install(registry: Path) -> None` (replaces `places.of`,
`execution.for_session`, `git_workspace.for_session` for the sessions in the registry);
`launch_fake(session: str, agent: str, place: ContainerPlace, backend: ContainerBackend,
spec) -> state.Agent`.

- [ ] `FakeProvider.render`: when `folder.place` is a `ContainerPlace`, `AGENT` and the
  hook/MCP commands' script are `/lado-tests/fake_agent.py` and
  `/lado-tests/fake_provider.py`; the host paths otherwise. Run
  `uv run pytest tests/test_launch_bundle.py -n0` → the record equal.
- [ ] `FakeProvider.materialize`: a `ContainerPlace` folder → `base.write` into a staging
  folder with `python="/opt/uv/tools/lado/bin/python"` (read the image's interpreter once
  with `docker exec ... readlink -f $(command -v lado)`'s venv), `tar` into the
  container as the agent's user, `(launch, base.Blocker())`; a local folder → the
  product's `materialize` as today.
- [ ] `fake_provider.py` at import: `LADO_TEST_PLACES` set → `container_place.install`.
- [ ] `launch_fake`: the session and agent rows and the launch token as
  `runtime._start_session` records them (name the mirrored functions in its docstring),
  render, the environment of D1 step 3, materialize, `start_host`.
- [ ] Commit: `Launch the fake agent at the tests' container place (LAD-443)`.

## Task 4: The contract on both backends (D8)

**Files:** create `tests/backend_contract.py`, `tests/integration/test_backend_contract.py`,
`tests/container/test_backend_contract.py`.

**Produces:** `Contract` (a dataclass: `backend`, `workspace`, `session`, `handle(path) ->
Handle`, `other_handle(path) -> Handle`, `window_text(agent) -> str`, `read_file(handle)
-> str`) and `CASES: list[Callable[[Contract], None]]`; each test file parametrizes over
`CASES` by function name.

- [ ] Write every case of D8 in `backend_contract.py` (the program typed into is `sh -c
  'while read l; do echo "$l" >> got; done'` in the place's folder; the terminal case runs
  the viewer's argv under `pty.fork()` and reads until the marker or 10 s).
- [ ] The integration side: `LocalBackend` on the test's socket (the `isolated` fixture),
  `LocalGitWorkspace` on `agent_helpers.init_repo`; `uv run pytest -m integration -n auto
  tests/integration/test_backend_contract.py` green.
- [ ] The container side: the fixture of Task 2; the popup case expects `Unsupported`;
  `uv run pytest -m container -n0 tests/container/test_backend_contract.py` green.
- [ ] Commit: `Run one backend contract on tmux and on a container (LAD-443)`.

## Task 5: The skeleton and its gaps (D8, D9, D13)

**Files:** create `tests/container/test_agent_in_container.py`.

- [ ] Fixtures: the test's server started on demand from `fake_provider.py` with
  `LADO_TEST_PLACES`; the registry naming the session; `launch_fake` the supervisor.
- [ ] `test_hooks_recorded` (the agent idle in the database after its session-start
  hook), `test_tools_answered_and_messages_delivered` (type `agents`, then `send human
  hi`; the feed has the message; a human message sent through the server reaches the fake
  agent's `inputs`), `test_lado_paths_absent` (`test -e` of the host's `LADO_HOME`,
  `/home/*/.lado`, the host's tmux socket folder → absent), `test_socket_as_seen`,
  `test_no_tcp_listener_added` (the server's listening sockets: only the UI's port),
  `test_no_image_variable_reaches_the_agent` (`LADO_CONTAINER` and the others absent from
  the agent's `/proc/self/environ` as `sh` shows it).
- [ ] `KNOWN_GAPS`: the entries of D9, one `test_gap[<name>]` each, `xfail(strict=True,
  reason="<what is missing>; ends when <the change, in words>")`. Turn one green on purpose
  once (assert the opposite), see the run fail on XPASS, revert.
- [ ] `grep -rn "LADO_CONTAINER\|in_container" src/lado` on the agent's side (hooks,
  `hook_entry`, `agent_client`, `mcp_stdio`): the result in the build report (D13).
- [ ] Commit: `Show the fake agent answered from a container and list its gaps (LAD-443)`.

## Task 6: Docs and the record

- [ ] `docs/testing.md`: the container backend, the contract (both markers), the gaps and
  how one is closed; how long the container job took before and after.
- [ ] `docs/design/agent-api.md`: row 10 decided (the experiment's numbers: owner and mode
  per `--user` on Linux and Docker Desktop, latency per call against the host's), "built"
  for the tests' backend, the shipped one still open.
- [ ] `docs/research/isolation-threats.md`: T13 not taken (no TCP); T14: group 0 for the
  tests' backend on Docker Desktop only, open for the shipped one.
- [ ] `docs/design/agents.md`: D12's sentence; `docs/design/modules.md`: `errors.py`'s
  new classes, `execution.py`'s names.
- [ ] `openspec validate container-test-backend --strict`; the trial archive in a copy
  (`.lado/sdlc.md`, Checks). Commit: `Document the tests' container backend and decide the
  socket for a container agent (LAD-443)`.

## Task 7: Measurements and the manual check

- [ ] CI: the longest `integration` shard, the median of three runs of the pull request
  against three of `main` the same day (at most +5 %); the container job's time per cell
  before and after.
- [ ] Size: added, removed and net non-test lines; the test backend's lines apart.
- [ ] The pull request's manual check (the standing rules' traps): Linux first
  (`lado-check`, Kilo; the container tests if its user reaches Docker, else as the human
  decides), then the Mac (Docker Desktop, Claude Code): `make docker`, `uv run pytest -m
  container -n0 tests/container/test_backend_contract.py
  tests/container/test_agent_in_container.py`, and a normal session on the branch; an
  agent's launch (start to idle) on the branch against `main`, sides alternated, on both
  machines (+20 % threshold).
