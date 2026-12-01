# Design: the Agent API's process-model record

## Context

The change is a document: `docs/design/agent-api.md`, new, linked from
`docs/design/agents.md` and `docs/design/modules.md`. Its approved text follows under
"The document" and is written into the file as it stands; the build changes it only for
facts found untrue against the code (and says so in its report). The rows' numbers are the
document's own; they are no step of a plan.

## Decisions of the change

- **D1. The record is a design document, not a spec.** Its rows are decisions and open
  items, with no rule the code can be checked against yet; the rules go into the protocol
  spec (`openspec/specs/agent-api`), a later change. So this change has no delta and is
  archived with `--skip-specs`.
- **D2. Sources by kind.** Each row names its source: the code (a module or constant), the
  plan in `docs/research/`, or the prototype with its number; the prototype is cited by its
  draft pull request #388, its measurements copied into the row, so the document stands
  when the pull request is closed and its branch deleted.
- **D3. No epic numbering.** The document names the plan's stages (M2a, M2b) and questions
  (Q-1, Q-2), which `docs/research/session-isolation-dev-plan.md` defines in the
  repository, but no step of the epic and no link into `docs/epics/`.
- **D4. Links.** `docs/design/agents.md` gets one sentence at its start (the halves' move
  and the process model, with the link); `docs/design/modules.md` gets the link in the
  lines of `agent_client.py` and `agent_api.py`. `AGENTS.md` is left as it is: the map
  points at `docs/design/agents.md`, which now points on; a line in Read more is for a
  document an agent needs in any task.

## The document

The file `docs/design/agent-api.md`, whole:

````markdown
# The Agent API: the process model

What runs where once agents reach LADO through the Agent API: the process that serves it,
where its entry is, what happens to the session loop, and what is still open. The hook and
`lado mcp` are already split into a client half (`agent_client.py`) and a server half
(`agent_api.py`) that run in one process ([agents.md](agents.md)); this record is the model
the move of the server half into `lado server` is built against. The protocol itself (the
version handshake, the token, event ids, retries, deadlines, the on-disk queue) is not here:
it is the spec `openspec/specs/agent-api`. The plan behind it:
[session-isolation-plan.md](../research/session-isolation-plan.md) (D2, section 6.1) and
[session-isolation-dev-plan.md](../research/session-isolation-dev-plan.md) (stages M2a and
M2b, the questions Q-1 to Q-11); the stages named below are that plan's.

Nothing here is built yet: today the two halves run in one process, and the session loop is
a process of its own (`loop.py`). A row's status says whether it is decided or open, and in
which stage it is built or decided.

## Sources

