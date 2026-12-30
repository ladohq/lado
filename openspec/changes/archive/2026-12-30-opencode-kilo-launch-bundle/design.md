## Context

The code at `23196661` (main after LAD-446). OpenCode's and Kilo's launch today:

| Where | What it does |
|---|---|
| `runtime._spec` | the temporary and queue folders; the token minted and its key record written; `AgentSpec` with LADO's MCP server and the kits' servers named with the interpreter's real path, as `base.renders` is false for the family |
| `base.prepare` | `render` returns `None`, so it refuses another place by name (`ForeignPlace`), then calls `launch_command` and wraps the `Launch` in a bundle of no files |
| `OpenCodeFamily.launch_command` | `base.config_dir` (makes the folder); `role.md` written; `config`: `base.link_skills(<folder>/skills)` (the folder removed, made, a link per skill) for `skills.paths`, the plugin's URI with `hooks` (`base.hook_argv` per event, the real interpreter first) and `tuiWait`, LADO's and the kits' MCP servers (`command` the whole argv), `permission` (the subclass's), `autoupdate`, `snapshot`, the model, the model servers as providers, the plan agent, the read-only denies; the config file (`kilo.json` / `opencode.json`) written as `json.dumps(config, indent=2)`; `tui.json` with the TUI plugin's URI and its hook; the argv (`--auto`, `--agent plan`, `--model`, `--prompt <notice>` after the command); the variables: the subclass's `env` (the config's text in `KILO_CONFIG_CONTENT` / `OPENCODE_CONFIG_CONTENT`, the switches), the TUI config's path, the servers' keys, `own_state`'s `XDG_STATE_HOME`, OpenCode's npm switches (`server_env`, reading the user's config folder) |
| `OpenCodeFamily.own_state` | in the agent's state folder (`base.state_path`, outside the config folder): when `<state>/<cli>/model.json` is missing, the user's (`XDG_STATE_HOME` or `~/.local/state`, from `spec.environ`) copied without LADO's servers (`without_servers`), a warning when unreadable; the same for `kv.json`, copied as bytes; the folder made |
| `materialize` (the base's) | `write` of a bundle of no files, then `first_hook_blocker` (the base's: nothing) |

The family's tests reach the launch through `launch_command` (`tests/test_providers.py`:
`_family_launch` and five direct calls); `tests/real_clis.py` wraps it for `--model`;
`tests/test_runtime.py` has two stand-in providers on `launch_command`;
`tests/test_launch_bundle.py` tests the old path (`_Neither`, the refusal at another place)
and names the renderers `{"claude", "codex"}`. No fake provider of the integration suite is
of the family (`FakeServerProvider` borrows two of its functions, not its launch).

## Goals / Non-Goals

Goals: OpenCode's and Kilo's launch as a pure render and a materialize that writes it byte
for byte as today, the state folder included; no provider left on `launch_command` and the
old path removed; LAD-441's three review fixes holding for the family; nothing a user sees
changes, nothing gets slower.

Non-goals: copied skills or plugins; the CLIs' folders out of `LADO_HOME`; LADO's own launch
files in the bundle; a place other than the local one; any schema, CLI, MCP or UI change.

## Decisions

### D1. The family renders; its state folder is its materialize's

