## Context

The code at `4a1fbe4a` (main after the place handles). The three seams and what each
assumes of the place today:

| Seam | Its local implementation | What it assumes of this machine |
|---|---|---|
| `ExecutionBackend` (`execution.py`) | `LocalBackend`: tmux on a socket (`tmux.py`) | the socket's server runs here; `cwd` resolved by `Handle.local_path()` |
| `GitWorkspace` (`git_workspace.py`) | `LocalGitWorkspace`: `trusted_git` on this machine, with the session's environment (or the server's, for the UI's reads) | the repository and worktrees are folders here; a few verbs touch the folder outside git (locks, removal of a leftover folder) |
| The launch bundle (`providers/base.py`) | `Provider.render` (pure, writes a folder's paths as text of its place), `Provider.materialize` (`write` here, LADO's interpreter for `${LADO}`, then `first_hook_blocker`) | `materialize` refuses a handle of another place |

Around them, the runtime's launch (`runtime._start_session`, `spawn_worker`,
`_before_window`, `_launch_env`, `_command`) writes LADO's own files of an agent on this
machine: `env.json` (read by `lado.agent_env` in the window, after a PATH check against the
host's PATH), the agent's temporary folder under `/tmp/lado-<uid>`, the token's key record,
commit authors, the GitHub and GitLab CLIs' configs, lead skills; and gives the agent
LADO's variables (`providers.agent_env`: `LADO_HOME`, `LADO_TMUX_SOCKET`,
`LADO_AGENT_API_ADDRESS`, the launch token, ...).

The Agent API: `lado server` listens on `/tmp/lado-<uid>/api-<h>.sock` (folder 0700,
socket 0600, `server/agent_socket.py`); the client (`agent_client.py`) connects to the
path in `LADO_AGENT_API_ADDRESS` over `AF_UNIX` and sends the launch's token. The record
(`docs/design/agent-api.md`, row 10) left open how an agent in a container gets that
socket: Docker Desktop shows a mounted socket as `root:root 0660`, so an agent of another
uid got `EACCES` in the prototype; native Linux keeps the host's owner and mode (not
measured).

The container tests (`tests/container/`, marker `container`) drive the `docker` CLI
against LADO's image (`LADO_TEST_IMAGE`, else `lado:local`, `make docker`), name every
object with the run's prefix and reap leftovers; CI runs them on amd64 and arm64 in two
shards each.

## Goals / Non-Goals

Goals: a second place that lacks LADO's home and tmux socket; the three seams carry it;
the fake agent launched there reaches the server and is answered; one contract run on both
backends; every gap listed, red when it closes unnoticed; the transport decided by
measurement.

Non-goals: a shipped backend; the whole session start at the second place; any schema
change; real CLIs in the container; the CI cell with canaries.

## Decisions

### D1. The skeleton launches through the seams in the runtime's order, not through `start_session`

A test helper, `container_place.launch_fake(session, agent, ...)`, does what the runtime
does for one agent, with the runtime's own public pieces where they are place-neutral:

1. records the session and the agent as the runtime does (the same `state` functions;
   the repository and the agent's working folder are the container's paths, the rows
   keep a handle's text as for every place);
2. renders the fake provider's bundle for the agent's folder, a handle of the container
   place (`Provider.render`, unchanged);
3. builds the launch's environment from `providers.agent_env(agent)` and the bundle's
   `launch.env`, with `LADO_AGENT_API_ADDRESS` the TCP address of D5 and
   `PATH`, `HOME`, `TMPDIR` the container's own; the variables `agent_env` gives that name
   this machine (`LADO_HOME`, `LADO_TMUX_SOCKET`, ...) are passed as they are and listed as
   gaps (D9);
4. materializes the bundle into the container (D4);
5. starts the agent's window with `ContainerBackend.start_host` (the first agent) or
   `launch`.

`runtime.start_session` and `spawn_worker` on a container place are out: `_command`'s
`env.json` and its PATH check, the temporary folder, the login checks, the repository's
tool, commit authors, the CLIs' configs and lead skills are this machine's, and each is a
gap with the change that moves it (option B of the proposal, declined). The helper names
the runtime's functions it mirrors in its docstring, so a change of the runtime's order is
seen in review.

### D2. `ContainerPlace`: a `Place` with the container's name, handles in the container

```python
@dataclass(frozen=True)
class ContainerPlace(places.Place):
    container: str  # the Docker container's name (the run's prefix + the session)
```

`places.Place` is already an open dataclass; no product change is needed for a place that
adds a value. Its handles: the repository `/work/repo`, a worker's worktree
`/work/repo/.lado/worktrees/<session>/<worker>` (the runtime's convention, so the rows
read the same), an agent's folder `/agent/<session>/<agent>`. None of them is under the
host's `LADO_HOME` or `/tmp/lado-<uid>`: the container never sees either path (a test
asserts it, D9).

