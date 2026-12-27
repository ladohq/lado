## Context

The code at `11dc1a12` (main after the launch bundle). The paths the core keeps for agents
and runs, and where they cross a seam:

| Path | Kept as | Crosses a seam at |
|---|---|---|
| The session's repository | `Session.repo: str` | `git_workspace.for_session` (`LocalGitWorkspace(sess.repo)`); `runtime._start_session` → `ExecutionBackend.start_host(..., repo, ...)`; `runtime.session_worktrees` and `_repo_tool` → `git_workspace.local(repo)` |
| A worker's worktree | `Agent.cwd: str`, built in `runtime.spawn_worker` as `Path(sess.repo) / ".lado" / "worktrees" / session / worker` | `GitWorkspace.add_worktree`, `remove_worktree` (spawn and its rollback), `gone`, `remove_work` (finish), `work_state` (work view, finish preview); `ExecutionBackend.launch(..., str(worktree), ...)`; `materialize(..., agent.cwd, ...)`; `git_workspace.local(agent.cwd).origin_url()` (the GitHub CLI config of a launch) |
| A run's worktree | `Run.worktree: str`, built in `runs.start` the same way | `add_worktree` (start, `_restore_worktree`), `gone`, `remove_work`, `tip`, `has_changes` (close, `_unfinished`); `Path(run.worktree).exists()` in `_restore_worktree` opens it outside any seam |
| An agent's config folder | `providers.base.config_path(agent): Path` under `LADO_HOME` | `base.prepare` → `Provider.render(..., folder)`; `runtime._before_window` → `Provider.materialize(bundle, folder, cwd, env)` |
| A path git printed | `git_workspace.ReportedPath` (`NewType` over `str`) | given back as a `str` (`uninstall._work`/`_judge`: `entry.path` to `work_state`, `gone`); the providers' look-ups (`gitpaths.rev_parse`, `git_root`, `main_root`) open them in `first_hook_blocker`, which `materialize` calls |

`Codex`, `OpenCode` and `Kilo` keep `launch_command(agent, session, spec, notice)`, which
gets no path from the core: each finds `config_path(agent)` itself.

## Goals / Non-Goals

Goals: a type that names a place and a path in it; the three seams take it and refuse
anything else; for the local place the path is today's absolute path, so nothing changes;
the relation of `ReportedPath` to a handle decided; a check that names what it can and
cannot catch.

Non-goals: a second place or backend; a schema change; copying skills; the providers that
do not render; the fingerprint; LADO's own files of an agent; any user-visible change.

## Decisions

### D1. A handle is a place and an absolute path, in its own module

`src/lado/places.py`, near a leaf: it imports `errors` and `state`, and
`providers.base` only inside `agent_folder` (which imports this module):

```python
@dataclass(frozen=True)
class Place:
    name: str  # "local"; a later place adds its own value


LOCAL = Place("local")  # this machine


@dataclass(frozen=True)
class Handle:
    place: Place
    path: PurePosixPath  # absolute, as a process at the place sees it

    def __truediv__(self, part: str) -> "Handle": ...  # a path in it
    def local_path(self) -> Path: ...  # on this machine


class ForeignPlace(LadoError): ...  # a handle of another place where only this machine's is served
```

- `Handle.__post_init__` refuses a relative path (ValueError). `/` takes one or more
  relative parts and refuses an absolute part or `..` (ValueError), so a handle never
  leaves the folder it was joined from by accident.
- `local_path()` returns `Path(self.path)` for `LOCAL` and raises `ForeignPlace` naming
  the place otherwise.
- `PurePosixPath`, not `Path`: a handle is never opened through itself, and every place
  LADO targets (Linux, macOS, a Linux container) is POSIX; native Windows is refused at
  the console script already.
- `Place` is an open value, not an enum: the next change's test-only backend under
  `tests/` makes its own place without editing the core.

