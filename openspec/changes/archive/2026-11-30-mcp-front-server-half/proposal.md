Task: LAD-332

## Why

Every agent's LADO MCP server is one process, `lado mcp` (`python -m lado.mcp_stdio`, as
each provider's config starts it). It does two jobs:

- **The front** (`mcp_stdio.Front`). It answers the first requests from a cache, and it
  reads and writes `lado.db` itself: the agent's row for its tool set (`Front._prepare`) and
  the launch's `mcp_ready` event (`Front._record_ready`).
- **The MCP SDK.** The front loads it in its main thread and talks to it over two pipes.

The coming Agent API moves LADO's state behind one server, and `lado mcp` becomes its
client, as `lado hook` already is (`agent_client`, `agent_api`). Today nothing marks that
line in `lado mcp`:

- the front module imports `lado.state` at its top;
- it checks the agent token itself (`agent_token.refusal` in `main`);
- it is wired to the in-thread SDK by hand.

As a result, neither the state nor the SDK can be moved behind a transport without
rewriting the front.

**Cause.** The front was written to make the start fast (the change
`mcp-server-fast-start`). It was one process that owns everything, and its two reads of
state went straight to `lado.state`.

Options weighed (the long-term cost of each):

- **A (taken).** The front reaches state only through the hook's two modules.
  - Three calls of `agent_client` are each served by `agent_api` in the same process: the
    token check at the start, the tool set, and `mcp_ready`.
  - The front talks to its MCP backend through one small interface (`McpBackend`). The
    in-thread SDK is its only implementation.
  - Cost: three short functions on each side of the seam and one backend class. The
    transport later replaces the bodies of the client's calls and adds a second backend;
    the front does not change.
- **B.** A second pair of modules for `lado mcp` (an MCP client and an MCP server half).
  - Cost: two server halves with two token checks to keep in step, and the transport
    would have to be built twice. This contradicts the brief's "one client, one server".
- **C.** Keep the reads in the front, behind lazy imports of `lado.state`.
  - Cost: the front module would pass the import test, but it would still own state. The
    seam would be cosmetic, and the next stage would rewrite it anyway.

## What Changes

- **`agent_client.py`** gets the `lado mcp` side of the seam:
  - `McpCall(session, agent, instance)`;
  - `mcp_refusal(token, call)`: why the token is refused, or None;
  - `mcp_tool_set(token, call)`: the agent's tool set; raises `Refused` for a refused
    token;
  - `mcp_ready(token, call)`.

  Each is a lazy `from lado import agent_api` and the same call there.
- **`agent_api.py`** serves them.
  - Each checks the token (`agent_token.refusal("mcp", …)`) before it reads any state.
  - Then it reads the agent's row and gives `mcp_stdio.tool_set` of it (a `SchemaError`
    is no row, as today), or records `MCP_READY` with the launch's instance (a
    `SchemaError` records nothing, as today).
  - Its imports of `hooks` and `providers` move into the hook functions, so loading
    `agent_api` for `lado mcp` costs what loading `state` and `agent_token` costs today
    (design D6).
- **`mcp_stdio.py`.** Its import loads none of `lado.state`, `lado.runtime`, `lado.tmux`.
  - `main` reads the token and refuses through `agent_client.mcp_refusal`, with the same
    text and exit as today, before it claims stdin and stdout.
  - `Front._prepare` gets the tool set through `agent_client.mcp_tool_set`, and
    `Front._record_ready` records through `agent_client.mcp_ready`.
  - The cache's folder comes from `lado_home.path()` (below).
  - `Front` talks to an `McpBackend`:
    - `load()` is the slow part, before the front's lock;
    - `open(token, call, record_ready)` gives an `McpStream` of `send_line`, `recv_line`
      and `run`.
    - The one implementation, `InThreadBackend`, wraps today's `load`, `mcp_server.build`,
      the two pipes and `mcp_server.serve`, with the threads and their order as they are.
- **`lado_home.py` (new)** holds the one rule of where `LADO_HOME` is (`LADO_HOME`, else
  `~/.lado`, not made). `state.home_path` is that function, and the front reads the cache
  folder by it without loading `lado.state` (D5).
- **Documents:**
  - docs/design/agents.md: `lado mcp`, its front and backend, and where the token is
    checked;
  - docs/design/modules.md: `mcp_stdio.py`, `agent_client.py`, `agent_api.py`,
    `lado_home.py`;
  - AGENTS.md's Layout: one module line.
- **A patch.** No schema change, no new tool, option or command. The argv and environment
  of `lado mcp` stay the same. Nothing a user or an agent sees changes. No CHANGELOG line.

## Scope

- Code:
  - new modules: `src/lado/lado_home.py`;
  - changed: `src/lado/mcp_stdio.py`, `src/lado/agent_client.py`, `src/lado/agent_api.py`,
    `src/lado/state.py` (`home_path`).
  - Not changed: `src/lado/mcp_server.py` (`build`, `serve` and its use of
    `mcp_stdio.tool_set`/`instructions` keep their signatures, D8).