### D3. `ContainerBackend` and `ContainerGitWorkspace` in `tests/container_place.py`

`ContainerBackend(ExecutionBackend)`, `place` its `ContainerPlace`, `socket = None`:

- **One container per session**, started by `start_host` from LADO's image with its
  entrypoint replaced by `tini` and a process that waits; `--user` the host's uid and gid; `--label` and name with the run's prefix (`container_helpers.PREFIX`), so the
  run's reaping covers it; the repository is copied in, not mounted (the workspace's git
  runs on the container's own files, never on a folder the host also opens), the fake agent's scripts mounted read-only at
  `/lado-tests` (D6); no folder of the host's `LADO_HOME` or `/tmp/lado-<uid>` is mounted
  (the Agent API is reached over TCP, D5).
- **Its own tmux server** inside, on `/run/agent/tmux.sock` (`tmux -S`), never `-L lado`
  and never under `/tmp/tmux-<uid>`: `start_host` makes the session and the first window,
  `launch` a window, `alive` is the container running and `has-session`, `agents` is
  `list-windows`, `kill` `kill-window`, `kill_session` removes the container, `type_text`
  types literally and then submits as the local backend does.
- **The terminal**: `open_terminal` makes a viewer session inside the container's tmux
  linked to the agent's window (the same labels and options as the local one) and returns
  `Viewer(name, ["docker", "exec", "-it", <container>, "tmux", "-S", <socket>, "attach",
  ...], size)`; `terminal_size`, `close_terminal`, `close_viewers` act in the container;
  `attach_command` is `docker exec -it ... attach`.
- **`popup`**: not overridden, so it raises `Unsupported("popup", backend)` as the
  interface says for a backend without one.
- **Its errors**: `ExecutionError` (D10) with docker's stderr; `ProgramMissing` when
  `docker` cannot run.
- It reuses `tmux.py`'s argument builders only where they are separate functions; it
  adds no parameter to `tmux.py` for the container.

`ContainerGitWorkspace(LocalGitWorkspace)` overrides only how a command runs and how a
handle is read: `_here` serves a handle of its place and returns its path text; `_run`
(and `_in_english`, `add_worktree`) runs the same `git` arguments in the container by LADO's
own `lado.trusted_git` of the image (`docker exec ... python -c`), so the same `-c`
neutralisers and the replaced common folder of the content commands apply there, with the
place's environment (D12). A verb that touches the folder outside git (whether a worktree's
folder is there, the worktree lock, the `info/exclude` file the local verbs edit) is
overridden to act on the container's files; the contract covers the verbs the runtime's
launch, a worker's spawn and its finish and a run's start use (D8: `exclude_worktrees`,
`leftover` and `remove_leftover`, `remove_work` among them).

### D4. The bundle materialized into the container

`FakeProvider.materialize` (test code) serves a handle of a `ContainerPlace`: it calls
`base.write(bundle, staging, python=<the image's interpreter>)` into a staging folder under
the test's temporary folder, then copies the staging folder into the container's agent
folder with the files owned by the agent's user (`tar` through `docker exec -i --user`),
and returns `(launch, Blocker())` (the fake agent asks for no trust there). Its links
(skills, absolute host paths) are written as links whose targets the container cannot see:
a gap (D9). `base.write` and `Provider.materialize` are unchanged; the product's
`materialize` still refuses a foreign handle, as its spec says.

### D5. The transport: TCP with the launch's token, a listener only the tests open

Decided by the experiment (its section below) and the human: a mounted Unix socket does not
cross Docker Desktop's file sharing at all (`EOPNOTSUPP` for every user, root included), so
the one transport that works on both machines is TCP, the agent's token its guard.

- **The client** (`agent_client._Connection`): an address `tcp://<host>:<port>` in
  `LADO_AGENT_API_ADDRESS` connects over TCP (the host a name or an IP literal); any other
  address is a Unix socket's path, as today. Everything above the connection (headers,
  token, retries, `why_unreachable`) is the same.
