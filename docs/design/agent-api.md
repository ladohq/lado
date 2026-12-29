# The Agent API: the process model

What runs where now that agents reach LADO through the Agent API: the process that serves
it, where its entry is, what happened to the session loop, and what is still open. The hook
and `lado mcp` are split into a client half (`agent_client.py`) and a server half
(`agent_api.py`) ([agents.md](agents.md)); the move of the server half into `lado server`
is done (stage M2a), and this record is the model it was built against, kept true to the
code. The protocol itself (the
version handshake, the token, event ids, retries, deadlines, the on-disk queue) is not here:
it is the spec [`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md). The plan behind it:
[isolation-plan.md](../research/isolation-plan.md) (D2, the stages M2a and M2b, the open
question Q-7, the decided Q-1, Q-2, Q-3 and Q-12); the stages named below are that plan's.
"Plan 6.1" and the other questions name the full research before its cleanup, at commit
[`d59ab4a1`](https://github.com/ladohq/lado/tree/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research)
(`session-isolation-plan.md`, `session-isolation-dev-plan.md`).

Built so far: the Agent API's entry in `lado server` (decisions 3 and 11, "The entry as
built" below), which processes each hook event once and keeps the client's deadline ("Hook
events in the server" below), its client (decision 9, "The client as built" below), the
on-disk queue of what a hook could not hand to the server ("The on-disk queue" below), and
the sessions' passes in the server (decision 4, "The sessions' passes in the server"
below). Every agent reaches LADO through the server, which runs while sessions do; the old
path, where the two halves ran in the agent's own process and the session loop was a
process of its own, is gone (0.53.0), and an agent it launched that is still running fails
cleanly ("An older launch" below). A row's status says
whether it is decided or open, and in which stage it is built or decided.

## Sources

- **The code**: first written on commit `4626451a`; each "as built" section below follows
  main as it changes.
- **The plan** above.
- **The prototype**: a throwaway end-to-end run of the two halves over a real socket of
  `lado server`, with the integration tests' fake agent in Docker containers (draft pull
  request [#388](https://github.com/ladohq/lado/pull/388), never merged). Its numbers were
  measured on a Mac (macOS 27.0, arm64, Docker Desktop, Engine 29.9.3) and on Linux without
  Docker; they are medians unless a row says otherwise.

## Decisions

| # | Decision | Options | Why | Status | Source |
|---|---|---|---|---|---|
| 1 | `lado server` is mandatory: one server per `LADO_HOME` serves the Agent API, and agents never touch LADO's files themselves | (a) optional as today, started by `lado ui`; (b) **mandatory** | Only a process outside the agents can hold LADO's state once agents run without `LADO_HOME` (the boundary of stage M2b); for a native install it is one announced change of the default | decided 2026-11-27; built in M2a; LADO's default since 0.52.0, the only way since 0.53.0 | plan D2 and 6.1 |
| 2 | How it is kept up: `lado start`, `lado attach`, the hook client and `lado mcp` start it when it is not running (`server_start`), the clients once per process and never waiting past the hook's deadline, and only with the `LADO_HOME` their launch gave them (`providers/base.agent_env`), so a client starts the server of its own home and never `~/.lado` by default; a client without `LADO_HOME` (an agent in a container, M2b) starts nothing, and its call fails as in 6 until the server is up; in Docker the server is the container's command, so the image needs no change; `lado doctor` checks it answers; its crash goes to the error journal | (a) a system service (launchd, systemd); (b) **started on demand by whoever needs it** | (b) is how the session loop is kept up today (`loop.ensure`), needs no installer step per OS, and starts the server of the `LADO_HOME` the caller uses, which a service of the user's account would not | decided; built: `lado start`, `lado attach`, the hook client and the front of `lado mcp` (The start on demand below) | plan 6.1; `loop.ensure`, `server_start`, `server/run.ensure`, `providers/base.agent_env`, `docker/Dockerfile` |
| 3 | The Agent API's socket: `/tmp/lado-<uid>/api-<h>.sock`, `<h>` the first 12 hex digits of the SHA-256 of the resolved `LADO_HOME`; the parent is **always `/tmp`**, whoever starts the server, and the starter's `TMPDIR` is not used; the socket 600, its folder `lado-<uid>` 700, the folder checked as the agents' temporary folders are (not a link, a folder, the user's own: `providers/base.make_temp_dir`); a folder another user made first stops the server with an error naming the path (a refused start, never a takeover); the server writes the path to `server.json` and gives it to agents in a variable; its periodic chores make the socket again when it is gone; the path stays the same across restarts, whoever starts the server (2), and is never under an agent's own temporary folder (`lado-<uid>/<session>/<agent>`); its length is fixed (about 35 bytes, at most 42 with a 10-digit uid) whatever `LADO_HOME` and `TMPDIR` are, so no setting can take it over the limit: the server needs no length check and no "set a shorter `TMPDIR`" hint, and a unit test asserts the path does not grow with a long `LADO_HOME` or `TMPDIR` | (a) `LADO_HOME/agent-api.sock`; (b) a fixed `/tmp/lado-<uid>/agent-api.sock`; (c) **beside the agents' temporary folders, one per `LADO_HOME`**. The parent's source: (c1) the starter's `TMPDIR` without the launch's variables (`agent_env.without_launch`); (c2) the parent written at the first start and kept in `LADO_HOME`; (c3) **always `/tmp`** | A Unix socket's path is at most 104 bytes on macOS and 108 on Linux: (a) went over it in the prototype with a test's `LADO_HOME` (caught by a unit test), and a user's `LADO_HOME` may be as long. (b) is shared by two `LADO_HOME`s of one user (the tests, a developer's second LADO). (c1) is not enough: a launch's `TMPDIR` replaced the layers', and the agent's hook would see `/tmp` where the human's terminal on macOS sees its own `TMPDIR`. (c2) keeps a remembered state that can go stale. (c3) gives the same path to every starter (the human's terminal, a CLI command, a hook with an agent's `TMPDIR`), about 35 bytes, far below the 104-byte limit, and nothing remembered. macOS and systemd-tmpfiles delete old files of `/tmp`, hence the check in the chores. No fallback to another folder: a refusal names the path | decided; the parent decided 2026-12-02 (always `/tmp`, the human's answer to question #9931); built (`server/agent_socket.py`, the folder's check `providers/base.own_folder`, a check every 2 s instead of the chores' 10 minutes; the variable `LADO_AGENT_API_ADDRESS` gives agents the path, `providers/base.agent_env`) | prototype (the unit test of the path's length); `providers/base.temp_path`, `providers/base.make_temp_dir`, `runtime.py` (the launch's `TMPDIR`), `agent_env.without_launch`; question #9931 |
| 4 | The session loop's passes (`loop.passes`: windows, starts, turns, the sweep) run in `lado server`, a thread per running session, under a per-session lock (`loop.take_lock`), so another process and the server never both run one session's pass | (a) a process of its own per session, as before; (b) **a thread per session in the server** | One process fewer per session; the server runs anyway (1); no agent's process starts LADO's own processes any more (the server makes a supervisor's start: start_session in the server below) | decided; built (The sessions' passes in the server below); the process of its own removed in 0.53.0 | plan 6.1; `loop.take_lock`, `loop.passes`, `server/run.Keeper` |
| 5 | The command of the session loop's process goes with the in-process path, one minor release after the default flips | (a) **removed with the old path**; (b) kept as a debugging command that refuses while the server runs the session | Only LADO itself starts it; a command nobody uses is kept true to the code for nothing | decided 2026-12-01; removed with the old path in 0.53.0 | plan, Q-1 and M2b (the old path's removal) |
| 6 | Agents keep LADO's tools across a restart of `lado server` (an update, a crash): a tool call while the server is down fails with a plain error that the server is unreachable and the call can be repeated, and the next call after the server is back works, without restarting the agent. The mechanism, taken by the protocol spec: each tool call is a request of its own, no long-lived stream | (a) a long-lived stream per `lado mcp`, as in the prototype; (b) the front reconnects its stream; (c) **a request per tool call** | In the prototype `lado mcp` held one stream to the server; when the server stopped, the stream and `lado mcp` died, and the CLI (the fake agent, like the real CLIs) does not start its MCP server again: every later tool call failed (`BrokenPipeError` in the supervisor's window, twice) and the message to the human never arrived. (c) has no connection to lose and matches the hooks' requests with retries | decided 2026-12-01: a request per tool call ([`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md)) | prototype (the outage run, Mac and Linux) |
| 7 | What `lado server stop` does while sessions run (Q-2) | (a) **refuse, naming the sessions and the command that stops them (`lado stop --all`), with `--force` that stops anyway** (the plan's recommendation); (b) stop the sessions first, then itself; (c) stop only itself: the agents' hooks wait or queue and their tool calls fail until it is back (6) | `lado update` and `lado uninstall` already stop the sessions first; the choice is what a human typing the command expects. Input from the prototype: a stopped server cut every running agent off LADO's tools (6) | decided 2026-12-15 (the human at LAD-406's design gate): (a), refused while sessions run, a `lado.db` it cannot read refuses nothing; built (`server/run.stop_by_hand`, docs/cli.md); `lado ui --host`/`--port` moves a running server instead of the hint to stop it first | plan, Q-2; LAD-406 |
| 8 | Tools run in the server's process, so what an agent launch needs (the environment's layers, `LADO_ENV_DIR`, `LADO_REPOS`, `LADO_AGENT_ENV`, the tmux socket) is the session's, recorded with it, never the server process's own environment | (a) the server's environment, as the prototype did; (b) **the session's** | In the prototype the workers `spawn_worker` started got the server's layers, and the server had to run on the sessions' tmux socket. One server serves every session of its `LADO_HOME`, so its own environment is nobody's | decided; built for hook events: their server half takes the model server, the keys and the tmux socket from the launch's files, LADO's kept keys and the session's record (`sessions.environment`, "Hook events in the server"); built for the sessions' passes: the session's timings, recorded with the socket ("The sessions' passes in the server"); built for `list_models`: the sources of the agents' layers (`LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS`, the login shell's starting variables), never a secret's value, recorded in the same record, and an `inherit` session's environment sent by its front with the call ("list_models in the server"); built for `finish_worker`: its git on the agents' environment resolved from that record, its tmux on the recorded socket ("finish_worker in the server"); built for the run tools: `flow_start`'s git, a run's end and the UI's Finish and gate answer on the agents' environment resolved from that record, their tmux on the recorded socket ("The run tools in the server"); built for `spawn_worker`: the worker's layers resolved once per call from that record, every git of the call on them, the launch's own settings (`LADO_ENV_DIR`, `LADO_REPOS`, the tests' `LADO_TEMP_PARENT`) from the record, its window on the recorded socket ("spawn_worker in the server"); the other tools that start agents in M2a (the rest of the session's environment, into the same record) and M2b (the agent's environment without LADO's variables) | prototype |
| 9 | The client half has an entry of its own that imports `agent_client` and not `lado.cli`; it reaches the server by the socket's path in a variable and needs no `LADO_HOME` for that (with one, on the host, it may start the server: 2), and its errors go to the server's error journal | (a) `lado hook` / `lado mcp` through `lado.cli`, as today; (b) **a light entry** | The import of `lado.cli` and `lado.hooks` is most of a hook's time: on the Mac with agents in containers a whole `lado hook` through the socket took 96.4 ms (p95 118.7, n=20), the client alone 26.9 ms (p95 35.6), the socket call itself 0.3 ms; on Linux without Docker 85 ms against 22.5 ms. Without `LADO_HOME` in the container the client's own journal would be lost with it | decided; built: `hook_entry.py` and the transport of `agent_client.py` ("The client as built"); measured on Linux (aarch64 container, 20 runs): a hook through `lado.cli` 81.5 ms, the light entry 72.5 ms with the old in-agent server half and 39 ms through the socket | prototype; the measurement of the client's pull request |
| 10 | How an agent in a container reaches the Agent API | (a) the container's entry, as root, changes a mounted socket's owner; (b) whoever hands the socket out makes it with the agent's owner; (c) **TCP with the token**; (d) the socket's group | Measured on both machines (LAD-443, 2026-12-29): a mounted socket does not cross Docker Desktop's file sharing at all (`EOPNOTSUPP` for every user, root included; the `root:root 0660` the prototype saw no longer shows), so (a), (b) and (d) fail there; on native Linux (Docker 27) it keeps the host's owner and mode and works for the agent's uid. TCP works on both: through `host.docker.internal` to a loopback listener on Docker Desktop, on the default bridge's gateway on Linux (a loopback listener is not reachable from a Linux container; `--network host` would join the container to every loopback service of the host). A call costs about 1 ms on Linux, socket or TCP alike, and 0.86 ms from a container on the Mac against 0.15 ms on the host. One transport for both, so the Linux CI checks the path the Mac uses; the token is the only guard (isolation-threats T13) | **built for the tests' container backend**: the client takes a `tcp://<host>:<port>` address, `Entry.listen_tcp` opens a listener only a caller in the server opens (no option or variable of LADO does), on loopback or a private IPv4 address; the shipped backend decides its transport again | experiment (Linux, Docker Desktop for Mac) |
| 11 | Threads: the Agent API listens on an entry of its own beside the UI's port (not a mount on the UI's app, so no UI route is reachable on it), a thread per connection; a hook or a tool call holds its thread until it answers; the sessions' passes are a thread each (4) | (a) **a thread per connection**; (b) a pool with a cap | A session has a few agents and LADO a few sessions, so threads do not run short; a cap would make one slow call wait for another. What holds a thread long: the `session_start` hook waits until the agent's `lado mcp` is ready, up to 20 s (`hooks.MCP_READY_TIMEOUT`; 126 to 782 ms in the prototype, the first start of a fresh image the slowest), and a tool runs as long as it runs. The deadlines on both sides and the rule when the client gave up are the protocol spec's | the model decided; the deadlines decided in [`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md); the entry built (`server/agent_socket.py`: the standard library's threading Unix-socket server, no lock or pool shared by connections), and the server half's waits end by the hook's `Lado-Wait` | plan (M2a's entry); prototype; `hooks.MCP_READY_TIMEOUT` |

## The entry as built

`lado server` opens the entry (`server/agent_socket.py`) after its lock and before the UI's
port, once it has loaded LADO's MCP SDK (`lado.mcp_server`). An agent's first tool list and
its start hook reach a new server together, and with the SDK loaded in the first one's path
(1.2 s on a fresh install's first start on Linux, 0.4 s in LADO's container) the start
hook's answer, which has one attempt of 2 s, was ten times slower; a false "could not be
reached" came at such a start. Loaded first, the server starts later by that much, and both
answer at once (The numbers, measured). The load is in every `lado server`: its start is
0.2 s longer with a warm cache (1.2 s on a fresh install) and its process holds about 27 MB
more. The entry then checks `/tmp/lado-<uid>`
(`providers/base.own_folder`), binds the socket at a temporary name, makes it 600 and moves
it onto its path, so the path is never missing or open meanwhile, and a socket a killed
server left is replaced. A folder that is a link, a file or another user's stops the start
with its path and the way out; nothing is taken. `server.json` names the socket as
`agent_api`; the server removes it when it stops, when it is still the file it made.

**A TCP listener beside it** (decision 10): `Entry.listen_tcp(host)` listens on a free port
of `host` with the same handler, checks and stopping as the socket (503 from the start of
the shutdown, closed with the socket) and gives the address `tcp://<host>:<port>`. `host`
must be an IPv4 literal of loopback or a private network: a host name, an IPv6, unspecified,
global or multicast address is refused before anything binds. Every request without a
valid agent token is refused 401, as on the socket, and that token is then the only guard:
any local user can connect to a loopback listener, and any container of the machine to one
on the bridge's gateway. No path of LADO calls it (a unit test walks `src/lado/` for a
caller); only the tests' server opens it (`tests/integration/fake_provider.py`, under
`LADO_TEST_AGENT_TCP`), for the agent of the tests' container backend.

