# An agent's launch as render and materialize: design

Task: LAD-441. Change: `openspec/changes/launch-bundle/`.

## What the user sees

Nothing. Starting a session, spawning a worker, stop and resume, the waiting window of a
login, Claude Code's trust of the repository, its first run and the approval of an API key
behave as before and are no slower. Codex, OpenCode and Kilo launch exactly as before.

Out: Codex, OpenCode and Kilo on the new types; LADO's own launch files (temporary and
queue folders, the token's record, lead skills, git authors, gh and glab configs,
`env.json`) in the bundle; a place other than the local one; copied skills; `env.json`
without keys; paths as handles; any schema, CLI, MCP or UI change.

## Root cause

`Provider.launch_command` both decides an agent's launch and writes it into the agent's
folder, with LADO's interpreter fixed in every hook command and MCP server; Claude Code's
global config is settled by a separate call afterwards. There is no value a second place
could write, and no way to work out a launch without changing files.

## Options

| | What | Long-term cost |
|---|---|---|
| A | Keep `launch_command`; get the launch by running it under a recording filesystem | Purity rests on patching; a later place replays filesystem calls; the interpreter stays fixed |
| B (taken) | A pure `render` returning a `Bundle` (files as `Text`/`Json`, links, folders cleared, the `Launch`, `${LADO}` for the interpreter); one `materialize` in the base writes it and settles the CLI's config; providers not moved keep `launch_command` behind `base.prepare` | ~150 lines of types and base functions; each provider rewritten once as data |
| C | A script or an archive for the place to run or unpack | Types nothing; a place that runs LADO's scripts is a command proxy |

B against ROADMAP.md: the next stages run agents in a container or as their own OS user;
B gives them one value to write there with their own interpreter. Against AGENTS.md:
neutral core (the types know no CLI; Claude Code and the fake agent render, the others
say so); one source of truth (decided in `render`, written in `materialize`); no silent
drops (a placeholder that cannot be resolved is refused; a provider with neither half
fails loudly); only what is used (every field is used by Claude Code or the fakes).

## The design

- **Types** (`providers/base.py`): `Text`, `Json`, `Bundle(launch, files, links, clear)`,
  `LADO = "${LADO}"`.
- **Placeholder**: in an argv element or a `Json` string, the whole string becomes the
  interpreter's path; a string starting with `${LADO} ` gets the path quoted for the
  shell. In a variable it is refused. The producers (`run_module`, `hook_argv`,
  `hook_command`, `mcp_server`, `mcp_exec.wrap`, `ResolvedAgent.mcp_servers`) take the
  interpreter to name; the runtime asks for `${LADO}` for a provider that renders.
- **`render(agent, session, spec, folder, notice)`**: pure; Claude Code's is today's
  `launch_command` with each write an entry of the bundle.
- **`materialize(bundle, folder, cwd, env)`**: checks, makes the folder, clears, writes
  files and links, resolves the argv, then `first_hook_blocker` (Claude Code's
  `edit_config`); returns the `Launch` and the `Blocker`.
- **Runtime**: `_launch_command` → `base.prepare` (render, or `launch_command` wrapped
  with no files); `_before_window` → `materialize` where `first_hook_blocker` was.
- **Fake providers** render; the fake agent makes its own log folder.

## Testing

A record of today's launches taken on `main` first, compared byte for byte after; a purity
test by snapshots and a failing process stand-in; the placeholder's forms and refusals;
the trust absent after render and present after materialize; the list of rendering
providers; the whole integration suite unchanged on the fakes' two halves; smoke for
Claude Code in CI; the manual check on `lado-check` then the Mac.

## Thresholds

The longest integration shard ≤ `main` + 5 % (median of three each); an agent's launch
≤ +20 % on each machine; net growth reported, past ~600 ask the human.
