# Paths as handles of a place: implementation plan

**Goal:** the paths the core keeps for agents and runs cross `ExecutionBackend`,
`GitWorkspace` and the launch bundle as handles (a place and a path in it); the local
place resolves them to today's paths; nothing a user sees changes; no schema change.

**Architecture:**
- `src/lado/places.py` (new): `Place`, `LOCAL`, `Handle`, `ForeignPlace`, `of`, `repo`,
  `worktree`, `run_worktree`, `agent_folder`, `local` (D1, D2).
- `src/lado/execution.py`: `place`, handle `cwd` for `start_host`/`launch` (D3).
- `src/lado/git_workspace.py`: handle `root`, `place`, folder verbs on handles,
  `handle(reported)`, `at` (D4, D5); `src/lado/providers/gitpaths.py` typed (D5).
- `src/lado/providers/base.py`, `src/lado/providers/claude.py`: `render`'s folder,
  `materialize`'s folder and cwd, `prepare`'s refusal (D6, D9).
- `src/lado/runtime.py`, `src/lado/runs.py`, `src/lado/uninstall.py`,
  `src/lado/projects.py`: the callers (D7).
- `tests/integration/fake_provider.py`: the fakes' `render` (D6).
- Docs: `docs/design/modules.md`, `docs/design/agents.md`, `AGENTS.md` (D11).

**Tech stack:** Python 3.10+ standard library (`dataclasses`, `pathlib.PurePosixPath`,
`ast` in the test); pytest.

**Spec:** `openspec/changes/place-handles/` (proposal, design.md D1-D12, the delta
`place-handles`) and `docs/superpowers/specs/2026-12-26-place-handles-design.md`.

## Global Constraints

- The same files, bytes, links, argv, variables, git commands, tmux calls and rows as
  today; `tests/data/launch_bundle/` untouched and still equal.
- No assertion of any existing test changes; only call shapes (a handle for a plain
  path), each file in the build report.
- No schema change (`SCHEMA_VERSION`, `MIGRATIONS` untouched); no CLI, MCP, UI or API
  change; no CHANGELOG line; no step numbers or links to `docs/epics/` in code, docs or
  specs.
- `codex.py`, `opencode_family.py`, `kilo.py`, `opencode.py` untouched.
- Size: net non-test growth in the build report (added, removed, net); past ~600 ask the
  human.

## Review Focus

- Every seam verb of D3, D4, D6 refuses a non-handle and a foreign handle before acting.
- No `Path(...)`/`os.path` on a session's repository or a worktree in `runtime.py` and
  `runs.py` where a seam verb exists; `_restore_worktree` through `gone`.
- `ReportedPath` becomes a handle only through `GitWorkspace.handle`.
- The rows' text equals today's (`str(handle.path)` vs `str(Path(...))`).
- `places.local`'s allow-list: each entry a folder of no session, with its reason.

## Tests per requirement

| Requirement | Test | Layer |
|---|---|---|
| The seams take handles of a place | `tests/test_execution.py::test_a_plain_path_is_refused_by_name`, `tests/test_git_workspace.py::test_a_folder_verb_refuses_a_plain_path_by_name`, `tests/test_launch_bundle.py::test_materialize_refuses_a_plain_path_writing_nothing`, `tests/test_launch_bundle.py::test_render_refuses_a_plain_path` | unit |
| The local place gives today's paths | `tests/test_places.py::test_a_local_handle_is_the_same_path`; `tests/test_execution.py::test_a_local_handle_gives_tmux_the_same_folder_as_before`; `tests/test_git_workspace.py::test_add_worktree_with_a_handle_runs_git_as_before`; `tests/test_launch_bundle.py::test_a_materialized_launch_is_the_recorded_one[<case>]` with handles | unit |
| Every session's place is the local one, not stored | `tests/test_places.py::test_every_session_is_local`; `SCHEMA_VERSION` by the diff | unit, review |
| A handle of another place is refused here | `tests/test_execution.py::test_a_handle_of_another_place_is_refused_by_name`, `tests/test_git_workspace.py::test_a_folder_verb_refuses_a_handle_of_another_place_by_name`, `tests/test_launch_bundle.py::test_materialize_refuses_a_handle_of_another_place_writing_nothing`, `tests/test_launch_bundle.py::test_a_provider_that_does_not_render_is_refused_at_another_place` | unit |
| A path git reported becomes a handle only through its workspace | `tests/test_git_workspace.py::test_a_reported_path_becomes_a_handle_of_the_workspace_s_place`; the grep test's `Handle(` and `places.local` rules | unit |
| Handles are made and resolved only where allowed | `tests/test_place_handles.py` (four rules, red once on purpose) | unit |
| (across processes, end to end) | the integration suite unchanged: `test_agents.py`, `test_flow_runs.py`, `test_git_vectors.py`, `test_worker_model.py`, `test_mcp_tool_calls.py`, `test_leftover_processes.py` and the rest in CI | integration |
| (UI, real CLIs) | the UI suite and smoke in CI; the manual check on both machines | ui, smoke, manual |

The regression run: `make lint`, `make test`, the changed integration files with `-m
integration`, the changed UI files with `-m ui`, then CI's full `make check` and smoke on
the pull request.

## Steps

### 0. Baseline

1. Note `main`'s three integration runs of the day (longest shard each).

### 1. The handle

1. `tests/test_places.py` first (red): join, refusals, `local_path`, `ForeignPlace`,
   `of`, the record functions.
2. `places.py`; green; `make lint && make test`; commit.

### 2. The seams

1. `execution.py`: the new cases of `tests/test_execution.py` red, then the change; the
   existing cases with handles. Callers in `runtime.py` (`start_host`, `launch`) in the
   same commit so `make test` stays green.
2. `git_workspace.py` and `gitpaths.py`: the same, with the callers of the folder verbs
   in `runtime.py`, `runs.py`, `uninstall.py`, `projects.py` in the same commit
   (`_restore_worktree` through `gone`).
3. `providers/base.py`, `claude.py`, the fakes' `render`: the record test with handles,
   the refusals; `_before_window` and `prepare` in the same commit.
4. After each: `make test`; the integration files of task 3.1 and 3.2 with `-m
   integration`; commit.

### 3. The check

1. `tests/test_place_handles.py`; shown red once on a scratch change, then green; commit.

### 4. Docs, check, measurements

1. `docs/design/modules.md`, `docs/design/agents.md`, `AGENTS.md`; `tests/test_agents_md.py`.
2. Push; the pull request with the manual check for `lado-check` and the Mac from the
   start.
3. CI green (UI, smoke included); three runs for the shard's median.
4. The Linux run (checker agent, Kilo), the checklist fixed, then the Mac run (real
   Claude Code); the launch and work-view timings on both; the size; all in the build
   report.
