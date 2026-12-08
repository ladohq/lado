Task: LAD-383

## Why

In `server` mode (`LADO_AGENT_API=server`) the hooks, the MCP protocol's housekeeping and
the ten simple tools already reach LADO through `lado server`. `list_models` still runs in
the supervisor's own `lado mcp`: its first call loads the MCP SDK and LADO's tool code there
(4.4 s on a Mac, almost all of it the SDK's cold load), opens `lado.db`, resolves the
user's login shell and reads every secret layer (the outside folder, LADO's secrets, the
project's secrets) inside the agent's process tree. It is the first tool that needs the
agents' environment, and the server has none of it: one server serves every session of its
`LADO_HOME`, so its own environment is nobody's (the Agent API's decision 8).

Two older defects of the same root show at the command line: `lado ls` and `lado stop`
look for a session's tmux on the socket of the shell they run in, not on the one the session
recorded. From a shell with another `LADO_TMUX_SOCKET`, `lado ls` calls a running session
"tmux session is gone", and `lado stop --all` marks it stopped in `lado.db` while its
windows go on running with no LADO behind them.

Root cause: everything that acts for a session (the agents' environment, its tmux
socket) is taken from the environment of whichever process runs the code, and a session
records only its socket, its mode and its timings.

Options weighed (`design.md` D1, D2):

- A (taken): the session's record (`sessions.environment`) grows by what resolving the
  agents' environment needs that is not a secret: `LADO_AGENT_ENV`, `LADO_ENV_DIR`,
  `LADO_REPOS` and the variables a login shell starts from (`HOME`, `USER`, `LOGNAME`,
  `SHELL`, `TMPDIR`, `LANG`, `SSH_AUTH_SOCK`). The server resolves the layers from the
  record each call, reading the secret files anew as today. A session in
  `LADO_AGENT_ENV=inherit` mode, whose agents take the starting process's whole
  environment, gets it from the supervisor's `lado mcp` with the call, in memory, as the
  in-process path takes it today. Long-term cost: one more set of keys in an existing
  record; the inherit case keeps leaning on the agent's environment until the agents run
  apart from the user's environment, where it is decided again.
- B: record the whole environment of the starting process, secrets included, in
  `lado.db` or a file beside it. Rejected: the user's keys would stay on disk in plain
  text for the session's life (today they live on disk only between a launch and its
  window's start).
- C: keep `list_models` in the front until the agents' environment is not the user's.
  Rejected: the SDK's cold load stays, and the server mode cannot become the default
  while a tool needs the agent's process tree.

## What Changes

- **A start records the session's environment.** Every `lado start` and resume (and a
  start from the UI) records, beside the tmux socket, the mode and the timings already
  there: `LADO_AGENT_ENV` (always, `shell` when unset), `LADO_ENV_DIR` and `LADO_REPOS`
  when set, and the login shell's starting variables that are set. No value of a secret
  layer is recorded; the secret folders are read when a tool needs them, as now.
- **`list_models` runs in `lado server` in `server` mode**, on the call route the simple
  tools use (one request per call, the same texts, the 50 s wait), with the agents'
  environment resolved from the session's record, never from the server's own. The
  supervisor's `lado mcp` loads no MCP SDK and opens no `lado.db` for it. A session in
  `inherit` mode gets the environment of the supervisor's `lado mcp`, sent with the call
  and kept nowhere.
- **A session started before the record** (by an earlier LADO, and not restarted since)
  gets a clear refusal from `list_models` in `server` mode: `session "<name>" was started
  by an earlier LADO and has no recorded environment for list_models; restart it: lado
  stop <name>, then lado start`. The server's own environment is never used instead.
  `lado update` restarts every running session, so after it the record is there.
