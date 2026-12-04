Task: LAD-374

## Why

In `server` mode (`LADO_AGENT_API=server`) every hook of an agent and the front of its
`lado mcp` reach LADO through `lado server`, but nothing starts that server: only `lado ui`
does, and only the human runs it. What it costs today:

- **A session in `server` mode without a server is deaf.** `lado start` launches the agents;
  their hooks find no socket, retry for 10 s, and queue what they learned; `lado mcp` exits
  after its 10 s with "LADO server is unreachable", and the CLI does not start it again.
  Nothing tells the human why.
- **A message typed while the server was down hangs.** The sweep holds a typed message's
  retype and failure while no server runs ("The server holds back retyping after its own
  start"): right, as its receipt may wait in the launch's queue, but with nobody to start
  the server the message is neither confirmed, nor typed again, nor failed, and its sender
  is not told.
- **`lado doctor` says nothing about the server**, though in `server` mode LADO does not
  work without it.
- **A server that died unseen** (killed, out of memory, an interpreter crash) leaves no trace
  but a `server.json` that the next command quietly removes.
- **A flaky integration test** (LAD-373): `test_server_outage.py::
  test_a_queue_is_read_when_the_socket_is_made_again` fails about once in three runs in
  `server` mode, on `main` too, and turns `ci-ok` red on pull requests.

Root causes. The spec decided that whoever needs the server starts it (the record's decision
2, `openspec/specs/agent-api`: "The client reaches the server by the socket's path and
starts it only with its own home"), and that part was left for later: the client's transport
gives up or queues, and `lado start` never looks for a server. The flaky test reads the
feed's notice as soon as the agent turns idle, but the server applies a queued batch's
events first and adds the notice after the batch (`agent_socket._apply_folder`, then
`_notice`): the test sometimes looks between the two.

Options weighed for keeping the server up (`design.md` D1):

- A (taken, as the record decided): started on demand by whoever needs it, the way the
  session loop is kept up today (`loop.ensure`): `lado start` and `lado attach`, the hook's
  client and the front of `lado mcp`, each with the `LADO_HOME` it runs under. Nothing per
  OS, and the server is always the caller's home's. Long-term cost: one light starter module
  shared by the CLI and the clients; the clients' path to it goes away for agents without
  `LADO_HOME` (agents in containers), which start nothing.
- B: a system service (launchd, systemd user unit). An installer step per OS, and a
  service of the user's account serves `~/.lado` only, not a test's or a second LADO's home.
- C: only `lado start` starts it, the clients never. A server that dies under a running
  session stays down until the human acts; the hung messages stay.

Options weighed for LAD-373 (`design.md` D10):

- A (taken): the test waits for the notice (`wait_for`), then checks that it stays one. The
  check is as strict as before: exactly one notice, and it must come.
- B: the server adds the notice in the transaction of the batch's first event. One notice
  per outage needs the whole batch (its count, its span), so it would be written before it
  is known; nothing a user sees is wrong today (the notice follows the event by
  milliseconds).

## What Changes

- **The server starts when it is needed** (`server` mode only):
  - `lado start` (every form, the resume included) starts the server of its `LADO_HOME`
    before it launches an agent and waits until it answers, saying so in one line; when the
    server does not come up, the start is refused with the server's reason and `server.log`;
  - `lado attach` starts it when it is down, without waiting, as it starts a session's loop;
  - an agent's hook and the front of its `lado mcp` start it when they find no server
    listening on the socket: once per process, only with the `LADO_HOME` their launch gave
    them, never waiting past their budget; a client without `LADO_HOME` starts nothing;
  - two starters at once leave one server: the server's lock decides, and a server started
    in the background that finds another running exits quietly;
  - a failing start is not repeated by every hook: one start per `LADO_HOME` per 10 s.
- **A message typed while the server was down is confirmed once**: the agent's hook starts
  the server, and the receipt arrives live or from the queue, as the spec's hold expects.
- **The started server runs with the caller's settings, not its launch**: `LADO_HOME`, the
  tmux socket, the Agent API's mode, the workspace and the outside folder; never an agent's
  token, config folders or temporary folder. `server.log` says who started it.
- **LADO's own stops keep the server down**: `lado update` holds the server's lock from the
  server's stop to its resume, and `lado uninstall` to its end, so a hook of an agent being
  stopped cannot start the server meanwhile.
- **`lado doctor` has a line `LADO server`**: whether the server runs, and whether its
  Agent API answers on its socket. In `server` mode a failing check (`FAIL`) when either is
  not so; in the default mode an `info` line. doctor starts nothing.
- **The error journal gets the server's crash**: a server found to have ended without its
  own cleanup gets one line, and so does a refused start of a server started in the
  background, whose output nobody reads.
- **LAD-373**: the flaky test waits for the notice; its cause is shown by a red run first.
- **Tests**: the integration tests that need a stopped server keep it down by holding its
  lock; `test_update_process.py` and `test_uninstall_process.py` run in both modes.
- Docs: `docs/design/agent-api.md` (the start on demand, its "Not built yet"),
  `docs/design/agents.md`, `docs/design/modules.md` (the starter), `docs/cli.md`
  (`lado start`, `lado attach`, `lado doctor`, `lado server stop` in `server` mode,
  `server.log`), `docs/testing.md` (keeping a server down). CHANGELOG `### Improved`:
  `lado doctor` shows the server, wording approved by the human.

## Scope

In: the start on demand by `lado start`, `lado attach`, the hook's client and the front of
`lado mcp` in `server` mode; the starter's environment, lock, quiet loser and 10 s
throttle; the refusal of `lado start` when the server does not come up; update's and
uninstall's hold of the server's lock; `lado doctor`'s `LADO server` line in both modes; the
journal lines of a dead server and of a refused background start; the LAD-373 fix; the
tests that keep a server down; the update and uninstall process tests in both modes; a
container test that the image's server answers on its socket. Tests at the unit and
integration layers in both modes, the container test, a live run, the manual check on
macOS, Linux and the Docker image.

Out of scope:

- The server mode as the default: a later change; until then nothing changes in the default
  mode but doctor's `info` line.
- What `lado server stop` does while sessions run: a later change decides it (refuse with
  `--force`, or stop the sessions first). Until then a hook started after the stop starts the
  server again; `docs/cli.md` says so.
- The sessions' passes in the server, and tool calls over the socket: later changes. The
  session loop does not start the server: a typed message's own prompt-submit hook does.
- Agents without `LADO_HOME` (agents in containers): they start nothing, by the spec;
  whoever runs them keeps the server up.
- A system service (launchd, systemd): option B above.
- The Docker image's entry: the server is already the container's command; a container test
  checks that its socket answers, and nothing in the image changes.

## Capabilities

### Modified Capabilities

- `agent-api`: who starts the server and how (the clients' start once per process, the
  lock, the throttle, the started server's environment); `lado start` and `lado attach` in
  `server` mode; the hold of a typed message ends with the start on demand.
- `doctor`: the `LADO server` line in both modes.
- `error-journal`: a dead server and a refused background start are written.
- `uninstall`: the server stays down while the uninstall runs.
- `test-processes`: a test keeps a server down by its lock; no test is pinned to the
  default mode for want of a start on demand.

## Impact

- Code: a new light module `src/lado/server_start.py` (the starter, the standard library
  and `lado.interpreter` only); `src/lado/agent_client.py` (the start in the transport);
  `src/lado/agent_env.py` (`without_launch` moved to a light place, shared);
  `src/lado/server/run.py` (`start_background` through the starter, the hidden
  `--started-by`, the quiet loser, the log's rotation after the lock, the dead server's
  line); `src/lado/runtime.py` (`start_session`'s ensure), `src/lado/cli.py` (`lado start`'s
  line, `lado attach`, `lado server --started-by`), `src/lado/self_update.py`,
  `src/lado/uninstall.py` (the lock held), `src/lado/doctor.py` (the line).
- No schema change, no new dependency, no MCP tool change. A hidden option of `lado server`
  (`--started-by`), not shown in its help. Version: the unreleased 0.51.0 already holds a
  minor; this change adds no further bump.
- Tests: unit (`tests/test_agent_client.py`, `tests/test_server_start.py`,
  `tests/test_doctor.py`, `tests/test_server_runs.py`, `tests/test_self_update.py`,
  `tests/test_uninstall.py`),
  integration with the fake agent in both modes, the container test, a live run of the four
  CLIs.
