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
canaries (the next change); a TCP port in `lado server`.

## Root cause

The three seams (`ExecutionBackend`, `GitWorkspace`, the launch bundle) and the place
handles each have one implementation, the local one. A seam with one implementation
proves only that the local code moved behind it; whether the interface is complete, and
whether an agent can reach the server without LADO's paths, shows only when a second
implementation at a place without those paths runs the same cases.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | A container backend under `tests/`, the fake agent launched through the seams in the runtime's order, the contract on both backends, the gaps as strict expected failures | ~600-800 test lines, ~40 product lines; the next CI cell and every later place reuse it |
| B | The whole `runtime.start_session` on the container place | The runtime's own launch files (`env.json`, temporary folder, token record, authors, CLI configs, lead skills) made place-aware now: most of the later steps in one, product changes the frame forbids |
| C | The contract only, no agent | Never shows the Agent API reached from the second place |

A against ROADMAP.md: the stages "an OS user or a container per session" each add a place
and its backend; the contract is what each of them must pass, and the gaps list is the
work left between this change and them. Against AGENTS.md: neutral core (the container
backend uses the interfaces only; the fake agent stands for every provider, the real
CLIs' bundles are later changes, said so); one source of truth (a session's place chosen
in one function, by the tests; nothing stored); no silent drops (every gap a strict
expected failure; the popup refused by name); only what is used (no product hook for
places, no TCP listener).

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
- **The transport**: the Agent API's socket file mounted at `/run/lado/api.sock`; the
  agent's process as the host's uid, in group 0 where the socket shows as root's (Docker
  Desktop); no TCP (D5, by the experiment).
- **The contract** (`tests/backend_contract.py`), run by
  `tests/integration/test_backend_contract.py` and `tests/container/test_backend_contract.py`.
- **The skeleton and its gaps** (`tests/container/test_agent_in_container.py`): the agent
  answered, LADO's paths absent, `KNOWN_GAPS` as strict expected failures.
- **Product**: `ExecutionError` and `ProgramMissing` in `errors.py`, tmux's errors under
  them; the import test widened.

Every decision with its reason: `openspec/changes/container-test-backend/design.md`
D1-D13. The experiment's results: its section "Experiment".

## Tests per requirement

| Requirement | Test | Layer |
|---|---|---|
| No module reaches tmux through the execution module | `tests/test_execution_imports.py::test_no_module_reaches_tmux_through_execution` (red once on purpose) | unit |
| A backend's errors share one neutral base | `tests/test_execution.py::test_tmux_errors_are_neutral_execution_errors`, `::test_a_missing_tmux_is_program_missing`; `tests/container/test_backend_contract.py::test_container_errors_are_neutral` | unit, container |
| The same contract runs against every backend | `tests/integration/test_backend_contract.py` and `tests/container/test_backend_contract.py`, the cases of `tests/backend_contract.py` (D8), same ids | integration, container |
| An agent at a place without LADO's files reaches the server | `tests/container/test_agent_in_container.py::test_hooks_recorded`, `::test_tools_answered_and_messages_delivered`, `::test_lado_paths_absent` | container |
| What the second place lacks is listed and expected | `tests/container/test_agent_in_container.py::test_gap[<name>]` (strict xfail each); one turned XPASS on purpose once, shown red | container |
| The container agent reaches the Agent API by its mounted socket | `tests/container/test_agent_in_container.py::test_socket_as_seen`, `::test_no_tcp_listener_added` | container |
| (nothing changes for users) | the whole suite unchanged; `tests/data/launch_bundle/` equal; the manual check on both machines | all, manual |