Options (proposal): B (aliases) carries no place; C (relative paths per backend) loses the
place when a path leaves the seam. A against ROADMAP.md: the stages "a container or an OS
user per session" each add a `Place` and a backend; against AGENTS.md: neutral core (no
provider in it), one source of truth (D2), no silent drops (D3, D4, D6, D9), only what is
used (each name below has a caller in this change).

### D2. Handles are made from the records in one place; the rows keep strings

`places.py` holds the only functions that make a handle from a record:

| Function | Handle |
|---|---|
| `of(sess) -> Place` | `LOCAL` for every session: the one spot a later `sessions.backend` column plugs into |
| `repo(sess)` | `Handle(of(sess), sess.repo)` |
| `worktree(agent)` | `Handle(of(<agent's session>), agent.cwd)` (the supervisor's is the repository) |
| `run_worktree(run)` | `Handle(of(<run's session>), run.worktree)` |
| `agent_folder(agent)` | `Handle(of(...), providers.base.config_path(agent))` |
| `local(path)` | `Handle(LOCAL, path)`: a folder of this machine of no session |

`worktree`, `run_worktree` and `agent_folder` take the session record when the caller has
it, to read no row twice; with none they read it (`state.get_session`). No schema change
(B1): the rows keep `str`; `spawn_worker` and `runs.start` build the worktree as
`places.repo(sess) / ".lado" / "worktrees" / session / name` and store
`str(handle.path)`, the same text as `str(Path(...))` today on POSIX.

### D3. ExecutionBackend: `place`, and handles for the working folder

- `ExecutionBackend.place: places.Place`; `LocalBackend.place = places.LOCAL`, whatever
  its socket (a socket picks a tmux server on this machine, not a place).
- `start_host(session, agent, cwd: Handle, command)` and `launch(session, agent, cwd:
  Handle, command)`. `LocalBackend` checks first: not a `Handle` → `TypeError` naming the
  verb; a handle of another place → `ForeignPlace` naming the verb and the place (one
  check for every seam, `places.served(verb, handle, place)`); then passes
  `str(cwd.local_path())` to tmux, the same string as today.
- The host's own operations (`host_open_window`'s `cwd`, login windows) act on this
  machine by definition and keep `str`.

### D4. GitWorkspace: a handle root, handles for folders, `at`

