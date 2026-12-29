# A test-only container backend and a contract test: design

Task: LAD-443. Change: `openspec/changes/container-test-backend/`.

## What the user sees

Nothing. Sessions, agents, the UI, the CLI and Docker behave as before and are no slower;
the same files, command lines and rows; the launch record unchanged. What changes is in
the tests: the fake agent also runs in a Docker container, where LADO's home folder and
its tmux socket do not exist, and still talks to `lado server`; one set of checks runs
against both ways of running agents; what the container still lacks is listed and
checked, so the next steps see each gap close.

Out: a container backend users can choose; LADO's whole session start inside a
container; any schema change; real agent CLIs in the container; the CI cell with
canaries (the next change); any way for a user to open the Agent API on TCP.

## Root cause

The three seams (`ExecutionBackend`, `GitWorkspace`, the launch bundle) and the place
handles each have one implementation, the local one. A seam with one implementation
proves only that the local code moved behind it; whether the interface is complete, and
whether an agent can reach the server without LADO's paths, shows only when a second
implementation at a place without those paths runs the same cases.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | A container backend under `tests/`, the fake agent launched through the seams in the runtime's order, the contract on both backends, the gaps as strict expected failures | ~600-800 test lines, ~150-200 product lines; the next CI cell and every later place reuse it |
| B | The whole `runtime.start_session` on the container place | The runtime's own launch files (`env.json`, temporary folder, token record, authors, CLI configs, lead skills) made place-aware now: most of the later steps in one, product changes the frame forbids |
| C | The contract only, no agent | Never shows the Agent API reached from the second place |

A against ROADMAP.md: the stages "an OS user or a container per session" each add a place
and its backend; the contract is what each of them must pass, and the gaps list is the
work left between this change and them. Against AGENTS.md: neutral core (the container
backend uses the interfaces only; the fake agent stands for every provider, the real
CLIs' bundles are later changes, said so); one source of truth (a session's place chosen
in one function, by the tests; nothing stored); no silent drops (every gap a strict
expected failure; the popup refused by name); only what is used (no product hook for
places; the TCP listener has one caller, the tests' server, and no option opens it).

## The design

- **`tests/container_place.py`**: `ContainerPlace(places.Place)` with the container's
  name; handles in the container (`/work/repo`, the worktrees under it, `/agent/<session>/
  <agent>`); `ContainerBackend` (one container of LADO's image per session, its own tmux
  server on `/run/agent/tmux.sock`, the terminal through `docker exec -it`, `popup`
  refused by name); `ContainerGitWorkspace` (the local workspace's git commands through
  `docker exec`, the place's own environment); `install(registry)` (D7) and
  `launch_fake(...)` (D1).
- **The fake provider** renders the container's script paths into the argv and hooks
  when the folder is a container handle, and materializes the bundle into the container
  (staging folder, then `tar` as the agent's user).
- **The transport** (D5, by the experiment and the human): TCP with the launch's token. A
  mounted socket does not cross Docker Desktop's file sharing (`EOPNOTSUPP` for every
  user). The client takes a `tcp://host:port` address; `Entry.listen_tcp(host)` opens a
  listener beside the socket, loopback or private addresses only; only the tests' server
  calls it: `127.0.0.1` reached as `host.docker.internal` on Docker Desktop, the bridge's
  gateway (read from Docker) on Linux. Reach: every local user and, on Linux, every
  container, each refused without the token.
- **The contract** (`tests/backend_contract.py`), run by
  `tests/integration/test_backend_contract.py` and `tests/container/test_container_contract.py`.
- **The skeleton and its gaps** (`tests/container/test_agent_in_container.py`): the agent
  answered, LADO's paths absent, `KNOWN_GAPS` as strict expected failures.
- **Product**: `ExecutionError` and `ProgramMissing` in `errors.py`, tmux's errors under
  them; the import test widened; the client's TCP address and the server's TCP listener.

Every decision with its reason: `openspec/changes/container-test-backend/design.md`
D1-D13. The experiment's results: its section "Experiment".

## Tests per requirement

| Requirement | Test | Layer |
|---|---|---|
| No module reaches tmux through the execution module | `tests/test_execution_imports.py::test_no_module_reaches_tmux_through_execution` (red once on purpose) | unit |
| A backend's errors share one neutral base | `tests/test_execution.py::test_tmux_errors_are_neutral_execution_errors`, `::test_a_missing_tmux_is_program_missing`; `tests/container/test_container_contract.py::test_container_errors_are_neutral` | unit, container |
| The same contract runs against every backend | `tests/integration/test_backend_contract.py` and `tests/container/test_container_contract.py`, the cases of `tests/backend_contract.py` (D8), same ids | integration, container |
| An agent at a place without LADO's files reaches the server | `tests/container/test_agent_in_container.py::test_hooks_recorded`, `::test_tools_answered_and_messages_delivered`, `::test_lado_paths_absent` | container |
| What the second place lacks is listed and expected | `tests/container/test_agent_in_container.py::test_gap[<name>]` (strict xfail each); one turned XPASS on purpose once, shown red | container |
| The container agent reaches the Agent API over TCP with its token | `tests/container/test_agent_in_container.py::test_address_by_docker_host`, `::test_token_off_command_lines` | container |
| The client reaches a TCP address as well as a socket's path | `tests/test_agent_client.py::test_tcp_address_connects_over_tcp`, `::test_nothing_listens_at_tcp_address`; `tests/integration/test_agent_api_tcp.py::test_hook_over_tcp` | unit, integration |
| The Agent API listens on TCP only when a caller opens it, and never on a reachable address | `tests/test_agent_socket.py::test_listen_tcp_refuses[0.0.0.0, ::, 8.8.8.8, localhost]`, `::test_listen_tcp_on_loopback`; `tests/integration/test_agent_api_tcp.py::test_server_opens_no_tcp_by_itself`; `tests/test_agent_socket.py::test_no_product_caller_of_listen_tcp` (an AST walk) | unit, integration |
| A call over TCP without a valid token is refused | `tests/integration/test_agent_api_tcp.py::test_no_token_refused`, `::test_wrong_token_refused` | integration |
| The TCP listener stops with the server's socket | `tests/integration/test_agent_api_tcp.py::test_tcp_listener_stops_with_server` | integration |
| (nothing changes for users) | the whole suite unchanged; `tests/data/launch_bundle/` equal; the manual check on both machines | all, manual |
