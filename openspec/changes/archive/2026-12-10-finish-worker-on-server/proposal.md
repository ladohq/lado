Task: LAD-387

## Why

In `server` mode (`LADO_AGENT_API=server`) the hooks, the protocol's housekeeping, the ten
simple tools and `list_models` already reach LADO through `lado server`. `finish_worker`
still runs in the supervisor's own `lado mcp`: its first call loads the MCP SDK there,
opens `lado.db`, runs git on the worker's worktree and branch and `tmux kill-window` inside
the agent's process tree, on that process's environment. It is the first tool moved to the
server that changes git and tmux, and the server's own environment is nobody's (the Agent
API's decision 8): git run there would use the `PATH`, `HOME` (global git config and its
hooks) of whoever started the server, not the session's.

A small defect of the call route shows with it: a call that changes LADO's state and fails
in the server with LADO's own error (500) keeps its `started` row, so a repeat of its id,
sent when the 500 answer was lost on the way, says "LADO server restarted during <tool>",
which is not what happened; and the agent's error of the 500 itself does not say to check
before calling again, although part of the call may have been made.

Root cause: the work of a tool is done with the environment of whichever process runs it;
the move of `list_models` gave the server the session's environment only for the resolve
of the agents' layers, not for the git LADO runs itself.

Options weighed (`design.md` D2):

- A (taken): in the server, the git of `finish_worker` runs on the agents' environment of
  the session, resolved from its record (its login shell, the outside folder, LADO's and
  the project's secrets), as `list_models` resolves it; an `inherit` session's comes with
  the call. Long-term cost: a login shell's start per call in `server` mode (measured; the
  plan's bound decides whether it is a finding); one rule for every later tool that runs
  git for a session.
- B: the front sends its own environment with every `finish_worker` call and git runs on
  it. Rejected: the user's secrets cross the socket on each call for every session, and
  the tool keeps leaning on the agent's process tree, which the move to the server is
  meant to end.
- C: git on the record alone with LADO's base `PATH`, no shell. Rejected: another git than
  the agents' (on macOS Homebrew's git is on the shell's `PATH`, not the base one), so the
  same finish could behave otherwise in the two modes.

## What Changes

- **`finish_worker` runs in `lado server` in `server` mode**, with and without `discard`,
  on the call route the simple tools use (one request per call, the same texts, the 50 s
  wait): `runtime.finish_worker`, `close_worker`, `remove_work`, the git on the worker's
  worktree and branch and `tmux kill-window`. The supervisor's `lado mcp` loads no MCP SDK
  and opens no `lado.db` for it. The result and the refusals are the default mode's.
- **Its git runs on the session's agents' environment** resolved from the session's record,
  never the server's; its tmux on the session's recorded socket. An `inherit` session gets
  the environment of the supervisor's `lado mcp`, sent with the call and kept nowhere, as
  for `list_models`.
- **A session without the record is refused** before anything changes, with the text
  `list_models` gives, naming `finish_worker`.
- **A repeat after a cut** is never made twice: the call is recorded `started` before it
  acts; a repeat of its id after the server died meanwhile ends with "LADO server restarted
  during finish_worker; check list_agents before calling it again".
- **A started call that fails in the server** (500) keeps its failure as the answer of its
  id, so a repeat gets it instead of "restarted during"; the agent's error of the 500 says
  where to check (`check list_agents before calling it again`), for every tool whose calls
  change LADO's state.
- Unchanged: the default mode (no login shell, git on the `lado mcp` process's
  environment), `lado finish` on the command line, the tool's parameters and result.

## Scope

In: `finish_worker` on the call route; the git of its call on the session's environment;
the refusal of a session without the record; the kept failure of a started call and the
500's text; the docs (`docs/design/agent-api.md`, `docs/design/agents.md`,
`docs/design/modules.md`); tests at the lowest layers, the integration files of finishing
workers and of tool calls in both modes, the isolation case, a `server`-mode live case per
CLI, the timings; a time-boxed look at the flaky test of a message to a closed window
(LAD-386), fixed here only when its cause is in the code this change touches.

## Out of scope

- **The git and tmux of a run's end in `flow_advance`** (the run's worktree and branch
  removed, its workers' windows closed): it already runs in the server, on the server's own
  environment; it is fixed with the move of `flow_start` and `flow_cancel`, which share the
  run's worktree code, and `docs/design/agent-api.md` names the gap meanwhile.
- **`spawn_worker`, long operations (an operation id polled past 50 s)**: a change of their
  own. A `finish_worker` slower than 50 s gets the existing "did not answer within 50 s;
  check list_agents" error, and the server finishes it.
- **`flow_start`, `flow_cancel`, `start_session`**: each moves in a change of its own.
- **`lado attach`, `lado start` over a running session and `lado update` from another tmux
  socket**: the same defect as the fixed `lado ls` / `lado stop`, left to a task of its own.
- **`write_artifact`'s file read and encoded even when the tool refuses**: this change does
  not touch that path.
- **`lado finish` on the command line**: it runs in its own process, on the shell's
  environment, in both modes, as today.
- **Removing the in-process path**: it goes when `server` becomes the only mode.

## Impact

- Code: `src/lado/agent_client.py` (`finish_worker` in `SERVER_TOOLS`, `WHERE_SEEN`,
  `ENVIRONMENT_TOOLS`; the 500's text for a tool of `WHERE_SEEN`), `src/lado/agent_api.py`
  (the failure kept for a started call), `src/lado/runtime.py` (git on the bound session's
  environment), `src/lado/agent_env.py` (the binding's resolved environment for git),
  `src/lado/mcp_stdio.py` (the 500's text).
- Specs: agent-api.
- Docs: `docs/design/agent-api.md` ("Not built yet": the command tools left, the run's end
  in `flow_advance`), `docs/design/agents.md`, `docs/design/modules.md`.
- Tests: `tests/test_agent_client.py`, `tests/test_agent_api*.py` or
  `tests/test_agent_socket.py`, `tests/test_runtime.py`, `tests/test_agent_env.py`,
  `tests/test_mcp_stdio.py`; integration `test_agents.py` (finish and discard through the
  tool) and `test_mcp_tool_calls.py` in both modes; `tests/live/` a `server`-mode finish
  per CLI.
- Schema: none. CHANGELOG: none (`server` mode is opt-in and the default mode does not
  change). Version: rides the minor already open (`0.52.0`); on its own it would be a minor
  (the Agent API's behaviour in `server` mode).
