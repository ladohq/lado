## Context

The code at `fd40481d` (main after LAD-440). An agent's launch today:

| Where | What it does |
|---|---|
| `runtime._spec` | makes the agent's temporary folder (`base.make_temp_dir`) and queue folder (`base.make_queue_dir`); builds `AgentSpec` with `mcp={"lado": base.mcp_server(agent), **resolved.mcp_servers(base_env)}`; `mcp_server` calls `base.agent_env`, which mints the token and writes its key record into the config folder |
| `runtime._launch_command` | calls `Provider.launch_command(agent, session, spec[, notice])`, records the model (`state.set_model`), adds the default-model warning |
| `ClaudeProvider.launch_command` | `base.config_dir(agent)` (makes the folder); writes `mcp.json` (the servers, `alwaysLoad`, LADO's `timeout`), `settings.json` (hooks by `base.hook_command`, permissions, `enableAllProjectMcpServers`, bypass prompt, a model server's settings), `prompt.md`; links the skills under `skills/.claude/skills` (`base.link_skills`) or removes `skills/` when there are none; returns `Launch(argv, env, model, cli_env)` with `--mcp-config`, `--settings`, `--append-system-prompt-file`, `--add-dir` per skill root and read folder, `--permission-mode`, `--model` |
| `runtime._before_window` | `_launch_env` (writes git author files, gh and glab configs into the folder); `Provider.first_hook_blocker(cwd, env)`: Claude Code's `_record_trust`, `_record_first_run`, `_approve_key` through `edit_config`, after `claude auth status`; then the login hold and the window command (`agent_env.command` writes `env.json`) |
| `lado.login_wait` | in a window waiting for a login, `first_hook_blocker` again once logged in |

LADO's interpreter is in every hook command (`hook_argv` → `interpreter.run_module`), in
LADO's MCP server (`mcp_server`) and in a kit's MCP server wrapped for secrets
(`mcp_exec.wrap`). Codex (`codex.py`), OpenCode and Kilo (`opencode_family.py`) call
`hook_argv`/`hook_command` themselves. The tests' fake providers
(`tests/integration/fake_provider.py`) implement `launch_command`; `FakeClaudeProvider`
and `FakeCodexProvider` rewrite the files their parent wrote. Tests call Claude Code's
`launch_command` directly in `tests/test_providers.py` (8 calls), parametrized over all
providers in `tests/test_providers.py` and `tests/test_project_variables_core.py`, patch
it in `tests/test_runtime.py` (one test) and wrap it in `tests/real_clis.py` (`with_model`,
live tests).

## Goals / Non-Goals

Goals: Claude Code's launch as a pure render and a materialize that writes it; types the
other providers reuse; LADO's interpreter a placeholder resolved at the place; the CLI's
config settled at materialize; the fake providers on both halves; nothing a user sees
changes, nothing gets slower.

Non-goals: Codex, OpenCode and Kilo on the new types; LADO's own launch files in the
bundle; a place other than the local one; copied skills; `env.json` without keys; paths
as handles; a schema, CLI, MCP or UI change.

## Decisions

### D1. A data bundle from a pure render, one materialize in the base

Taken: option B of the proposal. Option A (a recording filesystem around
`launch_command`) proves purity only by patching, and a later place would have to replay
filesystem calls; the interpreter's path would stay in the text. Option C (a script or an
archive for the place) types nothing, and a place that runs LADO's scripts is a command
proxy. Against AGENTS.md: neutral core (the types and `materialize` know no CLI; two
providers render, Claude Code and the fake agent, and the other three say loudly that
they do not yet, D7); one source of truth (a provider's launch is decided in one place,
`render`, and written in one, `materialize`); no silent drops (a placeholder where it
cannot be resolved is refused, D3; a provider with neither half cannot be launched,
D7); only what is used (each field of the bundle is used by Claude Code or the fake
providers). Against ROADMAP.md's coming stages (agents in a container or as their own OS
user): the container's place implements its own materialize of the same bundle.

