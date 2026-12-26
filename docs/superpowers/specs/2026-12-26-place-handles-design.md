# Paths as handles of a place: design

Task: LAD-442. Change: `openspec/changes/place-handles/`.

## What the user sees

Nothing. Starting a session, spawning a worker, its work view, the finish preview,
finishing merged or discarded, a flow run's close, stop and resume behave as before and
are no slower. The same files, command lines, git commands and database rows.

Out: a second place or backend; any schema change (`sessions.backend`); copying skills;
Codex, OpenCode and Kilo on `render`; the read-only fingerprint; LADO's own files of an
agent; the host's own operations; any CLI, MCP, UI or API change.

## Root cause

The paths the core keeps for agents and runs (an agent's config folder, a worktree, the
session's repository) are plain strings, and the three seams (`ExecutionBackend`,
`GitWorkspace`, the launch bundle) take them as plain strings. "Where" and "which path
there" are one value, and "on this machine" is implied everywhere: a later place's path
could be opened here without anything noticing.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | `places.Handle(place, path)` made from records in one module; the seams take handles and refuse anything else; `LOCAL` resolves to today's path | ~80 lines and the seams' signatures; a later place adds a `Place` and a backend |
| B | `NewType` aliases at the seams | Carries no place: the container step redoes every signature and caller |
| C | Backends and workspaces per place, paths relative to it | A path leaving the seam (a row, a message) loses its place; the core can still open it here |

A against ROADMAP.md: the stages "a container or an OS user per session" each add a place
and its backend, and the core already names "where" apart from "which path". Against
AGENTS.md: neutral core (no CLI in it; the providers that do not render are refused by
name at another place), one source of truth (a session's place decided in one function,
not stored), no silent drops (a plain path or a foreign handle refused loudly at every
seam), only what is used (every name has a caller here).

## The design

- **`places.py`**: `Place`, `LOCAL`, `Handle(place, path: PurePosixPath)` with `/` and
  `local_path()`, `ForeignPlace`; `of(sess)` (always `LOCAL`), `repo`, `worktree`,
  `run_worktree`, `agent_folder`, `local(path)`.
- **`ExecutionBackend`**: `place`; `start_host`/`launch` take the working folder as a
  handle; `LocalBackend` refuses a string (`TypeError`) and a foreign handle
  (`ForeignPlace`), then hands tmux the same string as today.
- **`GitWorkspace`**: `root` a handle, `place`; the folder verbs take handles;
  `handle(reported)` is the only way a `ReportedPath` becomes a handle, of the
  workspace's place; `at(handle)`; `local(folder)` for folders of no session.
- **The launch bundle**: `render` gets the agent's folder as a handle and writes its
  paths as the place's text; `materialize` resolves the folder and the working folder on
  this machine; a provider that does not render is refused at another place by name.
- **The core**: spawn, start, finish and its preview, the work view, a run's start,
  restore and close use handles from `places`; rows keep `str(handle.path)`.
  `_restore_worktree` asks the workspace whether the worktree is gone instead of opening
  the path itself.
- **`ReportedPath` and the providers**: what git prints stays text of its place; the
  providers' look-ups run inside `materialize`, at the place, and open paths there as
  today.

## Testing

Unit tests of the handle and per seam (a local handle gives the same path; a string and a
foreign handle refused); the launch record of the launch-bundle change equal byte for
byte; a grep-style test over `src/lado/` (handles made only in `places.py`, resolved only
in the local implementations, `places.local` only on its allow-list, no stored path or
`str(...)`/`Path(...)` passed to a seam verb), with what it cannot catch named; the
run-time refusal makes the whole suite (unit, integration, UI, smoke) prove the callers it
reaches converted. No new integration test: no new behaviour crosses a process.

## Checks and thresholds

The whole suite green with no assertion changed; `SCHEMA_VERSION` unchanged; the manual
check on `lado-check` (Kilo) then the Mac (real Claude Code); the longest integration
shard at most `main` + 5 % (median of three); an agent's launch and the work view's
request at most +20 % on both machines; net growth in the build report (past ~600: ask
the human).