Taken: option B of the proposal. A leaves two launch paths in the base for good. C (the
family's `write_launch` sets the config's variable) leaves `render`'s bundle silent on a
variable the CLI needs; the next provider with a config in a variable would repeat the
step. Against AGENTS.md: neutral core (the base gains one field, `file_env`, used by both
CLIs of the family; nothing of OpenCode's in it); one source of truth (the variable is the
written file's text, never a second rendering of it; the launch decided in `render` only);
no silent drops (a variable naming a file the bundle lacks, a listed place without the
placeholder, a render without a bundle: refused); only what is used (`file_env` by Kilo and
OpenCode; `OpenCodeBundle`'s fields by the family's `write_launch`). Against ROADMAP.md's
coming stages (an OS user or a container per session): the place runs the family's
`write_launch` with its own interpreter, and the state folder's "when missing" is asked
where the agent's state is.

The family stays one implementation: Kilo and OpenCode differ only in what their
subclasses already override (`permission`, `env`, `server_env`, `bypass_argv`, names), so
no split per CLI is needed.

### D2. `OpenCodeFamily.render`

Today's `launch_command` with each write an entry of the bundle, in the folder handle
`render` is given; every path written into the config or a variable is
`base.in_folder(folder, ...)`:

- `role.md`: `Text(spec.prompt)`; `instructions` names it.
- `skills`: `clear=("skills",)`, `folders=("skills",)`, a link `skills/<name>` per skill;
  `skills.paths` names the folder. This is what `link_skills` did (removed, made, linked);
  `base.link_skills`, then unused, is removed.
- The config file (`self.config_file_name`): `Json(config, lado=...)`, the listed places
  (D8 of the launch bundle's last change): `("plugin", 0, 1, "hooks", <event>, 0)` for each
  hook, and `("mcp", <name>, "command", 0)` for each of `base.lado_servers(spec.mcp)`. The
  hooks are `base.hook_argv(agent, event, python=base.LADO)`.
- `tui.json`: `Json({"plugin": [[TUI_PLUGIN.as_uri(), {"hook": ...}]]}, lado=(("plugin", 0,
  1, "hook", 0),))`.
- The argv as today (`argv`, the notice after the command); the variables as today but the
  config's, which is `file_env` (D3); the warnings empty (D4 adds them); the model
  `session_choice(spec)`.
- `server_env` still reads the user's config folder for the plugin package: reading the
  user's files is allowed, and the folder is the one the agent's CLI reads at its place.
- The plugins' URIs stay `PLUGIN.as_uri()` and `TUI_PLUGIN.as_uri()`, paths of LADO's
  package on this machine (out of scope: copying them).

The family's `launch_command` is removed; the module docstring's "half of
`launch_command`'s steps" reads `render`'s.

### D3. A variable holding a file's written text: `Bundle.file_env`

`Bundle.file_env: Mapping[str, str]`, a variable's name to a file of the bundle by its
relative path. `base.write` refuses, writing nothing, a name that is also in
`launch.env` or a path that is not among the bundle's files; it sets each variable to the
text it writes for that file (`_text`, the interpreter put in), so the two are the same
bytes, as `launch_command` gave the same `text` to both. The check "no variable holds
`${LADO}`" stays for `launch.env`; a `file_env` variable holds the interpreter's path only
where its file lists it. `write` adds the `file_env` variables after `launch.env`'s: the
order of an environment's variables reaches no CLI, and the record compares the variables
as a mapping (Kilo's `KILO_CONFIG_CONTENT` sat between its two switches before).

### D4. The state folder at materialize: `OpenCodeBundle` and `write_launch`

`opencode_family.OpenCodeBundle(base.Bundle)`, frozen, with the family's own fields:

- `state: str`: the agent's state folder as text (`base.state_path(agent)`), the value of
  `XDG_STATE_HOME`;
- `user_state: str | None`: the user's state root, `spec.environ`'s `XDG_STATE_HOME`, else
  its `HOME` + `/.local/state`, else `None` (no seeding), read at render from the spec,
  since the agent's environment at materialize already has LADO's `XDG_STATE_HOME`.

`OpenCodeFamily.write_launch(bundle, folder, cwd, env, python)`: `base.write`, then
today's `own_state` steps on those two paths, unchanged: `model.json` copied without LADO's
servers when the agent's is missing, `kv.json` copied as bytes when missing, each with
today's warning when the user's cannot be read, the state folder made; the warnings
appended to the Launch's. The order of writes changes only inside the config folder
(`role.md`, the config, `tui.json`, the links, where today the links came before the
config): nothing reads them before the CLI starts. The state files still come after the
config's.

### D5. The old path removed

With every provider rendering: `Provider.render` becomes abstract (a provider without it
cannot be made: `TypeError` naming `render`); `Provider.launch_command`, `base.renders` and
`prepare`'s fallback with its `ForeignPlace` refusal go; `prepare` keeps the refusal of a
render that gives no bundle ("<title> gave no launch bundle"), since nothing would put the
interpreter in. `runtime._spec` names the interpreter by `base.LADO` for every provider.
Tests of the removed path go with it: `_Neither`'s and the refusal of a non-rendering
provider at another place (`tests/test_launch_bundle.py`); the stand-ins on
`launch_command` in `tests/test_runtime.py` render a bundle of no files instead (the same
argv and warnings); `real_clis.with_model` keeps only its rendering branch. The build report
lists each removed or rewritten test by name.

### D6. The spec's titles

The living requirement "Providers that do not render keep their launch" is removed, and
with it its scenario "A Codex agent launched" (it described OpenCode and Kilo) and "A
provider starts to render"; the rule that a test names the renderers becomes the added
requirement "Every provider renders its launch", whose test names all four CLIs. In
`place-handles`, the clause on a provider that does not render and the scenario "Codex at
another place" go; the scenario "An OpenCode or Kilo bundle at another place" says what is
refused now (`materialize`, as for Codex).

### D7. Tests

Per requirement of the delta, at the lowest layer that catches it:

- Rendering changes nothing: unit, `tests/test_launch_bundle.py`'s purity test with `kilo`
  and `opencode` in `RENDERING`; the case gives a user state root with `model.json` and
  `kv.json` and a server model on OpenCode (npm switches read), and checks the agent's
  state folder is not made.
- Materializing writes what the launch wrote: unit. Before any code change, `record.py`
  gains the family's cases and, for them only, the agent's state folder in the snapshot
  (`state`: files and folders, LADO's own entries `temp-dir` and `agent-api-queue` left
  out; the Claude Code, Codex and fake records unchanged); the plugins' folder normalised as
  `<PLUGINS>`; run on `main`, the records are committed alone. Cases, each for `kilo` and
  `opencode`: plain; skills, read folders and a kit server (mode `default`); read-only;
  `plan`; bypass; a model and a temporary folder; a model server with a key and limits
  (OpenCode: npm's switches; and with the plugin package in the user's config folder: none);
  the user's state with LADO's servers in `model.json` and a `kv.json`; the user's
  `model.json` unreadable (a warning); the agent's state already there (nothing copied); a
  notice on the argv. The test renders and materializes each and compares byte for byte.
- A variable of a file's text: unit, `base.write`: the variable equals the written file
  with an interpreter path holding a space; a name also in `launch.env`, or a file the
  bundle lacks, refused with nothing written.
- The state folder at materialize: unit: after `render` the agent's state folder is absent
  and the user's files unread (a file the test makes unreadable gives no warning at render);
  after `write_launch` they are copied, as the record pins.
- Every provider renders: unit, `test_the_providers_that_render_are_named` becomes "every
  registered provider renders" with the four CLIs named; a provider class without `render`
  cannot be made.
- A render without a bundle: unit, the existing test, its message as D5.
- Another place (place-handles): unit, an OpenCode and a Kilo bundle with a test place's
  folder or working folder refused at `materialize`, nothing written, no process started.
- LAD-441's fixes for the family: F1, `test_no_prompt_or_input_on_the_command_line` reads
  `render`'s signature for every provider; F2, the record's skills case has a kit server
  through `mcp_exec` and a kit argument spelling `${LADO}` kept; F3, the refusal test.
- The existing family tests unchanged in what they assert, their launch through
  `agent_helpers.provider_launch` (names only, each listed in the build report).
- Across processes: the whole integration suite unchanged (no fake of the family; nothing
  new crosses processes); `make test-js` unchanged (the plugins are not edited); smoke for
  Kilo and OpenCode in CI runs the real CLIs on the rendered launch.

### D8. Docs and version

`docs/design/agents.md`: "An agent's launch: render and materialize" names every provider
as a renderer, `file_env`, the family's `write_launch` and its state folder, and drops the
paragraph on providers that do not render; the state folder's paragraph (the agent's
`XDG_STATE_HOME`) names `write_launch` instead of `own_state`'s call in the launch.
`docs/design/modules.md`: `providers/base.py`, `providers/opencode_family.py`,
`runtime.py`. No CHANGELOG line; by itself a patch.

### D9. Measurements, size, manual check

- The longest `integration` shard: median of three CI runs of the pull request against
  three of `main` the same day, the same shard; at most `main` + 5 %.
- A Kilo and an OpenCode agent's launch (the CLI's start to its first hook, apart from
  `lado start`'s model check) on `lado-check` and the Mac, eight pairs or more after a
  warm-up pair, branch and `main` alternated; past +20 % the build stops and tells the
  human with numbers.
- Size: added and removed non-test lines and the net in the build report; past ~400 net,
  ask the human whether to split per CLI.
- The pull request carries the manual check for two runners, Linux first, with the brief's
  checklist traps: per CLI, the files a launch writes on a test home with a stand-in CLI
  compared with `main`'s (the config folder, the state folder, argv and variables' names);
  a real session (supervisor and worker, skills, MCP tools, hooks, a worker's commit, a
  message both ways, a finish after a merge, stop and resume). The model accounts: on
  both machines OpenRouter through LADO's model servers (the human's answer), the credits
  checked first and a top-up asked of the human when they run low; the human's own Kilo and
  OpenCode logins are not touched.
- No experiment before the build: the CLIs get the same files and variables, which the
  record pins; nothing is assumed about how they load plugins or what they read at start.

## Risks / Trade-offs

- The config's variable could drift from its file → `file_env` makes it the same text by
  construction; the record compares both.
- The state folder is outside the agent's config folder → it stays out of the base's
  bundle, in the family's `write_launch`, with the record's snapshot covering it.
- Removing `launch_command` breaks an outside provider → there is none: providers are
  LADO's own (`providers/__init__.py`), and a kit cannot add one.
- A missed listed place leaves `${LADO}` in a hook → the record shows the interpreter there
  byte for byte; the purity test sees the placeholder in the bundle.