### D2. The bundle's shape

In `providers/base.py`, frozen dataclasses:

- `Text(text: str)` and `Json(data: object)`: a file's content. `Json` is written as
  today's files are, `json.dumps(data, indent=2)`; `Text` as it is. Only `Json` data may
  hold the placeholder (D3), so a role's text is never changed.
- `Bundle(launch: Launch, files: Mapping[str, Text | Json] = {}, links: Mapping[str,
  Path] = {}, clear: tuple[str, ...] = ())`: paths relative to the agent's folder;
  `links` maps a link's path to its absolute target (a skill folder); `clear` names the
  folders removed before writing (Claude Code: `skills/.claude/skills` when it has
  skills, made again by its links, and `skills` when it has none, which is what
  `link_skills` and the `rmtree` of today do);
  `launch` is today's `Launch` (argv, env, warnings, model, effort, cli_env), its argv
  with the placeholder.

A relative path that is absolute or holds `..` is refused by `materialize` (ValueError),
before anything is written.

### D3. LADO's interpreter as the placeholder `${LADO}`

`base.LADO = "${LADO}"`. It may stand in an argv element and in a string of `Json` data,
in two forms only: the whole string (an argv element, a JSON `command`) becomes the
interpreter's path; a string that starts with `${LADO} ` (a shell command, a hook of
Claude Code's settings) has the path quoted for the shell (`shlex.quote`) in its place.
So a hook command comes out as `shlex.join` makes it today, also for a path with a space
or a quote. Anywhere else (a variable, a `Text` file) it is not resolved: a variable that
holds it makes `materialize` refuse the bundle, naming it, before any write.

The producers take the interpreter to name, `python: str = sys.executable`:
`interpreter.run_module`, `base.hook_argv`, `base.hook_command` (which joins the rest
with `shlex.join` and puts the placeholder bare in front), `base.mcp_server`,
`mcp_exec.wrap`, `kits.ResolvedAgent.mcp_servers`. `runtime._spec` passes `base.LADO`
for a provider that renders (`base.renders(provider)`, D7), else nothing; a provider
that renders passes it to `hook_command` itself. Every other caller of `run_module`
(the server's start, the popup, `lado_command`) is unchanged.

### D4. `render` and its inputs

`Provider.render(agent, session, spec, folder, notice=None) -> Bundle | None`, `None` by
default (D7). `folder` is the agent's config folder as a path (`base.config_path`, which
makes nothing). It may read LADO's database (`hook_argv` reads the session's repository
for a read-only agent) and the spec; it writes, removes and links nothing and starts no
process. What has side effects in today's path stays before it, in `runtime._spec`, and
reaches it only through the spec: the temporary folder, the queue folder, the token
(D11).

`ClaudeProvider.render` is today's `launch_command` with each write turned into an entry
of the bundle: `mcp.json` and `settings.json` as `Json`, `prompt.md` as `Text`, the skill
links under `skills/.claude/skills/<name>`, `clear` as D2 says; the argv names the files
under `folder`. Its `notice` refusal and its model, `cli_env` and env stay as they are.

### D5. `materialize` and its order

`Provider.materialize(bundle, folder, cwd, env) -> tuple[Launch, Blocker]`, concrete in the
base, overridden by no provider in this change:

1. check the bundle (D2's paths, D3's variables);
2. make `folder` as `config_dir` does; remove each folder of `clear`;
3. write each file (parents made), then each link (parents made, a link there replaced);
4. resolve the placeholder in the argv;
5. `self.first_hook_blocker(cwd, env)`: Claude Code's trust, first run and key approval
   (`edit_config`), as today.

The file part (1-4) is also `base.write(bundle, folder) -> Launch`, which the tests'
helper uses (D10). The order of writes is today's: the provider's files, then the CLI's
config, then the window. No experiment is needed: no write moves past another.

