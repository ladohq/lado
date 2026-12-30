## Context

The code at `235ad1ba` (main after LAD-444). Codex's launch today:

| Where | What it does |
|---|---|
| `runtime._spec` | the temporary and queue folders; the token minted and its key record written (`base.agent_env` through `base.mcp_server`); `AgentSpec` with LADO's MCP server and the kits' servers named with `${LADO}` only for a provider that renders |
| `base.prepare` | `render` returns `None` for Codex, so it calls `CodexProvider.launch_command` and wraps the `Launch` in a bundle of no files |
| `CodexProvider.launch_command` | `base.config_dir` (makes the folder); reads the user's Codex config and carries some keys; the trust entry (`_trust_entry`, `gitpaths.main_root`: git); LADO's hooks with their `trusted_hash` over the command (`_hooks`, the real path of the folder in the key); the repository's own hooks trusted (`_repo_hook_files`: git); on a model server `_on_server`: the provider entry, then `codex debug models --bundled` for the catalogue, `models.json` written and `model_catalog_json` set, or removed with a warning; without one `models.json` removed; `base.agent_env(agent)` for the variables' names (mints a second token and rewrites the key record); the git permission profile (`_git_profile`: git); `base.link_skills(home/skills)` (an empty folder when there are none); `config.toml` written `0600`; on Linux and not bypass, `codex sandbox -- true` (`_sandbox_error`): in LADO's container a failure drops the profile, rewrites `config.toml` and adds `--sandbox danger-full-access`, elsewhere a warning; `user-codex-home` written; the argv (`--no-daemon`, `-m`, `-a on-request` or `--dangerously-bypass-approvals-and-sandbox`, `--sandbox`, the notice last) |
| `CodexProvider.materialize` (the base's) | `write` of a bundle of no files, then `first_hook_blocker`: `auth.json` removed on a server, else `_settle_login` (a key file or a link to the user's `auth.json`); the trust and the repository hooks' review read from the written `config.toml` |

`FakeCodexProvider` (`tests/integration/fake_provider.py`) launches by `launch_command`:
the fake agent's rendered files written, then Codex's `_on_server` and `_write_config`.
`tests/test_codex.py` reaches the launch through its helper `_launch` and two direct calls;
`tests/real_clis.py` wraps `launch_command` for `--model`.

## Goals / Non-Goals

Goals: Codex's launch as a pure render and a materialize that writes it byte for byte as
today; the place's facts taken at materialize; `FakeCodexProvider` on both halves; the
three leftovers of the launch bundle's review settled; nothing a user sees changes,
nothing gets slower.

Non-goals: OpenCode and Kilo; copied skills; LADO's own launch files in the bundle; a
place other than the local one; any schema, CLI, MCP or UI change.

## Decisions

### D1. Codex renders; its place facts are its materialize's

Taken: option B of the proposal. A (Codex stays on `launch_command`) leaves Codex local
for good and gives OpenCode and Kilo no example of place facts. C (all place-dependent work
at materialize) makes `render` a partial launch: its model and argv depend on the trust
and the repository's model, so the runtime could no longer record the model from the
rendered bundle (`runtime._launch_command`), and the record could not compare `render`'s
result. Against AGENTS.md: neutral core (the base gains a file kind, a mode, folders and
one overridable step, none of them Codex's; Claude Code, Codex and the fakes render, and
OpenCode and Kilo say loudly that they do not, as before); one source of truth (Codex's
launch decided in `render`, its place facts taken in one step, `write_launch`); no silent
drops (a listed place without the placeholder and a renderer without a bundle are refused);
only what is used (each new field is used by Codex or by the fake Codex). Against ROADMAP.md's
coming stages: a container's place runs Codex's `write_launch` with its own interpreter and
its own `codex` binary, which is where the catalogue and the sandbox must be asked.

### D2. The Codex bundle

`codex.CodexBundle(base.Bundle)`, frozen, with Codex's own fields:

- `catalogue: dict | None`: the server's part of the one model's catalogue entry (slug,
  display name, description, context windows, `PLAIN_MODEL`) and its path's key, or `None`
  without a model server;
- `server: str`: the server's name for the warning when the list cannot be made;
- `sandbox_before: int | None`: how many argv elements at its end (the notice: 1, else 0)
  `--sandbox danger-full-access` goes before when the sandbox cannot start in LADO's
  container, so that an element put in further up after render does not move it; `None`
  when no probe is due (bypass mode);
- `warned_at: int`: where in the warnings the one about a list of models that cannot be
  made goes, so that their order is today's;
- `agent: str`: the agent's name in the warnings.

`render` returns it; `base.prepare`, the runtime and `materialize` pass it on as a
`Bundle`. The base knows nothing of these fields.

### D3. The base's file kinds

- `Toml(data, lado=(), mode=None)` beside `Text(text, mode=None)` and `Json(data, lado=(),
  mode=None)`: TOML written by Codex's writer, moved from `codex.py` to a neutral module
  `lado/toml_text.py` (`toml_text`, `Unwritable`; Codex keeps `_keep` and imports them). A
  `mode` writes the file as `_write_config` does today: opened with that mode, then
  `fchmod`, so an existing file gets it too; `None` writes as `write_text` does.
- `Bundle.folders: tuple[str, ...]`: folders made, empty, when missing (Codex's `skills/`
  without skills, as `link_skills` makes it today).
- `Bundle.clear` removes a file as well as a folder (Codex: `models.json` without a
  server).

The record's snapshot gains the agent folder's folders, so an empty one is compared too.

### D4. `CodexProvider.render`

Today's `launch_command` with each write an entry of the bundle, and with nothing that
starts a process or writes:

- The folder is the handle `render` is given; `CODEX_HOME`, `model_catalog_json` and
  every path written into the config are `base.in_folder(folder, ...)`.
- The repository's git folders come from `spec.git` (D6): `_trust_keys`, the default trust
  root (the main root), `_repo_hook_files` and `_git_profile` take them instead of calling
  `gitpaths`; each gives what it gives today (`main_root` is the common dir's parent, else
  `cwd`; outside git all are `None`, as today).
- The variables' names for `mcp_servers.*.env_vars` come from `base.agent_env_names(agent)`
  (D7), not from `agent_env`, which mints a token and writes its key record.
- LADO's hooks are written with `${LADO}` in their command, the shell form, and a
  `trusted_hash` computed over that command; `write_launch` recomputes it (D5).
- On a model server, `_on_server` is split: the pure part (the provider entry, the model,
  the settings switched off, the limits) and `model_catalog_json` set in its place in the
  config, so that the key order, and so the TOML's bytes, are today's; the catalogue's
  server part goes into `CodexBundle.catalogue`.
- The sandbox's argv index and the notice stay as today's argv orders them.

The user's own config, the repository's hook files and `.codex/config.toml` are still read
in `render`: reading is allowed, and they are the user's and the repository's files at the
place the agent runs.

### D5. `write_launch`: the place's facts, in today's order

`Provider.write_launch(bundle, folder, cwd, env) -> Launch` (local paths): the base's is
`write(bundle, folder)`. `materialize` refuses a foreign handle as today, calls
`self.write_launch`, then `self.first_hook_blocker`. `CodexProvider.write_launch`:

