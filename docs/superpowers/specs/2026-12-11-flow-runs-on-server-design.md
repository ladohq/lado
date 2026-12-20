# The run tools on the server: design

Task: LAD-390. Change: `openspec/changes/flow-runs-on-server/`.

## What the user sees

In `server` mode (`LADO_AGENT_API=server`, opt-in) the supervisor's `flow_start` and
`flow_cancel` are made by `lado server`, not by the supervisor's own process:

- a slow run start (a slow `git worktree add`) no longer ends after 50 s: the agent waits up
  to 120 s; past that, "LADO server is still running flow_start after 120 s; check
  flow_status before calling it again", and the run still starts;
- the server restarted during a start or a cancel: "LADO server restarted during
  flow_start; check flow_status before calling it again", and the run is never started
  twice;
- a second `flow_start` of the same run name while the first still runs, or a second
  `flow_cancel` of the same run: "… is still running; check flow_status";
- the git of a run's start and of its end (worktree and branch removed) runs with the
  session's environment (`PATH`, `HOME`, git's config and hooks, the outside folder's
  variables), whoever started the server and from wherever.

In both modes:

- the UI's Finish button, and a gate's answer in the UI that ends a run, run their git
  with the session's environment and close windows on the session's tmux socket; a session
  started by an earlier LADO is refused there with "restart it: lado stop, then lado
  start";
- a finish of a worker is refused while another finish of the same worker runs, whoever
  started each (the supervisor, the UI, `lado finish`);
- after a run start cut before its run was recorded, the same `flow_start` again removes the
  empty branch and worktree left behind and starts the run, saying so in its notices; a
  leftover with work is refused, naming it and the git commands that remove it;
- after a cancel cut before its workers' windows closed, `flow_cancel` again closes them.

Nothing else changes: the tools, their parameters and results are the same.

## Root cause

The run tools are the last command tools but `start_session` made in the agent's process.
Git that `lado server` runs outside an agent's call (the UI) acts for no session, so the
binding of git to the session's environment (`runtime.git_environment`) does nothing there;
inside a call, the run's end was never bound. The finish guard is a set in one process's
memory, while finishes come from three kinds of process.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | both tools on the call route as long operations; every git `lado server` runs for a session, an agent's or the UI's, on the session's recorded environment, resolved before anything is stored; the run rules of `spawn_worker` (guard, leftover) reused; a lock file per finish | a line in each tool table; one helper that acts for a session outside a call, reused by `start_session` and later UI actions; a login shell per run end and per Finish in the UI |
| B | move only the two tools | the run's start and end on two environments; the UI's Finish keeps the defect |
| C | the UI's git stays on the server's environment, documented | the Finish's hooks and credentials depend on who started the server (any agent's hook, `lado ui` from another shell) |

Against the roadmap and the principles: A keeps one source of truth (the session's record
is the only source of an agent's environment in the server), works for every provider (the
route is provider-neutral; the live case runs the four CLIs), drops nothing silently (a
session without the record is refused by name), and adds no field, tool or option. It is
the step before `start_session` moves, which reuses D7's helper; removing the in-process
path later deletes code only.

## Decisions

The numbered decisions are in `openspec/changes/flow-runs-on-server/design.md`:

- D1 the two tools as long operations (120 s); `flow_cancel` resolves no environment;
- D2 `flow_start`'s one resolve, every git on it, the refusal naming it;
- D3 one start per run name, one cancel per run, in the process that makes them;
- D4 the leftover of a cut start cleared by the spawn's rule, made general;
- D5 a repeated cancel closes the workers a cut cancel left;
- D6 a run's end resolves before the move is stored, only when the move ends the run;
- D7 the UI acts for a session in Finish and a gate's answer, in both modes; reads stay;
- D8 one finish per worker across processes, by a lock file;
- D9 isolation, shown red once by a temporary lock held across the start;
- D10 the negative tests by a git wrapper recording ancestry and environment;
- D11 the test layers;
- D12 no schema step, a CHANGELOG line, the open minor.

