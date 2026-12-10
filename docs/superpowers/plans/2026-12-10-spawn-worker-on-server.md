# spawn_worker on the server: implementation plan

**Goal:** in `server` mode `spawn_worker` (plain and for a run) runs in `lado server` as a
long operation (deadline 120 s), its whole start on the session's recorded environment and
tmux socket, with no login shell, secret layer or git in the supervisor's process tree; a
session without the record is refused before anything is made; a start cut by a restart is
made once; a name is started by one call at a time; a retry with the name of a cut start
clears an empty leftover. The default mode keeps its process and environment.

**Architecture:**
- `agent_client.py`: `spawn_worker` in `SERVER_TOOLS`, `ENVIRONMENT_TOOLS`, `WHERE_SEEN`
  (`list_agents`) and `LONG_TOOLS` (120.0) (D1).
- `runtime.py`: `spawning(session)`, the call's one resolve of the layers and git bound to
  it (`git_environment` taking resolved layers); `spawn_worker` reusing the bound layers;
  `_starting` and its lock (D4); `_clear_leftover` (D5); `recorded_environment` records
  `LADO_TEMP_PARENT` when set (D3).
- `mcp_server.py`: the tool opens `runtime.spawning(session)` around `runs.spawn_worker` and
  `runtime.spawn_worker` (D2).
- `agent_env.py`: `setting(name)`, the bound environment's value of a LADO setting, else
  the process's (D3).
- `providers/base.py`: `agent_api_env`, `agent_env`, `temp_path` read through
  `agent_env.setting` / the record; `providers/codex.py`: `spec.environ` with no fallback
  while acting (D3).

**Tech stack:** Python 3.10+ standard library; pytest with the fake agent, real tmux, real
git and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/spawn-worker-on-server/` and
`docs/superpowers/specs/2026-12-10-spawn-worker-on-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead; more than
  one: ask the human).
- A hook or a simple call in the default mode over 10 % slower than on `main` (median of
  20): stop and ask the human. `spawn_worker` in `server` mode over 20 % slower than in the
  default mode: a finding for the lead with the timings.
- A worker's start under some CLI that may pass 120 s (the deadline): stop and ask the
  human, with the measurement and the options.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run, and report each run's cost.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red on `main`'s code before its fix, and the build report (or
  the pull request) shows the command and the output, or an `xfail(strict=True)` commit
  comes first.
- Tests and manual checks write only under their own temporary folders and use their own
  `LADO_HOME` and `LADO_TMUX_SOCKET`; never the working `lado` socket.

## Review focus

1. A session started with `LADO_AGENT_ENV=inherit`: the worker's environment is the front's,
   sent with the call, and nothing of it lands in `agent_requests`, `hooks.log`,
   `server.log` or the journal (task 3, a unit test with a failing spawn).
2. A `spawn_worker` with `run` whose run worktree is gone: the restore's `git worktree add`
   runs on the session's environment, not the server's (task 3, integration).