1. make the folder (as `config_dir` did first today);
2. with a catalogue: `codex debug models --bundled` in the agent's environment with
   `CODEX_HOME` the folder (`_listed_model`'s binary part); on success `models.json` joins the
   files (`Text`, `json.dumps(..., ensure_ascii=False)` as today); on failure it joins
   `clear`, `model_catalog_json` is dropped from the config and today's warning is added;
3. the interpreter put into the config (`base.put_lado`), then LADO's hooks' `trusted_hash`
   computed again over the real commands (`hook_hash`), in place, so the order stays;
4. `base.write` of the result;
5. with `sandbox_before` and on Linux: `_sandbox_error` in `cwd`; in LADO's container a
   failure drops the profile, writes `config.toml` again and inserts `--sandbox
   danger-full-access` before the last `sandbox_before` elements, with today's warning;
   elsewhere today's warning.

The environment of the two Codex commands is `materialize`'s `env` (the agent's, with
`CODEX_HOME`), where it was the spec's environment with `CODEX_HOME`: the agent's own,
which a place other than this one has. No file depends on it. The order of writes is
today's: the catalogue before `config.toml`, the probe after it, the login last.

### D6. The repository's git folders in the spec

`AgentSpec.git: base.GitFolders | None` (`top`, `git_dir`, `common_dir`, each a
`git_workspace.ReportedPath` or `None`), read by `runtime._launch_command` for every agent
(after a worker's worktree is made, which `_spec` comes before) through
`git_workspace.at(places.local(agent.cwd))`, one `rev-parse --path-format=absolute
--show-toplevel --git-dir --git-common-dir`; when it fails, each of the three asked alone,
so a folder where one of them fails gives what `gitpaths` gives today. `None` in a spec
built elsewhere (tests): Codex then reads none, as outside git. A Claude Code launch gains
the one call; Codex's ~seven calls become it. Not a handle: the paths are text for the
place, as `render`'s are.

### D7. The variables' names without a token

`base.agent_env_names(agent) -> list[str]`: the keys of `agent_env`, from the same table
(`agent_env` builds its dict from it), without minting the token or writing its key
record. Today Codex's call minted the same token again (a token is a MAC of the session,
agent and instance under the current key) and wrote the same record again; the record is
now written once, by `runtime._spec`. It is LADO's file, outside the bundle and the golden
record.

### D8. The leftovers of the launch bundle's review

- **F2, fixed.** `Json` and `Toml` list the places of the interpreter, `lado: tuple[tuple[str
  | int, ...], ...]` (each a path of keys and indexes into the data); `write` puts it in only
  there, in its two forms, and refuses a listed place that holds neither (a renderer's bug).
  A string elsewhere, a kit server's argument or variable, is written as it is. In the
  argv, only an element that is the placeholder whole is put in (no shell form there: a
  notice line is never changed). Claude Code lists its MCP servers' `command` and its
  hooks' `command`; the fake agent its hooks' first elements and its MCP servers'
  `command`; Codex its MCP servers' `command` and its hooks' `command`.
- **F3, fixed.** `base.prepare` refuses a provider whose `renders()` is true but whose
  `render` returned `None` (ValueError naming the provider), before calling
  `launch_command`, since its spec names the placeholder that nobody would put in.
- **F1, fixed in the test.** `test_no_prompt_or_input_on_the_command_line` reads the
  signature of `render` for a provider that renders and of `launch_command` otherwise.

### D9. The fake Codex renders

`FakeCodexProvider.render` returns a `CodexBundle`: `FakeLoginProvider`'s bundle plus
`config.toml` as `Toml` (mode `0600`) from Codex's pure server part, the server's
variables and `catalogue`, `sandbox_before=None`. Its `write_launch` is Codex's. Its
`render = base.Provider.render` and `launch_command` go.

### D10. Tests

Per requirement of the delta, at the lowest layer that catches it:

- Rendering changes nothing: unit, `tests/test_launch_bundle.py`'s purity test with
  `codex` and `fake-codex` in `RENDERING` (no file written, no process started: git and
  Codex included); a user Codex config and a git repository in the case.
- Materializing writes what the launch wrote: unit. Before any code change, `record.py`
  gains Codex and fake-Codex cases and the folders in its snapshot; run on `main`, the
  records are committed alone. Codex cases: plain; skills, read folders and a kit server
  (default mode); read-only; a model; bypass; a model server with a key and limits (a
  fake `codex` on `PATH` printing a bundled list); a linked worktree of a git repository
  (trust root, profile, a repository hook trusted); a user config with carried keys, a
  projects entry and a hook's trust; the sandbox failing in LADO's container (Linux pinned,
  `LADO_CONTAINER=1`, the fake `codex` failing the probe); the catalogue failing. Each
  case pins `sys.platform`, `LADO_CONTAINER` and `PATH`, so the record is the same on Linux
  and the Mac. Fake Codex: plain, a model server. The test renders and materializes each
  (its file part, `write_launch`) and compares byte for byte.
- The place's facts at materialize: unit, `tests/test_codex.py`: the catalogue's command
  runs at `write_launch`, not at `render`; a hook's `trusted_hash` equals `hook_hash` over
  the written command with an interpreter path holding a space.
- The listed places: unit, a kit server's argument and variable `${LADO}` written as they
  are; a listed place without it refused, nothing written; a notice line kept.
- A renderer without a bundle: unit, refused by name, `launch_command` not called.
- The providers that render: `test_the_providers_that_render_are_named` becomes
  `{"claude", "codex"}`; `test_a_provider_that_does_not_render_is_refused_at_another_place`
  keeps `kilo` and `opencode`; a Codex bundle given a handle of another place is refused at
  `materialize` (the place-handles scenario).
- The existing Codex tests unchanged in what they assert; their launch through
  `agent_helpers.provider_launch`, which calls the provider's `write_launch` (names only,
  each listed in the build report); `real_clis.with_model` adds `--model` to the rendered
  argv for Codex as for Claude Code (live: written, not run).
