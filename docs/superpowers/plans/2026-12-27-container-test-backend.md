# A test-only container backend and a contract test: implementation plan

**Goal:** the fake agent runs in a Docker container through `ExecutionBackend`,
`GitWorkspace` and the launch bundle, reaches `lado server` with no `LADO_HOME` or LADO
tmux socket there, and one contract runs green on the local and the container backend;
what the container lacks is listed as strict expected failures; nothing changes for users.

**Architecture:**
- `src/lado/errors.py`, `src/lado/tmux.py`, `src/lado/execution.py`: `ExecutionError`,
  `ProgramMissing` and tmux's errors under them (D10).
- `src/lado/agent_client.py`, `src/lado/server/agent_socket.py`: the TCP address and the
  TCP listener (D5).
- `tests/container_place.py` (new): `ContainerPlace`, `ContainerBackend`,
  `ContainerGitWorkspace`, `install`, `launch_fake` (D1-D7).
- `tests/integration/fake_provider.py`: render and materialize at the container place;
  `install` at start under `LADO_TEST_PLACES` (D4, D6, D7).
- `tests/backend_contract.py` (new), `tests/integration/test_backend_contract.py` (new),
  `tests/container/test_container_contract.py` (new): the contract (D8).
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
  change; no CHANGELOG line; no path of the product calls `Entry.listen_tcp` (only the
  tests' server), and no option or variable of LADO opens it.
- No step numbers, no "not built yet (step …)", no links to `docs/epics/` in code, docs,
  specs or test reasons.
- The container backend and its helpers live under `tests/`; nothing under `src/` imports
  them or names Docker.
- Every container, network and image tag the new tests make carries the run's prefix
  (`container_helpers.PREFIX`) and is removed by the existing reaping.
- Size: net non-test growth and the test backend's lines apart in the build report; past
  ~600 net non-test lines ask the human.

## Review Focus

- The token: never in a command line, `docker` argument, `tmux -e`, log or error text;
  the TCP listener refuses every call without a valid one.
- The listener's address: an IP literal, loopback or private; a wildcard, global address or
  host name refused before binding.
- The container's environment: no image variable (`LADO_CONTAINER`, `LADO_REPOS`,
  `LADO_ENV_DIR`, `CLAUDE_CONFIG_DIR`) reaches the agent's window; the test asserts it.
- A run on Docker Desktop: the listener's host and the agent's address chosen from
  `docker info`'s answer, the Linux gateway read from `docker network inspect`; the Mac run
  proves it.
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
| A backend's errors share one neutral base | `tests/test_execution.py::test_tmux_errors_are_neutral_execution_errors`, `::test_a_missing_tmux_is_program_missing`; `tests/container/test_container_contract.py::test_container_errors_are_neutral` | unit, container |
| The same contract runs against every backend | every case of `tests/backend_contract.py` through `tests/integration/test_backend_contract.py` and `tests/container/test_container_contract.py` | integration, container |
| An agent at a place without LADO's files reaches the server | `tests/container/test_agent_in_container.py::test_hooks_recorded`, `::test_tools_answered_and_messages_delivered`, `::test_lado_paths_absent` | container |
| What the second place lacks is listed and expected | `tests/container/test_agent_in_container.py::test_gap[...]`, one per `KNOWN_GAPS` entry, strict xfail; one forced XPASS shown red once | container |
| The container agent reaches the Agent API over TCP with its token | `::test_address_by_docker_host`, `::test_token_off_command_lines` | container |
| The client reaches a TCP address as well as a socket's path | `tests/test_agent_client.py::test_tcp_address_connects_over_tcp`, `::test_nothing_listens_at_tcp_address`; `tests/integration/test_agent_api_tcp.py::test_hook_over_tcp` | unit, integration |
| The Agent API listens on TCP only when a caller opens it, and never on a reachable address | `tests/test_agent_socket.py::test_listen_tcp_refuses[...]`, `::test_listen_tcp_on_loopback`, `::test_no_product_caller_of_listen_tcp`; `tests/integration/test_agent_api_tcp.py::test_server_opens_no_tcp_by_itself` | unit, integration |
| A call over TCP without a valid token is refused | `tests/integration/test_agent_api_tcp.py::test_no_token_refused`, `::test_wrong_token_refused` | integration |
| The TCP listener stops with the server's socket | `tests/integration/test_agent_api_tcp.py::test_tcp_listener_stops_with_server` | integration |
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

## Task 1b: The Agent API over TCP (D5)

**Files:** modify `src/lado/agent_client.py` (`_Connection`), `src/lado/server/agent_socket.py`
(`Entry.listen_tcp`, `Entry.close`); test `tests/test_agent_client.py`,
`tests/test_agent_socket.py`, create `tests/integration/test_agent_api_tcp.py`; modify
`tests/integration/fake_provider.py` (the test server's opening under
`LADO_TEST_AGENT_TCP`).

**Produces:** `Entry.listen_tcp(host: str) -> str` (`tcp://<host>:<port>`, ValueError naming
the address for a host name, unspecified, global or multicast address); the client's
`tcp://` addresses; `fake_provider.py`'s server writes the address to
`$LADO_TEST_AGENT_TCP_FILE`.

