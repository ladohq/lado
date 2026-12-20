# spawn_worker on the server: design

Task: LAD-389. Change: `openspec/changes/spawn-worker-on-server/`.

## What the user sees

In the default mode nothing changes, but for one corner of a crash (the last item below).

In `server` mode (`LADO_AGENT_API=server`, opt-in) a worker the supervisor starts is
started by `lado server`, not by the supervisor's own process:

- the worker's environment (`PATH`, `HOME`, the secrets, LADO's variables) is the one the
  session recorded at its start, whoever started the server and from wherever;
- a slow start (a slow `git worktree add`, a slow login shell) no longer ends after 50 s:
  the agent waits up to 120 s for the worker; past that, "LADO server is still running
  spawn_worker after 120 s; check list_agents before calling it again", and the worker
  still starts;
- the server restarted during a start: "LADO server restarted during spawn_worker; check
  list_agents before calling it again", and the worker is never started twice;
- a second `spawn_worker` of the same name while the first still starts: "spawn_worker of
  <worker> is still running; check list_agents";
- after a start cut before its worker was recorded, a retry with the same name removes the
  empty branch and worktree left behind and starts the worker, saying so in its warnings;
  a leftover with work is refused, naming it and the two git commands that remove it. This
  holds in both modes.

## Root cause

The tools that start agents are the last command tools made in the agent's own process,
and the variables only a launch needs (the Agent API's mode, the outside folder and the
workspace passed on, the tests' temporary parent, Codex's fallback) are read from whichever
process makes the launch. In the server that is `lado server`, whose environment is nobody's.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | `spawn_worker` on the call route as a long operation; the whole start in the server, the layers resolved once from the record, git on them, the launch's own variables from the record | a line in each tool table; one rule for the launch's variables that `start_session` and `flow_start` reuse; a guard of names being started |
| B | the front sends its environment with every spawn | the user's secrets over the socket on every spawn; the worker keeps the supervisor's environment |
| C | only git and tmux in the server, the layers resolved in the front | the login shell and the secrets stay in the agent's tree; the start split over two processes with no one place to undo it |

For the leftover of a cut start: clear an empty one on a retry by name (taken); a refusal
naming it (the supervisor's retry would fail, and a read-only supervisor cannot run git);
the worker's row written before its worktree (the session loop's 60 s rule for a row with
no window would end a slow start, in both modes).

Against AGENTS.md: **neutral core**: nothing here is a CLI's but Codex's fallback, in
`providers/codex.py`; the move works for all four; **one source of truth**: the session's
record is where every variable of the launch comes from in the server, read through one
reader (`agent_env.setting`), the call's row is the operation; **no silent drops**: a
session without the record is refused by name, a leftover with work is refused by name, a
cleared one is said in the warnings; **only what is used**: no new field but the tests'
`LADO_TEMP_PARENT` in the record, which the tests' server-mode spawns need. Against
ROADMAP's coming stages: `flow_start` and `start_session` reuse `spawning`'s one resolve and
the launch's variables from the record; when `server` becomes the only mode, the default
mode's reads of `os.environ` go.

## How it works (server mode)

```
supervisor's lado mcp                    lado server
  POST /mcp/call spawn_worker id=X ────▶ record X started; on a thread:
                                          spawning: layers from the record (one login shell),
                                            git bound to them
                                          name chosen under the lock (one start per name)
                                          leftover? empty → removed; with work → refused
                                          git worktree add; row; provider config;
                                          tmux new-window on the session's socket
                 ◀── 200 result (≤ 2 s) | 202 {operation: X}
  POST /mcp/operation id=X ────────────▶ … until the result or 120 s
```

Details: `design.md` D1-D9.

## Tests by layer

| Requirement | Layer |
|---|---|
| spawn_worker in the server, its environment, nothing in the agent's tree | integration (`test_mcp_tool_calls.py`, `test_agents.py`, canaries), both modes |
| the launch's variables from the record | unit (`test_agent_env.py`, providers, `test_codex.py`) |
| one resolve per call, git bound, the refusal without the record | unit (`test_runtime.py`) |
| one start per name | unit (`test_runtime.py`), integration (held by a git hook) |
| the leftover | unit with a real repository (`test_runtime.py`), integration (the kill) |
| long operation, restart, deadline | integration, `server` mode |
| isolation | integration, a hook's mark |
| each real CLI | live, `server` mode, four CLIs |
| the macOS keychain | by hand |

## Version

No schema step; no CHANGELOG line (`server` mode is opt-in, the default mode's change shows
only after a crash in the middle of a start); rides the open 0.52.0, alone a minor.
