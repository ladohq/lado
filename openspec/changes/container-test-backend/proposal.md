Task: LAD-443

## Why

The core reaches agents through three seams: `ExecutionBackend` (`execution.py`),
`GitWorkspace` (`git_workspace.py`) and the launch bundle (`Provider.render` and
`materialize`, `providers/base.py`), and names every path it hands them as a handle of a
place (`places.py`). All three have one implementation, the local one, and every place is
this machine. Nothing yet shows that they carry a second place: that an agent can run
where `LADO_HOME` and LADO's tmux socket do not exist and still reach `lado server`
through the Agent API. Until something runs there, every later step of moving the agent
away from LADO's files rests on an untested claim, and nothing catches a new piece of the
core that bypasses a seam.

Root cause: a seam with one implementation proves only that the local code was moved
behind it, not that the interface is complete; the gaps show only when a second
implementation, at a place that lacks LADO's files, runs the same cases.

Options weighed (`design.md` D1):

- A (taken): a container backend under `tests/` (never shipped) that runs the fake agent
  in a Docker container, its own `Place` and handles, a git workspace that runs git in the
  container, and the fake provider's bundle materialized there; the fake agent is
  launched through the seams in the order the runtime launches an agent, and its hooks
  and MCP calls are answered by the test's `lado server`; one contract test runs the same
  cases against the local backend and the container one. Long-term cost: ~600-800 test
  lines and ~150-200 product lines (the neutral error base, the TCP transport);
  the next step's CI cell and every later place reuse the backend and the contract.
- B: the whole `runtime.start_session` on the container place. Proves more, but the
  runtime still writes LADO's own launch files on this machine (`env.json` and its PATH
  check, the agent's temporary folder, the token's key record, commit authors, the GitHub
  and GitLab CLIs' configs, lead skills): making them place-aware is the work of the
  later steps that move them, and doing it here would be most of those steps in one,
  with product changes the step's frame does not allow.
- C: the contract test only, both backends driven by hand with a shell program, no agent.
  Cheapest; but it never shows the Agent API reached from the second place, which is the
  point of the step.

## What Changes

- **A container place for the tests** (`design.md` D2, D3): `tests/container_place.py`
  (new) with `ContainerPlace`, a `places.Place` with the container's name, its handles
  (the repository, a worker's worktree, an agent's folder, all paths in the container),
  `ContainerBackend` (an `ExecutionBackend`: one container per session, a tmux server of
  its own inside it on a socket that is not LADO's, `popup` refused by name) and
  `ContainerGitWorkspace` (a `GitWorkspace` that runs the same git commands in the
  container).
- **The fake agent in the container** (`design.md` D4, D6): the fake provider renders
  its bundle for a folder of the container place and materializes it into the container;
  the agent's window runs with the launch's environment and no other (not the image's);
  it reaches the server by the transport of D5; its hooks and MCP calls are answered.
- **The transport** (`design.md` D5): TCP with the launch's token. The experiment showed
  a mounted Unix socket does not work on Docker Desktop at all; TCP works on both machines.
  The client connects to a `tcp://<host>:<port>` address; `lado server`'s Agent API can
  open a TCP listener beside its socket, only on loopback or a private address, never a
  wildcard or global one; no path of the product opens it, only the tests' server does;
  every call without a valid token is refused, as on the socket.
- **The session's place in the tests** (`design.md` D7): the place of a session is
  chosen by the tests alone, in the test process and in the test's `lado` processes
  (`fake_provider.py`), from a registry the test writes; `places.of` stays `LOCAL` in the
  product; nothing is stored.
- **One contract, two backends** (`design.md` D8): `tests/backend_contract.py` (new)
  holds the cases (start, alive, agents, launch, type, kill, kill the session, terminal
  bytes and size, the attach command, the optional popup; the workspace's verbs); run
  against the local backend under the marker `integration` and against the container one
  under `container`.
- **What does not work there yet, listed** (`design.md` D9): each gap is a strict
  expected failure in the container test, named by what it lacks and the change that ends
  it; an expected failure that starts passing fails the run.
- **Carried items** (`design.md` D10-D13): one neutral base class for the backends'
  errors (`ExecutionError`, `ProgramMissing` in `errors.py`; tmux's subclass them); the
  import test catches `execution.tmux.<name>`; the environment rule at a container place
  written down; `LADO_CONTAINER=1` looked at in the container run.
- **Docs**: `docs/testing.md` (the container backend, the contract, the known gaps),
  `docs/design/agent-api.md` (record row 10 decided, with the experiment's numbers),
  `docs/research/isolation-threats.md` (T13: TCP taken for the tests' backend only, who can
  connect; T14: not needed), `docs/design/modules.md` (`errors.py`, `execution.py`).

## Scope

In: `tests/container_place.py`, `tests/backend_contract.py`,
`tests/integration/test_backend_contract.py`, `tests/container/test_container_contract.py`,
`tests/container/test_agent_in_container.py` (new); `tests/integration/fake_provider.py`
(render and materialize at the container place, the registry's install);
`tests/container/conftest.py` and `container_helpers.py` where the new tests need a
fixture; `tests/test_execution_imports.py`; `tests/test_execution.py` for the base class;
`src/lado/errors.py`, `src/lado/tmux.py`, `src/lado/execution.py` (the error base);
`src/lado/agent_client.py` (a TCP address), `src/lado/server/agent_socket.py` (the TCP
listener), their unit and integration tests; the docs above.

## Out of scope

- A shipped container backend or any place a user can choose (the epic's decision Q7a):
  the backend lives under `tests/`.
- The whole session start on the container place (option B): the runtime's own launch
  files stay on this machine; each is a listed gap with the change that moves it.
- Any schema change (the epic's decision B1): a session's place is not stored.
- A way for users to open the TCP listener (a flag, a variable, a setting): only the
  tests open it; the shipped backend decides its transport again.
- A mounted Unix socket for Linux beside TCP (the human's choice): one transport, so CI's
  Linux run checks the same path the Mac uses.
- Moving LADO's own files to the agent's folder, the agent's environment without LADO's
  variables, the git credential helper through the Agent API: later changes; here they
  are listed gaps.
- Codex, OpenCode, Kilo and Claude Code in the container: only the fake agent runs
  there; the real CLIs' bundles come with their changes.
- The CI cell that runs agents on the container backend with canaries: the next change.
- Copying skills instead of linking them: the container cannot see the kits' folders;
  a listed gap.
- A server restart while a container agent runs (the listener's port changes): a listed
  gap for the shipped backend.

## Impact

- Code: product ~+150-200 lines (`errors.py`, `tmux.py`, `execution.py`, `agent_client.py`,
  `server/agent_socket.py`), the tests' backend
  and contract ~600-800 lines, counted apart in the build report (past ~600 net non-test
  lines: ask the human).
- Behaviour: none for users. The same sessions, files, command lines, rows and launch
  record (`tests/data/launch_bundle/` unchanged); `SCHEMA_VERSION` unchanged.
- Tests: the contract on both backends; the agent in the container; the strict expected
  failures; the import test widened.
- CI: the container job (amd64 and arm64, two shards) runs the new container tests; its
  time before and after in the build report; the longest integration shard against
  `main` the same day (+5 % at most).
- Speed: an agent's launch on the branch against `main` on both machines (+20 %
  threshold).
- Security: a TCP listener exists only in the tests' server; its reach (every local user,
  on Linux every container, the token the only guard) is written into the threat model's
  T13; nothing changes for a user's LADO.
- Release: no user-visible change, no CHANGELOG line; by itself a patch; ships in 0.53.0
  with the rest of its series.
