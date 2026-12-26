Task: LAD-441

## Why

An agent's launch today is one call per provider, `Provider.launch_command`, that both
decides what the agent needs (its config files, its links to skills, its variables and
its command line) and writes it into the agent's config folder under `LADO_HOME`; Claude
Code's settling of its global config (the trust of the session's repository, the first
run, the approval of an API key: `edit_config`) follows in `first_hook_blocker`, called
by `runtime._before_window`. Both run in LADO's own process, on LADO's paths, with LADO's
own interpreter (`sys.executable`) written into every hook command and MCP server.

A later way to run agents (a container, an OS user of its own) must write that launch
where the agent runs, with that place's interpreter. Today the "what" cannot be had
without the "write": there is nothing to hand to another place, and no test can show that
working out a launch changes nothing.

Root cause: the provider's launch mixes deciding and writing in one call, and the
interpreter's path is fixed in the decided text.

Options weighed (`design.md` D1):

- A: keep `launch_command`, and get "the what" by running it under a recording
  filesystem. Cheap; but purity rests on patching, a later place would replay recorded
  calls, and the interpreter stays fixed in the text.
- B (taken): a pure `render` per provider returning a `Bundle` (files as data, links,
  folders to clear, the command line and variables, LADO's interpreter as the placeholder
  `${LADO}`), and one `materialize` in `providers/base.py` that writes it at the place and
  then settles the CLI's config there. Codex, OpenCode and Kilo keep `launch_command`
  behind the same entry until they move. Long-term cost: a few types and two base
  functions (~150 lines); each provider's launch is rewritten once as data.
- C: a bundle as a script or an archive for the place to run or unpack. General, but types
  nothing, and a place that runs scripts from LADO is a command proxy.

## What Changes

- **The launch bundle's types** in `providers/base.py` (`design.md` D2): `Bundle` (the
  files under the agent's folder, each `Text` or `Json` data; the links to skill folders;
  the folders cleared first; the `Launch` with its command line and variables), and the
  placeholder `LADO = "${LADO}"` for LADO's interpreter.
- **`render` is pure** (`design.md` D4): `Provider.render(agent, session, spec, folder,
  notice)` returns the `Bundle`, given the agent's folder as a path it does not make; it
  writes no file, makes no folder or link and starts no process. Claude Code's
  `launch_command` becomes `ClaudeProvider.render`, the same files with the same content.
- **`materialize` writes it at the place** (`design.md` D5): `Provider.materialize(bundle,
  folder, cwd, env)` makes the folder, clears what the bundle names, writes its files and
  links, puts the local interpreter for `${LADO}` in its command line and files, then
  settles the CLI's config (`first_hook_blocker`: Claude Code's trust, first run and key
  approval, `edit_config`), and returns the `Launch` and the `Blocker`. Locally it writes
  byte for byte what the launch writes today.
- **The interpreter as a placeholder** (`design.md` D3): `hook_argv`, `hook_command`,
  `mcp_server`, `kits.ResolvedAgent.mcp_servers` and `mcp_exec.wrap` take the interpreter to name
  (default `sys.executable`); the runtime asks for `${LADO}` for a provider that renders.
- **One entry in the runtime** (`design.md` D6, D7): `base.prepare` renders, or for a
  provider that does not render yet calls its `launch_command` (which writes at once, as
  today) and wraps the result in a bundle with no files; `runtime._before_window` calls
  `materialize` where it called `first_hook_blocker`.
- **The tests' fake providers render** (`design.md` D9): `FakeProvider`,
  `FakeClaudeProvider` and the others in `tests/integration/fake_provider.py` implement
  `render`, but `FakeCodexProvider`, which runs Codex's own config code and moves with
  Codex; `materialize` is the base's.
- **Docs**: `docs/design/agents.md` gains "An agent's launch: render and materialize";
  `docs/design/modules.md` its entries of `providers/base.py`, `providers/claude.py` and
  `runtime.py`.

## Scope

In: the types; `providers/base.py` (the bundle, `prepare`, `materialize`, the interpreter
parameter of `hook_argv`, `hook_command`, `mcp_server`); `kits.ResolvedAgent.mcp_servers` and
`mcp_exec.wrap` (the same parameter); `providers/claude.py`; `runtime.py` where it
launches (`_spec`, `_launch_command`, `_before_window` and their callers in
`_start_session` and `spawn_worker`); the tests' fake providers; the tests below; the docs
above.

## Out of scope

- Codex, OpenCode and Kilo: they keep `launch_command`, behind the same entry, said in
  the base's docstring, in `docs/design/agents.md` and by a test that names which
  providers render; later changes move them onto these types.
- LADO's own launch files outside the provider's launch: the agent's temporary and queue
  folders, the token's key record, the lead skills, the git author files, the GitHub and
  GitLab CLIs' configs and `env.json`: written by the runtime as today. They are not the
  provider's, and a place other than the local one is not built yet; the change that
  builds one lists them.
- Copying skills into the place instead of linking them: needed only by a place that
  cannot see the kits' folders.
- `env.json` without keys: a later change.
- Paths as handles of a place: `render` takes today's absolute paths.
- The waiting window's settling (`lado.login_wait` calls `first_hook_blocker` once logged
  in): unchanged; it runs where the agent runs already.
- Any schema, CLI, MCP or UI change; any change of what a launch writes or of the order
  of its writes.

## Impact

- Code: `providers/base.py` (~+150), `providers/claude.py` (the launch rewritten as data,
  about the same size), `runtime.py` (~+20), `kits.py` and `mcp_exec.py` (a parameter).
  Expected net growth ~250 lines; the build report gives added, removed and net (past ~600
  net: ask the human).
- Behaviour: none. The same files, links, variables and command line, the same edits of
  Claude Code's config, in the same order.
- Tests: a golden record of today's Claude Code and fake launches, taken on `main` before
  any change, compared after; the purity test; the materialize order; the placeholder;
  the list of rendering providers. Tests that call Claude Code's `launch_command` reach
  it through a test helper (names only, `design.md` D10).
- Speed: an agent's launch (spawn to its first hook) on Linux and the Mac (threshold
  +20 %); the longest integration shard against `main` the same day (threshold +5 %).
- Release: an internal seam, no user-visible change, no CHANGELOG line; ships in 0.53.0
  with the rest of its series. By itself it would be a patch.
