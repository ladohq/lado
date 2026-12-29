# Codex's launch as render and materialize: design

Task: LAD-446. Change: `openspec/changes/codex-launch-bundle/`.

## What the user sees

Nothing. A Codex agent starts, logs in, loads its skills, MCP tools and hooks, runs on a
model server, in its sandbox or (in LADO's container, where the sandbox cannot start)
without it, stops and resumes as before, and is no slower. Claude Code, OpenCode and Kilo
launch as before.

Out: OpenCode and Kilo on the new types; copied skills; LADO's own launch files in the
bundle; paths at another place; any schema, CLI, MCP or UI change.

## Root cause

`CodexProvider.launch_command` decides the launch, writes it, and asks the place where
the agent runs (the installed Codex's models, whether its sandbox starts, the real
interpreter its hooks are trusted by) in one call; it also runs git for the repository's
folders and mints a token for the variables' names. Nothing of it can be had as data, so
Codex starts only on this machine.

## Options

| | What | Long-term cost |
|---|---|---|
| A | Codex stays on `launch_command` behind `prepare` | None now; Codex never starts at another place; no example of place facts for OpenCode and Kilo |
| B (taken) | `render` returns a `CodexBundle`; Codex overrides one base step, `write_launch`, for its place facts; git folders through the spec; token names without a token | One subclass, one step, `Toml`, file modes, empty folders (~60 lines in the base); Codex rewritten once as data |
| C | All place-dependent work in `materialize`, a partial config from `render` | `render` stops describing the launch (model and argv depend on trust); the record cannot hold it |

B against ROADMAP.md: the container place runs `write_launch` with its own interpreter
and `codex`, which is where the catalogue and the sandbox must be asked. Against AGENTS.md:
neutral core (no Codex field in the base), one source of truth (decided in `render`, place
facts in `write_launch`), no silent drops (a listed place without the placeholder, a
renderer without a bundle: refused), only what is used.

## The design

The decisions are numbered in `openspec/changes/codex-launch-bundle/design.md`:

- D2 the Codex bundle; D3 the base's file kinds (`Toml`, `mode`, `folders`, `clear` of a
  file); D4 `CodexProvider.render`; D5 `write_launch` and its order; D6 the git folders in
  the spec; D7 the variables' names without a token; D8 the review's leftovers (F1-F3);
  D9 the fake Codex; D10 tests; D11 measurements and the manual check; D12 docs.

## Leftovers of the launch bundle's review

- F1: fixed in the test (it reads `render`'s signature for a renderer).
- F2: fixed: the interpreter only at the places a file lists; a kit's text as given.
- F3: fixed: a renderer returning no bundle is refused by name.

## Known gaps (named for the change that builds another place)

- The real path of the agent's folder in a hook's trust key and the repository's git
  folders are read on this machine at render.
- Skills are links to the kits' folders.
- The token's key record, `env.json` and the other launch files of LADO's own are written by
  the runtime.
