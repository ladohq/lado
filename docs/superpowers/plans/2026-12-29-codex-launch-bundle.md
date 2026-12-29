# Codex's launch as render and materialize: implementation plan

**Goal:** Codex's launch is a pure `render` returning a `CodexBundle` and a materialize
whose file step (`write_launch`) takes the place's facts and writes it byte for byte as
today; the fake Codex renders; F1-F3 of the launch bundle's review are settled; nothing a
user sees changes.

**Architecture:**
- `src/lado/toml_text.py` (new): `toml_text`, `Unwritable`, moved from `codex.py` (D3).
- `src/lado/providers/base.py`: `Toml`, `mode` on the file kinds, `Bundle.folders`, `clear`
  of a file, the listed places `lado=` and `put_lado`, `Provider.write_launch`,
  `materialize` through it, the F3 refusal in `prepare`, `agent_env_names`,
  `GitFolders` and `AgentSpec.git` (D3, D5-D8).
- `src/lado/providers/claude.py`: its listed places (D8).
- `src/lado/providers/codex.py`: `CodexBundle`, `render`, `write_launch`; `launch_command`
  removed; the git helpers on `spec.git`; `_on_server` split (D2, D4, D5).
- `src/lado/runtime.py`: `_spec` fills `AgentSpec.git` (D6).
- `tests/integration/fake_provider.py`: `FakeCodexProvider.render`, the fakes' listed
  places (D8, D9).
- Docs: `docs/design/agents.md`, `docs/design/modules.md` (D12).

**Tech stack:** Python 3.10+ standard library; pytest (unit, integration with the fake
agent).

**Spec:** `openspec/changes/codex-launch-bundle/` (proposal, design.md D1-D12, the deltas
`launch-bundle` and `place-handles`) and
`docs/superpowers/specs/2026-12-29-codex-launch-bundle-design.md`.

## Global Constraints

- The same files, bytes, modes, links, folders, argv, variables, warnings, model and
  effort as today; the same login settling; the same order of writes (catalogue, config,
  probe, login).
- `opencode_family.py`, `kilo.py`, `opencode.py` and the plugins are not edited.
- No assertion of any existing test changes; only names (the helpers' calls), each line in
  the build report.
- No schema, CLI, MCP or UI change; no CHANGELOG line; no step numbers or links to
  `docs/epics/` in code, docs or specs.
- Size: net non-test growth in the build report (added, removed, net); past ~400 ask the
  human.

## Review Focus

- The TOML's key order (`model_catalog_json`, the hooks' state) and the files' modes.
- The interpreter's listed places: every place listed, a kit's text untouched.
- Nothing in `render` that starts a process (git, `codex`) or writes (`agent_env`).

## Tests per requirement

| Requirement | Tests | Layer |
|---|---|---|
| Rendering a launch changes nothing | the purity test with `codex`, `fake-codex` (git repo, user config, server) | unit |
| Materializing a bundle writes what the launch wrote before | the record test with Codex's and the fake Codex's cases (D10); the listed places: a kit's `${LADO}` kept, a listed place without it refused, a notice kept | unit |
| Providers that do not render keep their launch | `test_the_providers_that_render_are_named` (`claude`, `codex`); the OpenCode/Kilo tests, `make test-js` unchanged | unit, js |
| A renderer without a bundle is refused | `prepare` with a renderer returning `None` | unit |
| Codex's place facts are taken at materialize | the catalogue's command at `write_launch` only; a hook's hash over the written command (interpreter with a space); the container's sandbox case | unit |
| A handle of another place is refused here (place-handles) | a Codex bundle at a test place refused at `materialize`, nothing run | unit |
| (across processes) | the whole integration suite on `fake-codex`'s render and `write_launch` | integration (CI) |
| (real CLI) | smoke for Codex; the manual check | smoke (CI), manual |

The regression run: `make lint`, `make test`, the changed integration files with `-m
integration`, then CI's full `make check` and smoke on the pull request.

## Steps

### 0. The record (before any code change, on `main`'s code)

1. `tests/data/launch_bundle/record.py`: the folders in the snapshot; the Codex and
   fake-Codex cases of D10, each pinning `sys.platform`, `LADO_CONTAINER` and `PATH` (a fake
   `codex` printing a bundled list and answering the probe), a git repository and a linked
   worktree where the case says; today's `launch_command` for both.
2. Run it; the Claude Code and fake records change only by their folders; commit the
   script and the records alone ("Record today's launches of Codex (LAD-446)").
3. Note `main`'s three integration runs of the day (longest shard each).

### 1. The base

1. `toml_text.py`; `Toml`, `mode`, `folders`, `clear` of a file; the listed places and
   `put_lado`; `write_launch` and `materialize` through it; the F3 refusal;
   `agent_env_names`; `GitFolders`, `AgentSpec.git`.
2. Claude Code's and the fakes' listed places (their records equal).
3. `tests/test_launch_bundle.py`: the listed places, the F3 refusal, red then green.
4. `make lint && make test`; commit.

### 2. The runtime

1. `_spec` fills `AgentSpec.git` (one `rev-parse`, each alone on failure).
2. `make test`; commit.

### 3. Codex

1. `CodexBundle`, `render`, `write_launch`; the git helpers on `spec.git`; `_on_server`
   split; `launch_command` removed.
2. The purity, record and place-facts tests green; `tests/test_codex.py` through
   `agent_helpers.provider_launch` (which calls `write_launch`); `real_clis.with_model`;
   F1's test. `make test`; commit.

### 4. The fake Codex

1. `FakeCodexProvider.render`; its `launch_command` removed.
2. Its record and purity tests; the integration files that use `fake-codex` with
   `-m integration`; commit.

### 5. Docs, check, measurements

1. `docs/design/agents.md`, `docs/design/modules.md`.
2. Push; the pull request with the manual check for `lado-check` and the Mac.
3. CI green (smoke for Codex included); three runs for the shard's median.
4. The Linux run (checker agent: Codex installed in its home, OpenRouter through LADO's
   model servers, the credits checked first), the checklist fixed, then the Mac run on
   the human's own Codex login (ChatGPT); the launch time on both; the size; all in the
   build report.