### D6. Where the runtime calls them

`runtime._launch_command` calls `base.prepare(agent_cli, agent, sess, spec, notice)` at
today's place and returns the `Bundle`; the model, effort and warnings come from
`bundle.launch` as from today's `Launch`. `_layer_warnings` reads `bundle.launch.env`.
`_before_window` takes the bundle: it computes `env = _launch_env(agent, base_env,
bundle.launch)` (variables never hold the placeholder, D3), calls
`agent_cli.materialize(bundle, config_path(agent), agent.cwd, env)` where it called
`first_hook_blocker`, and uses the returned `Launch` for the login hold, the window
command and `_keychain_warnings`; it returns that `Launch` to `_start_session` and
`spawn_worker`. The provider's files are then written after the launch's warnings are
read instead of before; those reads do not look at them. A failed launch is undone by
the same steps as today (`remove_config_dir`).

### D7. Providers that do not render yet

`base.prepare` calls `render`; for `None` it calls the provider's `launch_command`, which
writes its files at once as today, and returns `Bundle(launch)` with no files, so
`materialize` only settles. `Provider.launch_command` stops being abstract: the base's
raises `NotImplementedError` naming `render`, so a provider with neither half fails at
its first launch, loudly. `base.renders(provider)` tells whether a class overrides
`render`. Said where it differs: the base's docstring, `docs/design/agents.md`, and
`tests/test_launch_bundle.py`, which names exactly the providers that render (`claude`)
and those that do not (`codex`, `kilo`, `opencode`), so a change that moves one changes
the list.

### D8. `edit_config` stays Claude Code's, called only at materialize

`edit_config`, `_record_trust`, `_record_first_run`, `_approve_key` and
`first_hook_blocker` are not changed; `first_hook_blocker` is called by `materialize` and
by `lado.login_wait` (the waiting window, where the agent runs), never by `render`. The
AGENTS.md exception (Claude Code's trust, first run and key approval, in the agent's own
HOME) is unchanged.

### D9. The fake providers render

