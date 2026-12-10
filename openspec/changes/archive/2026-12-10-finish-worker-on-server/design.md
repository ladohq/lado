## Context

The code at `dc058f35` (main after `list_models` moved to the server):

- `mcp_server`'s tool `finish_worker(name, discard)` calls `runtime.finish_worker(session,
  name, discard)`: `finish_preview` (the worker's row, `_work_state`: `git rev-parse`,
  `rev-list`, `status --porcelain`, `log`), then for a worker that owns its worktree
  `gone` and `remove_work` (`git worktree remove [--force]` or `prune`, `git branch -D`),
  then `close_worker`: the row deleted and its undelivered messages dropped, the event
  `finished`, `tmux.kill_window`, the agent's config and state folders removed (the
  temporary folder by its recorded link, `providers.base.remove_agent_state`). Every git
  call goes through `runtime._run_git(repo, *args, env=None)`: `subprocess.run` with the
  calling process's environment.
- In `server` mode the supervisor's `lado mcp` sends a call of a tool in
  `agent_client.SERVER_TOOLS` to `POST /mcp/call`; `finish_worker` is not one, so the front
  loads the SDK and runs it in its own process, where `os.environ` is the supervisor's
  launch environment (the agents' layers merged, its provider's login, LADO's launch
  variables).
- `agent_api.mcp_call` records a call of a tool in `agent_client.WHERE_SEEN` as `started`
  (`state.start_request`) before `_made`, and its answer after (`state.store_request`). An
  exception of `_made` leaves the row `started`; the route answers 500 `internal error`,
  journaled; the front does not retry a 500 and tells the agent `LADO server failed:
  internal error`. A repeat of the id (only when an attempt's answer was lost on the way)
  gets `cut(RESTARTED, tool)`.
- `agent_api._made` runs every call inside `_environment`: `runtime.session_environment`
  (the recorded tmux socket, `tmux.using`) and `agent_env.acting_for(session, record,
  environ, tool)`. Only the resolves of the agents' layers (`agent_env.layers`,
  `from_shell`, `outside`, `source`) read that binding; git and the providers' calls do not.
- `runs._close` (a run's end, reached by `flow_advance` in the server) calls
  `runtime.remove_work` and `runtime.close_worker` directly, not `finish_worker`.

## Goals / Non-Goals

Goals: in `server` mode `finish_worker` (with and without `discard`) runs in the server,
its git on the session's agents' environment and its tmux on the session's socket; the
front loads no SDK and opens no LADO file for it; a session without the record is refused
before anything changes; a repeat after a cut or a failure is never made twice and says
where to check. Non-goals: the run's end in `flow_advance`, the other command tools, long
operations, `lado finish`.

## Decisions

### D1. `finish_worker` joins the call route as a call that changes LADO's state

`agent_client.SERVER_TOOLS` gains `finish_worker`; `WHERE_SEEN["finish_worker"] =
"list_agents"` (a finished worker is gone from it; a worker still listed was not
finished); `ENVIRONMENT_TOOLS` gains it (D3). So the call is recorded `started` before it
acts, a repeat of its id after a death of the server ends with "LADO server restarted
during finish_worker; check list_agents before calling it again" and runs nothing, a
call cut on the way says the same with "went away during", and a call slower than 50 s
ends with "LADO server did not answer finish_worker within 50 s; check list_agents
before calling it again" while the server finishes it. No `git worktree list` in the text:
`list_agents` is where every agent can look, and a finish that stopped half way is
finished by calling it again (`gone` already tolerates a missing worktree or branch).

The tool set stays the server's to decide: a read-only supervisor's call is refused as in
one process ("role <role> is read-only"), a worker's as a tool it does not have.

### D2. Its git runs on the session's agents' environment, resolved once per call

`runtime.finish_worker` binds, for its whole call, the environment its git runs on:

- under `agent_env.acting_for` (a call in the server), the agents' environment of the
  session, `agent_env.merge(runtime.agent_layers(sess.project), ())`: the login shell
  started with the recorded base, the outside folder the record names, LADO's secrets and
  the project's layer, read now. No provider's login names: git is no agent CLI;
- with nothing bound (the default mode, `lado finish`), nothing: git runs on the
  process's environment as today, and no login shell starts.

It is resolved eagerly, before `finish_preview` reads anything, so a refusal (D4) or a
failed shell comes before any change and with its own text, never wrapped as "cannot read
its work". `runtime._run_git` with `env=None` takes the bound environment when there is
one (a context variable of `runtime`, as `tmux.using` binds the socket), else the
process's. The binding is `finish_worker`'s alone: the run's end in `flow_advance`
(`runs._close`) keeps the server's environment until the run tools move (out of scope),
and no other tool's call starts a login shell.

Options: A (taken) the agents' environment from the record; B the front's environment sent
with every call (the user's secrets over the socket on each call, and the tool keeps
leaning on the agent's process tree); C the record with LADO's base `PATH` and no shell
(another git than the agents': Homebrew's on macOS is on the shell's `PATH` only). A's cost
is one login shell per call in `server` mode (`agent_env.TIMEOUT` 10 s at most); the
timings (tasks 1.1, 7.3) tell whether it passes the bound "not slower than the default
mode by more than 20 % or 1 s", and a breach is a finding for the lead, not a reason to
drop A.

### D3. An `inherit` session's git runs on the environment sent with the call

With `finish_worker` in `ENVIRONMENT_TOOLS` the front sends its `os.environ` with the
call, as for `list_models`; `acting_for` binds it for an `inherit` record (the record's
`LADO_*` settings over it) and ignores it otherwise. It is written to no row, log, journal
or trace: a unit test checks that a failing `finish_worker` call journals no part of it.

### D4. A session without the record is refused before anything changes

D2's eager resolve meets `agent_env.NotRecorded` for a record without `LADO_AGENT_ENV`
(or an `inherit` one with nothing sent); `runtime.agent_layers` turns it into the
`LadoError` `session "<name>" was started by an earlier LADO and has no recorded
environment for finish_worker; restart it: lado stop <name>, then lado start` (the tool's
name comes from the binding). The worker's row, window, worktree and branch stay. The
default mode never binds, so it never refuses.

### D5. A started call that fails keeps its failure as its answer

In `agent_api.mcp_call`, for a tool of `WHERE_SEEN`, an exception of `_made` (LADO's own
failure; the tool's refusals are results, not exceptions) stores, before it goes on to the
route's 500, a JSON-RPC error answer for the id: `LADO server failed during <tool>; check
<where> before calling it again`. A repeat of the id gets that answer and runs nothing,
instead of "restarted during". When the store itself fails the row stays `started`, and a
repeat says "restarted during", which is still a safe text. The front's error of a 500 for
a tool of `WHERE_SEEN` becomes `LADO server failed: <error>; check <where> before calling
it again` (`agent_client` builds it, `mcp_stdio._server_failed` uses it); for the other
tools it stays `LADO server failed: <error>`. The route's 500, its journal line and the
"never retried" rule do not change.

### D6. The tmux of the call is the session's, through the existing binding

`_environment` already binds the recorded socket for every call; `tmux.kill_window` and
`close_worker`'s hint (`tmux -L <socket> kill-window ...`) read it. A session with no
recorded socket fails loudly (`tmux.NoSocket`), as for the other tools. Nothing new is
built for tmux; an integration test proves the window is closed on the session's socket.

### D7. Isolation as for any call

A thread per connection and no lock held while git or the login shell runs: `finish_worker`
holds no transaction across git (`state` writes in `close_worker` are short and after git).
The isolation test makes A's finish slow with a `reference-transaction` git hook in A's
repository that sleeps, and measures B's simple call and hook against the plan's bound
(within 2× B's baseline and under 1 s).

### D8. The flaky refusal of a message to a closed window, time-boxed

`test_mcp_tool_calls.py::test_a_message_to_a_closed_window_is_refused_with_its_reason`
(LAD-386) fails at times in `server` mode: `send_message` to a killed window is accepted.
`finish_worker` closes windows with the same `tmux.kill_window`, so the build looks for
the cause for at most two hours (a race in the test, or the server's window check against
the session's socket), fixes it here only when the cause lies in the code this change
touches, and otherwise names what it found in the build report for LAD-386.

### D9. No schema step, no CHANGELOG line

The record (`sessions.environment`) is the one the previous change wrote; no key is added.
`server` mode is opt-in and the default mode does not change, so no CHANGELOG line; the
change rides the open `0.52.0`.

## Risks / Trade-offs

- A login shell per `finish_worker` in `server` mode: on a slow shell profile (macOS zsh
  with many plugins) the finish takes up to that shell's start longer than in the default
  mode; measured, and a breach of the bound goes to the lead.
- Until the run tools move, a run's end through `flow_advance` in `server` mode removes the
  run's worktree with the server's git environment; named in `docs/design/agent-api.md`.
- A `finish_worker` on a very large worktree slower than 50 s ends for the agent with the
  "did not answer within 50 s; check list_agents" error while the server finishes it; long
  operations come with `spawn_worker`.

## Migration Plan

None: no schema step, no new record key. A session started before the record gets D4's
refusal in `server` mode until it is restarted (`lado update` restarts every session).

## Open Questions

None.