- [ ] Unit: `test_listen_tcp_refuses` for `0.0.0.0`, `::`, `8.8.8.8`, `localhost`,
  `224.0.0.1` (nothing listening after); `test_listen_tcp_on_loopback`;
  `test_no_product_caller_of_listen_tcp` (an AST walk of `src/lado/` finds no call of
  `listen_tcp` but its definition); `test_tcp_address_connects_over_tcp` and
  `test_nothing_listens_at_tcp_address` (the reason "nothing listens at the address").
  Run → FAIL.
- [ ] Implement `listen_tcp` (a threading TCP server class with the same `_Handler`, the
  entry's stopping event, `ipaddress.ip_address` checks before binding; closed in
  `Entry.close`) and the client's TCP connection (`urllib.parse.urlsplit` of the address;
  `socket.create_connection((host, port), timeout)`).
- [ ] Integration (`tests/integration/test_agent_api_tcp.py`, the fake agent on the host
  with its address set to the TCP one): `test_hook_over_tcp`, `test_no_token_refused`,
  `test_wrong_token_refused` (401, nothing read), `test_tcp_listener_stops_with_server`,
  `test_server_opens_no_tcp_by_itself` (the server's listening TCP sockets, by `ss -ltnp`
  on Linux / `lsof` on macOS for its pid, are the UI's port only). `uv run pytest -m
  integration -n auto tests/integration/test_agent_api_tcp.py`.
- [ ] Commit: `Let the Agent API's client and server speak TCP when a test opens it (LAD-443)`.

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
  --label <prefix label> --user <uid>:<gid> -v <tests/integration>:/lado-tests:ro
  --entrypoint sleep <IMAGE> infinity`), copies the
  repository into `/work/repo` as the agent's user (`tar` through `docker exec -i --user
  <uid>`, so its files are the agent's), then
  `tmux -S /run/agent/tmux.sock new-session -d` under `env -i` with the launch's
  environment.
- `agent_api_host() -> tuple[str, str]`: (the host to listen on, the host the agent
  dials): `("127.0.0.1", "host.docker.internal")` when `docker info --format
  {{.OperatingSystem}}` is `Docker Desktop`, else the bridge's gateway from `docker network
  inspect bridge` twice.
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
- [ ] `uv run pytest -m container -n0 tests/container/test_container_contract.py` green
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
`tests/container/test_container_contract.py`.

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
  `uv run pytest -m container -n0 tests/container/test_container_contract.py` green.
- [ ] Commit: `Run one backend contract on tmux and on a container (LAD-443)`.

## Task 5: The skeleton and its gaps (D8, D9, D13)

**Files:** create `tests/container/test_agent_in_container.py`.

- [ ] Fixtures: the test's server started on demand from `fake_provider.py` with
  `LADO_TEST_PLACES`; the registry naming the session; `launch_fake` the supervisor.
- [ ] `test_hooks_recorded` (the agent idle in the database after its session-start
  hook), `test_tools_answered_and_messages_delivered` (type `agents`, then `send human
  hi`; the feed has the message; a human message sent through the server reaches the fake
  agent's `inputs`), `test_lado_paths_absent` (`test -e` of the host's `LADO_HOME`,
  `/home/*/.lado`, the host's tmux socket folder → absent), `test_address_by_docker_host`,
  `test_token_off_command_lines` (no `ps` line of the host or the container holds the token),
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
- [ ] `docs/design/agent-api.md`: row 10 decided as (c), TCP with the token (the
  experiment's numbers: the socket refused on Docker Desktop, latency per call against the
  host's on both machines), "built" for the tests' backend, the shipped one still open; the
  client's `tcp://` address; the listener only a caller in the server opens.
- [ ] `docs/research/isolation-threats.md`: T13 taken for the tests' backend only (who can
  connect, from the experiment; the token the only guard; open for the shipped backend);
  T14 not needed (nothing in the container runs as root).
- [ ] `docs/design/agents.md`: D12's sentence; `docs/design/modules.md`: `errors.py`'s
  new classes, `execution.py`'s names.
- [ ] `openspec validate container-test-backend --strict`; the trial archive in a copy
  (`.lado/sdlc.md`, Checks). Commit: `Document the tests' container backend and decide TCP
  for a container agent (LAD-443)`.

## Task 7: Measurements and the manual check

- [ ] CI: the longest `integration` shard, the median of three runs of the pull request
  against three of `main` the same day (at most +5 %); the container job's time per cell
  before and after.
- [ ] Size: added, removed and net non-test lines; the test backend's lines apart.
- [ ] The pull request's manual check (the standing rules' traps): Linux first
  (`lado-check`, Kilo; the container tests if its user reaches Docker, else as the human
  decides), then the Mac (Docker Desktop, Claude Code): `make docker`, `uv run pytest -m
  container -n0 tests/container/test_container_contract.py
  tests/container/test_agent_in_container.py`, and a normal session on the branch; an
  agent's launch (start to idle) on the branch against `main`, sides alternated, on both
  machines (+20 % threshold).
