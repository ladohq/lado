Task: LAD-447

## Why

Since the launch bundle (`openspec/specs/launch-bundle`), Claude Code, Codex and the tests'
fake providers render an agent's launch as data, and one `materialize` writes it where the
agent runs. OpenCode and Kilo are the last providers on the old path:
`OpenCodeFamily.launch_command` decides and writes in one call, behind `base.prepare`, and
so their agents start only on this machine, and the base keeps a second launch path for
them alone.

Root cause: the family's launch mixes three kinds of work in one call:

- deciding the launch from LADO's data, the spec and the user's files (the config with the
  plugins, MCP servers, skills and permissions; the TUI config; the argv; the variables,
  npm's switches read from the user's config folder);
- writing it (`role.md`, the config file, `tui.json`, the skill links) and putting the
  config's text, with LADO's interpreter in its hooks and MCP command, into a variable
  (`KILO_CONFIG_CONTENT`, `OPENCODE_CONFIG_CONTENT`), which a bundle may not hold the
  interpreter's placeholder in;
- seeding the agent's own state folder (`LADO_HOME/agent-state/<session>/<agent>`, the
  CLI's `XDG_STATE_HOME`) from the user's model memory and TUI settings, each only when the
  agent's folder lacks it: a fact of the place, and a folder outside the agent's config
  folder, where a bundle writes.

Options weighed (`design.md` D1):

- A: keep OpenCode and Kilo on `launch_command` (today). No cost now; the base keeps two
  launch paths for good, and the family never starts at another place.
- B (taken): `OpenCodeFamily.render` returns an `OpenCodeBundle` (the base's `Bundle` with
  the agent's state folder and the user's state root); the config's variable is named in
  the bundle as "the written text of this file" (`Bundle.file_env`), set at write; the
  family's `write_launch` seeds the state folder after the base's `write`. Then no provider
  is left on `launch_command`, and the old path goes. Long-term cost: one base field
  (~15 lines), one small subclass and one overridden step in the family; the family's launch
  rewritten once as data.
- C: as B, but the family's `write_launch` sets the config's variable itself from the
  written file. One field less in the base, but `render`'s bundle no longer says where the
  variable's value comes from (a launch described only in part), and the next provider with
  a config in a variable would repeat it.

## What Changes

- **OpenCode and Kilo render** (`design.md` D2-D4): `OpenCodeFamily.render` is today's
  `launch_command` with each write an entry of the bundle: `role.md` (`Text`), the config
  file (`Json`, the interpreter listed in its plugin's hooks and LADO's MCP servers'
  commands), `tui.json` (`Json`, the TUI plugin's hook listed), the skill links under
  `skills/` (cleared first, an empty `skills/` without skills), the argv with the notice,
  the variables. It starts no process and writes nothing. `launch_command` is removed.
- **A variable of a file's text** (`design.md` D3): `Bundle.file_env` maps a variable to a
  file of the bundle; `write` sets it to that file's written text, the interpreter put in.
  Kilo's `KILO_CONFIG_CONTENT` and OpenCode's `OPENCODE_CONFIG_CONTENT` are named so.
- **The agent's remembered state at materialize** (`design.md` D4): the family's
  `write_launch` makes the agent's state folder and copies the user's model memory (without
  LADO's servers) and TUI settings into it, each when missing, with today's warnings.
- **The old path removed** (`design.md` D5): `Provider.launch_command`, `base.renders`, the
  fallback and the refusal at another place in `base.prepare`; `Provider.render` abstract;
  `runtime._spec` always names the interpreter by the placeholder. A render that gives no
  bundle stays refused by name.
- **The golden record** gains OpenCode's and Kilo's launches, recorded on `main` first,
  with the agent's state folder in their snapshot (`design.md` D7).
- **Spec titles** (`design.md` D6): the scenarios "A Codex agent launched" and "Codex at
  another place", which since the last change describe only OpenCode and Kilo, go with the
  rules they belong to; another place's refusal of an OpenCode or Kilo bundle is a scenario
  of its own.
- **Docs**: `docs/design/agents.md` ("An agent's launch: render and materialize", the
  state folder), `docs/design/modules.md` (`providers/base.py`, `providers/opencode_family.py`,
  `runtime.py`), the family's docstring.

## Scope

In: `providers/opencode_family.py` (render, the bundle, write_launch); `providers/kilo.py`
and `providers/opencode.py` (only what reads `launch_command`'s names);
`providers/base.py` (`file_env`, the old path removed, `render` abstract);
`runtime._spec` (the placeholder for every provider); the tests' stand-ins of providers that
used `launch_command` (`tests/test_runtime.py`, `tests/test_launch_bundle.py`,
`tests/real_clis.py`); the family's tests through `agent_helpers.provider_launch`; the
record; the docs above.

## Out of scope

- Copying skills or the plugins instead of linking or pointing at LADO's package: needed
  only by a place that cannot see this machine's folders; a later change. The plugins'
  `file://` URIs stay paths of LADO's installed package, as today.
- Moving the CLIs' config and state folders out of `LADO_HOME`: a later change; the state
  folder keeps its place and the variable its value.
- LADO's own launch files (temporary and queue folders, the token's key record, `env.json`):
  they stay with `runtime`, as decided for the launch bundle.
- What Kilo itself writes into the user's own Kilo folders (`~/.config/kilo`,
  `~/.local/share/kilo-uts`, `~/.bun`): the CLI's doing, the same as on `main`; a later
  experiment.
- The plugins (`opencode_plugin.js`, `opencode_tui_plugin.js`): not edited.
- Any schema, CLI, MCP or UI change; anything a user sees; a CHANGELOG line.

## Impact

- Code: `opencode_family.py` (the launch as data plus `write_launch`, about the same size),
  `base.py` (~+15 for `file_env`, ~-35 for the old path), `runtime.py` (~-1). Expected net
  growth ~0-100 non-test lines; the build report gives added, removed and net (past ~400
  net: ask the human whether to split per CLI).
- Behaviour: none. The same files with the same bytes, the same links and folders, the same
  state folder's files, argv, variables, warnings and model.
- Speed: none expected (the same work, in another order inside one process). Measured
  (`design.md` D9).
- Release: an internal seam, no user-visible change, no CHANGELOG line; ships in 0.53.0
  with the rest of its series. By itself a patch.
