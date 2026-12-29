Task: LAD-446

## Why

Since the launch bundle (`openspec/specs/launch-bundle`), Claude Code and the tests' fake
providers render an agent's launch as data and one `materialize` writes it where the agent
runs. Codex still launches the old way: `CodexProvider.launch_command` decides and writes
in one call, behind `base.prepare`, and so a Codex agent starts only on this machine. A
later place (a container, an OS user of its own) needs Codex's launch as a bundle too.

Root cause: Codex's launch mixes three kinds of work in one call, where Claude Code's had
only two:

- deciding the launch from LADO's data and the user's Codex config (pure work, apart from
  `git rev-parse` for the repository's folders and the token minted by `base.agent_env`,
  which Codex calls only for the variables' names);
- writing it (`config.toml` private, `user-codex-home`, the skill links, removing an old
  `models.json`);
- facts only the place where the agent runs can give: the installed Codex's own list of
  models (`codex debug models --bundled`, for a model server's catalogue), whether Codex's
  sandbox starts there (`codex sandbox -- true` on Linux, and whether LADO runs in its
  container), and the hashes of LADO's hooks, which Codex trusts by their command, the
  interpreter's real path inside it.

Options weighed (`design.md` D1):

- A: keep Codex on `launch_command` and wrap its result in a bundle of no files (today).
  No cost now; Codex can never start at another place, and the next step (OpenCode, Kilo)
  has no example of a provider with place facts.
- B (taken): `CodexProvider.render` returns a Codex bundle (the base's `Bundle` with the
  few facts Codex's own materialize needs); the base's `materialize` writes the files
  through a provider step `write_launch`, which Codex overrides to take its place facts
  around the base's `write`; the repository's git folders reach `render` through the spec.
  Long-term cost: one subclass, one overridable step, a TOML file kind and a file mode in
  the base (~60 lines), Codex's launch rewritten once as data.
- C: move all of Codex's place-dependent work (trust, git profile, catalogue, sandbox) into
  `materialize`, and let `render` give a partial config. Fewer types; but `render` would
  no longer describe the launch (its model and argv depend on the trust), and the golden
  record could not hold `render`'s result.

## What Changes

- **Codex renders** (`design.md` D2-D4): `CodexProvider.render` is today's
  `launch_command` with each write turned into an entry of the bundle: `config.toml` as
  TOML data written private (`0600`), `user-codex-home` as text, the skill links under
  `skills/`, an empty `skills/` when there are none, `models.json` removed when there is no
  model server. It starts no process and writes nothing. `launch_command` is removed from
  `codex.py`.
- **Codex's place facts at materialize** (`design.md` D5): `CodexProvider.write_launch`
  lists the installed Codex's models for a model server's catalogue and writes
  `models.json` (or drops `model_catalog_json` from the config with today's warning), puts
  the interpreter in, computes LADO's hooks' `trusted_hash` over the real commands, writes
  the bundle, then probes Codex's sandbox on Linux and, in LADO's container, rewrites the
  config without the permission profile and adds `--sandbox danger-full-access` to the
  argv, as today. Then the base settles the login (`first_hook_blocker`, unchanged).
- **The base** (`design.md` D3, D6, D7): `Toml` beside `Text` and `Json`, a `mode` for a
  file, `folders` (made empty) in a bundle, `clear` removing a file as well as a folder;
  `materialize` calls `self.write_launch` (by default `write`) then
  `first_hook_blocker`; the agent's variables' names without minting a token
  (`base.agent_env_names`); the repository's git folders in `AgentSpec.git`, read by
  `runtime._launch_command` with one `git rev-parse`, once a worker's worktree is made.
- **Review leftovers of the launch bundle** (`design.md` D8): the interpreter is put in only
  at the places a bundle lists, never in a kit's arguments or variables (F2); a provider
  that renders but returns no bundle is refused by name (F3); the test that keeps the
  prompt off the command line reads `render`'s signature for a provider that renders (F1).
- **The tests' `FakeCodexProvider` renders** (`design.md` D9): the fake agent's bundle plus
  Codex's own server config, materialized by Codex's `write_launch`.
- **The golden record** gains Codex's and the fake Codex's launches, recorded on `main`
  first (`design.md` D10).
- **Docs**: `docs/design/agents.md` ("An agent's launch: render and materialize": Codex,
  place facts, the listed places of the interpreter), `docs/design/modules.md` (the
  entries of `providers/base.py`, `providers/codex.py`, `runtime.py`).

## Scope

In: `providers/codex.py` (render, write_launch, the git and token reads moved out);
`providers/base.py` (the file kinds, `folders`, `clear`, `write_launch`, the listed places
of the interpreter, `agent_env_names`, `AgentSpec.git`, the F3 refusal); `providers/claude.py`
(only its listed places of the interpreter); `runtime._launch_command` (the git folders);
`tests/integration/fake_provider.py`; the tests below; the docs above.

## Out of scope

- OpenCode and Kilo: the next change moves them onto these types; they keep
  `launch_command`, and the test naming the rendering providers says so.
- Copying skills instead of linking them: needed only by a place that cannot see the kits'
  folders; a later change.
- LADO's own launch files (temporary and queue folders, the token's key record, `env.json`,
  git authors, gh and glab configs): they stay with `runtime`, as decided for the launch
  bundle. The token is still minted in `runtime._spec`; Codex's render only names the
  variables.
- Codex's login settling (`first_hook_blocker`: `auth.json` a link to the user's file or a
  key file of its own) and the waiting window's settling: unchanged; they already run at
  materialize.
- Paths at another place: `render` writes the handle's paths as today; the real path of the
  agent's folder in a hook's trust key and the repository's git folders are read on this
  machine, as only this place exists.
- Any schema, CLI, MCP or UI change; anything a user sees; a CHANGELOG line.

## Impact

- Code: `codex.py` (the launch rewritten as data plus `write_launch`, about the same size),
  `base.py` (~+80), `claude.py` (~+10), `runtime.py` (~+10). Expected net growth ~150-250
  non-test lines; the build report gives added, removed and net (past ~400 net: ask the
  human).
- Behaviour: none. The same files with the same bytes and modes, the same links and empty
  folders, the same argv, variables, warnings, model and effort, the same login settling,
  in the same order of writes.
- Speed: a Codex launch runs one `git rev-parse` in the runtime instead of about seven in
  Codex's code; a Claude Code launch gains that one call. Measured (`design.md` D11).
- Release: an internal seam, no user-visible change, no CHANGELOG line; ships in 0.53.0
  with the rest of its series. By itself a patch.