- Tests:
  - `tests/test_lazy_imports.py`: the front loads no state;
  - a new `tests/test_mcp_halves.py`: the three calls, the token before any read, the
    backend seam;
  - `tests/integration/test_mcp_start.py`: an agent configured as by the previous release,
    with and without a token, lists and calls tools;
  - the whole suite otherwise unchanged.
- Documents: docs/design/agents.md, docs/design/modules.md, AGENTS.md's Layout.

## Out of scope

- **A remote backend, a socket, a server process.** These are the next stage's work. The
  backend interface is shaped for one, but only the in-thread SDK implements it.
- **Moving the answer cache** (`LADO_HOME/mcp-cache/`). It stays where it is and is read by
  the front, as the brief says. Moving it belongs to the later step that moves the agent's
  files out of `LADO_HOME`.
- **The table of event classes per CLI.** A separate task.
- **The front's error journal through the server half.** A failure of the front's threads
  or of its cache still journals by `lado.telemetry` in the front's process, imported only
  on that error. The hook's client does the same through `hook_done` today. A journal call
  across the seam belongs to the transport, which will decide what a client may write
  (D9).
- **The in-thread backend checking the token again.** It runs in the process that checked
  the token at its start; a remote backend will check the token it is opened with (D3).
- **Running a real older release in a test.** That would need PyPI and the network inside
  the suite. The previous release's configuration is tested instead, and the real old
  process under a new install is the manual check's first part (D11).
- **A CHANGELOG line.** Nothing a user sees changes.

## Acceptance criteria

- **AC-1.** `import lado.mcp_stdio` in a fresh process loads none of `lado.state`,
  `lado.runtime`, `lado.tmux`. A unit test in `tests/test_lazy_imports.py` checks this and
  is seen red first.
- **AC-2.** The front reads the agent's tool set and records `mcp_ready` only through
  `agent_client`.
  - A unit test with the calls replaced checks that the front's cache key follows the
    tool set the server half gave, and that `mcp_ready` is recorded once, by that call.
  - `tests/test_mcp_stdio.py` stays green and unchanged.
- **AC-3.** The server half checks the token before any read of state.
  - `agent_api.mcp_tool_set` with a token of another launch raises `Refused`, without a
    call of `state.get_agent`.
  - `agent_api.mcp_ready` with such a token records nothing.
  - Both log the refusal to `hooks.log` and journal it as `mcp:token`.
  - These unit tests are seen red with the check removed.
  - `lado mcp` with a wrong token still exits before it answers anything, with the same
    line. The tests of `main` stay unchanged.
- **AC-4.** The front talks to its backend only through `McpBackend`. A unit test runs the
  front with a fake backend:
  - the backend gets the client's lines in order;
  - its answers reach the client, but the ones to what the front answered from the cache;
  - its error at `run` ends `Front.run` with that error.

  `tests/test_mcp_stdio.py`, `tests/test_mcp_server.py`, and the integration tests
  `tests/integration/test_mcp_start.py` and `tests/integration/test_mid_turn_messages.py`
  stay green and unchanged.
- **AC-5.** An agent whose `lado mcp` entry is as the previous release writes it (the same
  argv and environment) lists the tools and calls a tool through this version's `lado mcp`.
  This holds both with a token and without one (an agent launched before tokens; one
  `no agent token` line in `hooks.log`). An integration test with the fake agent checks it.
- **AC-6.** The first `tools/list` on a warm cache is not slower than on main by more than
  30 ms. The measure is the median of 20 runs of the probe of the change
  `mcp-server-fast-start`, on main and on the branch, recorded in the pull request.
- **AC-7.** The documents and checks:
  - docs/design/agents.md and docs/design/modules.md say so;
  - `openspec validate mcp-front-server-half --strict` passes;
  - `make lint`, `make test`, the integration tests and `ci-ok` are green, the smoke
    `tests/smoke/probe_mcp.py` and the tool-call smoke too;
  - `make test-live-local` passes for the four CLIs on the pull request's head.
- **AC-8.** The manual check of the pull request passes on the human's macOS and on the
  Linux host with Kilo:
  - an update in place under a running session, with the agents calling LADO's tools (a
    message, a worker's report, an artifact);
  - `lado stop` and `lado start`, each agent calling a tool, and "ready" after the start;
  - the way back to the previous release.

## Impact

- **Users and agents:** nothing changes, and the start stays as fast (AC-6).
- **Agents launched before the update:** their `lado mcp` keeps running on the code it
  loaded. A new `lado mcp` of the same configuration serves them, because the argv and
  environment do not change. The way back works the same way. The documents and the
  checklist still give it in the usual order: `lado stop`, the install, `lado start`.
- **Kits:** nothing changes. The rule is the same for every agent, role, kit and provider.
- **Specs:** a new capability `mcp-front-halves`. The capabilities `agent-token` (the
  refusal of `lado mcp`) and `mcp-server-start` (the cache, `mcp_ready`) hold unchanged.