Each request is checked in this order, and only the last step reads or writes LADO's state:

0. a server that is stopping (`Entry.stopping`, called at the start of `app.Server`'s
   shutdown) answers every request 503 `server stopping` until its socket closes, reading no
   state; a request taken before finishes as it is;
1. the route: anything but `POST /hook/event`, `POST /hook/done`, `GET /mcp/tools`,
   `POST /mcp/ready`, `POST /mcp/answer`, `POST /mcp/call` and `POST /errors` is 404;
2. `Lado-Api-Version`, digits only, of the versions served (`agent_client.API_VERSION` and
   the one before it, when there is one): else 409 naming them;
3. `Authorization: Bearer <token>`: else 401 `no agent token`;
4. the token's signature by LADO's key (`agent_token.verify`, the key file only): else 401
   with its fixed reason;
4b. the agent the request names: `Lado-Session`, `Lado-Agent` and `Lado-Instance`, each
   once and percent-encoded UTF-8 (`agent_client.IDENTITY`), else 400 naming the header;
   names other than the token's are 401 `another launch`, by the rule of one process
   (`agent_token.matches`), logged in `hooks.log` and journaled under the request's names as
   one process does (`hook` for the hook's routes, `mcp` for the front's, `agent-api` for
   `/errors`);
5. `Content-Length` (no `Transfer-Encoding`), at most 8 MiB, on `/mcp/call` the base64 of
   an artifact's 25 MiB and 1 MiB more (`agent_socket.CALL_MAX_BODY`, about 34 MiB): else
   400, or 413 before a byte of the body is read;
6. the body, a JSON object with exactly the route's fields of their types; on the hook
   routes `Lado-Age` (the seconds since the hook started) and `Lado-Wait` (the seconds the
   client waits for this answer), on `/hook/event` `Lado-Event-Id` (32 lowercase hex
   digits), and on `/mcp/call` `Lado-Wait` and `Lado-Call-Id` (32 lowercase hex digits):
   else 400 naming the field or header;
7. the launch: an agent row of another launch than the token's is 401 `another launch`;
   without a row the call goes on;
8. the route's call to `agent_api`, with the session, agent and launch of the token alone.

A refused token is one line in `hooks.log` (never the token), and a forged or stale one also
a line of the error journal; a hook's refusal that marks its launch (below, "A refused
launch") is journaled once, under the launch's names. An error of the call is 500
`internal error`, its trace in `server.log`; but a database of another schema (`state.SchemaError`), which is never
journaled: the hook's routes answer it as one process does (below), any other route 409
with its text and one line in `hooks.log`. Every non-200 answer closes the connection, after taking a body the request
declared within the cap and nothing read yet (a client writes it after its headers, and the
write would fail on a closed connection before it reads the answer); a connection that sends nothing
for 60 s is closed. Every 2 s a thread checks that the socket is still the file it made and
makes it again when not (a cleaner of `/tmp`); a folder that fails the check leaves the UI
serving and is told once per change in `server.log` and the error journal.

### Hook events in the server

Each hook event is processed once per launch and id (`Lado-Event-Id`):

- **In flight.** The entry keeps the events being processed in memory, by session, agent,
  launch and id, behind a lock held only for the dict's lookup. A repeat that comes meanwhile
  (a client whose connection broke tries again) waits on that event's own flag for its
  answer, up to its deadline, then gets 503 `event in progress`, which the client takes as
  unreachable and tries again.
- **Answered.** Otherwise the entry looks for the id's row in `agent_requests`
  (`state.stored_request`) and returns the answer kept there, applying nothing. Without one,
  the server half processes the event and writes the row, with the answer it sends, as the
  last write of the event's transaction (`agent_api.hook_event(in_server=True)`).
