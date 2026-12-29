## 0. Baseline

- [ ] 0.1 (open: measured from CI after the pull request's runs, with 7.1, reported in the
  build report) `main`'s three integration runs of the day noted (the longest shard each) and
  the container job's time per cell on `main`. Check: the run ids and numbers in the build
  report.
- [x] 0.2 The experiment's results (Linux and Docker Desktop for Mac) in `design.md`'s
  "Experiment", and D5 decided from them (TCP with the token) before the build. Check: the
  section filled; the reports are the run's artifacts `linux-experiment` and
  `mac-experiment-report`.

## 1. The neutral errors and the import rule (D10, D11)

- [x] 1.1 `errors.py`: `ExecutionError`, `ProgramMissing`; `tmux.TmuxError` and
  `TmuxMissing` under them; `execution.ExecutionError` and `Missing` name them. Check:
  `tests/test_execution.py::test_tmux_errors_are_neutral_execution_errors`,
  `::test_a_missing_tmux_is_program_missing`; `make test`.
- [x] 1.2 `tests/test_execution_imports.py` catches `execution.tmux.<name>`. Check:
  `::test_no_module_reaches_tmux_through_execution`, red once on purpose.

## 1b. The Agent API over TCP (D5)

- [x] 1b.1 `agent_client.py`: a `tcp://host:port` address connects over TCP. Check:
  `tests/test_agent_client.py::test_tcp_address_connects_over_tcp`,
  `::test_nothing_listens_at_tcp_address`.
- [x] 1b.2 `server/agent_socket.py`: `Entry.listen_tcp(host)`, refusals before binding,
  stopping and closing with the entry; no product caller. Check:
  `tests/test_agent_socket.py::test_listen_tcp_refuses`, `::test_listen_tcp_on_loopback`,
  `::test_no_product_caller_of_listen_tcp`.
- [x] 1b.3 `fake_provider.py`'s server opens it under `LADO_TEST_AGENT_TCP`. Check:
  `uv run pytest -m integration -n auto tests/integration/test_agent_api_tcp.py` (hook over
  TCP, no and wrong token refused, stops with the server, none opened by itself).

## 2. The container place and backend (D2, D3, D5, D6, D12)

- [x] 2.1 `tests/container_place.py`: `ContainerPlace`, `ContainerBackend` (all required
  verbs; `popup` refused by name), the agent's TCP address from `docker info` (Docker
  Desktop: loopback, `host.docker.internal`; Linux: the bridge's gateway), `env -i` for the
  container's tmux, the environment with the token in a 0600 file. Check: the container contract's
  backend cases (4.2).
- [x] 2.2 `ContainerGitWorkspace`: the local workspace's git through `docker exec`, the
  place's environment, the verbs outside git acting in the container or refused by name.
  Check: the container contract's workspace cases (4.2); the host variable not seen.

## 3. The fake agent at the container place (D1, D4, D6, D7)

- [x] 3.1 `fake_provider.py`: `render` with the container's script paths for a container
  folder, `materialize` into the container, `install` under `LADO_TEST_PLACES`. Check:
  `uv run pytest tests/test_launch_bundle.py -n0` (the record equal).
- [x] 3.2 `container_place.install` and `launch_fake`. Check: 5.1's tests.

## 4. The contract on both backends (D8)

- [x] 4.1 `tests/backend_contract.py` and `tests/integration/test_backend_contract.py`.
  Check: `uv run pytest -m integration -n auto tests/integration/test_backend_contract.py`.
- [x] 4.2 `tests/container/test_container_contract.py`. Check: `uv run pytest -m container
  -n0 tests/container/test_container_contract.py` (after `make docker`).

## 5. The skeleton and its gaps (D8, D9, D13)

- [x] 5.1 `tests/container/test_agent_in_container.py`: hooks recorded, tools answered,
  a delivered message reaches the agent, LADO's paths absent, the address by Docker's host,
  the token off command lines, no image variable in the agent's environment. Check: `uv run pytest -m
  container -n0 tests/container/test_agent_in_container.py`.
- [x] 5.2 `KNOWN_GAPS` as strict expected failures, reasons in words; one forced XPASS
  shown red once. Check: the run's report lists each as xfailed.
- [x] 5.3 `LADO_CONTAINER` on the agent's side: the grep in the build report; a change
  only if a path reads it. Check: the build report.

## 6. Docs

- [x] 6.1 `docs/testing.md`, `docs/design/agent-api.md` (row 10 decided: TCP with the
  token, the experiment's numbers; the client's TCP address; the listener only the tests
  open), `docs/research/isolation-threats.md` (T13: taken for the tests' backend only, who
  can connect; T14: not needed, nothing runs as root), `docs/design/agents.md` (D12), `docs/design/modules.md`.
  Check: `openspec validate container-test-backend --strict` and the trial archive.

## 7. Measurements and the manual check

- [ ] 7.1 (open: needs the pull request's three CI runs, measured on the review's
  visits) CI: the longest integration shard (median of three against `main`'s, +5 % at
  most); the container job's time before and after. Check: the numbers in the build
  report.
- [x] 7.2 Size: added, removed and net non-test lines, the test backend's lines apart.
  Check: the build report.
- [ ] 7.3 (open: the runners' check after the review; the container tests ran on
  lado-check during the build) The pull request's manual check, Linux first, then the Mac (Docker Desktop): the
  container tests, a normal session on the branch, the launch timing against `main`
  (+20 %). Check: the runners' reports.