3. A spawn that fails after the row (a provider's launch error): `_undo` runs in the server
   on the bound git and socket, and the name leaves the set of names being started
   (task 4, unit).
4. A leftover branch whose worktree folder was deleted by hand: cleared by `prune` and
   `branch -D` when it holds no commit of its own (task 5, unit).
5. A start without a name while a named start of `developer` runs: it never takes
   `developer` (task 4, unit).

## Task 1. Timings and the red tests

- Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only:
  `spawn_worker` (fake agent) in the default mode and in `server` mode, median of 10; the
  turn-end hook and `list_agents` in the default mode, median of 20. A real start per CLI
  (Claude Code, Codex, Kilo, OpenCode) timed once in the container, to hold against the
  120 s deadline.
- Red on `main`:
  1. integration `test_mcp_tool_calls.py`, `server` mode: a `spawn_worker` with a fake
     `$SHELL` and a `git` wrapper first on the session's `PATH`, each writing its process's
     ancestry (`/proc/<pid>/status` PPid chain) to a file, and a secret layer (LADO's
     secrets file) whose read is seen by its access time or by a project secret's folder
     traced the same way: no recorded ancestry holds the supervisor's `lado mcp` pid (red:
     every one does);
  2. integration, `server` mode: the session started with `LADO_ENV_DIR` naming a folder
     that holds `MARK`; `lado server` started from a shell with `SERVER_ONLY=1`, another
     `LADO_ENV_DIR`, `PATH` and `HOME`; the supervisor's `lado mcp` given, by the fake
     agent, `LADO_REPOS=/agent-only` that the record lacks: the worker's `env.json` has
     `MARK`, the record's `LADO_ENV_DIR`, no `LADO_REPOS`, no `SERVER_ONLY` (red on main:
     the front passes its own `LADO_REPOS` on);
  3. integration, `server` mode: a `post-checkout` hook of the session repository holds
     `git worktree add` 55 s (a mark file written when the hold begins); the call gets the
     worker's row, and the held git ran outside the supervisor's tree (red on main by the
     second assertion, since the front makes the spawn there without a 50 s bound; with
     `spawn_worker` on the call route but not in `LONG_TOOLS` it is red by the first,
     "did not answer within 50 s");
  4. integration, `server` mode: the server killed while the poll waits on a held spawn and
     started again: "LADO server restarted during spawn_worker; check list_agents before
     calling it again", one worker at most in `list_agents`, no second `git worktree add`
     (the wrapper's log).

## Task 2. The call route

**Files:** `src/lado/agent_client.py`; tests `tests/test_agent_client.py`,
`tests/test_agent_socket.py`.

- `SERVER_TOOLS += ("spawn_worker",)`, `ENVIRONMENT_TOOLS += ("spawn_worker",)`,
  `WHERE_SEEN["spawn_worker"] = "list_agents"`, `LONG_TOOLS["spawn_worker"] = 120.0`.
- Unit: `cut(STILL_RUNNING, "spawn_worker")` reads "LADO server is still running
  spawn_worker after 120 s; check list_agents before calling it again"; the front sends
  its environment with a `spawn_worker` call; `providers.base.TOOL_TIMEOUT` is still 150.
- `server_mode_front` unit test of "a tool the server does not run yet" moves to
  `flow_start`.

## Task 3. The start's environment in the server

**Files:** `src/lado/runtime.py`, `src/lado/mcp_server.py`, `src/lado/runs.py`,
`src/lado/agent_env.py`, `src/lado/providers/base.py`, `src/lado/providers/codex.py`; tests
`tests/test_runtime.py`, `tests/test_agent_env.py`, `tests/test_providers_base.py` (or the
file that tests `agent_api_env`), `tests/test_codex.py`.

**Interfaces:**
- `agent_env.setting(name: str) -> str | None`: the bound environment's value while
  `acting()`, else `os.environ.get(name)`.
- `runtime.spawning(session: str) -> ContextManager[None]`: under `acting()`, resolves
  `agent_layers(project)` once (a `LadoError` naming `spawn_worker` for a session without
  the record), binds them for the call (a context variable read by `spawn_worker`) and git
  to `agent_env.merge(layers)`; else binds nothing.
- `runtime.git_environment(sess, layers: agent_env.Layers | None = None)`.

Steps:
- Unit, red first: under `acting_for` with a record naming `LADO_ENV_DIR=/a` and mode
  `server`, while `os.environ` has `LADO_ENV_DIR=/b` and no `LADO_AGENT_API`:
  `providers.base.agent_env(agent)` has `LADO_ENV_DIR=/a`, `LADO_AGENT_API=server` and the
  socket's address; `temp_path` uses the record's `LADO_TEMP_PARENT`; Codex's config is
  written from `spec.environ` with `os.environ` holding a different `CODEX_HOME`.
- Implement `setting`, the providers' reads, `recorded_environment` with
  `LADO_TEMP_PARENT`.
- Unit, red first: `spawning` starts one login shell per call (a counting fake `from_shell`)
  for a run's spawn whose worktree is gone, and the restore's git gets the bound
  environment (`_run_git`'s `env`).
- Implement `spawning`; `runtime.spawn_worker` takes the bound layers when there are, else
  resolves as today; `mcp_server`'s tool opens `spawning` around both branches.
- Unit: an `inherit` session's failing spawn journals no part of the sent environment.
- Unit: a session without the record: `spawn_worker` in the server is refused naming
  `spawn_worker`, and no git runs (the wrapper's log empty).
- Grep the spawn path for `os.environ` / `os.getenv` again; each hit read through
  `setting` or named in the build report with why it is the server's to read.

## Task 4. One start per name

**Files:** `src/lado/runtime.py`; tests `tests/test_runtime.py`.

- Unit, red first: a `spawn_worker("developer")` held inside `git worktree add` (a
  patched `git` that waits on an event) and a second `spawn_worker(name="developer")` on
  another thread: the second raises `LadoError("spawn_worker of developer is still
  running; check list_agents")` and nothing of it runs; two without a name get
  `developer` and `developer-2`; the pair leaves the set after an exception of the launch
  (`_undo` ran).
- Implement `_starting: set[tuple[str, str]]` with `_starting_lock`, the name chosen and
  added under the lock (taken = rows | kept branches | `_starting` of the session).

## Task 5. The leftover of a cut start

**Files:** `src/lado/runtime.py`; tests `tests/test_runtime.py`, integration
`tests/integration/test_agents.py`.

- Unit with a real git repository, red first:
  - branch `lado/s/developer` at `HEAD` with a clean worktree, no row: `spawn_worker(name=
    "developer")` removes both, starts, and its warnings hold "removed the empty worktree
    and branch of an earlier start of developer";
  - the same with the worktree folder deleted by hand: `prune`, `branch -D`, start;
  - a commit on the branch that `HEAD` lacks, or an uncommitted file: refused, the text
    names the branch, the worktree and `git worktree remove <path>` / `git branch -D
    <branch>`; all still there;
  - without a name: `developer-2`, the leftover untouched.
- Implement `_clear_leftover(sess, worker, branch, worktree, warnings)` called after the
  name's checks, before `git worktree add`, only when the branch exists and no row and no
  start of it runs.

## Task 6. End to end

**Files:** `tests/integration/test_mcp_tool_calls.py`, `tests/integration/test_agents.py`,
`tests/integration/test_project_secrets_canary.py`,
`tests/integration/test_model_settings_canary.py`.

- `test_mcp_tool_calls.py`, `server` mode: task 1's four tests green; a quick spawn
  answered with no poll is covered by the unit tests of the route; the deadline shortened
  in the test ends with "still running" and the worker starts; two `spawn_worker` of one
  name while the first is held: the refusal; a spawn with `run` whose worktree is gone;
  the isolation case (D6): A held in `post-checkout` with its mark, B's simple call, poll
  and hook within 2× B's baseline and under 1 s.
- `test_agents.py` spawn cases and the two canaries in both modes: `uv run pytest -m
  integration -n auto <files>` and the same with `--agent-api server`; CI's `make
  test-integration` and `make test-integration AGENT_API=server`.
- The regression run: `make lint`, `make test`, and CI green (`ci-ok`).

## Task 7. Live and timings

- `tests/live/`: a `server`-mode case per CLI: the supervisor spawns a worker, the worker
  works and answers it (`send_message`). Run with `make test-live-local` in LADO's
  container on the four CLIs, OpenRouter's account balance checked first, the cost
  reported (over $1: ask).
- Timings after, as in task 1, on the branch: the default mode's hook and `list_agents`
  within 10 % of main's; `spawn_worker` in `server` mode within 20 % of the default
  mode's.

## Task 8. Docs

- `docs/design/agent-api.md`: decision 8's row (built for `spawn_worker`: the launch's own
  variables from the record), "Not built yet" (left: `flow_start`, `flow_cancel`,
  `start_session`), the long tools' table; `docs/design/agents.md` (where a worker starts in
  each mode); `docs/design/modules.md` (`runtime`: the names being started, the leftover).
  Check: read against the code.

## Task 9. Manual checklist

In the pull request from the start, by the brief's standing rules (isolated
`LADO_HOME`/`LADO_TMUX_SOCKET` in every command, the cleanup included; each trial repository
with its own commit author; zsh-safe; `find -H /tmp`; one-OS lines under `uname`; `LC_ALL=C`
for timings; `env | grep LADO_` and `unset` first; who started the server named from
`hooks.log`, `lado log` or `server.json`; sockets listed before and compared after; idle
awaited up to 2 minutes after a kill; in the container `kill -9` instead of `lado server
stop`). Run word for word on Linux in LADO's container with a real agent before the review,
then by the lead on `lado-check` (Kilo and OpenCode), the checklist fixed, then by the
human on macOS (Claude Code). Each time:

1. a real supervisor spawns a worker; the worker has the session's mark variable and its
   secrets, and nothing of the server's own;
2. a spawn held by a `post-checkout` hook over 50 s reaches its result;
3. the server killed in the middle of a held spawn, three times in a row: "check
   list_agents", one worker; the retry with the same name clears the empty leftover;
4. the default mode as before;
5. `cat errors.jsonl` whole.

On macOS also: a worker started by a server that a hook started reads Claude Code's login
from the keychain; last, optional: the login window and its write to the keychain, only if
the human agrees to log out of Claude Code on that account.