## Acceptance criteria

- AC-1 In `server` mode `flow_start` runs in `lado server` as a long operation: no git and
  no MCP SDK module in the supervisor's `lado mcp` tree; run, result and notices as in the
  default mode.
- AC-2 In `server` mode `flow_cancel` runs in `lado server` as a long operation; workers'
  windows closed on the session's socket; result and refusals as in the default mode.
- AC-3 `flow_start`'s git runs with the session's mark, `PATH` and `HOME`, none of the
  server's; an `inherit` session's with the front's environment, kept nowhere.
- AC-4 A session without the record: `flow_start` refused naming it before anything is
  made; `flow_cancel` works.
- AC-5 A `flow_start` held 70 s reaches its result; one past 120 s ends "still running …
  check flow_status" and the run starts.
- AC-6 The server killed during a `flow_start` poll: "restarted during flow_start; check
  flow_status", one run, no second `git worktree add`; the same for `flow_cancel`.
- AC-7 The same run name while it starts is refused; two unnamed starts of one task get
  `<base>` and `<base>-2`; a cancel while one runs is refused.
- AC-8 A retry after a cut start clears an empty leftover (notice) and refuses one with
  work, naming it; in both modes.
- AC-9 A repeated `flow_cancel` closes the workers a cut cancel left; with none left,
  "cancelled already".
- AC-10 A run's end by `flow_advance` in `server` mode runs its git with the session's mark;
  a session without the record is refused and the run stays open in its step.
- AC-11 The UI's Finish and a gate's answer that ends a run run their git with the
  session's mark and their tmux on its socket, in both modes; a session without the record
  is refused before anything changes.
- AC-12 A finish of a worker is refused while another of the same worker runs in any
  process; a killed finish blocks nothing.
- AC-13 Session A's held `flow_start` keeps B's hook, `list_agents` and `flow_cancel` within
  2× B's baseline and under 1 s; the test shown red once.
- AC-14 The default mode's agents' calls run in their own `lado mcp` as before; the default
  mode's hook and `list_agents` within 10 % of `main`'s.

## Testing

Per requirement, the lowest layer that catches its bugs (AGENTS.md, Testing):

| Requirement | Layer | Where |
|---|---|---|
| A long operation (the run tools' scenarios) | unit + integration | `test_agent_client.py`; `integration/test_mcp_tool_calls.py` (held 70 s, deadline shortened, restart) |
| A front loads no SDK (`start_session` now) | unit | `test_mcp_stdio.py` |
| A session without the record (run start, run end, cancel) | unit + integration | `test_runs.py`; `integration/test_mcp_tool_calls.py` |
| A worker finished once (across processes) | unit + integration | `test_runtime.py` (lock file); `integration/test_flow_runs.py` or the UI's route test (`lado finish` refused while held) |
| flow_start runs in the server | integration | `integration/test_mcp_tool_calls.py` (ancestry, mark, inherit, isolation) |
| flow_cancel runs in the server | integration | `integration/test_mcp_tool_calls.py`, `integration/test_flow_runs.py` |
| One start or cancel at a time | unit + integration | `test_runs.py`; the held name in `integration/test_mcp_tool_calls.py` |
| The leftover of a cut run start | unit + integration | `test_runs.py` (real repository); the restart case |
| A repeated cancel | unit + integration | `test_runs.py`; the restart case |
| A run's end on the session's environment | integration | `integration/test_flow_runs.py` (mark) |
| The UI on the session's environment | integration | a real `lado server`, its HTTP routes, both modes |

End to end: `tests/integration/test_flow_runs.py` whole in both modes; the live case per
CLI (a run started, its worker's report, the run's end). Regression: `make lint`, `make
test`, `make test-integration` and `make test-integration AGENT_API=server` in CI, `ci-ok`.