- **One transaction.** `agent_api.hook_event` runs `hooks.handle` in `state.transaction()`:
  every `state` call of the thread uses its connection, a call's own
  transaction a savepoint of it, and typing into tmux and writing or removing the agent's
  files run after its commit (`state.after_commit`). The waits come before it
  (`hooks.prepare`: the session start's wait for LADO's MCP server, a fingerprint without the
  client's snapshot), as the write lock it holds stops every other session's hooks. A death
  before the commit keeps neither the effects nor the id, so the id sent again is processed
  anew; an error the server half catches keeps what it did before the error, with the id and
  the answer `null`, so a repeat does not run it a second time halfway.
- **Not processed.** A failure outside the event's own handling (`BEGIN IMMEDIATE` past
  SQLite's busy wait, the commit, a read before it, a wait of `hooks.prepare`, the read of
  the id's row) keeps nothing, not even the id: it goes to `hooks.log` and the journal
  (`server:agent-api`) and is answered 503 `event not processed`
  (`agent_api.NotProcessed`), which the client tries again within its budget and then
  queues. An error inside `hooks.handle` keeps the rule above: a half-done event tried again
  would apply its first half twice.
- **The deadline.** The request's arrival plus `Lado-Wait` less 0.25 s
  (`agent_socket.WAIT_MARGIN`): the session start's wait for LADO's MCP server ends by then
  (`HookCall.wait_until`, at most `hooks.MCP_READY_TIMEOUT`), and so does a repeat's wait.
  SQLite's own busy wait (10 s) is not bounded.
- **A client gone.** The event is finished and its row written anyway; the answer's write
  fails quietly. Nothing marks what it handed over as not taken: a repeat of the id prints
  the kept answer, and without one the sweep types those messages in after
  `runtime.HOOK_OUTPUT_WAIT` (75 s), longer than any client waits (`ANSWER_WITHIN`, 25 s).
- **A day.** The server forgets the rows a day old at its start and in its chores every ten
  minutes (`server/run.prune`); a failure goes to the error journal. `/hook/done` keeps no
  id of its own: one attempt, and marking a print twice is harmless.
- **The print by ids.** An answer carries the ids of the messages its output hands over
  (`"messages"`, `Answer.messages`, from `runtime.hand_over`), and the row keeps them.
  `/hook/done` (its `Lado-Event-Id` is the event's) takes the ids from the answer kept under
  that id and marks those printed, or on a failure makes those typed
  (`state.output_printed`, `output_not_taken` by ids), never a batch handed over later; an
  answer kept before the ids were marks what was handed over since the hook began, as
  before.

- **The launch's data** (decision 8). The server's environment is no agent's, so the server
  half acts on what LADO recorded (`agent_api._launch`, `providers/base.HookLaunch`): the
  model server the launch runs on from its files (`Provider.launched_on`, as the session
  loop reads it), and as the keys no error's text may hold the kept key of every model
  server (`model_settings.kept_keys`), read once per event and only for an error. A key changed in Settings under a
  running agent is not scrubbed (the agent's variable still holds the old one; the server
  only knows the new one), as on the session loop's Codex path; it is accepted. No client sends a key.
- **The tmux socket.** Each session records the socket its windows run on at every start and
  resume (`sessions.environment`, `LADO_TMUX_SOCKET`), with the timings
  set in the starting process and the sources of its agents' environment
  (`runtime.recorded_environment`, "list_models in the server"). The server half binds them
  for the whole event, its typing after the commit included (`runtime.session_environment`:
  `tmux.using` and the timings, context variables: another connection's thread is not
  bound). A session started before the record has none: the
  event types nothing (`tmux.NoSocket`), `hooks.log` gets one line naming the session and
  `lado stop`, then `lado start`, nothing is journaled, and what it handed over stays sent
  for the session loop's sweep.
- **Another schema.** `lado.db` of another schema than the server's (LADO upgraded under a
  running session) is answered `{"answer": null}`, or `{}` on
  `/hook/done`, the line in `hooks.log` that says LADO was upgraded under a running session,
  nothing journaled, nothing changed.
- **The error journal.** A hook's error in the server goes to the server's journal and its
  usage statistics follow the server's choice (`telemetry.state()` of `lado server`'s
  environment and `consent.json`), as `POST /errors` does.

The table's `kind` and `state` are text: a hook event is `hook`, `answered`; a tool call
`tool`, `started` then `answered` ("Tool calls in the server" below); a long call's row is
its operation's record ("A long call: its operation polled"), with no schema step of its
own.

### The MCP housekeeping in the server