- Across processes: the whole integration suite, unchanged, runs `fake-codex` on render
  and `write_launch`; no new integration test, since no new behaviour crosses processes.
- Smoke for Codex (CI) and the manual check (D11).

### D11. Measurements, size, manual check

- The longest `integration` shard: median of three CI runs of the pull request against
  three of `main` the same day, the same shard; at most `main` + 5 %.
- A Codex agent's launch (spawn to its first hook) on `lado-check` and the Mac, branch and
  `main` alternated; past +20 % the build stops and tells the human with numbers.
- Size: added and removed non-test lines and the net in the build report; past ~400 net,
  ask the human whether to split.
- The pull request carries the manual check for two runners, Linux first: a real Codex
  session (supervisor and worker, skills, MCP tools, hooks, a message both ways, a finish,
  stop and resume) and the files a Codex launch writes on a test home compared with
  `main`'s. The model accounts (the human's answer): on `lado-check` OpenRouter through
  LADO's model servers, Codex installed into the checker's own home, the credits checked
  first and a top-up asked of the human when they run low; on the Mac the human's own
  Codex login (ChatGPT), so the shared login file's link is checked by hand there.
- No experiment before the build: the login settling is unchanged code at the same point,
  and `CODEX_HOME`'s contents are pinned by the record.

### D12. Docs and version

`docs/design/agents.md`: "An agent's launch: render and materialize" names Codex among the
renderers, the provider step `write_launch` and Codex's place facts, the listed places of
the interpreter. `docs/design/modules.md`: `providers/base.py`, `providers/codex.py`,
`runtime.py`, the new `toml_text.py`. AGENTS.md: the module line `toml_text.py` only if the
map needs it (it lists modules: one line). No CHANGELOG line; by itself a patch.

## Risks / Trade-offs

- A config key added at materialize would move in the TOML → `model_catalog_json` is set
  in its place at render and only dropped at materialize; the hashes are replaced in place.
- The record pins the platform: a Mac-only or Linux-only difference would hide → the case
  of the sandbox pins Linux; on the Mac the probe never runs, today and after.
- The Codex commands' environment changes from the spec's to the agent's → neither command
  writes a file of the record; the smoke and the manual check run real Codex.
- Listing the interpreter's places can miss one → the golden record catches a placeholder
  left in a file.
