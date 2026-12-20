# finish_worker on the server: design

Task: LAD-387. Change: `openspec/changes/finish-worker-on-server/`.

## What the user sees

In the default mode nothing changes.

In `server` mode (`LADO_AGENT_API=server`, opt-in) the supervisor's `finish_worker`, with
and without `discard`, runs in `lado server`: the same parameters, result and refusals; the
first call no longer waits for the MCP SDK's cold load in the supervisor's `lado mcp`. The
worker's worktree and branch are removed with the git the session's agents use (their login
shell's `PATH`, their `HOME` and its global git config and hooks), never with the
environment of the shell that started the server; the window closes on the session's own
tmux socket. A finish in one session holds up no hook or call of another.

- A session started by an earlier LADO and not restarted since gets, before anything is
  removed: `session "<name>" was started by an earlier LADO and has no recorded
  environment for finish_worker; restart it: lado stop <name>, then lado start`.
- A call cut by a restart of the server is never made twice: its repeat says "LADO server
  restarted during finish_worker; check list_agents before calling it again".
- A call that fails in the server with LADO's own error tells the agent to check
  `list_agents` before calling it again (for every tool whose calls change LADO's state),
  and a repeat of the same call gets that failure instead of "restarted during".

## Root cause

A tool's work is done with the environment of whichever process runs it. In one process
per agent that was the session's own; `lado server` serves every session of its
`LADO_HOME`, so its environment is nobody's. The move of `list_models` gave the server the
session's environment for the resolve of the agents' layers only; the git LADO runs itself
still takes the process's.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | git of the call on the agents' environment resolved from the session's record; an `inherit` session's sent with the call | a login shell per `finish_worker` in `server` mode; one rule for every later tool that runs git for a session |
| B | the front sends its environment with every call, git runs on it | the user's secrets over the socket on each call; the tool keeps leaning on the agent's process tree |
| C | the record with LADO's base `PATH`, no shell | another git than the agents' (Homebrew's on macOS), so the two modes can differ |

A holds against the roadmap: the later command tools (`spawn_worker`, the run tools,
`start_session`) need the same resolved environment; it adds no second source of truth (the
record is the one), no provider detail above `providers/`, and works the same for every
CLI (the git and tmux calls are LADO's own).

## Decisions

The technical decisions are `design.md` D1-D9: `finish_worker` on the call route as a call
that changes state (`list_agents` as where to check); its git on the session's environment
resolved once, eagerly, only under the server's binding; `inherit` from the sent
environment, kept nowhere; the refusal before any change; a started call's failure kept as
its answer, and the 500's text saying where to check; tmux through the existing socket
binding; isolation as for any call; a time-boxed look at the flaky refusal of a closed
window; no schema step and no CHANGELOG line.

## Out of scope

The run's end in `flow_advance` (its git on the server's environment until the run tools
move), `spawn_worker` and long operations, `flow_start`, `flow_cancel`, `start_session`,
`lado attach` / `lado start` / `lado update` from another tmux socket, `write_artifact`'s
file read before a refusal, `lado finish` on the command line, removing the in-process
path. Reasons: `proposal.md`, Out of scope.

## Tests

Plan: `docs/superpowers/plans/2026-12-10-finish-worker-on-server.md` (tests per
requirement, the red ones first, the isolation case, live per CLI, timings, the manual
checklist on Linux then macOS).