`POST /mcp/answer` takes `{"request": <the client's JSON-RPC request>, "initialize": <the
params of its initialize, or null>}` from a front of `lado mcp` and answers
`{"messages": [...]}`: what LADO's MCP SDK sends for that request (`agent_api.mcp_answer`,
`mcp_server.answer`), its result or error under the client's id, for `subscriptions/listen`
its acknowledgment alone. The request may be any request but a `tools/call` (that is
`POST /mcp/call`'s): the protocol's housekeeping (`agent_client.HOUSEKEEPING`: `initialize`,
`server/discover`, `ping`, the lists of tools, prompts, resources and resource templates,
`subscriptions/listen`), which a front sends before its first call, or any other method,
which the SDK answers or refuses with its own error (`resources/read`, a method it does not
know). It needs a method, a number or text id, and to be one the SDK
reads (pydantic's check of the message, `agent_api.Unreadable`); else 400 naming it. Any other error of the call, a `ValueError` of LADO's own too, is the route's
500, its trace in `server.log` and the journal. The SDK answers it in a session of its own: a
handshake client's request after the given `initialize` and `notifications/initialized`,
whose answer is dropped; a 2026-07-28 request, which carries its version, alone. Both eras
are the SDK's, so a version a CLI speaks is served as soon as the SDK serves it.

The SDK server is built for the token's agent and its tool set (`agent_api.tool_set`), its
instructions naming the agent, once per launch: the server keeps it in memory by session and
agent, replaces it at the agent's next launch and drops one whose agent is gone when it
builds another, and every ten minutes in its chores (`server/run.drop_built`). A lock of its
own is held for its build only: each answer and call runs in a session of the SDK's own, so
one agent's answers and calls go side by side; the mapping's lock is held for its lookup
only, so a session whose build or answer hangs holds up no other's. Nothing of it is written
to disk and it records nothing: the front records `mcp_ready`.

### Tool calls in the server

`POST /mcp/call` takes `{"request": <the client's tools/call>, "initialize": <the params of
its initialize, or null>, "file": null | {"path", "data"} | {"error"}, "environ": <an object
of strings, null or left out>}` under `Lado-Call-Id` and answers `{"message": <the JSON-RPC
answer>}`. The request must call a tool by its name, with a number or text id; else 400
naming it, as for a message the SDK cannot read. Every LADO tool is the server's
(`agent_client.SERVER_TOOLS`: `send_message`, `read_messages`, `ask_human`, `recommend`,
`list_agents`, `list_artifacts`, `read_artifact`, `write_artifact`, `flow_status`,
`flow_advance`, `list_models`, `finish_worker`, `spawn_worker`, `flow_start`,
`flow_cancel`, `start_session`); a name outside them gets the SDK's error, as below.
`environ`, the front's environment, comes with a call of a tool that resolves the agents'
environment (`agent_client.ENVIRONMENT_TOOLS`: `list_models`, `finish_worker`,
`spawn_worker`, `flow_start`, `flow_advance`, whose move may end its run, and
`start_session`, whose new session's agents start from it); a front
started before the field leaves it out. The call runs through the agent's SDK server above
(`agent_api.mcp_call`, `mcp_server.call`), so its result, error and image shapes are the
SDK's; a tool outside the agent's set gets the SDK's error, a read-only
role's command tool LADO's refusal. It runs on the session's recorded tmux socket and
timings (`runtime.session_environment`), with no limit of time (a tool cut would go on in
the SDK's worker thread with its answer lost), and LADO's refusals are the tool's error
with their reason (`mcp_server._reasons`).

Each call is made once per launch and call id, by its tool:

- **A call that changes LADO's state** (`send_message`, `ask_human`, `recommend`,
  `write_artifact`, `flow_advance`, `finish_worker`, `spawn_worker`, `flow_start`,
  `flow_cancel`, `start_session`: `agent_client.WHERE_SEEN`) is recorded
  `tool`, `started` in `agent_requests`, committed, before it runs (`state.start_request`),
  and `answered` with its answer once made. A repeat of its id gets the kept answer and
  makes nothing; one whose row is `started` and never answered (the server died during the
  call) gets the JSON-RPC error "LADO server restarted during <tool>; check <where its
  effect shows> before calling it again" and makes nothing. One that fails with LADO's own
  error (the route's 500, journaled) keeps as its answer the JSON-RPC error "LADO server
  failed during <tool>; check <where> before calling it again" (`agent_api._keep_failure`),
  as part of it may have been made: a repeat of its id, sent when the 500 was lost on the
  way, gets that and makes nothing; when that answer cannot be kept, the row stays
  `started` and a repeat gets "restarted during". The agent's error of the 500 itself says
  where to check too: `LADO server failed: <error>; check <where> before calling it again`
  (`agent_client.server_failed`); for the other tools it stays `LADO server failed:
  <error>`. A row that cannot be read or written (busy past SQLite's
  wait) is 503 `call not made`, nothing done. On a database of another schema (LADO
  upgraded under the running session) no row is kept and the call runs all the same: the
  tool's own error says why, and nothing is journaled.
- **A call that changes nothing** (`list_agents`, `list_artifacts`, `read_artifact`,
  `flow_status`, `list_models`) keeps no started row: a repeat after a restart runs it
  again. Its answer is kept as `answered` only when it carried the agent's queue, so a
  repeat takes no second batch; with nothing queued (`state.has_pending`, a read) no row is written and no write
  transaction begins, and a repeat reads again.
- **`read_messages`** runs whole in one `state.transaction()` with its takes and its
  answered row (its tool is async, so it runs on the thread that holds the transaction): a
  death before the commit leaves every message unread, and a repeat reads them. Nothing on
  its path ends the transaction (`state.read_messages`, `take_pending` and the attachments'
  reads: each `BEGIN IMMEDIATE ... COMMIT` is a savepoint of it). The other tools never run
  inside a transaction: they type into tmux and write the artifacts' store, and the write
  lock would hold up every session meanwhile.

The agent's queue rides on the answer (`mcp_server.carry`, one maker of the text block and
`lado_messages`, on a result and an error result): the
built SDK server takes none (`carry=False`), and `agent_api.mcp_call` takes it
(`runtime.take_mid_turn`) in the transaction that keeps the answer, and only before the
client's `Lado-Wait` less `WAIT_MARGIN`: a call finished later takes nothing, and the queue
goes at the turn's end; a `read_messages` finished later is undone and answered 503 `call
not made`. A JSON-RPC error or a result without content carries nothing, and the queue
waits.

A repeat that comes while its call is made waits for the first's answer within its own
`Lado-Wait`, then 503 `call in progress` (the in-flight map of the hook events,
`agent_socket._once`). A connection has its own thread and holds nothing another needs, so a
call that hangs in one session holds up neither another session's calls nor its hooks, nor
the same agent's other calls.

### list_models in the server

`list_models` reads each agent CLI's list with the agents' environment (`runtime.agent_layers`),
which in the server is the session's, never the server's own (decision 8). At every start and
resume the session records, beside its socket, mode and timings, where that environment comes
from (`agent_env.recorded`): `LADO_AGENT_ENV` always (`shell` when unset), `LADO_ENV_DIR` and
`LADO_REPOS` when set, and the login shell's starting variables (`agent_env.SHELL_BASE`) that
are set; no value of the outside folder, of LADO's secrets or of a project's. The call runs
under `agent_env.acting_for` (`agent_api._made`), a context variable that `source`, `layers`,
`from_shell` and `outside` read instead of the process's environment: in `shell` mode the
login shell starts from the recorded variables and the recorded folder is read at the call;
in `inherit` mode the agents' environment is the `environ` the front sent, without its
launch's variables and with the record's `LADO_AGENT_ENV`, `LADO_ENV_DIR` and `LADO_REPOS`
over it. A key the record lacks is unset, never the server's. The sent environment lives for
the call only: no row of `agent_requests`, no line of `server.log`, `hooks.log` or the
journal holds it.

A session whose record lacks `LADO_AGENT_ENV` (started by an earlier LADO, not restarted
since) gets the tool's error `session "<name>" was started by an earlier LADO and has no
recorded environment for list_models; restart it: lado stop <name>, then lado start`, and no
CLI's list runs (`agent_env.NotRecorded`); an `inherit` record with nothing sent, likewise.
`lado update` resumes the sessions that ran at the update, so they have the record after it;
the others record it at their next `lado start`.

The 50 s wait covers the login shell's 10 s (`agent_env.TIMEOUT`) and the CLIs' lists; a
session's list held by its shell holds up no other session's call or hook (a thread per
connection, no lock held meanwhile).

The lists themselves are kept by the process (`lado.model_lists`, LAD-399): the one `lado
server` keeps them for every session. A list is kept under its CLI and a SHA-256 of the environment it was read with
(another project's layers get their own; the digest is in memory only), and given again
while the CLI's program and the files its provider names (`Provider.model_list_sources`:
OpenCode's and Kilo's config, logins and catalogue, Codex's config, login and cache) are
unchanged by a stat, for at most 10 minutes (`model_lists.KEPT`), the time a gateway's new
model may take to show. A list that could not be read is never kept, so each call shows its
own failure. The lists a call lacks are read at the same time, each in a thread of its own
with the environment resolved before it starts, so the first call waits for the slowest
CLI, not for the sum; a key being read is read once, a second caller waiting for it. A
start, a resume and `spawn_worker` never refuse a name, nor choose another CLI for it, on a
kept list: a name a kept list lacks reads that list anew first
(`model_settings._listed_with`). The launch window's checks while the human types use the
kept list, and its Read again reads now and keeps the new list for `list_models` too.

### finish_worker in the server

`finish_worker`, with and without `discard`, is a call that changes LADO's state: where it
shows is `list_agents` (a finished worker is gone from it; a finish that stopped half way is
finished by calling it again, as a worktree or branch already gone is no reason to refuse).
Its git (`lado.git_workspace`: the work's state, `git worktree remove` or `prune`, `git branch
-D`) runs on the agents' environment of the session, never the server's own: under
`agent_env.acting_for`, `runtime.finish_worker` resolves the layers once
(`runtime.git_environment`: `agent_env.merge(runtime.agent_layers(project))`, no CLI's
login), before anything is read, and binds them in a context variable that `_run_git` reads
when it is given no environment. So in `shell` mode it starts the recorded login shell, and in
`inherit` mode it takes the `environ` the front sent, as `list_models` does; a session
without the record gets `session "<name>" was started by an earlier LADO and has no recorded
environment for finish_worker; restart it: lado stop <name>, then lado start` before
anything changes. The window closes on the session's recorded socket
(`runtime.session_environment`). `lado finish` binds nothing: git runs on the process's
environment, and no login shell starts.

`finish_worker` is a long call ("A long call: its operation polled" below): a finish
slower than 2 s (a large worktree, a slow git hook) answers with its operation's id, and the
front polls it to the result, up to 120 s from the call. A worker is finished by one call at
a time, whichever process makes it (`lado server` for an agent or the UI, `lado finish`): another finish of it while one runs is refused with `finish_worker
of <worker> is still running; check list_agents`, before anything else is read, and changes
nothing (`runtime._finishing`: an exclusive `flock` of the file
`LADO_HOME/locks/finish/<session>/<worker>`, held for the finish, the file kept until `lado
forget` of the session; a process that dies lets go of it, so a finish it cut blocks
nothing). A finish held by git holds up no other session's call, poll or hook.

### spawn_worker in the server

`spawn_worker`, with and without `run`, is a call that changes LADO's state, seen in
`list_agents`, and a long call: a start slower than 2 s (a slow login shell or `git worktree
add`) answers with its operation's id, polled to the worker's row up to 120 s from the call.
Under `agent_env.acting_for`, the tool opens `runtime.acting_layers`: the session's layers are
resolved once, before anything is read or made (the recorded login shell, or the `environ`
an `inherit` session's front sent, kept nowhere), bound for the start (`runtime.spawn_worker`
takes them instead of resolving again) and for every git of the call
(`runtime.git_environment`), the run's worktree made again when it is gone
(`runs._restore_worktree`) and the providers' look-ups of a folder's repository
(`git_workspace.GIT_ENV`) too: one login shell per call. A session
without the record gets `session "<name>" was started by an earlier LADO and has no recorded
environment for spawn_worker; restart it: lado stop <name>, then lado start` before anything
is made. The launch's own settings are read from the record while acting
(`agent_env.setting`), a name it lacks unset, never the server's: the socket's address of
this `LADO_HOME`
(`providers.base.agent_api_env`), `LADO_ENV_DIR` and `LADO_REPOS` (`providers.base.
agent_env`), the tests' `LADO_TEMP_PARENT` (`providers.base.temp_path`, recorded at the start
when set); Codex's config is written from the agent's environment alone
(`codex._own_environ`). The window opens on the session's recorded socket; tmux itself is
the server's, as for every call.

A name is started by one call at a time: another `spawn_worker` naming a worker whose start
runs is the tool's error `spawn_worker of <worker> is still running; check list_agents`,
before the start reads or makes anything (the call's resolve of the layers, which changes
nothing, comes first), and a start without a name never takes a name being started
(`runtime._starting`). A start cut between its `git worktree add` and its row
(the server died) leaves the branch `lado/<session>/<name>` and maybe its worktree: the
operation's poll says "restarted during spawn_worker", and a retry with that name clears
them when they hold no work (no commit the repository's `HEAD` lacks, no file but the
branch's, an ignored one such as an `.env` counted too: `git status --porcelain --ignored`),
saying so in its warnings and `loop.log`, or is refused naming the branch, its worktree and
the git commands that remove them (`runtime._clear_leftover`). A start held by
git holds up no other session's call, poll or hook.

The `git worktree` commands of one repository (a start's add, a finish's remove, a prune, a
list) run one at a time, across threads and processes (`lado.git_workspace`, a lock under
`LADO_HOME/locks/worktrees/`): two `git worktree add` at once race inside git, and one would
fail with `failed to read .git/worktrees/<other>/commondir`. So two `spawn_worker` without a
name, or a `spawn_worker` and a `flow_start`, made at once both start. A command that waits
longer than 60 s for another one is refused with `another change of the worktrees of <repo>
still runs; try again`; a start refused so leaves no worker, worktree or branch of its own.

### The run tools in the server

`flow_start` and `flow_cancel` are calls that change LADO's state, seen in `flow_status`, and
long calls (120 s). `flow_start` binds `runtime.git_environment` for the call: the session's
layers resolved once, before anything is read or made (the recorded login shell, or the
`environ` an `inherit` session's front sent, kept nowhere), every git of the start on them
(`exclude_worktrees`, the leftover's check, `git worktree add`); a session without the record
gets `session "<name>" was started by an earlier LADO and has no recorded environment for
flow_start; restart it: lado stop <name>, then lado start` before anything is made.
`flow_cancel` runs no git and resolves nothing: its workers' windows close on the session's
recorded socket, and a session without the record is not refused.

A run name is started, and a run cancelled, by one call at a time in the process that makes
them (`runs._busy`, a lock held only to look it up and change it; `lado server`): another `flow_start` naming a run
whose start runs, or another `flow_cancel` of a run whose cancel runs, is the tool's error
`<tool> of <run> is still running; check flow_status`, and a start without a name never takes
a name being started. A start cut between its `git worktree add` and its row leaves the run's
branch `lado/<session>/<run folder>` and maybe its worktree; the same start again clears them
by the spawn's rule (`runtime._clear_leftover`, checked only when the branch is there),
saying so in its `notices` and `loop.log`, or is refused naming them. Two run names of one
folder (`solo/x-one` and `solo-x/one`) are one run for the guard, and a branch a run or a
worker of the session has (a run `task/x` and a worker `task-x` share `lado/<s>/task-x`) is
never a leftover: `branch <branch> belongs to <run or worker>; choose another name`, for
`spawn_worker` too. A cancel cut after the
run was marked leaves its workers' windows open: `flow_cancel` of the cancelled run closes
them and names them under `finished_workers`, without recording the cancel again; with none
left it is refused as `run "<run>" is cancelled already`.
The run's `git worktree add` waits for the repository's other worktree commands as a
spawn's does (`lado.git_workspace`, above).

A run's end (`runs._commit` of a move into an end state: `flow_advance`, a gate's answer,
`lado flow-set`) binds `runtime.git_environment` around storing the move and closing the run
(`runs._close`: the work's state, `git worktree remove`, `git branch -D`, the workers'
windows), so in `lado server` the layers are resolved, or the session refused naming the
tool, before the move is stored: a refusal leaves the run in its step. A move that does not
end the run resolves nothing. `flow_advance` is in `ENVIRONMENT_TOOLS` for this: its front
sends its environment, used only when the move ends the run. Outside the server (`lado
answer` in a terminal, the popup, `lado flow-set`) nothing is bound.

The UI's actions that change a session's git act for the session as an agent's call does
(`runtime.acting_for_session`: the recorded socket and timings, and
`agent_env.acting_for` with the server's own environment as the `inherit` case's `environ`,
the record's settings over it): the Finish button (`POST .../agents/{agent}/finish`, named
`Finish` in the refusal) and a gate's answer (`POST .../gates/{gate}/answer`, `a gate's
answer`). The finish resolves its layers as `finish_worker` does, the answer only when it
ends the run. The UI's reads of git (`finish-preview`, `details`) act for no session: a
login shell on each open of a panel would be too slow, and the Finish checks again.

### start_session in the server

`start_session`, the supervisor's start of a session the human approved, is a call that
changes LADO's state and a long call (120 s). Nobody but the human sees every session (the
agent has no tool that lists them), so where it shows is "with the human whether the new
session runs (lado ls)": a start cut by the server's restart ends with `LADO server
restarted during start_session; check with the human whether the new session runs (lado ls)
before calling it again`. A repeat is safe by itself: a start cut before the step that takes
the name (`state.add_session`) made nothing, and the repeat starts the session; one cut after
it finds the name taken and is refused as `exists already`.

The call acts for the calling session, and the new session is in the caller's repository,
project and tmux server, so it takes the caller's record, never the server's own
environment. The tool claims the name first (`runtime.claiming_session`), then opens
`runtime.acting_layers` as `spawn_worker` does: the caller's layers resolved once (its
recorded login shell, or the `environ` an `inherit` caller's front sent, kept nowhere),
before anything is read or made, and taken by the new session's checks and start
(`runtime.agent_layers` returns them while bound), its git on them too (the repository's
check, the commit author's look: `commit_authors._git_env`). A caller without the record
gets `session "<name>" was started by an earlier LADO and has no recorded environment for
start_session; restart it: lado stop <name>, then lado start` before any row, copied
artifact or window. The new session's record is the caller's: while acting,
`runtime.recorded_environment` takes the socket `runtime.session_environment` bound (the
caller's), the timings and `LADO_TEMP_PARENT` through `agent_env.setting`, and
`agent_env.recorded` the record's own `RECORDED` keys (`LADO_AGENT_ENV`, `LADO_ENV_DIR`,
`LADO_REPOS`, the shell's base variables). Its supervisor's window opens on the caller's
socket, and the server's keeper takes its passes (`server/run.wake`): no process of the supervisor's tree runs the start's login shell, git or tmux,
also when its `lado mcp` started the server on demand (no process's child: The start on
demand). A
session the UI started recorded the server's own socket then, so the session it starts gets
the same. On macOS the window starts as a worker's does (`gui_session.ensure_server` on the
caller's tmux server, which runs already), so Claude Code reads its login from the keychain.
The workspace (`LADO_REPOS`: `projects.workspace`, so a project's repository, the projects'
refusal of a folder in `projects/` and the warning of a folder outside it) is the caller's
recorded one too (`agent_env.setting`), as it is for every call and UI action acting for a
session; the folder's check runs its git on the agents' environment (`runtime.check_repo`).
Read from the server's own process: its place on macOS (`gui_session`) and tmux itself, as
for every call.

A session name is started by one call at a time in the process that starts it
(`runtime._sessions_starting`, a lock held only to look it up and change it; the server
makes every start, the agents' and the UI's): a start of a name whose start
runs is refused with `start_session of <name> is still running; check with the human
whether the new session runs (lado ls)` and changes nothing, before the call's resolve.
Across processes (`lado start` by hand) `state.add_session` decides, and the loser is
refused as `exists already`. A start held in the caller's login shell holds up no other
session's call, poll or hook.

Not covered: a start cut after `state.add_session` and before its supervisor's window (a
window of seconds) leaves the session stored with no window; a repeat is refused as `exists
already`, and the human resumes or forgets it (BACKLOG.md).

### A long call: its operation polled

A tool that may run long (`agent_client.LONG_TOOLS`, by its deadline from the call:
`finish_worker`, `spawn_worker`, `flow_start`, `flow_cancel` and `start_session` 120 s) is sent as any tool call, one `POST /mcp/call`. The server makes it
on a thread of its own under the call's flight (`agent_socket._in_background`, `_fly`) and
answers within 2 s (`LONG_ANSWER_WITHIN`, or the request's own `Lado-Wait` when shorter):
200 `{"message"}` when done, else 202 `{"operation": <the call's Lado-Call-Id>}`. The thread
finishes the call and keeps its answer in the call's row whether or not anyone polls; its
own error is journaled there, as the route's would be, and kept as "failed during". A
repeat of the call's id meanwhile waits on the same flight and gets the same 200 or 202. The
call carries the agent's queue only when done within the 2 s: a later answer may never be
polled, and the queue waits for the turn's end.

The operation's id is the call's own (128 random bits, kept under its launch), and its record
is the call's row in `agent_requests`. `POST /mcp/operation` (the token, the agent's names,
`Lado-Call-Id`, `Lado-Wait`; no body) answers by the call's state (`_mcp_operation`,
`agent_api.operation`):

| The call's state | Answer |
|---|---|
| made by this server | waits on its flight within `Lado-Wait` less `WAIT_MARGIN`: done, 200 `{"message"}`; else 202 `{"operation"}` |
| answered, its row's `at` within the last 10 minutes (`KEEP_OPERATION`) | 200 `{"message": <the kept answer>}` |
| `started`, and no flight of this server makes it (the server that started it died) | 409 `restarted` |
| no row (another launch's id too, or a hook event's), or answered more than 10 minutes ago | 404 `unknown operation` |
| its row could not be read (busy past SQLite's wait) | 503 `operation not read` |

The 10 minutes are the poll's own check of the row's `at`; the server's prune of rows older
than 24 h stays as it is. Its kept answer is the JSON-RPC message with the client's own
request id, as the call would have answered.

LADO writes, in the config it makes for each agent, a tool timeout of its own MCP server
above the longest deadline (`providers/base.TOOL_TIMEOUT`, 150 s), so no CLI gives up on a
call the front still polls (`docs/design/agents.md`, "LADO's tool timeout").

The file of a `write_artifact` call is read on the agent's side ("The client as built"):
`file` is its resolved path and its bytes in base64, or the reason the agent's side refused
it, which the server gives as the tool's error. The server never opens the file: it checks
the resolved path by the same rule (`agent_client.checked`: the agent's worktree or
temporary folder, never `LADO_HOME`) and writes the artifact from the bytes
(`artifacts.given_file`). `GET /mcp/tools` answers the folders the rule takes with the tool
set: `{"tool_set": ..., "folders": {"cwd", "temp", "home"} | null}` (null without the
agent's row, where the tool says why).

`POST /errors` takes a client's unexpected error: `where`, `lado` (the client's version),
`type`, `message`, `traceback`, `chain`, `stack`, `fingerprint` and `provider`, all required
and no other. The fields that go to the usage statistics must have the scrubbed form's
shapes, else 400 naming the field: `type` and each of `chain` (at most 3) a type's dotted
name, each of `stack` (at most 200, the client sends its innermost)
`lado/<file>.py:<function>:<line>` or `<external>`, `fingerprint` 16 hex digits, `where` a
place of the client (`hook:<the CLI's event>` of at most 40 characters, `mcp:cache`,
`mcp:stdio`), `lado` a version, `provider` null or a provider's name; so no free text of
the client's can leave the machine in them (a word shaped as a name still can: the shapes
bound it, they cannot tell it). The server writes it to its `errors.jsonl` with its own
`lado` and the client's as `client_lado`, the session and agent of the token
(`telemetry.record_client`), and nothing of it goes to the usage statistics, whatever the
choice: a word shaped as a name could still be a secret. `lado bug-report` carries the
journal.

## The client as built

Every launch gives the agent `LADO_AGENT_API_ADDRESS`, the path the server binds
(`agent_socket.socket_path`, known before the server runs; `providers/base.agent_api_env`),
and `LADO_AGENT_API_QUEUE`, its launch's queue folder ("The on-disk queue" below). A client
never calls `agent_api` itself; the variable that once chose to run the server half in the
agent's process instead is read by no one.

**An older launch.** An agent an older LADO launched that way has neither variable, and an
upgrade made outside `lado update` (`uv tool upgrade`, `pip install -U`) may leave it
running with this LADO's hooks and `lado mcp`. Its client is told apart by the missing
address alone (`agent_client.OlderLaunch`) and computes no path of LADO for it: each hook
event writes one line to the `hooks.log` of its environment's `LADO_HOME` (none without one),
`<native> <session>/<agent>: this agent was launched by an older LADO and cannot reach this
one; restart its session (lado stop, then lado start)` (`agent_client.OLDER_LAUNCH`), queues
nothing, starts no server and exits 0 printing nothing; its error reports send nothing. A
`lado mcp` its CLI starts anew writes the same line once (`mcp <session>/<agent>: …`) and
answers on its stdio without the SDK (`mcp_stdio.notice`): `initialize` with the sentence as
its instructions, the lists empty, every `tools/call` an error result carrying it, `ping`
`{}`, any other request the JSON-RPC error -32601 carrying it, nothing to a notification,
until the end of its input. A front already running keeps its old code until the session
restarts; after the restart its agents have the address and work. The earlier LADO's server
may still run then; the restart's `lado start` (and `lado attach`) restarts a server whose
`server.json` names another version (`server/run.ensure`, `other_version`), as `lado ui`
does, so the session's passes run in this LADO's server.

Every hook runs `lado.hook_entry` (decision 9), which imports `agent_client` and the
standard library only; its argv carries the event's class (`--class`) and the CLI's limit
(`--limit`), so the client keeps its budget without the providers. `lado.cli hook`, the argv
of agents launched before, calls the same entry.

`agent_client` speaks HTTP/1.1 over the socket with `http.client`, one connection per
request (to a TCP port instead for an address `tcp://<host>:<port>`, decision 10: the rest is
the same), with `Authorization: Bearer`, `Lado-Api-Version`, `Lado-Wait` (the request's
timeout), the agent it acts for (`Lado-Session`, `Lado-Agent`, `Lado-Instance`: the hook's
arguments, `lado mcp`'s `LADO_SESSION`, `LADO_AGENT` and `LADO_INSTANCE`, "" when unset, or
the call an error report is of) and, on the hook's routes, `Lado-Age` (seconds since the hook began, monotonic) and
`Lado-Event-Id` (128 random bits per hook run, the same in every attempt and in its
`/hook/done`).

| Call | Attempts | Each attempt's timeout |
|---|---|---|
| a hook that needs an answer (or of the previous argv, no class) | again while unreachable, after 0.1 s doubling to 1 s, until 10 s from the hook's start or the CLI's limit less the reserves (0.5 s and 1 s), whichever is first | what is left to the limit less the reserves, at most 25 s from the hook's start (the session-start hook's server half waits up to 20 s for LADO's MCP tools); 10 s from the start without a limit |
| a notification | one; again while a server is starting (below), after 0.1 s doubling to 1 s, within the same 2 s | 2 s, or what is left to the limit less the reserves where shorter; nothing left (0.05 s): no attempt |
| `/hook/done`, `/errors` | one | as a notification's |
| the front of `lado mcp` (`/mcp/tools`, `/mcp/answer`, `/mcp/ready`) | again while unreachable, for 10 s from the call | 10 s |
| a tool call of the front (`/mcp/call`), its `Lado-Call-Id` the same in every attempt | again while unreachable, after 0.1 s doubling to 1 s, for 10 s from the call; never after an attempt without an answer in time | 50 s (`agent_client.TOOL_ANSWER_WITHIN`, below Kilo's and OpenCode's default tool timeout of 60 s) |
| a long call's poll (`/mcp/operation`), after a 202, under the call's `Lado-Call-Id` | again until the result or the tool's deadline from the call (`LONG_TOOLS`); one without an answer in its wait is polled again; while unreachable, after 0.1 s doubling to 1 s, for 10 s | 10 s (`OPERATION_POLL`), or what is left of the deadline |

Unreachable: no address, no socket, nothing listening, a connect that times out, a
connection ended before the status line, and 503. A request that went out and got no answer
in time ends the call: its budget is spent. 400, 401, 404, 409 and 413 are refusals, and any
other status but 200 is the server's own failure (it journaled the trace): both are
logged once and never tried again or queued, whatever the class; a hook prints nothing and
exits 0, the front's call ends with the error, and at its start `lado mcp` exits with it, or
with "LADO server is unreachable" after its 10 s. Later, a housekeeping request the server
did not answer gets a JSON-RPC error saying why ("LADO server is unreachable", "LADO server
did not answer", "the agent's token is refused: …", "LADO server failed: …", the last also
journaled, once), and `lado mcp` goes on: the next request tries again.

The front sends each tool call as one request on a thread of its own
(`mcp_stdio.Front`, `agent_client.mcp_call`), so a slow call holds up no quick one, and
writes its answer when it comes; every other request goes to `POST /mcp/answer` in order,
a notification and a client's answer nowhere (no answer is due, and the server keeps no
session to hear them), and a `tools/call` without a tool's name gets the front's own
JSON-RPC error (-32602). The SDK never loads in `lado mcp`'s process. A
call the server never
answered ends with a JSON-RPC error by whether its request reached the server whole:

| Case | The error the agent gets |
|---|---|
| no attempt's request was written whole (none listening, 503 before any check, `call not made`), for 10 s | `LADO server is unreachable; the call was not made; it can be repeated` |
| a request was written whole, then the connection ended or 503 `call in progress`, and the server stayed unreachable to the end of the 10 s | `LADO server went away during <tool>; check <where> before calling it again` |
| no answer within 50 s | `LADO server did not answer <tool> within 50 s; check <where> before calling it again` |
| the server says the call was cut by its restart (a repeat of the call, or 409 `restarted` to a poll) | `LADO server restarted during <tool>; check <where> before calling it again` |
| a long call still running at its deadline (the server goes on) | `LADO server is still running <tool> after <deadline> s; check <where> before calling it again` |
| 404 `unknown operation` to a poll | `LADO server no longer knows <tool>'s operation; check <where> before calling it again` |
| the server unreachable for 10 s during a poll | `LADO server went away during <tool>; check <where> before calling it again` |

`<where>` is where the effect shows (`agent_client.WHERE_SEEN`): `send_message` "with the
recipient whether the message arrived", `ask_human` "with the human whether the question
arrived (send_message to="human")", `recommend` "with the human whether the recommendation
shows on the question", `write_artifact` `list_artifacts`, `flow_advance` `flow_status`,
`finish_worker` and `spawn_worker` `list_agents`, `flow_start` and `flow_cancel`
`flow_status`, `start_session` "with the human whether the new session runs (lado ls)"; a
call that changes nothing says "it can be
repeated" instead.
A refused token is "the agent's token is refused: …", the server's failure "LADO server
failed: …" (journaled once), with "; check <where> before calling it again" for a call that
changes LADO's state after a 5xx, never after a refusal (4xx), which made nothing ("Tool
calls in the server"). The
file of a `write_artifact` call is resolved, checked and read here by the tool's own rule
(`agent_client.own_file`, `read_file`: the folders from `GET /mcp/tools`, the size before
the read), and sent as bytes, or as its refusal, in the tool's words;
nothing of a refused file is sent. A hook's event, its `/hook/done` and a
`/errors` report whose server stayed unreachable to the end of the budget, or whose request
got no answer within it, are queued (`agent_client._queue`), with why they wait (`cause`,
`agent_client._cause`, the last attempt's outcome): `late` for no answer in time, a 503 but
`server stopping` (`event not processed`, `event in progress`) or a connect that timed out
(something holds the socket, its backlog full); `starting` for nothing listening while a
server is starting; `unreachable` for anything else (no address, nothing listening, LADO
keeping the server down, 503 `server stopping`, a connection ended before the answer).
No time left for an attempt takes the cause of the attempt before it, `unreachable` when
there was none. A server is starting while the one this process started runs
(`os.kill(pid, 0)`), or while the server's lock of the client's `LADO_HOME` is held and LADO
does not keep it down (`server_start.starting`); the start's throttle is no sign, and a
client without `LADO_HOME` (an agent in a container) sees only the first. While it is
starting a hook tries again within its own budget, a notification's 2 s and its
confirmation's included, and the stop hook too, which starts none; no budget grows. Every
outcome but an answer is one line in `hooks.log` (`<event> <session>/<agent>: agent-api
<route>: <what>`, never the token), ending with what became of it: `; queued (late)`,
`; queued (starting)`, `; queued` (an outage's), or `; not queued: <why>` (no queue folder,
a launch from before the queue; no agent token; over the queue's caps; the write's error).
The client's own
unexpected errors (one before its event was sent, the transport's, the front's journal lines
`mcp:cache` and `mcp:stdio`) go to `POST /errors` (`agent_client.report_error`); in one
process to `telemetry.record` as before.

## The on-disk queue

What a hook learned while the server could not take it waits in its launch's queue and is
applied once when the server reads it (`agent_queue.py`, both halves'; the server's reader in
`server/agent_socket.py`).

- **The folder.** `<agent state>/agent-api-queue/<launch>/` (`providers/base.queue_path`),
  700, made by the launch, which removes the agent's earlier launches'
  folders; its path is the agent's `LADO_AGENT_API_QUEUE`, so a client finds it without
  `LADO_HOME`. In it: the entries, `dropped`, and `refused/`.
- **An entry.** One JSON object per file, `<written ns>-<id>-<kind>.json`, written as a hidden
  `.tmp` (600) in the same folder and renamed. Its fields, all required but `cause` and no
  other: `format` (1), `api`, `kind`, `session`, `agent`, `instance`, `token`, `id` (the
  event's; a new one for an error report), `written` (the client's `time.time()`), `age`
  (seconds since the hook began, monotonic), `cause` (`late`, `starting` or `unreachable`;
  an entry without it, of an earlier LADO, is `unreachable`; `format` stays 1, as an
  earlier server meets the field only on a way back, which stops the sessions first and
  removes their queues unread), and by kind: `event` the CLI's `native`, `payload`, `snapshot`
  and `class`; `printed` `/hook/done`'s `native`, `answer` and `failure`; `error`
  `/errors`'s body. Never an answer to print.
- **The caps.** 1 MiB per entry (a payload holds a turn's last answer or a whole prompt:
  tens of KB are common), 1000 entries and 16 MiB per launch. An entry over them is not
  written: one line `<written> <kind> <native>` is appended to `dropped`, which stops
  growing at 64 KiB (its count then says "at least").
- **The reads.** At the server's start, before it serves (`server/run.serve`); before any
  request of a launch whose token and launch passed, that launch's folder (a live request
  waits up to its deadline for a read under way, then 503 `event in progress`); and every
  2 s after the socket's check (`agent_socket.watch`). One lock per launch; a folder with
  nothing to read costs one listing. A folder of another launch than the agent's current one
  is removed unread, with a line in `hooks.log`.
- **Strict.** An entry over a cap, not JSON, with a field missing, unknown or of the wrong
  type, a format or version not served, a token `agent_token.verify` refuses or another
  launch's, or a body the live route would refuse, is moved to `refused/` (the 20 newest
  kept), named with why in `hooks.log` and `errors.jsonl` (`server:agent-queue`), never the
  token, and never applied. A `.tmp` older than a minute is removed.