- **`lado ls` and `lado stop` follow the session's recorded tmux socket.** `lado ls` tells
  whether each session runs on its own socket; `lado stop <name>` and `lado stop --all`
  stop each on its own socket. A line names the socket when it is not the shell's:
  `pay "Payments"  ~/repo  (tmux socket lado-dev)`, `Stopped session "pay" (tmux socket
  lado-dev).` The line `Only sessions on tmux socket "<socket>" are seen.` goes; a session
  started before LADO recorded its socket is still looked for on the shell's socket, and
  `lado stop --all` says so in one line when there is such a session.
- **A tmux call bound to a session with no recorded socket fails loudly** in the
  server's checks of whether a session or window is there (`has_session`, `window_names`,
  `pane_pids`, `popup`, the loop's `tmux_gone`), instead of reading as "no session".
- Unchanged: the default mode, `list_models`'s parameters and result, the other heavy
  tools, the hooks.

## Scope

In: the record and its readers; the agents' environment resolved from a given record
(`agent_env`); `list_models` on the call route; the refusal of a session without a record;
`lado ls`, `lado stop` and `lado stop --all` on the recorded socket; the loud failure of
an unbound socket in the tmux checks; the docs (`docs/design/agent-api.md`,
`docs/design/agents.md`, `docs/design/modules.md`, `docs/cli.md`); the tests at the lowest
layers, the integration files of the models in both modes, the isolation case, a
`server`-mode live case for each CLI, the timings; a CHANGELOG line for `lado ls` and
`lado stop`.

## Out of scope

- **`lado attach`, `lado start` over a running session, and the check before `lado
  update` or a migration on another tmux socket**: the same defect, left to a task of its
  own (the human's choice), so this change stays the size the step planned.
- **`finish_worker`, `spawn_worker`, `flow_start`, `flow_cancel`, `start_session`**: each
  moves to the server in a change of its own; the variables only a launch needs (the
  agent's `TMPDIR` under the layers', `LADO_AGENT_API`, the launch variables, Codex's
  `spec.environ or os.environ`, where `gui_session` places the agent, `PATH` in
  `runtime.check_repo`) move with `spawn_worker`.
- **Which tmux socket a session started from the UI runs on**: it is still the server's
  own (the socket of whoever started the server first); it is decided with the server's
  `start_session`.
- **A record of the secret layers' values**: decided against (B above).
- **The two small defects of the call route** (a `started` row kept after a 500, so a
  repeat of its id says "restarted during"; `write_artifact`'s file read and encoded even
  when the tool refuses): `list_models` changes nothing, so it writes no `started` row, and
  this change touches neither path.
- **Removing the in-process path**: it goes when `server` becomes the only mode.

## Impact

- Code: `src/lado/runtime.py` (`recorded_environment`, the binding of the record,
  `list_models`, `session_status`, `stop_session`, `stop_all`), `src/lado/agent_env.py`
  (the layers from a given environment), `src/lado/agent_client.py` (`list_models` in
  `SERVER_TOOLS`, the environment sent with it), `src/lado/agent_api.py` (the record and
  the sent environment bound for the call), `src/lado/tmux.py` (`NoSocket` through the
  checks), `src/lado/loop.py` (`tmux_gone`), `src/lado/cli.py` (`lado ls`, `lado stop`).
- Specs: agent-api, session-stop.
- Docs: `docs/design/agent-api.md` (decision 8's status, "Not built yet"),
  `docs/design/agents.md`, `docs/design/modules.md`, `docs/cli.md` (`lado ls`, `lado
  stop`).
- Tests: `tests/test_runtime*.py`, `tests/test_agent_env.py`, `tests/test_agent_socket.py`,
  `tests/test_agent_client.py`, `tests/test_mcp_stdio.py`, `tests/test_tmux.py`,
  `tests/test_cli.py`; integration `test_worker_model.py`, `test_session_model.py`,
  `test_mcp_server.py` in both modes, `test_mcp_tool_calls.py` (isolation),
  a socket case for `lado ls` and `lado stop --all`; `tests/live/` a `server`-mode
  `list_models` case per CLI.
- Schema: none (`sessions.environment` is a JSON object; an older LADO ignores the new
  keys).
- Version: a minor (`lado ls` and `lado stop` change what users see).
