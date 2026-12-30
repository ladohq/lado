# OpenCode's and Kilo's launch as render and materialize: design

Task: LAD-447. Change: `openspec/changes/opencode-kilo-launch-bundle/`.

## What the user sees

Nothing. A Kilo or OpenCode agent starts, loads its plugins, skills, MCP tools and hooks,
runs on its model or a model server, remembers the user's last model pick and TUI settings
as before, stops and resumes as before, and is no slower. Claude Code and Codex launch as
before.

Out: copied skills or plugins; the CLIs' folders out of `LADO_HOME`; LADO's own launch
files in the bundle; what Kilo itself writes into the user's Kilo folders; any schema, CLI,
MCP or UI change.

## Root cause

`OpenCodeFamily.launch_command` decides the launch, writes it, puts the written config's
text (with LADO's interpreter in its hooks) into a variable, and seeds the agent's state
folder, outside its config folder, from the user's files when the agent's lack them, all in
one call. None of it can be had as data, so the family starts only on this machine, and the
base keeps a second launch path for it.

## Options

| | What | Long-term cost |
|---|---|---|
| A | The family stays on `launch_command` | None now; two launch paths in the base for good; the family never starts elsewhere |
| B (taken) | `render` returns an `OpenCodeBundle`; the config's variable is "the written text of this file" (`Bundle.file_env`); the family's `write_launch` seeds the state folder; the old path removed | One base field (~15 lines), a small subclass, one overridden step; the family's launch rewritten once as data |
| C | As B, the variable set by the family's `write_launch` | One field less; `render` no longer describes the variable; the next CLI with a config in a variable repeats it |

B against ROADMAP.md: the place of a session's own OS user or container runs the family's
`write_launch` with its own interpreter, and asks there whether the agent's state is
already seeded. Against AGENTS.md: neutral core (`file_env` names no CLI), one source of
truth (the variable is the written file's text), no silent drops (a bad `file_env`, a listed
place without the placeholder, a render without a bundle: refused), only what is used.

## The design

The decisions are numbered in `openspec/changes/opencode-kilo-launch-bundle/design.md`:
D2 the family's render; D3 `Bundle.file_env`; D4 `OpenCodeBundle` and the state folder at
`write_launch`; D5 the old path removed; D6 the spec's titles; D7 tests; D8 docs and
version; D9 measurements and the manual check.

## LAD-441's review fixes, for the family

- F1: the prompt test reads `render`'s signature, now for every provider.
- F2: the interpreter only at the listed places: the plugin's hooks, the TUI plugin's hook,
  LADO's and `mcp_exec`'s MCP commands; a kit's text as given (the record's skills case).
- F3: a render without a bundle refused by name.

## Known gaps (named for the change that builds another place)

- The plugins are `file://` URIs of LADO's installed package, and the skills links to the
  kits' folders: a place that cannot see this machine needs copies.
- The state folder is in `LADO_HOME`; `XDG_STATE_HOME` names it as this machine's path.
- The token's key record, `env.json` and LADO's other launch files are the runtime's.