- **Applying.** Oldest first (`written`, then the name), each through the live path: an
  `event` through the same in-flight table and kept ids as a live request (`_process`), so an
  id already processed applies nothing; `printed` as `/hook/done`; `error` to the journal.
  A queued event waits for nothing and takes no fingerprint (`hooks.prepare(queued=True)`:
  a read-only agent's turn without the client's snapshot is a failed check), and nobody
  prints its output, so a turn's end has the queue typed in; its kept answer is `null`. The
  file goes after the event's commit. An entry not processed now (503, or its event in a
  live request's flight, which a pass does not wait for) stays, and at its third failed read
  it is moved aside; the batch stops there, so a later entry never goes before it, and a
  live request of the launch is answered 503 `event not processed` while its queue is not
  applied whole or could not be read (journaled).
- **Dating.** A batch read at the server's time `R`, `W` its newest `written`: an entry's
  hook began at `R − (W − (written − age))` (`agent_socket.batch_starts`). Only the client's
  differences count, never its time of day; no date is after the read, and one errs only
  later, by the time between the newest write and the read. So a queued turn end from
  before a live turn start is late (`hooks._late`), and changes nothing. Left open: a queued
  turn start read by its turn end's live request is dated `age` before the read, and that
  end is taken as late when its own age is over the start's, though it began after it; as
  a live request's age is over the retries' 10 s by milliseconds at most, the window is
  those milliseconds, and its outcome passes with the agent's next hook (the agent stays
  busy until then). A header with the hook's start on the client's clock would close it, a
  change of the protocol for that window; a unit test pins the boundary.
