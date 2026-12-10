## Context

The code at `b82d5d65` (main after the simple tools moved to the server):

- `runtime.list_models(session, provider)`: `running_session`, then
  `model_settings.cli_models(sess, only, env, _listing(env))` with `env =
  partial(agents_env, agent_layers(sess.project))`. `agent_layers` is
  `agent_env.layers(project_secrets.layer(project))`: the login shell's environment
  (`from_shell`: `$SHELL -ilc` started with `SHELL_BASE` of `os.environ` and the base
  `PATH`, cwd `HOME`) or, with `LADO_AGENT_ENV=inherit`, `without_launch(os.environ)`; the
  outside folder `LADO_ENV_DIR` names (`outside`); LADO's secrets; the project's layer. The
  CLIs' lists run with that environment (`provider.model_list(env)`: `opencode models`,
  `kilo models`, `codex debug models`; Claude Code's are built in), and `_installed` looks
  for each CLI on its `PATH`. Every `os.environ` read is the calling process's.
- In `server` mode the supervisor's `lado mcp` sends a call of a tool in
  `agent_client.SERVER_TOOLS` to `POST /mcp/call`; `list_models` is not one, so the front
  loads the SDK and runs it in its own process, where `os.environ` is the supervisor's
  launch environment (its login shell's, with `LADO_ENV_DIR` and `LADO_REPOS` copied in by
  `providers.base.agent_env`; `LADO_AGENT_ENV` is not passed).
- `agent_api._made` runs a call inside `runtime.session_environment(session)`: the
  recorded tmux socket (`tmux.using`) and timings, bound in a context variable.
