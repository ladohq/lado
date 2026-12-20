## Context

The code at `f5d954cc` (main after the long `finish_worker`):

- `mcp_server`'s tool `spawn_worker(task, name, provider, role, without, run, model)` calls
  `runs.spawn_worker` for a run (`_restore_worktree`: `git worktree prune` and `git worktree
  add` when the run's worktree is gone) or `runtime.spawn_worker`. It is in `COMMAND_TOOLS`,
  not in `agent_client.SERVER_TOOLS`, so in `server` mode the front of `lado mcp` loads the
  SDK and makes the whole start in its own process.
- `runtime.spawn_worker`: `providers.base.agent_api_env()` (the mode from `os.environ`), the
  session, the kits, `git branch --list lado/<session>/*` (kept names), the name and its
  checks against `state.list_agents`, `agent_layers(project)` (the login shell `$SHELL
  -ilc` or the inherited environment, the outside folder, LADO's secrets, the project's
  layer), `_worker_start` (the model's check), `check_login`, `_repo_tool` (git `remote`),
  `_spec`, then `git worktree add -b <branch> <worktree> HEAD` (not for a run), the row
  (`_add_agent`), the task queued, `_launch_command` (the provider writes the config),
  `_before_window` (`login_wait.command`, `env.json`), `tmux.new_window`,
  `state.window_opened`; a failure after the row undoes all of it (`_undo`).
- The launch's own variables come from the calling process: `providers.base.agent_api_env`
  reads `LADO_AGENT_API`, `providers.base.agent_env` reads `LADO_ENV_DIR` and `LADO_REPOS`,
  `temp_path` falls back to `LADO_TEMP_PARENT` (the tests' parent of agents' temporary
  folders when the layers have no `TMPDIR`), `codex` uses `spec.environ or os.environ`.
- In the server a call runs in `agent_api._environment`: `runtime.session_environment`
  (the recorded tmux socket and timings) and `agent_env.acting_for` (the layers' resolves
  read the record, or the front's `environ` for an `inherit` session). Git is bound only by
  `runtime.git_environment`, used by `finish_worker`, which resolves `agent_layers` itself.
- The record (`sessions.environment`, JSON) holds the tmux socket, the mode, the timings
  set, `LADO_AGENT_ENV`, `LADO_ENV_DIR`, `LADO_REPOS` and the login shell's base variables.
- The long operation (`agent_client.LONG_TOOLS`, `POST /mcp/operation`, the call's row as
  its state) and the guard of one finish per worker (`runtime._finishing`) exist.
- The session loop ends a row with no window 60 s after its creation (`SPAWN_DEADLINE`); the
  row is written after `git worktree add`, so a slow add never counts against it.

## Goals / Non-Goals

Goals: in `server` mode `spawn_worker` (plain and for a run) runs in the server as a long
operation, its whole start on the session's recorded environment and socket, with no login
shell, secret layer or git in the agent's tree; a session without the record is refused
before anything is made; a start cut by a restart is made once; a name is started by one
call at a time; a retry with the name of a cut start clears an empty leftover. Non-goals:
the run tools, `start_session`, the default mode's process.

## Decisions

### D1. `spawn_worker` joins the call route as a long operation

`agent_client.SERVER_TOOLS` gains `spawn_worker`; `ENVIRONMENT_TOOLS` gains it (an
`inherit` session's layers come from the front's environment, D2); `WHERE_SEEN
["spawn_worker"] = "list_agents"` (a started worker is listed there); `LONG_TOOLS
["spawn_worker"] = 120.0`. The rest is the mechanism as built: `started` recorded before
the call acts, 200 within 2 s or 202 with the call's id, the poll to 120 s, "still
running", "restarted during", "no longer knows", the kept failure of a 500. The longest
deadline stays 120 s, so `providers.base.TOOL_TIMEOUT` stays 150 s and no provider's config
changes. A read-only supervisor's call and a worker's are refused by the server's tool set
as in one process.

The deadline: a start is a login shell (`agent_env.TIMEOUT` 10 s at most), the model's
check, git and one tmux call; 120 s leaves a slow `git worktree add` over 50 s room. The
timings (task 1.2) measure a start per CLI; one that may pass 120 s is the brief's threshold
(ask the human with the measurement).

### D2. One resolve per call, and every git of the call on it

The call resolves the session's layers once (`agent_layers`: under `acting_for`, the
record, or the front's environment for `inherit`) at its start, before it reads git or
changes anything, and binds git to `agent_env.merge(layers)` for the whole call, the run's
`_restore_worktree` included; `runtime.spawn_worker` takes the bound layers instead of
resolving again, so a call starts one login shell, as in the default mode. In code:
`runtime.git_environment` gets a form that takes already resolved layers, and an entry
binding (`runtime.spawning`, a context manager) that `mcp_server`'s tool opens around both
`runs.spawn_worker` and `runtime.spawn_worker`; without `acting_for` (the default mode,
`lado start`) nothing is bound and git keeps the process's environment, as today. A
session without the record meets `agent_env.NotRecorded` in that first resolve: the
`LadoError` names `spawn_worker`, and nothing is made.

Rejected: resolving in `runtime.spawn_worker` only (the run's worktree restore would run
git on the server's environment); a second resolve for git (two login shells per spawn).

### D3. The launch's own variables come from the bound record

The variables only a launch needs are read from the bound environment when a call acts for
a session (`agent_env.acting()`), never from `os.environ`:

| Variable | Default mode | In the server |
|---|---|---|
| `LADO_AGENT_API` (`base.agent_api_env`) and the socket's address | the process's | the record's mode (`server`), the address of this `LADO_HOME` |
| `LADO_ENV_DIR`, `LADO_REPOS` (`base.agent_env`) | the process's | the record's (an `inherit` session's: the record's over the sent environment, as `acting_for` binds) |
| `LADO_TEMP_PARENT` (`base.temp_path`, tests only) | the process's | the record's, recorded at the start like the timings, only when set |
| Codex's environment (`spec.environ or os.environ`) | as today | `spec.environ` alone (the merged layers); no fallback |
| `LADO_TMUX_SOCKET` (`tmux.socket()`) | the process's | the recorded socket (already bound) |

`agent_env` gives one reader of the bound settings (`agent_env.setting(name)`: the bound
environment's value, else the process's when nothing is bound), so the providers ask one
place. A key the record lacks is unset, never the server's. `runtime.recorded_environment`
adds `LADO_TEMP_PARENT` when set; no schema step (the record is JSON). The developer greps
the spawn path again for `os.environ` and `os.getenv` (providers, `logins`, `login_wait`,
`model_settings`, `kits`, `git_servers`); the canary test (task 1.3) catches what the grep
misses.

### D4. One start per name at a time

`runtime` keeps a process-wide set of the (session, worker) pairs being started, under a
lock held only to look up and change it (as `_finishing`). The name is chosen and added
under that lock: a given name already in the set is refused before the start reads or
makes anything (in `lado server` after the call's resolve of D2, which changes nothing),
`spawn_worker of <worker> is still running; check list_agents`; a start without a
name counts the names in the set as taken, so two at once get `developer` and
`developer-2`. The pair leaves the set when the start ends, by result or exception. In
`server` mode the server is the one process that starts workers; in the default mode each
`lado mcp` guards its own calls. A restart empties the set: the start it cut is over. The
refusal is a tool result, kept as the call's answer like any other.

### D5. A retry with the name of a cut start clears an empty leftover

A start cut by a death of its process between `git worktree add` and the row leaves the
branch `lado/<session>/<name>` and maybe its worktree, and no row. A `spawn_worker` given
that name, with no row of it and no start of it in the set (D4), looks at the leftover
before `git worktree add`:

- it holds no work: the branch has no commit that the session repository's `HEAD` lacks
  (`git rev-list --count HEAD..<branch>` is 0) and the worktree, when there, has no file
  but the branch's, an ignored one counted too (`git status --porcelain --ignored` empty:
  `git worktree remove` deletes an ignored `.env` without a word) → the worktree is removed (`git worktree
  remove`, or `prune` when its folder is gone) and the branch deleted, one line in
  `loop.log` and in the call's warnings ("removed the empty worktree and branch of an
  earlier start of <name>"), and the start goes on;
- it holds work → refused before anything changes: `a branch lado/<session>/<name> (worktree
  <path>) of an earlier start of <name> holds work; choose another name, or remove it:
  git worktree remove <path> and git branch -D lado/<session>/<name>`.

A start without a name skips kept names as today. A worker of a run uses the run's branch
and is not concerned. Both modes: the leftover is the same whoever died. The check runs
only when the branch exists, so a normal start pays nothing.

Rejected: the row written before `git worktree add` (the session loop's 60 s rule for a row
without a window would end a slow start, in both modes); a bare refusal naming the leftover
(the supervisor cannot run git itself when read-only, and the retry it was told to make
would fail).

### D6. Isolation

A thread per connection and per operation; no lock held while the login shell, git or tmux
runs; D4's lock only around a set's look-up. The isolation test holds A's `git worktree add`
in a `post-checkout` hook of A's repository that writes a mark when its hold begins (not a
sleep before the measure) and measures B's hooks, a simple call and a poll against B's
baseline: within 2× and under 1 s.

### D7. What runs where, tested

The negative test runs a `server`-mode supervisor's `spawn_worker` with a fake `$SHELL`
and a `git` wrapper first on the session's `PATH` that record their process's ancestry,
and a secret layer whose read is traced: none of them has the supervisor's `lado mcp` as an
ancestor, and the worker's environment has the session's mark (a variable of the record's
outside folder) and none of the server's own (a variable only the server's environment
has).

### D8. The macOS keychain, by hand

A worker started by a server that a hook started (and one started over ssh) reads its
Claude Code login from the keychain: a step of the manual checklist on the human's Mac.
The login window and its write to the keychain are an optional last step, run only when
the human agrees to log out of Claude Code on that account; otherwise the summary names it
as not checked.

### D9. No schema step, no CHANGELOG line, the version

The record gains an optional key in its JSON, no column. `server` mode is opt-in, and the
leftover's clearing in the default mode only shows after a crash in the middle of a start:
no CHANGELOG line, the docs name it. Rides the open 0.52.0; alone it would be a minor.

## Risks / Trade-offs

- A start longer than 120 s (a very slow login shell plus a slow `git worktree add`) ends
  with "still running … check list_agents", and the server finishes it; measured per CLI.
- D5 deletes a branch: only one named `lado/<session>/<name>`, with no row and no start
  running, holding no commit beyond `HEAD` and no file but the branch's, ignored ones
  included: nothing is lost. Such a branch is also one a forgotten session of the same
  name left (`lado forget` keeps worktrees): its worker's files hold it there the same
  way.
- A kill of the server mid-start after the row and before the window: the row's window
  never opens, and the session loop ends it after 60 s ("its start ended before its window
  opened"), as today; `finish_worker` removes its worktree and branch.

## Migration Plan

None. A session started before the record gets the refusal of D2 in `server` mode until it
is restarted; one started before `LADO_TEMP_PARENT` was recorded simply has none (tests
only).

## Open Questions

None.