- **The notice.** A batch with entries applied that tell of an outage, or with drops, adds
  the agent's event `server_unreachable`, "LADO server could not be reached from <agent>:
  its hooks tried for <n> s, <w> of its events waited in its queue" (`_told`). An entry
  tells of an outage when its cause is `unreachable`, or when it waited as `late` or
  `starting` longer than 60 s from its write to its read (`agent_socket.WAITED_LONG`: a
  server hung or never up; the one comparison of the client's `written` with the server's
  clock, one machine's); a late answer or a server starting gives no notice and moves
  nothing of the outage's memory below, and `hooks.log` keeps the hook's line. `w` counts
  and `n` measures those entries and the dropped ones: `n` from the first hook's start to
  the newest write on the client's clock (how long its hooks tried, not the outage's length,
  which the client's clock cannot tell), with "; <k> were lost (its queue was full)" when
  `dropped` counted any (then journaled once and cleared). One per agent and
  outage: a batch whose first hook began within 10 s of the last noticed batch's newest
  write adds none, unless it tells lost events. In memory: a restart mid-outage may add one
  more. `lado log` shows it.

## The hold after an outage

A message typed into an agent's window waits for its prompt-submit hook; with none after
its retry delay and the agent busy, the sweep types it again (`runtime._plan`). The receipt
may be on its way: in the hook's 10 s of retries, or in the launch's queue. So the sweep, in
whatever process runs it, holds a retype or a failure of a launch with a queue folder while
no server runs (`server/run.running` finds
none, or one of an earlier LADO without `started`), and after the server's start while the
agent made no request since (`seen_at` before `server.json`'s `started`, the server's time
after its lock and before its start's queue read), up to 60 s after the start
(`runtime.START_HOLD`; `LADO_START_HOLD` only in tests); the retry delays then count from
the hold's end (`runtime._hold_until`). A request since, live or from the queue, ends the
hold, and the usual rules apply. A requeue and the waits of a turn-end hook's output are not
held; a launch without a queue folder (an older launch, above) is not held and reads
nothing more. `server.json` is read
only when a retry or failure is due. The prompt-submit hook of a message typed
while no server ran starts the server (The start on demand), and its receipt, live or from
the queue, ends the hold; only an agent without `LADO_HOME`, which starts nothing, keeps
its typed messages sent until whoever runs it brings the server back.

## The start on demand

Whoever needs the server starts it, for its own `LADO_HOME`, through one
light starter (`lado.server_start`, the standard library, `lado.interpreter` and
`lado.launch_env` only, so a hook may import it):

- `lado start`, every form, before anything is made: a server that runs and answers
  `/api/health` is taken; else one is started (`--started-by cli:start`, the throttle
  ignored) and waited for 15 s (`server/run.ensure`, `wait_ready`). One that does not come
  up refuses the start with its reason and `server.log`; one it started is a line,
  `lado: started the LADO server for the agents: <url> (pid <n>)`. A start in the server's
  own process (the UI's) finds itself. One that answers but is of another LADO version is
  restarted on its address (`server/run.restart`, kept down from its stop to the new start,
  `--started-by cli:start`) and waited for; one that does not stop refuses the start.
- `lado attach` starts a server that is down, without waiting; one of another version it
  restarts and waits for (`loop.ensure(force=True)`); one of its own it leaves as it is, at
  once. No hook and no `lado mcp` stops a server.
- The client, at the first attempt that finds no server listening (no socket at the
  address, or nothing accepting on it), asks the starter, which starts it at most once per
  process (a hook's event and its confirmation share it; an ask that started nothing, as
  the lock is held or within the throttle, leaves it to a later attempt): `hook:<session>/<agent>`, `mcp:<session>/<agent>`. A
  timeout, a 503 (`server stopping`) or a missing address starts nothing, nor does the
  hook of an agent's stop (`--stop`: Claude Code's `SessionEnd`, OpenCode's and Kilo's
  `dispose`), whose event waits in the queue, so a `lado stop` with the server down leaves
  none behind. The budget does
  not change: a call that needs an answer keeps retrying within it (a server
  answers 0.4-0.9 s after its start in LADO's container, up to 3.5 s on a fresh install's
  first start on Linux), a notification tries again while the server it started runs, to
  the end of its 2 s, and queues as `starting` what the server did not take by then, which
  the started server reads with no notice. `hooks.log` gets `started lado server (pid <n>)`,
  the server's own pid. A hook with no address (an older launch) never loads the starter.

The starter starts nothing without `LADO_HOME` in its environment (a client), or with a
folder that is not there, which it never makes; nor while the server's lock is held (a
forced start, LADO's own command's, tries every 10 ms for up to 2 s, `LOCK_WAIT`, as
every check of the lock, a client's or another command's, holds it for a moment too: a
start that met one at its single try started nothing, and `lado ui`'s move of the server
then waited for no server; a client's start tries once); the server it starts tries for
its own lock the same 2 s before it takes the lock as another server's, as a check holds
it for milliseconds (up to 50 ms measured on a loaded machine, past 0.1 s on a CI runner:
a server that tried for 0.1 s took a check for a server and exited, LAD-425), a server for
its life; nor
within 10 s of the last start (`LADO_HOME/server-start`, 600), unless forced: only the
human's `lado attach` forces it (`loop.ensure(force=True)`); a `lado start` or the UI's start
of a session that runs brings its passes back within the 10 s, and in the server's own
process wakes its keeper and starts no process. Otherwise it
writes that stamp and starts `lado server --started-by <who>` in LADO_HOME, as no
process's child: it runs itself as a short-lived launcher (`python -m lado.server_start
<the server's argv>`, a session of its own), which starts the server in another session of
its own, writes its pid to the starter and exits at once, so the system adopts the server
(pid 1, launchd on macOS, or the nearest process that adopts orphans). Ending the starter's
whole process tree (a CLI that ends its MCP server's tree as it exits, as Kilo was seen to
on `lado stop`), or stopping the session whose agent started it, leaves the server serving
every other session; none of the processes it runs for a call (a login shell, git, tmux)
has that agent's process among its ancestors. The starter waits up to 5 s for the pid
(`LAUNCH_WAIT`; no pid is an OSError, the launcher's traceback in `server.log`) and knows
the server by it (`Started.pid`): `lado start` and `lado ui` watch that pid
(`server/run.wait_ready`), and refuse a server that ended as it started with the last line
of `server.log` since the start, or wait for the other server when the lock is held (the
one they started lost it). The server's output is appended to `server.log` (600), with the caller's environment less
what an agent's launch set (`launch_env.without_launch`), its CLI's variables and tmux's,
and with LADO's settings kept (`launch_env.SERVER_SETTINGS`: `LADO_HOME`,
`LADO_TMUX_SOCKET`, `LADO_REPOS`, `LADO_ENV_DIR`): never an agent's token,
config folders or temporary folder. Two starts at once are decided by the server's lock: a
server started with `--started-by` that finds it held exits 0 without a word, and only the
lock's holder bounds `server.log`; its start line ends `, started by <who>`. Its refused
start, which nobody reads, is journaled `server:start`; a `server.json` found with the lock
free, a server that ended without its own cleanup, is journaled `server:died` once
(`server/run.running`, or the next server's start, which finds it under its new lock). A
server that has come up (its lock held, the Agent API's socket listening, `server.json`
written, and uvicorn's startup done so that it serves: `app.Server`'s `serving`) removes the
stamp (`server_start.up`); one that fails before it serves (resuming sessions, uvicorn's
start) keeps it, so a server that fails there every time is tried once in 10 s. The throttle holds only a start that has
not come up or failed before it did, and after a server that came up dies (killed,
crashed), the next client that finds nothing listening starts another at once, so a hook
that needs an answer, or a `lado mcp` starting then, still gets it within its 10 s. A
long-lived `lado mcp` that started one server starts no second when that one dies later
(once per process): any agent's next hook does.

A server is kept down by holding its lock (`server/run.keep_down`): `lado update` from the
server's stop (from its own start when none ran) until the resume (it brings the UI server back before the
sessions on a release from 0.52.0rc1 on), `lado uninstall` from the server's stop to its end, and the integration tests
(`server_down`). `lado server stop` stops a server still starting too (its lock taken, no
`server.json` yet: `run.stop_starting` waits for the file). While sessions run it refuses
without `--force` (7); forced, their next hook starts the server
again. While `lado update` or `lado uninstall` keeps it down they also hold the update's
lock (`LADO_HOME/update.lock`, `server_start.UPDATE_LOCK`): a client that finds nothing
listening and both locks held (`server_start.kept_down`, which opens both read-only and
makes neither) asks for no server (`agent_client.KeptDown`): a hook makes no other
attempt and queues its event at once (`unreachable: LADO keeps the server down (lado update
or lado uninstall runs); queued (starting)`: the server LADO brings back applies it with
no notice unless it waited over `WAITED_LONG`), and the front of `lado mcp` tries again
within its `MCP_RETRY_FOR` (`_attempts`' `waits_kept_down`), then fails. 0.51.0's update
resumes the sessions before its `lado ui --port`, which moves the server while the
update's lock is held: an agent starting then found its `lado mcp` ended at once, with no
LADO tools for the launch; the move takes a second or two. Measured
on Linux, LADO's container: a turn-end hook in that state took 9.6 s on `main` (it
retried for its 10 s) and 6 ms with the check. The server's lock alone (`lado ui`'s
restart, a server starting) is a server starting: tried again within the budget, a
notification's too, as its server comes within a second or two.
`lado ui`'s restart (`server/run.restart`) writes the start's throttle before the old
server's stop and again before it lets go of the lock, so no client starts a server on
LADO's default address in between. The socket of a server that died without its own
cleanup is removed by whoever holds the server's lock with none running
(`server/run.remove_dead_socket`: `running`, the next server's start, `lado uninstall`),
only a socket at this home's computed path. A stop waits for the open UI requests (1 s),
the sessions' passes (4 s) and the socket's watcher (2 s), not for an Agent API request
under way: its client retries it under the same id and the next server processes it once.
`lado doctor` has a line `LADO server`:
whether the server runs and its socket answers one `GET /` within 2 s. A server that runs
and does not answer fails it, and so does no server while sessions run; no server and no
running session is information, as the server runs only while sessions do.

## A refused launch

A hook of an agent's current launch refused because LADO's key is gone or cannot be read
marks the launch refused (`agent_api.mark_refused`): in the server from the entry for a live hook's 401 and for a queued
entry of the launch so refused, and also for a 409 version not served when the token is
valid and names the launch. The key counts as gone only when the token's key id is the one
its launch recorded in its config folder (`token-key`, 600, written beside the token at
each launch: `agent_token.record_key`, `key_gone`): a token of an invented key id, a launch
from before the record, an earlier launch's refusal or a refused `lado mcp` call marks
nothing.

The mark is the agent's event `hooks_refused`, valid until its next `spawned` event (every
launch writes one): "LADO refuses <agent>'s hooks: <reason>. Its messages are not delivered;
restart the session: lado stop, then lado start". In one transaction its pending and typed
messages fail and the agent waits, with the notice as its reason; after the commit each
sender is told ("message #n to <agent> not delivered: LADO refuses <agent>'s hooks: ...").
Then nothing is handed over to it or typed into it (`state.take_pending`, `state.sweep`),
and a message sent to it fails at once, its send answering "not delivered: LADO refuses
<agent>'s hooks (<reason>); the human restarts the session: lado stop, then lado start"
(LADO's own is reported to the supervisor). The mark is made once: a later refusal of the
launch finds it, adds no event and is not journaled again; `hooks.log` keeps a line per
refusal. The mark stays when the key comes back: a hook of the marked launch then passes
the token's check and still changes nothing (`agent_api._marked`, one line in `hooks.log`),
so what failed and was told failed never comes back; the restart is the way out.

## The sessions' passes in the server

A session's regular pass (`loop.passes`: the windows, the starts, the turns, the sweep) runs
in `lado server`, in a thread of that session, for every running session; LADO starts no
process of its own for it: not `lado start` or its resume, not the supervisor's
`start_session` tool, not `lado attach`, not the container's resume (decision 4).

- **The record.** `lado start` and its resume record the tmux socket in
  `sessions.environment`, with the timings below. A key an older LADO recorded there (its
  agents' mode) is read by no one: the server passes every running session, whatever its
  record says of that.
- **The keeper.** A thread of the server (`server/run.Keeper`, started after the server's
  lock, stopped with it) looks at `lado.db` every second (`KEEP_EVERY`), at once after a
  start in its own process (`server/run.wake`), and starts a thread for each running
  session without a live one. One indexed read a second covers a start from any process, a
  holder of the lock that let go and a thread that died. The look, and each session's
  passes, keep one connection to `lado.db` for their run (`state.kept_connection`): a new
  connection parses the whole schema, and at eight a pass that was nearly all of the
  server's CPU at rest.
- **The lock.** The thread takes the session's lock file (`loop.wait_for_lock`) or ends at
  once, and the keeper's next look tries again: another process that holds it (the session
  loop of an older LADO left running by an upgrade made outside `lado update`) keeps the
  session until it lets go. `flock` belongs to an open file, so `loop.running()` in the
  server's own process (its UI's feed, a stop from the UI) sees the thread's lock as held,
  and a probe that holds it for a moment only delays the thread by a look.
- **The session's record.** The thread binds the session's record for its life
  (`runtime.session_environment`): its tmux socket, and the timings recorded only when the
  starting process set them (`runtime.TIMING_VARIABLES`, the tests' short delays; LADO's own
  otherwise, never the server's environment), the loop's interval among them. A session an
  older LADO started without recording its socket runs on the server's own, where `lado ls`
  looks for it too (`runtime.on_its_socket`). `tmux.NoSocket` never passes for "its tmux
  session is gone": the checks whether a session, its windows, panes or clients are there
  (`tmux.has_session`, `window_names`, `pane_pids`, `popup`, `loop.tmux_gone`) let it through
  as an error. A session whose tmux session is gone is left before its lock.
- **Its end.** The thread ends when the session is stopped or gone, its tmux session gone,
  the database of another schema, LADO_HOME deleted, which it does not make again
  (`state.home_not_made(here=True)`, for its own context only), when the session's record
  changes (a start again) and when the server stops (`loop ended: the LADO server stops`).
  Its start line in `loop.log` ends with `in lado server`. A pass's error goes to `loop.log`
  and the journal as `loop`; a failure of the thread outside a pass, or of the keeper's
  look, to `server.log` and the journal as `server:loop`, and the next look starts another.
- **Isolation.** Each session has its own thread and interval, and a pass holds no write
  transaction of `lado.db` across a tmux call (typing runs after the commit), so a pass hung
  in one session's tmux holds up neither another session's passes nor the hooks.
- **The start hold.** In the server's own process `runtime._hold_until` reads the server's
  start from memory (`server/run.STARTED`), not from its lock and `server.json`.
- **A server that is down.** The passes stop with it and come back when it is started again
  on demand (a hook, `lado mcp`, `lado start`, `lado attach`, `lado ui`); a message typed
  before is held, then typed at most once more (the start hold). `lado attach` starts the
  server past the 10 s throttle; a `lado start` of a running session, refused as already
  running, within it. `lado ls` names the server in its line while no thread holds the
  lock, but for a session started less than `server/run.TAKES_WITHIN` (3 s) ago while the
  server runs (`runtime.session_status`).
- **Repeats.** A session left with its tmux gone is not looked at again until it is
  started again (its record, its supervisor's launch and window: `server/run._start`), and
  a thread's failure outside a pass is told once per session until its passes run again.
  `lado stop` waits for the thread to let go of the lock.

Every tool call is the server's, `start_session` too ("start_session in the server"): no
agent's process runs LADO's state, git or tmux of a call, and `lado mcp` never loads the
SDK. The front queues only its error reports.

## The numbers, measured

The protocol's numbers were first estimates; each was measured through the server before it
became the default, and is kept or changed by one rule: a bound a request or a hold must
fit in is kept while the slowest successful run on the slowest machine takes at most half
of it, else raised to twice that run; a retention is kept while it outlasts twice what it
serves; the queue's caps are kept while the largest entry is under a quarter of 1 MiB and a
busy agent writes fewer than 250 entries in a 10-minute outage. Measured on 2026-12-11 in
LADO's container (Linux, aarch64, 16 CPUs; the fake agent of the integration tests and Kilo
7.8.40) and on a Linux machine of 10 CPUs (Kilo 7.8.40, a fresh install with no `.pyc`, as
a first start after an upgrade), 20 successful runs each, the times from the server's own
timing of each request (the client's age plus the server's time), never from a model:

| Number | Constant | What it must fit | Slowest measured | Decision |
|---|---|---|---|---|
| 10 s | `agent_client.RETRY_FOR`, `MCP_RETRY_FOR` | a hook that finds no server, starts it and is answered | 0.73 s (a turn-end hook after `kill -9` of the server, container); a cold `lado server` start, 3.51 s (Linux, fresh install) | kept |
| 2 s | `agent_client.ONE_ATTEMPT` | a notification's answer: Kilo's `tui.ready` at a session's start, on a server just started | 0.021 s (container), 0.052 s (Linux); before the SDK's early load 0.10 s and 0.59 s | kept |
| 2 s | `agent_client.LONG_ANSWER_WITHIN` | a long call's first answer (`spawn_worker`, the fake agent) | 0.15 s | kept; a slower call is polled, nothing fails |
| 25 s | `agent_client.ANSWER_WITHIN` | a hook that needs an answer (turn start and end), restarts included | 0.73 s | kept |
| 60 s | `runtime.START_HOLD` | a receipt still in its hook's retries (10 s) or in the queue the start reads | 0.73 s after a restart | kept: it covers the retries' 10 s six times |
| 120 s | `agent_client.LONG_TOOLS` | a long call's whole run | 0.15 s (`spawn_worker` of the fake agent); a real CLI's model check about 5.5 s | kept |
| 10 min | `agent_client.KEEP_OPERATION` | a long call's poll | its 120 s deadline | kept (5 times) |
| 24 h | `server/run.KEEP_EVENTS` | the longest gap from a hook's write to its queue to the server's read | 31 s in an outage of 75 s with a Kilo turn (container); a night's sleep of a laptop, the case it serves, not measured | kept: past it, an event processed live whose answer its hook never got, and that waited in its queue longer, would be applied once more |
| 1 MiB, 1000, 16 MiB | `agent_queue.ENTRY_MAX`, `ENTRIES_MAX`, `QUEUE_MAX` | a turn's last answer or a long prompt; a busy agent's 10-minute outage | the largest entry 609 bytes, 2 entries for a Kilo turn (its start and end) in an outage of 75 s (container); a 10-minute outage not run | kept: an entry under a quarter of 1 MiB by far; 250 entries in 10 minutes would take a turn every 5 s |

Beside them, the costs of the server against the old path in the agent's own process,
measured the same way before that path was removed: a simple
tool call (`list_agents` through `lado mcp`) 5.8 ms against 3.5 ms; `list_models` 2.3 s in
both, with the four CLIs installed; `spawn_worker` of the fake agent 86 ms against 55 ms;
the server's CPU at rest 0.32, 0.58 and 2.98 s a minute with 0, 1 and 5 sessions (median of
20 windows of 15 s, the passes at their production interval); `flow_start` 19.0 ms against
13.4 ms and `start_session` 55.7 ms against 42.4 ms (the fake agent); the UI's Finish 18.7
ms. The model check of each `spawn_worker` (its CLI's list of models, read in whichever
process runs the call) is Kilo's 1.6 s, OpenCode's 0.7 s, Codex's 19 ms; Claude Code gives
no list. On the Linux machine, 2 to 5 times slower on both paths alike: `list_agents` 31.9 ms
against 17.6 ms; `list_models` 7.9 s in both with Kilo and OpenCode installed, their own
lists 5.2 s and 2.6 s read one after the other; the server's CPU at rest 0.44, 1.04 and 4.48
s a minute with Kilo (5.42 with five OpenCode sessions); `lado server`'s start 2.3 s with a
warm cache. On a Mac (Apple M2, 8 cores, Claude Code): `list_agents` 11.6 ms against 6.8 ms,
`list_models` 3.0 s in both, the server's CPU at rest 0.80, 1.48 and 5.34 s a minute,
`lado start` 1.2 s. `list_models` past 5 s on the slower machine was a task of its own
(LAD-399): since, the lists are kept between calls and the missing ones read at once ("list_models
in the server"), so only a call with nothing kept waits, for the slowest CLI; these numbers
are from before it. `list_agents` is accepted as it is. The CPU at rest was nearly all the sessions' passes
opening `lado.db` about eight times a pass, each open parsing its whole schema; with the
passes and the keeper's look on one kept connection each, measured again on 2026-12-18 in
LADO's container (fake agent, the same way, main first, the same disk): 0.12, 0.08 and 0.46
s a minute with 0, 1 and 5 sessions, against 0.16, 0.28 and 2.02 on main (highest 0.20,
0.12, 0.68 against 0.24, 0.40, 3.40), and with Kilo 7.8.40 0.20, 0.32 and 0.60 against
0.32, 0.62 and 3.60; a message to an idle agent typed 0.064 s after its
send against 0.073 s (median of 20). The bar for every machine: with 5 sessions at most
3.05 s a minute and at most half of main's on the same machine. A message typed while no server ran and never confirmed is typed again 75.2 s
after the server's start (the hold's 60 s and the first retry's 15 s); a real receipt came
within 0.73 s of a restart, and with Kilo a message sent as the server was killed during a
call was handed over once, the supervisor idle again 5 to 35 s later, its turn going on.

The server's cold start, measured on 2026-12-19 in LADO's container (the fake agent, the
integration tests' layout, median of 10, main before and after the change of the server's
hint, its start line's order and the update's resume mode (openspec change
server-hints-and-resume-mode) alternately, three rounds on one disk): from the start of
`lado server` to its `server.json` 0.61 to 0.65 s before and 0.59 to 0.64 s after; from a notification hook's start with no server running to
the server's applying of its event 0.88 s in both (the hook started the server and was
answered live, with no queue). On the slower Linux machine (10 CPUs, Ubuntu 22.04; a real
agent's home, `uv run` included, median of 10, two rounds each) `lado server` to its
`server.json` took 2.279 and 2.282 s before and 2.254 and 2.285 s after with Kilo 7.10.0,
2.339 and 2.282 s against 2.318 and 2.290 s with OpenCode 1.19.6: past a notification's
2 s (`agent_client.ONE_ATTEMPT`), so the hook that started it may queue its event with the
cause `starting` (seen once in two runs: the server came 2.6 s after the hook's start), and
the server applies it at that launch's next request or its socket's next check, in order
and with no notice. On a Mac (Apple M2, Claude Code 2.1.353, the same way) 0.546 and 0.547 s
before and 0.546 and 0.546 s after; a hook that started the server saw its `server.json`
0.7 s after its own start and was answered live, nothing queued. Nothing in the start
was changed for it: a faster start would move the server's work (the MCP SDK's early load),
and the budget does not grow.
