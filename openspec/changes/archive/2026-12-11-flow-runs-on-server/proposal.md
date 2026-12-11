Task: LAD-390

## Why

In `server` mode (`LADO_AGENT_API=server`) the hooks, the simple tools, `list_models`,
`finish_worker` and `spawn_worker` already reach LADO through `lado server`. `flow_start`
and `flow_cancel` still run in the supervisor's own `lado mcp`: their first call loads the
MCP SDK there, `flow_start`'s `git worktree add` runs in the agent's process tree on that
process's environment, and a start slower than 50 s cannot be told apart from a failure. A
start cut by a restart leaves its branch, and the retry fails on git's "branch already
exists"; a cancel cut after the run was marked leaves its workers running, and the retry is
refused as "cancelled already".

Three more places run git for a session in `lado server` on the server's own environment:
the run's end in `flow_advance` (its worktree and branch removed: `runs._close`), and the
UI's Finish button and a gate's answer given in the UI that ends a run, in both modes. And
a worker's finish is guarded against a second one only inside one process, so the human's
Finish (UI or `lado finish`) and the supervisor's `finish_worker` can run at once.

Root cause: the run tools are the last command tools but `start_session` made in the
agent's process; git that `lado server` runs outside an agent's call does not act for any
session (`agent_env.acting`), so `runtime.git_environment` leaves it on the server's
environment; the finish guard is a set in one process's memory.

Options weighed (`design.md` D1, D6, D7):

- A (taken): `flow_start` and `flow_cancel` on the call route as long operations; every
  git that `lado server` runs for a session, an agent's call or the UI's, on the session's
  recorded environment, resolved before anything is stored; a run's name guarded while it
  starts; the leftover of a cut start cleared by the rule `spawn_worker` has; a finish
  guarded by a lock file per worker. Long-term cost: a line in each tool table, one helper
  that acts for a session from the UI, which `start_session` and later UI actions reuse;
  a login shell per run end and per Finish from the UI.
- B: move only the two tools; leave the run's end and the UI on the server's environment.
  Rejected: the git of one run would run on two environments (start on the session's, end
  on the server's), and the UI's Finish keeps the defect found on the way.
- C: the UI sends nothing and git of the UI keeps the server's environment, documented.
  Rejected: the server may be started by any agent's hook or by `lado ui` from another
  shell; the Finish button's git hooks and credentials would depend on who started it.

## What Changes

- **`flow_start` and `flow_cancel` run in `lado server` in `server` mode**, as long
  operations (deadline 120 s): the server answers within 2 s with the result or an
  operation id, and `lado mcp` polls. The supervisor's `lado mcp` loads no MCP SDK and runs
  no git for them. Results, notices and refusals are the default mode's.
- **`flow_start`'s git runs on the session's recorded environment**, resolved once per call
  before anything is made; a session without the record is refused naming `flow_start`.
  `flow_cancel` runs no git and is never refused for the record.
- **A cut call is made once**: after a restart the poll ends with "LADO server restarted
  during flow_start (flow_cancel); check flow_status before calling it again".
- **One start per run name and one cancel per run at a time**: "flow_start of <run> is still
  running; check flow_status", "flow_cancel of <run> is still running; check flow_status".
- **A retry clears the empty leftover of a cut start** (branch and worktree with no run), as
  for `spawn_worker`; one with work is refused naming it. In both modes.
- **A repeated `flow_cancel` of a cancelled run closes its workers still left**; with none
  left it is refused as today. In both modes.
- **A run's end in `lado server` runs its git on the session's environment** (an agent's
  `flow_advance` in `server` mode, the UI's gate answer in both), resolved before the move
  is stored, so a refusal leaves the run as it was.
- **The UI's Finish runs on the session's environment and socket**, in both modes.
- **A finish is refused while another finish of the same worker runs in any process**:
  `finish_worker`, the UI's Finish, `lado finish`.

## Scope

- The two tools on the call route; their environment, guard, leftover and repeat rules;
  the run's end's environment; the UI's Finish and gate answer acting for the session; the
  finish guard across processes.
- Tests at the lowest layers, the integration files of runs, tool calls and the UI's
  routes in both modes, the isolation case shown red once, a `server`-mode live case per CLI,
  the timings, the manual checklist (Linux first, then macOS).
- Docs: `docs/design/agent-api.md` (decision 8's row, "Not built yet", the long tools),
  `docs/design/agents.md`, `docs/design/modules.md`, `docs/design/ui.md` (Finish and a gate's
  answer run on the session's environment), `docs/cli.md` (`lado finish`'s refusal).

## Out of scope

- **`start_session`**: its own change, with the socket of a session started from the UI.
- **A stop of a session that stops a server an agent started**, **`lado update`, `attach`
  and `start` from another tmux socket**: later changes.
- **Removing the in-process path**: when `server` becomes the only mode.
- **The UI's reads of git** (the finish preview, an agent's details): they run on every open
  of a panel, and a login shell each would slow them; they stay on the server's
  environment. The Finish itself checks again on the session's.
- **A finish that removes the worktree's ignored files without a word** (BACKLOG): ignored
  files are mostly builds and environments (`.venv`, `node_modules`), so counting them as
  work would refuse nearly every finish; it needs a product rule of its own (the human's
  choice for this task).
- **`flow_advance` as a long operation**: a run's end adds one login shell (10 s at most)
  and git's removal to it, well under 50 s; measured (tasks 1.1, 7.2).
- **A step lost by a restart between the run's row and its first step's delivery**: the
  window is two writes of `lado.db`; the supervisor sees the run in `flow_status` and acts
  on its step from there.

## Impact

- Code: `agent_client.py` (`flow_start`, `flow_cancel` in `SERVER_TOOLS`, `WHERE_SEEN`,
  `LONG_TOOLS`; `flow_start` and `flow_advance` in `ENVIRONMENT_TOOLS`), `mcp_server.py`
  (the tools bind git),
  `runs.py` (the guard, the leftover, the repeated cancel, the end's binding), `runtime.py`
  (the leftover's rule shared, the helper that acts for a session outside a call, the
  finish's lock file), `server/app.py` (Finish and the gate's answer act for the session).
- Specs: agent-api.
- No schema step, no new dependency, no new MCP tool, parameter or CLI option.
  `TOOL_TIMEOUT` stays 150 s.
- Version: within the open 0.52.0 (a minor). A CHANGELOG line: the UI's Finish and gate
  answer run git on the session's environment, and a second finish of a worker is refused.
