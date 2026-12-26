Task: LAD-442

## Why

The core keeps the paths of agents and runs (an agent's config folder, a worker's or a
run's worktree, the session's repository) as plain strings, and hands them as plain
strings to its three seams: `ExecutionBackend` (`execution.py`) starts an agent's window
in a `cwd: str`, `GitWorkspace` (`git_workspace.py`) is got for a `root: str` and its
verbs take worktrees as `str`, and the launch bundle (`providers/base.py`) is rendered for
and materialized into a `folder: Path`, with the agent's `cwd: str`. A plain string says
"this path on this machine". A later way to run agents (a test container next, then an
OS user or a container per session) has paths of its own place; with plain strings
nothing tells a path of that place from one of this machine, and nothing stops the core
from opening one here.

Root cause: a path the core keeps for an agent or a run carries no place, so "where" and
"which path there" are one value, and "here" is implied everywhere.

Options weighed (`design.md` D1):

- A (taken): a handle type, a place and an absolute path in it, made in one module
  (`places.py`) from the session's records; the three seams take handles and refuse
  anything else; the local place resolves a handle to today's absolute path. Long-term
  cost: one small module (~80 lines) and the seams' signatures; every later place adds a
  `Place` value and its own backend, never a new path convention.
- B: type aliases only (`NewType` over `str`) at the seams. Cheapest; but carries no
  place, so the container step would redo the signatures and every caller.
- C: no handle; each backend and workspace is got for a place and takes paths relative to
  it. Light, but a path that leaves the seam (a row, a message) loses its place, and the
  core can still open it here without anything noticing.

## What Changes

- **A handle of a place** (`design.md` D1, D2): a new module `places.py` with `Place`
  (a name), `LOCAL` (this machine), `Handle(place, path)` (an absolute POSIX path at the
  place), joining a relative part (`handle / "x"`, checked), `local_path()` (the path on
  this machine; refused for another place), and the functions that make handles from the
  records: the session's place (`of`, always `LOCAL`: not stored), its repository, an
  agent's worktree and config folder, a run's worktree, and a folder of this machine of no
  session.
- **`ExecutionBackend` takes handles** (`design.md` D3): `start_host` and `launch` take
  the agent's working folder as a handle; each backend names its `place`; `LocalBackend`
  refuses a handle of another place and anything that is not a handle.
- **`GitWorkspace` takes handles** (`design.md` D4, D5): its `root` is a handle; every
  verb that names a folder (a worktree) takes a handle of its place; `handle(reported)`
  turns a path git printed (`ReportedPath`) into a handle of the workspace's place, the
  only way one becomes a handle; `at(handle)` gets a workspace for a handle;
  `local(folder)` stays for a folder of this machine of no session.
- **The launch bundle takes handles** (`design.md` D6, D9): `render` is given the agent's
  config folder as a handle and writes its paths into the command line as text of the
  place; `materialize` takes the folder and the working folder as handles and resolves
  them on this machine; a provider that does not render yet (Codex, OpenCode, Kilo) can
  be launched only on this machine, refused by name elsewhere.
- **The core makes handles from records** (`design.md` D7): `spawn_worker`, a session's
  start, finish and its preview, the work view, a run's start, restore and close build
  their paths from handles and store `str(handle.path)` in the rows as today.
- **A check** (`design.md` D8): the seams refuse plain paths at run time, so the whole
  suite proves each caller converted; a grep-style test keeps handles made and resolved
  only where allowed.
- **Docs**: `docs/design/modules.md` (a `places.py` entry; the seams' entries),
  `AGENTS.md`'s layout line, a paragraph in `docs/design/agents.md`.

## Scope

In: `places.py` (new); `execution.py` (`ExecutionBackend`, `LocalBackend`);
`git_workspace.py` (`GitWorkspace`, `LocalGitWorkspace`, `for_session`, `at`, `local`);
`providers/base.py` (`render`'s and `materialize`'s folder and cwd, `prepare`);
`providers/claude.py` (`render`'s use of the folder); `providers/gitpaths.py` (its result
typed `ReportedPath`); `runtime.py` (`spawn_worker`, `_start_session`, `_before_window`,
finish, its preview, `work_state`, `session_worktrees`, the launch's origin look-ups);
`runs.py` (start, `_restore_worktree`, close, `_unfinished`); `uninstall.py` and
`projects.py` only where they call a workspace verb that now takes a handle; the tests'
fake providers' `render`; the tests below; the docs above.

## Out of scope

- Any schema change, `sessions.backend` included (the epic's decision B1): every session's
  place is the local one, decided in one function, not stored; a user-facing second place
  brings the column.
- A second place or backend: the test container backend is the next change; nothing here
  is built for it beyond the type and the refusals.
- Copying skills instead of linking them: the bundle's link targets, the spec's skill and
  read folders and the agent's temporary folder stay paths of this machine; needed only by
  a place that cannot see them, so its change decides.
- Codex, OpenCode and Kilo on `render`: they keep `launch_command`, which gets no path from
  the core; they differ in being refused at another place, said by name.
- The read-only fingerprint (`hook_argv`'s `--read-only <worktree> <repo>` and
  `fingerprint.py`), the kits' git cache, clone, setup and a new folder's git, login
  windows and the host's own tmux operations: outside the three seams.
- LADO's own files of an agent (its state, queue and temporary folders, the token's key
  record, lead skills, git authors, `env.json`): written by the runtime under `LADO_HOME`
  as today; a later change moves them to the agent's own folder.
- The UI server's reads of a session's repository folder outside the seams (whether it
  still exists, which project it is in): host-side reads of the user's workspace.
- Any CLI, MCP, UI or API change; any change of what is stored, written or typed.

## Impact

- Code: `places.py` (~+80), `execution.py`, `git_workspace.py`, `providers/base.py`,
  `providers/claude.py`, `runtime.py`, `runs.py` (signatures and call sites), small edits
  in `uninstall.py`, `projects.py`, `gitpaths.py`. Expected net growth ~200-300 non-test
  lines; the build report gives added, removed and net (past ~600 net: ask the human).
- Behaviour: none. The same files, command lines, git commands, tmux calls and rows; the
  launch record of the launch-bundle change (`tests/data/launch_bundle/`) equal byte for
  byte; `SCHEMA_VERSION` unchanged.
- Tests: unit tests per seam and of the handle; the grep-style test; tests that call a
  seam's verb with a plain path pass a handle instead (no assertion changed; each file in
  the build report).
- Speed: an agent's launch and the work view's request against `main` on Linux and the
  Mac (threshold +20 %); the longest integration shard against `main` the same day
  (threshold +5 %).
- Release: an internal seam, no user-visible change, no CHANGELOG line; by itself a patch;
  ships in 0.53.0 with the rest of its series.