- **The listener** (`server/agent_socket.py`): `Entry.listen_tcp(host) -> str` opens a TCP
  listener beside the entry's Unix socket, on port 0 of `host`, serving the same handler,
  sharing the entry's stopping (503 while the server stops) and closed with it; it returns
  the address `tcp://<host>:<port>`. It refuses, opening nothing, a host that is not an IPv4
  literal (the tests' hosts are IPv4), an unspecified address (`0.0.0.0`, `::`), a global one (`ipaddress.is_global`)
  and a multicast one: it listens only on loopback or on a private address of the machine.
- **Only the tests open it.** No path of the product calls `listen_tcp`: `lado server`,
  `lado start`, the UI and every variable of LADO leave it closed. The test's `lado server`
  (`fake_provider.py`) opens it when the test variable `LADO_TEST_AGENT_TCP` names the host
  (wrapping `run.open_agent_api`), and writes the address to the file the variable
  `LADO_TEST_AGENT_TCP_FILE` names, for the test to read.
- **The address the container uses**: on Docker Desktop (`docker info` says `Docker
  Desktop`) the listener is on `127.0.0.1` and the agent's address is
  `tcp://host.docker.internal:<port>` (it resolves by default there); on native Linux the
  listener is on the default bridge's gateway, read from `docker network inspect bridge`
  (never written into the code), and the agent's address is that IP. A host listener on
  `127.0.0.1` is not reachable from a Linux container, and `--network host` would join the
  container to every loopback service of the host: both declined.
- **The token** is the only guard, so: every request over TCP is refused without a valid
  token of the launch it names, as the Agent API already refuses every request without one
  (the requirement "Every request carries the agent token..."); a token is one launch's;
  it reaches the container in the environment file of D6, never on a command line, in
  `docker` arguments or in a log.
- **Who else can connect** (written down from the experiment): any local user of the host
  (a loopback listener), and on Linux any container of the machine (the bridge's gateway),
  each answered 401 without the token. Another machine reaches the bridge's address only
  through a route added on purpose to the host (Docker enables forwarding); the listener
  never binds an address of an outside interface. Accepted for the tests' backend; the
  shipped backend decides again (the threat model's T13).
- **Speed**: about 1 ms a call through TCP or the socket alike on Linux, 0.86 ms from a
  container on the Mac against 0.15 ms on the host (record row 10 rechecked).
- A server restart gives the listener a new port; the agent's address names the old one: a
  listed gap for the shipped backend (D9), not a case of this change.

### D6. The image and the agent's environment

The agent's container is LADO's image (the same `IMAGE` the container tests use): it has
the branch's wheel, Python, git and tmux. Its image-wide variables (`LADO_CONTAINER`,
`LADO_REPOS`, `LADO_ENV_DIR`, `CLAUDE_CONFIG_DIR`, ...) do not reach the agent: its tmux
server and windows start with `env -i` and the launch's environment only (D1 step 3).
That environment holds the launch's token, so it never goes on a command line, into
`docker` arguments or `tmux -e`: it is written as a 0600 file of the agent's user into the
agent's folder in the container (by the same `tar` as the bundle), and the window runs
`python -m lado.agent_env <file> <argv>` of the image's LADO, which reads and removes it,
as the window does on this machine. The
fake agent's scripts (`tests/integration/fake_agent.py`, `fake_provider.py`) are mounted
read-only at `/lado-tests`; the fake provider's `render` writes those paths into the
argv and the hooks' commands when the folder is a handle of a `ContainerPlace`, the host's
paths otherwise (the launch record unchanged).

### D7. A session's place in the tests: a registry the test writes, read in each test process

`places.of` stays `LOCAL` in the product. `container_place.install(registry)` replaces
`places.of`, `execution.for_session` and `git_workspace.for_session` in the calling process
so that a session named in the registry (a JSON file: session -> container) gets its
`ContainerPlace`, `ContainerBackend` and `ContainerGitWorkspace`, and every other session
the local ones. The test process calls it through `monkeypatch`; `fake_provider.py` calls
it at start when the test variable `LADO_TEST_PLACES` names the registry, so the test's
`lado server` (started on demand from that file) delivers messages, answers tools and runs
a finish through the container backend. No column, no stored value, no product variable.

### D8. One contract, two backends

`tests/backend_contract.py` holds the cases as functions of a `Contract` fixture value (a
backend, a workspace, a session name, a way to read a window's text and a terminal's bytes,
a handle factory). Cases, each run on both:

- start a host in a folder of the place, `alive` true, `agents` names the first window;
  `launch` a second, `agents` names both;
- `type_text` reaches the program (a program that writes each line it reads to a file of
  the place, read back);
- `open_terminal` gives a viewer whose argv, run under a pseudo-terminal, prints bytes of
  the agent's window (a marker the program printed); `terminal_size` its size;
  `close_terminal` removes it; `close_viewers` removes the home's viewers;
- `attach_command` names the session;
- `kill` a window, `agents` no longer names it; killing a gone window is fine;
  `kill_session`, `alive` false;
- a plain path or a handle of the other place is refused by name before anything runs;
- `popup`: the local backend opens it on an attached client (as today, its own test),
  the container one raises `Unsupported` naming the verb;
- the workspace: `has_commit`, `current_branch`, `branches`, `add_worktree` with a new
  branch, `worktrees` lists it, `work_state` counts an uncommitted file, `has_changes`,
  `tip`, `gone`, `remove_worktree`, `delete_branch`, `prune_worktrees`, `merged`,
  `exclude_worktrees` and `include_worktrees`, `leftover` and `remove_leftover`,
  `remove_work`.

`tests/integration/test_backend_contract.py` (marker `integration`) runs them on
`LocalBackend` on the test's tmux socket and `LocalGitWorkspace` in a temporary
repository; `tests/container/test_container_contract.py` (marker `container`) on the
container ones. The same case ids on both, so a case missing on one side shows in the
report.

`tests/container/test_agent_in_container.py` runs the skeleton: the fake agent launched by
D1; its session-start hook recorded by the server (the agent's state in the database);
MCP calls answered (`list_agents` names it; `send_message` to the human shows in the
session's feed); a message
typed into it by the server's delivery reaches it; in the container `LADO_HOME`'s path,
`~/.lado` and LADO's tmux socket do not exist.

### D9. The gaps: strict expected failures, named by what ends them

`tests/container/test_agent_in_container.py` keeps the list `KNOWN_GAPS`, one test per gap,
each asserting the state the epic wants and marked `xfail(strict=True, reason=...)`: the
reason says what is missing and which change ends it in words ("ends when the agent's
logs move to its own folder"), never a step number or a link to the epic's files. A gap
that starts passing fails the run (XPASS strict), so its entry is removed in the change
that closes it. The list starts with:

| Gap | Ends when |
|---|---|
| `hooks.log` is written under the host's `LADO_HOME` (not in the container: the hook's log is lost) | the agent's logs move to its own folder |
| the on-disk queue under `LADO_HOME` is not reachable from the container | the queue moves to the agent's folder |
| the CLIs' config and state folders under `LADO_HOME` (the fake agent's come in the bundle) | the CLIs' folders move to the agent's folder |
| `LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS` in the agent's environment | the agent's environment drops LADO's variables |
| `env.json`, the agent's temporary folder, the token's key record, commit authors, the GitHub and GitLab CLIs' configs, lead skills: written by the runtime on this machine | each moves to the agent's folder (its change named in the reason) |
| the bundle's skill links point at the host's kits' folders | skills are copied, not linked, for a place that cannot see them |
| a server restart gives the TCP listener a new port, which the running agent does not learn | the shipped backend hands the address out anew |

The developer may find more on the way; each is added to the list the same way, never
skipped.

### D10. A neutral base for the backends' errors

`errors.py` gets `ExecutionError(RuntimeError)` ("an action on an agent's process
failed"; not a `LadoError`, which `runtime.REFUSALS` would take for a refusal of the core,
changing how every tmux failure is told) and `ProgramMissing(ExecutionError)` ("the backend's program cannot run at
all"). `tmux.TmuxError` subclasses `ExecutionError`, `tmux.TmuxMissing` subclasses
`TmuxError` and `ProgramMissing`; `execution.ExecutionError` and `execution.Missing` name
the neutral classes; `NoSocket` stays tmux's (a socket is tmux's notion). Every `except`
of the core keeps catching what it caught: a `TmuxError` is an `ExecutionError` as before.
The container backend raises the neutral ones.

### D11. The import test catches `execution.tmux.<name>`

`tests/test_execution_imports.py` fails when a module other than the allowed ones reads
the attribute `tmux` of the module `lado.execution` (`execution.tmux.x`, under any alias of
`lado.execution`), naming the module; red once on purpose. `tests/test_place_handles.py`
needs no change: the new backend is under `tests/` and its verbs are the interface's.

### D12. The environment rule at a container place

On this machine the UI's git reads run on the server's environment and a finish's git on
the session's (the record's decision 8). At a container place the host's layers mean
nothing: `ContainerGitWorkspace` runs git with the place's own environment (the container's
`PATH`, `HOME` and the same neutralising variables), whatever environment `for_session` is
given, and says so in its docstring; the test asserts a host variable given in `env` does
not reach the container's git. `docs/design/agents.md` gets one sentence: the rule is the
local place's; a place runs its git with its own environment.

### D13. `LADO_CONTAINER=1`

LADO's image sets it image-wide, so every process of LADO's container has it, agents
included. The container test asserts the agent's environment lacks it (D6's `env -i`). In
LADO's real image an agent's `lado` calls read it only through `update.in_container()`,
which no hook or tool path calls; the developer confirms by a grep in the build report and
changes nothing unless a path that reads it is found on the agent's side.