`FakeProvider.render` returns `fake.json` as `Json` (its hooks through this file's `lado
hook`, with `${LADO}` for the interpreter; its MCP servers; its prompt), the link folder
`skills` as links, and the argv `[${LADO}, fake_agent.py, <folder>/fake.json]`.
`FakeClaudeProvider.render` and `FakeServerProvider.render` change the parent's bundle
(its `settings.json` and the `lado` server's env; the variables) instead of rewriting
files. `FakeCodexProvider` keeps `launch_command`, writing the fake agent's rendered files
(`base.write`) and then its `config.toml` and model catalogue by Codex's own code, which
runs Codex for its list of models and writes as it goes; it moves with Codex. The fake
agent makes its own log folder (`fake-agents/<session>/<agent>`) at its start, as render
may not, and reads a missing skills folder as none (render makes no empty folder). The other test providers (`tests/test_runtime.py`,
`tests/test_login_wait.py`, `tests/test_model_check.py`) keep `launch_command`: they
exercise the path of a provider that does not render.

### D10. Tests

Per requirement of the delta, at the lowest layer that catches it:

- Rendering changes nothing: unit, `tests/test_launch_bundle.py`. Snapshot (path, mode,
  bytes, link target) of the test's `LADO_HOME`, the agent's HOME, `CLAUDE_CONFIG_DIR`
  and the temporary parent before and after `ClaudeProvider.render` and each fake
  provider's `render`, equal; `subprocess.Popen` and `os.posix_spawn` replaced by a
  failing stand-in during render.
- Materializing writes what the launch wrote: unit. Before any code change, a script run
  on `main` records Claude Code's and `FakeProvider`'s launches for fixed cases (no
  skills; skills and read folders; read-only; bypass; a model and a model server with a
  key and limits; a temporary folder) into `tests/data/launch_bundle/*.json`: each file's
  bytes, each link's target, argv and env, with the test home and `sys.executable`
  replaced by `<HOME>` and `<PYTHON>`. The test renders and materializes the same cases
  and compares byte for byte. Plus: a launch again without skills removes `skills/`.
- The placeholder: unit, the two forms, a path with a space and with a quote, a variable
  refused with nothing written, a path with `..` refused.
- The CLI's config at materialize: unit, a repository Claude Code does not trust: no
  config after render, the trust after materialize (the tests' `cli_logins` stands in
  for `claude auth status`); `test_runtime`'s existing trust tests unchanged.
- Providers that do not render: unit, the list in `tests/test_launch_bundle.py`;
  `tests/test_codex.py` and the OpenCode/Kilo tests of `tests/test_providers.py` and
  `make test-js` unchanged.
- Across processes: the whole integration suite, unchanged, runs every agent on the fake
  providers' render and materialize (hooks and `lado mcp` started from the materialized
  config, with the interpreter put in); no new integration test is needed, as no
  behaviour crosses processes that the suite does not already run.
- Smoke for Claude Code (CI) and the manual check (D12).

Names only, listed line by line in the build report: Claude Code's
`launch_command(...)` calls in `tests/test_providers.py` and the providers' loop of
`tests/test_project_variables_core.py` go through a helper `launched(provider, agent,
sess, spec, notice=None)` in `tests/agent_helpers.py` (`base.write(base.prepare(...))`);
`tests/test_runtime.py`'s failed-spawn test patches `render` for `claude`;
`tests/real_clis.py`'s `with_model` adds `--model` to `bundle.launch.argv` for a provider
that renders (a live helper: written, not run, unless the human asks).

### D11. LADO's own launch files stay with the runtime

The temporary folder, the queue folder, the token and its key record, the lead skills,
the git author files, the GitHub and GitLab CLIs' configs and `env.json` are written by
the runtime as today. They are LADO's, not the provider's, and the bundle has no place
other than the local one to go to yet. The change that builds such a place lists them as
its known gaps.

### D12. Measurements, size, manual check

- The longest `integration` shard: the median of three CI runs of the pull request
  against three of `main` the same day, the same shard; at most `main` + 5 %.
- An agent's launch, spawn to its first hook, on `lado-check` (Kilo or OpenCode, whose
  launch is unchanged, and the fake agent) and on the Mac (Claude Code), branch and
  `main` alternated; past +20 % the build stops and tells the human with numbers.
- Size: added and removed non-test lines and the net in the build report; past ~600 net,
  ask the human whether to split.
- The pull request carries the manual check for two runners (a checker agent on
  `lado-check`, then the human's Claude Code session on the Mac), Linux first, each
  writing a Markdown report: on Linux, a session with Kilo or OpenCode (unchanged
  launch) and the files a Claude Code launch writes on a test home compared with
  `main`'s, without a model; on the Mac, a real Claude Code session: the supervisor and a
  worker, their skills, MCP tools and hooks, a message both ways, a finish, stop and
  resume.

### D13. Docs and version

`docs/design/agents.md`: a section "An agent's launch: render and materialize" (the
bundle, the placeholder, the order, which providers render). `docs/design/modules.md`:
the entries of `providers/base.py`, `providers/claude.py`, `runtime.py`, `kits.py`,
`mcp_exec.py`. AGENTS.md unchanged. No CHANGELOG line; by itself a patch.

## Risks / Trade-offs

- A golden record may hide a difference the normalisation removes (two paths equal under
  `<HOME>`) → the cases use distinct folder names; the record keeps modes and link
  targets.
- Writing the provider's files after the warnings' reads instead of before → checked
  that none of them reads the folder (D6); the integration suite covers the starts.
- A provider's text that starts with `${LADO} ` by chance (a role inside `fake.json`) →
  only `Json` data is resolved and a role is `Text` for Claude Code; the fake agent's
  prompt in `fake.json` is the tests' own.