- `sessions.environment` (schema 47, a JSON object) holds `LADO_TMUX_SOCKET`,
  `LADO_AGENT_API` and the timings set, written by `runtime.recorded_environment()` at every
  start and resume (the UI's start included).
- `tmux.socket()` under a binding to a session with no socket raises `NoSocket`, a
  `TmuxError`; `has_session`, `window_names`, `pane_pids`, `popup` and `loop.tmux_gone`
  catch `TmuxError` and read it as "no session".
- `cli.cmd_ls` asks `runtime.session_status(sess)` (`tmux.has_session` on the
  environment's socket); `cmd_stop` calls `stop_session` / `stop_all`, which use
  `has_session` and kill on the environment's socket, after the line `Only sessions on
  tmux socket "<socket>" are seen.`

## Goals / Non-Goals

Goals: in `server` mode `list_models` runs in the server with the agents' environment of
the session, never the server's; the front loads no SDK and opens no LADO file for it; a
session without the record is refused loudly; `lado ls` and `lado stop` act on the
recorded socket; the unbound socket fails loudly in the tmux checks. Non-goals: the
other heavy tools, `lado attach` and `lado start` on another socket, a UI session's socket.

## Decisions

### D1. The record holds the sources of the layers, never their values

`runtime.recorded_environment()` adds to its dict, from `without_launch(os.environ)` of
the starting process:

- `LADO_AGENT_ENV`, always (the raw value, `shell` when unset or empty): its presence is
  the record's mark (D4);
- `LADO_ENV_DIR` and `LADO_REPOS` when set;
- each of `agent_env.SHELL_BASE` (`HOME`, `USER`, `LOGNAME`, `SHELL`, `TMPDIR`, `LANG`,
  `SSH_AUTH_SOCK`) that is set.

The server resolves the layers from these at each call: the login shell started with the
recorded base, the outside folder named by the recorded `LADO_ENV_DIR` read now, LADO's
secrets and the project's layer read now. No value of a secret layer is written anywhere
new. `LADO_REPOS` is recorded now although `list_models` does not read it: the later
tools need it, and every key added later would leave the sessions started in between
without a full record until their next restart.

Rejected: recording the whole environment (option B of the proposal: the user's keys in
plain text for the session's life); recording only what `list_models` reads (a second
round of "restart your session" for the next tool).

### D2. An `inherit` session's environment comes with the call

With `LADO_AGENT_ENV=inherit` the agents take the whole environment of the process that
starts them; today a worker's start or a `list_models` in the supervisor's `lado mcp`
takes that process's own (`without_launch(os.environ)`), itself inherited from the
session's start. The server cannot rebuild it without recording secrets (D1), so for a
tool that needs the environment (`agent_client.ENVIRONMENT_TOOLS`, today `("list_models",)`)
the front sends its own `os.environ` with the call, as a field `environ` of the
`/mcp/call` body. The server half binds it for the call only, applies `without_launch`
itself, and uses it only when the record says `inherit`; it is never written to
`agent_requests` (a call that changes nothing keeps only its answer, and only when it
carries messages), to `server.log`, to the error journal or to a trace. The socket is the
user's own (`/tmp/lado-<uid>/`, 0700).

The front always sends it for these tools: it cannot tell the session's mode (the record
is the server's), and a round trip to ask would cost every call. Long-term cost: an
`inherit` session leans on its supervisor's environment, as it does today; when the agents
run apart from the user's environment (a container backend), `inherit` is decided again.

Rejected: the server keeps the starter's environment in memory, handed over by `lado
start` (lost at every restart of the server, which a hook or `lado mcp` makes at any
time); the server's own environment for `inherit` (decision 8 forbids it).

### D3. The binding: one context variable in `agent_env`, set by the server half

`agent_env` gets a context variable of the environment a resolve acts for, and
`acting_for(record, sent)` to bind it; `source()`, `layers()`, `from_shell()` and
`outside()` read the bound environment, `os.environ` when none is bound. The resolve in
the in-process path is unchanged: nothing binds there. `agent_api._made` binds, inside
`session_environment`, the session's record and the environment sent with the call;
`runtime.session_environment` itself does not bind it, so the hooks' server half and the
passes stay as they are (they resolve no layers).

For `inherit` the bound environment is the sent one with `LADO_AGENT_ENV`, `LADO_ENV_DIR`
and `LADO_REPOS` taken from the record (set or removed as it says: the record is their one
source); for `shell` it is the record alone (`HOME` and the rest as recorded, never the
server's). A key the record lacks is unset, not the server's.

Rejected: an `environ` argument threaded through `agent_layers`, `model_settings` and
every provider's `model_list` (each later tool would thread it again); a binding in
`session_environment` (it would bind for code that never resolves layers, and make the
hooks' half depend on a full record).

### D4. A session without the record is refused, never helped by the server's environment

A bound record without `LADO_AGENT_ENV` (a session started by an earlier LADO), or an
`inherit` record with no environment sent, makes the first read of the bound environment
raise `agent_env.NotRecorded` (an `AgentEnvError`), which `agent_layers` turns into the
`LadoError` the tool returns as its reason: `session "<name>" was started by an earlier
LADO and has no recorded environment for list_models; restart it: lado stop <name>, then
lado start`. The tool's name comes from the call (`acting_for(..., tool=)`). Nothing falls
back to `os.environ` under a binding. The default mode never binds, so it never refuses.

### D5. `list_models` joins `SERVER_TOOLS` as a call that changes nothing

`agent_client.SERVER_TOOLS` gains `list_models`; it is not in `WHERE_SEEN`: a repeat of
its id runs again, a cut call says it can be repeated, and no `started` row is written.
The 50 s wait covers it: the shell's 10 s (`agent_env.TIMEOUT`) and the CLIs' lists
(`MODEL_LIST_TIMEOUT` 15 s each, run one after another) stay below it in practice; a
slower machine gets the existing "did not answer list_models within 50 s" error, and the
server finishes the call. The isolation of sessions holds as for any call: a thread per
connection, no lock held while the shell or a CLI runs.

### D6. `lado ls` and `lado stop` bind the session's recorded socket

`runtime.on_its_socket(sess)` binds `tmux.using(recorded socket)` when the record names
one and binds nothing otherwise (the environment's socket, as before: such a session was
started by a LADO that did not record it). `session_status`, `stop_session` (its own
session; on a pending migration, each session's check of `others`) and `stop_all` run
their tmux calls under it. `cmd_ls` adds `  (tmux socket <name>)` to the line of a running
session whose recorded socket is not `tmux.socket()` of the shell; `_print_stopped` adds
` (tmux socket <name>)` likewise. `cmd_stop --all` drops `Only sessions on tmux socket … are
seen.` and prints, when a session without a recorded socket was among the ones looked at,
`Sessions started before LADO recorded their tmux socket are looked for on tmux socket
"<socket>" only.` The UI's statuses use `session_status` and follow the same rule.

### D7. The tmux checks let `NoSocket` through

`has_session`, `window_names`, `pane_pids`, `popup` and `loop.tmux_gone` re-raise
`tmux.NoSocket` before their `except TmuxError`: an unbound socket is LADO's own error
with its way out (`lado stop`, `lado start`), never "the session is gone". Their callers
in the server (the hooks' half, the passes) already handle `NoSocket` where they bind
(`agent_api`, `runtime.post`); a caller that does not gets the error journaled as any
other.

### D8. No schema step; the way back needs nothing

The record is a JSON object; an older LADO reads only the keys it knows
(`session_environment`, `passes_in_server`) and compares records whole only to tell one
start from the next (`server/run._start`), which the new keys do not change between two
starts of one shell. `lado update <previous>` needs no copy of `lado.db` for this change;
the check on a trial home is that an older LADO starts and resumes a session recorded by
this one.

## Risks / Trade-offs

- `HOME` and `TMPDIR` recorded from a start made by the UI are the server's: such a
  session's starter is the server, as today in either mode.
- An `inherit` session sends its supervisor's environment over the socket on each
  `list_models`; the risk is a trace or log that prints a request body: none does today,
  and a unit test checks that a failing call journals no part of `environ`.
- The record's `SSH_AUTH_SOCK` path outlives the shell that set it; the login shell gets
  it as today's from a `lado mcp` started in that shell.

## Migration Plan

None: no schema step. A session running when LADO is upgraded by hand (not by `lado
update`) keeps its old record and gets D4's refusal from `list_models` in `server` mode
until it is restarted.

## Open Questions

None.
