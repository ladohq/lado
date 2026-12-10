Task: LAD-389

## Why

In `server` mode (`LADO_AGENT_API=server`) the hooks, the simple tools, `list_models` and
`finish_worker` already reach LADO through `lado server`. `spawn_worker` still runs in the
supervisor's own `lado mcp`: its first call loads the MCP SDK there, and the start of a
worker runs inside the agent's process tree, on that process's environment: the login shell
(`$SHELL -ilc`), every secret layer (LADO's secrets, the project's, the outside folder),
`git worktree add`, the provider's config and the worker's `tmux new-window`. The worker
then inherits whatever the supervisor's process had, not what the session recorded; and a
start slower than 50 s (a slow `git worktree add`, a slow login shell) cannot be told apart
from a failure, since `spawn_worker` is not a long operation.

Root cause: the tools that start agents are the last command tools still made in the
agent's process, and the variables only a launch needs (the Agent API's mode, the outside
folder and the workspace a supervisor passes on, the tests' temporary parent, Codex's
fallback to the process's environment) are read from whichever process makes the launch.
In the server that process is `lado server`, whose own environment is nobody's (the Agent
API's decision 8).

Options weighed (`design.md` D1, D3):

- A (taken): `spawn_worker` on the call route as a long operation (deadline 120 s), its
  whole start in the server: the session's layers resolved from its record once per call,
  git on them, the launch's own variables from the record, tmux on the session's socket.
  Long-term cost: a line in each tool table, one rule for the launch's variables that
  `start_session` and `flow_start` reuse, a guard of names being started.
- B: the front sends its environment with every `spawn_worker` and the server launches on
  it. Rejected: the user's secrets cross the socket on every spawn of every session, and
  the worker keeps the supervisor's process environment, which the move is meant to end.
- C: the server only runs git and tmux, the front still resolves the layers. Rejected: the
  login shell and the secret layers stay in the agent's tree, which the epic forbids, and
  the start is split across two processes with no single place to undo it.

## What Changes

- **`spawn_worker` runs in `lado server` in `server` mode**, with and without `run`, as a
  long operation: the server answers within 2 s with the result or an operation id, and
  `lado mcp` polls it up to 120 s from the call. The supervisor's `lado mcp` loads no MCP
  SDK, starts no login shell, reads no secret layer and runs no git for it. Result,
  warnings and refusals are the default mode's.
- **The worker starts on the session's recorded environment**: its layers resolved from the
  session's record (an `inherit` session's from the environment its front sends with the
  call, kept nowhere), git (`git worktree add`, the run's worktree restored) on them, its
  `LADO_AGENT_API`, `LADO_ENV_DIR`, `LADO_REPOS` and the tests' `LADO_TEMP_PARENT` from the
  record, its window on the session's tmux socket; nothing of `lado server`'s own
  environment.
- **A session without the record is refused** before anything is made, naming
  `spawn_worker`.
- **A start cut by a restart is made once**: the call is recorded `started` before it acts;
  the poll after a restart ends with "LADO server restarted during spawn_worker; check
  list_agents before calling it again", and no git and no tmux runs for it again.
- **One start per name at a time**: a `spawn_worker` naming a worker whose start still runs
  is refused ("spawn_worker of <worker> is still running; check list_agents"); a start
  without a name never picks a name being started.
- **A retry clears an empty leftover**: a `spawn_worker` with the name of a start cut
  before its worker was recorded (its branch, maybe its worktree, no row, no start running)
  removes them when they hold no work (no commit of their own, no file but the branch's, an ignored one counted too) and
  starts the worker; a leftover with work is refused, the refusal naming it. In both modes.
- Unchanged: the default mode's process and environment, the tool's parameters and result,
  the UI, `lado start`.

## Scope

- `spawn_worker` (plain and for a run) on the call route as a long operation; its start's
  environment from the record; the refusal of a session without it; the guard of names
  being started; the clearing of an empty leftover of a cut start.
- Tests at the lowest layers, the integration files of workers, tool calls and the secret
  canaries in both modes, the isolation case, a `server`-mode live case per CLI, the
  timings, the manual checklist (Linux first, then macOS with the keychain).
- Docs: `docs/design/agent-api.md` (decision 8's row, "Not built yet"), `docs/design/
  agents.md`, `docs/design/modules.md` where they name where a worker starts.

## Out of scope

- **`flow_start`, `flow_cancel`, the run's end in `flow_advance`, the UI's Finish button,
  `lado finish` without a guard against a second finish**: the run tools move in a change of
  their own; `spawn_worker` with `run` only restores a run's worktree that is gone.
- **`start_session`**: its own change, with `runtime.check_repo`'s `PATH` (on a start's
  path, not a spawn's) and the tmux socket of a session started from the UI.
- **A stop of a session that stops a server an agent started on demand** (seen with Kilo),
  **`lado update`, `attach` and `start` from another tmux socket**: later changes.
- **Removing the in-process path**: when `server` becomes the only mode.
- **A busy `lado.db` past 2 s at a call's first write**: the agent sees "LADO server no
  longer knows spawn_worker's operation; check list_agents" instead of a retry, as for
  `finish_worker`; left as it is, the mechanism is not touched.
- **Where `gui_session` places the agent**: the worker's parent is the session's tmux
  server, whose place is already read by its recorded socket; `gui_session.place()` is a
  fact of the machine for its "nobody logged in" line. Nothing changes; the macOS keychain
  is checked by hand.
- **A leftover of a start made without a name, or one with work**: a start without a name
  takes the next free name as today and leaves the leftover; one with work is refused by
  name. Removing them stays the human's.
- **A worker visible in `list_agents` from the very start of its spawn**: decided against
  (it changes the session loop's rule for a worker without a window in both modes).

## Impact

- Code: `agent_client.py` (`spawn_worker` in `SERVER_TOOLS`, `ENVIRONMENT_TOOLS`,
  `WHERE_SEEN`, `LONG_TOOLS`), `runtime.py` (the call's one resolve and git binding, the
  names being started, the leftover), `runs.py` (the binding around a run's worktree
  restore), `agent_env.py` (the bound record's settings), `providers/base.py`
  (`agent_api_env`, `agent_env`, `temp_path` from the bound record), `providers/codex.py`
  (no fallback to the process's environment in the server).
- Specs: agent-api, agent-variables.
- No schema step (the record is JSON; `LADO_TEMP_PARENT` is one more optional key), no new
  dependency, no new MCP tool or parameter, no CLI change. `TOOL_TIMEOUT` stays 150 s (the
  longest deadline is still 120 s).
- Version: within the open 0.52.0; alone it would be a minor (the Agent API's behaviour in
  `server` mode). No CHANGELOG line: `server` mode is opt-in; the leftover's clearing in the
  default mode is a corner of a crash, named in the docs.