- `GitWorkspace.root: Handle` and `GitWorkspace.place` (the root's place).
- The verbs that name a folder take a `Handle` of the workspace's place: `add_worktree`,
  `remove_worktree`, `gone`, `tip`, `work_state`, `has_changes(folder)`,
  `detached_commits(folder)`, `remove_work`. `LocalGitWorkspace` checks them as D3 does
  (`TypeError`, `ForeignPlace`) and runs git in `folder.local_path()` as today.
- `for_session(sess)` is `LocalGitWorkspace(places.repo(sess))`; a new
  `at(handle, env=None, timeout=None)` gets the workspace of a handle (a worktree's: the
  launch's GitHub CLI config); `local(folder: str, env, timeout)` stays, for a folder of
  this machine of no session (a start's checks, projects, clone, setup, a new folder,
  commit authors, uninstall, the providers' look-ups), as `at(places.local(folder), ...)`.
- `Leftover`, `WorktreeEntry`, `Top` keep their `ReportedPath` fields.
- What a verb names in its errors and messages (`named`, a refusal's `git worktree
  remove <path>`) is the handle's path text, as today.

### D5. A path git printed becomes a handle only through its workspace

`ReportedPath` stays what the git-workspace change made it: text git printed at the
workspace's place, shown or compared by the core, never opened. It becomes a handle only
through `GitWorkspace.handle(reported) -> Handle`, which gives it the workspace's own
place; so a path printed by one place can never be opened in another. Uses: `uninstall`
passing a listed worktree back to `work_state`/`gone`; comparing with a handle is
comparing `str(handle.path)` with the text (`session_worktrees`, `uninstall._work`).

The providers' look-ups are different: `gitpaths.rev_parse` runs in `first_hook_blocker`,
which `materialize` runs at the place where the agent runs, so the paths it opens are
paths of that place, opened there. `rev_parse` is typed `ReportedPath | None` (today
`str | None`); `git_root`, `main_root` and the providers' trust entries and sandbox
folders are unchanged. A place whose `materialize` does not run on this machine brings its
own (the next change).

### D6. The launch bundle: `render` gets the folder as a handle, `materialize` resolves

- `Provider.render(agent, session, spec, folder: Handle, notice)`: the paths it writes
  into the command line or a file are text for the place's process:
  `base.in_folder(folder, "mcp.json")`, which is `str((folder / "mcp.json").path)` and
  refuses a folder that is not a handle (`TypeError` naming `render`). Claude Code's and
  the fakes' `render` change only that; the bundle's bytes are the same (the launch
  record).
- `Bundle` is unchanged: its files are relative to the folder, its link targets
  (`links: Mapping[str, Path]`) stay paths of this machine (copying skills is out).
- `Provider.materialize(bundle, folder: Handle, cwd: Handle, env)`: the base resolves
  both with `local_path()` (`ForeignPlace` for another place), calls `write(bundle,
  folder.local_path())` and `first_hook_blocker(str(cwd.local_path()), env)`.
- `first_hook_blocker(cwd: str, env)` keeps `str`: `lado.login_wait` also calls it, in
  the agent's own window at its place.
- `base.prepare` passes `places.agent_folder(agent)`; `runtime._before_window` passes
  `places.agent_folder(agent)` and `places.worktree(agent)`.

### D7. The core's callers

- `runtime.spawn_worker`: the worktree a handle (D2); `add_worktree`, the rollback's
  `remove_worktree`, `launch` take it.
- `runtime._start_session`: `start_host(..., places.repo(sess), ...)`.
- Finish, its preview, `work_state`: `places.worktree(worker, sess)`.
- `runtime.session_worktrees(repo, session)` and `_repo_tool(repo, ...)`: their session
  callers pass the session's workspace or handle; `session_worktrees` compares the listed
  `ReportedPath`s with `str((places.repo(sess) / ".lado" / "worktrees" / session).path)`.
  `_repo_tool` and `session_worktrees` keep `local(repo)` only where no session exists yet.
- The launch's GitHub CLI config: `git_workspace.at(places.worktree(agent)).origin_url()`.
- `runs.start`, `_restore_worktree`, `_close`, `_unfinished`: `places.run_worktree(run)`.
  `_restore_worktree`'s `Path(run.worktree).exists()` becomes `WORKTREE in
  workspace.gone(handle, run.branch)` (git's own "is the folder there", `is_dir`): the
  core no longer opens the path itself. The only difference: a plain file left where the
  worktree was counts as gone and `add_worktree` then fails on it with git's message,
  where today the restore was skipped and the worker's window failed on a missing folder.
- `uninstall._work`/`_judge` and `projects`' scans: `workspace.handle(entry.path)` or
  `workspace.root / ...` for the folder they hand to a verb.

### D8. The check: refusal at run time, and a grep-style test

1. **At run time**: every seam verb of D3, D4, D6 refuses a non-handle with `TypeError`.
   The whole suite (unit, integration, UI, smoke in CI) then proves every caller it
   reaches passes a handle; a caller left on a string fails loudly.
2. **`tests/test_place_handles.py`** (AST over `src/lado/`, like
   `tests/test_git_workspace_imports.py`):
   - `Handle(` is called only in `places.py`;
   - `.local_path()` is called only in `execution.py`, `git_workspace.py` and
     `providers/base.py` (the local implementations);
   - `places.local(` is called only by the modules of an allow-list, each with its reason
     (folders of no session: `git_workspace.local`, a start's checks in `runtime.py`,
     `uninstall.py`, ...);
   - a seam verb (`start_host`, `launch`, `add_worktree`, `remove_worktree`, `gone`,
     `tip`, `work_state`, `has_changes`, `detached_commits`, `remove_work`,
     `materialize`, `render`) is never called with an argument that is a `.repo`, `.cwd`
     or `.worktree` attribute, or a `str(...)`/`Path(...)` call.

   What it cannot catch, named in its docstring: a path rebuilt from a handle's text and
   opened outside a seam (`Path(agent.cwd)` for something other than a seam), an argument
   passed under another name (a local variable holding a string: the run-time refusal
   catches it if a test reaches it), and a wrong join (`/ "worktree"` for `/ "worktrees"`:
   the existing behaviour tests catch that).

### D9. Providers that do not render: refused at another place, by name

`base.prepare` for a provider that does not render (Codex, OpenCode, Kilo) checks the
agent's folder handle: of the local place, `launch_command` runs as today; of another
place, `ForeignPlace("<title> does not render its launch: it starts only on this
machine")`. Today every place is local, so it is reached only by a unit test with a test
place. `launch_command` gets no handle: the core passes it no path.

### D10. Tests

- `tests/test_places.py` (unit): a handle of `LOCAL` gives the same `Path` as the string
  it was made from; `/` with one and several parts, refused for `..` and an absolute
  part; a relative path refused; `local_path()` of another place raises `ForeignPlace`;
  `of(sess)` is `LOCAL`; `repo`, `worktree`, `run_worktree`, `agent_folder` give the
  rows' strings and `config_path`.
- Per seam, that a handle of the local place gives the same path as before:
  `tests/test_execution.py` (`launch` and `start_host` call the recorded `tmux.new_window`
  and `new_session` with the same `cwd` string; a string refused; a foreign handle
  refused); `tests/test_git_workspace.py` (`add_worktree`, `work_state`, `gone` with a
  handle run git with the same folder and arguments; `handle(reported)` has the
  workspace's place; a string and a foreign handle refused); `tests/test_launch_bundle.py`
  (the launch record still equal byte for byte with handles; `materialize` refuses a
  foreign folder and a foreign cwd, writing nothing; `prepare` refuses a non-rendering
  provider at a test place, naming it).
- `tests/test_place_handles.py` (D8).
- No new integration test: no behaviour crosses a process anew; the existing integration
  suites are the regression (`test_agents.py`, `test_flow_runs.py`, `test_git_vectors.py`,
  `test_worker_model.py`, `test_mcp_tool_calls.py`, `test_leftover_processes.py`), the UI
  and smoke suites by CI.
- Existing tests that call a seam's verb or `render` with a plain path pass a handle
  instead (`tests/test_execution.py`, `tests/test_git_workspace.py`,
  `tests/test_launch_bundle.py`, `tests/test_runtime.py`, `tests/real_clis.py`,
  `tests/integration/fake_provider.py`, `tests/smoke/test_hook_waits.py`,
  `tests/ui/test_launch.py`, `tests/integration/test_leftover_processes.py`, as the build
  finds them): call shapes only, no assertion changed; each file in the build report.
- `SCHEMA_VERSION` unchanged: the reviewer checks the diff of `state.py` (types only, or
  none).

### D11. Docs

`docs/design/modules.md`: a `places.py` entry; the entries of `execution.py`,
`git_workspace.py`, `providers/base.py` say what they take. `AGENTS.md`: one layout line
for `places.py` (the file stays ≤200 lines). `docs/design/agents.md`, "Where agents run"
and "An agent's launch": a paragraph on handles and the local place. No step numbers or
`docs/epics/` links in any of them.

### D12. No experiment, no release line

The design rests on no assumption about another place: the only place is this machine,
and a handle's path there is today's string. The next change, which builds a second
place, checks how its paths look. No user-visible change: no CHANGELOG line; by itself a
patch; ships in 0.53.0.

## Risks / Trade-offs

- A caller the suite never reaches still passes a string: the run-time refusal fails it
  at its first real use, loudly; the grep test lowers the odds.
- `Path` vs `PurePosixPath` text: equal for absolute POSIX paths (no normalisation of
  `..` by either); the launch record proves it for the launch.
- The size: ~200-300 net; past ~600 the human decides on a split.