- **The code**, at commit `4626451a`, the one this record was written on.
- **The plan** above.
- **The prototype**: a throwaway end-to-end run of the two halves over a real socket of
  `lado server`, with the integration tests' fake agent in Docker containers (draft pull
  request [#388](https://github.com/ladohq/lado/pull/388), never merged). Its numbers were
  measured on a Mac (macOS 27.0, arm64, Docker Desktop, Engine 29.9.3) and on Linux without
  Docker; they are medians unless a row says otherwise.

## Decisions

| # | Decision | Options | Why | Status | Source |
|---|---|---|---|---|---|
| 1 | `lado server` is mandatory: one server per `LADO_HOME` serves the Agent API, and agents never touch LADO's files themselves | (a) optional as today, started by `lado ui`; (b) **mandatory** | Only a process outside the agents can hold LADO's state once agents run without `LADO_HOME` (the boundary of stage M2b); for a native install it is one announced change of the default | decided 2026-11-27; built in M2a, the default flips with its own CHANGELOG line | plan D2 and 6.1 |
| 2 | How it is kept up: `lado start`, any CLI command that needs the server, the hook client and `lado mcp` start it when it is not running (`server/run.start_background`), the clients once per call and never waiting past the hook's deadline, and only with the `LADO_HOME` their launch gave them (`providers/base.agent_env`), so a client starts the server of its own home and never `~/.lado` by default; a client without `LADO_HOME` (an agent in a container, M2b) starts nothing, and its call fails as in 6 until the server is up; in Docker the server is the container's command, so the image needs no change; `lado doctor` checks it answers; its crash goes to the error journal | (a) a system service (launchd, systemd); (b) **started on demand by whoever needs it** | (b) is how the session loop is kept up today (`loop.ensure`), needs no installer step per OS, and starts the server of the `LADO_HOME` the caller uses, which a service of the user's account would not | decided; built in M2a (automatic start) | plan 6.1; `loop.ensure`, `server/run.start_background`, `providers/base.agent_env`, `docker/Dockerfile` |
| 3 | The Agent API's socket: `<TMPDIR, else /tmp>/lado-<uid>/api-<h>.sock`, `<h>` the first 12 hex digits of the SHA-256 of the resolved `LADO_HOME`; the socket 600, its folder 700, the folder checked as the agents' temporary folders are (not a link, a folder, the user's own: `providers/base.make_temp_dir`); the server writes the path to `server.json` and gives it to agents in a variable; its periodic chores make the socket again when it is gone; the path stays the same across restarts, whoever starts the server (2), and is never under an agent's own temporary folder (a server a hook starts inherits the agent's `TMPDIR`, its folder `lado-<uid>/<session>/<agent>`); where the parent comes from so that it holds is open (below); a path over the limit stops the server with the path and the hint to set a shorter `TMPDIR` | (a) `LADO_HOME/agent-api.sock`; (b) a fixed `/tmp/lado-<uid>/agent-api.sock`; (c) **beside the agents' temporary folders, one per `LADO_HOME`** | A Unix socket's path is at most 104 bytes on macOS and 108 on Linux: (a) went over it in the prototype with a test's `LADO_HOME` (caught by a unit test), and a user's `LADO_HOME` may be as long. (b) is shared by two `LADO_HOME`s of one user (the tests, a developer's second LADO). (c) is about 80 bytes with macOS's usual `TMPDIR`. macOS and systemd-tmpfiles delete old files of `/tmp` and `TMPDIR`, hence the check in the chores. No fallback to another folder: a refusal names the path. The parent's source is open: the starter's `TMPDIR` without the launch's variables (`agent_env.without_launch`) is not enough, as a launch's `TMPDIR` replaced the layers' and the agent's hook would see `/tmp` where the human's terminal on macOS sees its own `TMPDIR`; options are the parent written at the first start and kept in `LADO_HOME`, or always `/tmp` (about 35 bytes) | decided, but for the parent's source, which is **open**; both decided and built in M2a (the Agent API's entry) | prototype (the unit test of the path's length); `providers/base.temp_path`, `runtime.py` (the launch's `TMPDIR`), `agent_env.without_launch` |
| 4 | The session loop's passes (`loop.run`: windows, starts, turns, the sweep) run in `lado server`, a thread per running session, under the same per-session lock (`loop.take_lock`), so a `lado loop` process and the server never both run one session's pass | (a) a `lado loop` process per session, as today; (b) **a thread per session in the server** | One process fewer per session; the server runs anyway (1); no agent's process starts LADO's own processes any more (today `start_session` from a supervisor's `lado mcp` starts a detached `lado loop`) | decided; built in M2a (the sessions' passes in the server) | plan 6.1; `loop.take_lock`, `loop.start` |
| 5 | The command `lado loop` goes with the in-process path, one minor release after the default flips; until then it stays for the old mode | (a) **removed with the old path**; (b) kept as a debugging command that refuses while the server runs the session | Only LADO itself starts it; a command nobody uses is kept true to the code for nothing | decided 2026-12-01; removed in M2a (the old path's removal) | plan, Q-1 and M2a (the old path's removal) |
| 6 | Agents keep LADO's tools across a restart of `lado server` (an update, a crash): a tool call while the server is down fails with a plain error that the server is unreachable and the call can be repeated, and the next call after the server is back works, without restarting the agent. Recommended mechanism: each tool call is a request of its own, no long-lived stream; the protocol spec decides it | (a) a long-lived stream per `lado mcp`, as in the prototype; (b) the front reconnects its stream; (c) **a request per tool call** | In the prototype `lado mcp` held one stream to the server; when the server stopped, the stream and `lado mcp` died, and the CLI (the fake agent, like the real CLIs) does not start its MCP server again: every later tool call failed (`BrokenPipeError` in the supervisor's window, twice) and the message to the human never arrived. (c) has no connection to lose and matches the hooks' requests with retries | the rule decided 2026-12-01; the mechanism in the protocol spec | prototype (the outage run, Mac and Linux) |
| 7 | What `lado server stop` does while sessions run (Q-2) | (a) **refuse, naming the sessions and the command that stops them (`lado stop --all`), with `--force` that stops anyway** (the plan's recommendation); (b) stop the sessions first, then itself; (c) stop only itself: the agents' hooks wait or queue and their tool calls fail until it is back (6) | `lado update` and `lado uninstall` already stop the sessions first; the choice is what a human typing the command expects. Input from the prototype: a stopped server cut every running agent off LADO's tools (6) | **open**; decided in M2a, before the default flips | plan, Q-2 |
| 8 | Tools run in the server's process, so what an agent launch needs (the environment's layers, `LADO_ENV_DIR`, `LADO_REPOS`, `LADO_AGENT_ENV`, the tmux socket) is the session's, recorded with it, never the server process's own environment | (a) the server's environment, as the prototype did; (b) **the session's** | In the prototype the workers `spawn_worker` started got the server's layers, and the server had to run on the sessions' tmux socket. One server serves every session of its `LADO_HOME`, so its own environment is nobody's | decided; built in M2a (the tools that start agents) and M2b (the agent's environment without LADO's variables) | prototype |
| 9 | The client half has an entry of its own that imports `agent_client` and not `lado.cli`; it reaches the server by the socket's path in a variable and needs no `LADO_HOME` for that (with one, on the host, it may start the server: 2), and its errors go to the server's error journal | (a) `lado hook` / `lado mcp` through `lado.cli`, as today; (b) **a light entry** | The import of `lado.cli` and `lado.hooks` is most of a hook's time: on the Mac with agents in containers a whole `lado hook` through the socket took 96.4 ms (p95 118.7, n=20), the client alone 26.9 ms (p95 35.6), the socket call itself 0.3 ms; on Linux without Docker 85 ms against 22.5 ms. Without `LADO_HOME` in the container the client's own journal would be lost with it | decided; built in M2a (the client transport) | prototype |
| 10 | The socket inside an agent's container: who makes it the agent's | (a) the container's entry, as root, changes its owner (the prototype: `chown` to the agent's uid); (b) whoever hands the socket out makes it with the agent's owner; (c) TCP with the token; (d) the socket's group | Docker Desktop shows a mounted socket as `root:root 0660` whatever it is on the host (`0600`, the user's), so the agent got `EACCES`. (a) works but needs an entry that starts as root, against rootless Docker, `--user` and `no-new-privileges`; (b) holds on native Linux, where a bind mount keeps the host's owner and mode (not measured in the prototype), and not on Docker Desktop, which shows every mounted socket as root's; (c) holds on Docker Desktop and costs 0.8 ms against 0.3 ms a call, but the port is open to every local process, the token its only guard; (d) gives it to gid 0 | **open**; decided where agents first run in a container (M2b, the second backend), leaning to (b) on native Linux and (c) on Docker Desktop | prototype (Mac, Docker Desktop) |
| 11 | Threads: the Agent API listens on an entry of its own beside the UI's port (not a mount on the UI's app, so no UI route is reachable on it), a thread per connection; a hook or a tool call holds its thread until it answers; the sessions' passes are a thread each (4) | (a) **a thread per connection**; (b) a pool with a cap | A session has a few agents and LADO a few sessions, so threads do not run short; a cap would make one slow call wait for another. What holds a thread long: the `session_start` hook waits until the agent's `lado mcp` is ready, up to 20 s (`hooks.MCP_READY_TIMEOUT`; 126 to 782 ms in the prototype, the first start of a fresh image the slowest), and a tool runs as long as it runs. The deadlines on both sides and the rule when the client gave up are the protocol spec's | the model decided; the deadlines open, in the protocol spec | plan (M2a's entry); prototype; `hooks.MCP_READY_TIMEOUT` |
````