## Experiment

`container-experiment.py` (run artifact), its own HTTP server on the host with a Unix
socket (folder 0700, socket 0600) and TCP listeners with a bearer token, 300 calls per path
(a new connection each, as LADO's client).

**Linux** (`lado-check`: Ubuntu 22.04, Docker 27.0.3, not rootless, amd64; 2026-12-29):

| Path | Seen in the container | Result | Latency median (p95) |
|---|---|---|---|
| the host itself, Unix socket | 1003:1003 0600 | 200 | 0.888 ms (1.150) |
| the host itself, TCP 127.0.0.1 | | 200 | 1.004 ms (1.277) |
| mounted socket, `--user 1003:1003` | 1003:1003 0600 (the host's owner and mode kept) | 200 | 0.968 ms (1.329) |
| mounted socket, `--user 0:0` | same | 200 (root passes the mode: no user namespace) | 0.977 ms |
| mounted socket, `--user 1003:0` | same | 200 (by the uid) | 0.990 ms |
| mounted socket, `--user 12345:12345` | the folder 0700; `EACCES` | refused | |
| TCP via `host.docker.internal` (host-gateway) to 127.0.0.1 | | connection refused | |
| TCP on the bridge gateway 172.17.0.1 | | 200 | 1.133 ms (1.420) |
| TCP 127.0.0.1 with `--network host` | | 200 | 1.116 ms (1.390) |

Who else: any container (one given nothing, one on its own network) reaches a listener
on the bridge gateway, the token its only guard (401 without or with a wrong one); a
127.0.0.1 listener is any local user's by the kernel's rules (another user not tested:
no `sudo -n`). The socket's mode keeps other uids out, not a root container. Every path
costs about 1 ms on this machine, the socket no slower than TCP; record row 10's 0.3 ms
and 0.8 ms were the Mac's.

**Docker Desktop for Mac** (the human's MacBook Air, arm64, macOS 27.2.1, Docker Desktop
4.102.0 with engine 29.10.1, VirtioFS, host networking off; 2026-12-29):

| Path | Seen in the container | Result | Latency median (p95) |
|---|---|---|---|
| the host itself, Unix socket | 501:0 0600 | 200 | 0.142 ms (0.296) |
| the host itself, TCP 127.0.0.1 | | 200 | 0.154 ms (0.229) |
| mounted socket, `--user 501:20`, `0:0`, `501:0`, `12345:12345` | the folder as the container's user; the socket `EOPNOTSUPP` | refused for every user | |
| TCP via `host.docker.internal` to the host's 127.0.0.1 | | 200 (401 without or with a wrong token) | 0.859 ms (1.229) |
| TCP 127.0.0.1 with `--network host` | | connection refused | |

Who else: a container given nothing and one on its own network both reach the host's
loopback listener through `host.docker.internal` (it resolves by default), the token
their only guard.

Reading for D5: the mounted socket works on native Linux (the host's owner and mode kept)
and not at all on Docker Desktop, where record row 10's `root:root 0660` no longer shows
(`EOPNOTSUPP` instead). TCP works on both: through `host.docker.internal` to a loopback
listener on the Mac, through a listener on the bridge's gateway on Linux. One transport
for both machines, so CI's Linux run exercises the same path the Mac uses.

## Risks / Trade-offs

- The test helper mirrors the runtime's launch order (D1); a change of the runtime is not
  seen by it automatically. Mitigation: its docstring names the functions; the gaps list
  shrinks as the runtime becomes place-aware, and the later steps replace the helper with
  the runtime itself.
- The TCP listener (D5) is guarded by the token alone and reachable by every local user
  and, on Linux, every container: acceptable only for the tests, which alone open it;
  recorded in T13's row; the shipped backend must decide again.
- LADO's image is large; the agent's container reuses the one the container tests built,
  so no second build. A run of the container job grows by the new tests' time (reported).
- `docker exec` per git call is slower than local git; the contract's git cases are few.
