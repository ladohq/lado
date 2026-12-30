# OpenCode's and Kilo's launch as render and materialize: implementation plan

**Goal:** OpenCode's and Kilo's launch is a pure `render` returning an `OpenCodeBundle` and
a materialize whose file step (`write_launch`) writes it and seeds the agent's state folder
byte for byte as today; no provider is left on `launch_command`, and the old path is
removed; nothing a user sees changes.

**Architecture:**
- `src/lado/providers/base.py`: `Bundle.file_env` in `write` (D3); `render` abstract,
  `launch_command`, `renders`, `link_skills` and `prepare`'s fallback removed (D5).
- `src/lado/providers/opencode_family.py`: `OpenCodeBundle`, `render`, `write_launch`;
  `launch_command` removed; `own_state` split into the render's paths and the
  `write_launch`'s seeding (D2, D4).
- `src/lado/providers/kilo.py`, `opencode.py`: only comments naming `launch_command`.
- `src/lado/runtime.py`: `_spec` names the interpreter by `base.LADO` always (D5).
- Docs: `docs/design/agents.md`, `docs/design/modules.md` (D8).

**Tech stack:** Python 3.10+ standard library; pytest (unit; the integration suite as the
regression run).

**Spec:** `openspec/changes/opencode-kilo-launch-bundle/` (proposal, design.md D1-D9, the
deltas `launch-bundle` and `place-handles`) and
`docs/superpowers/specs/2026-12-30-opencode-kilo-launch-bundle-design.md`.

## Global Constraints

- The same files, bytes, links and folders in the agent's config folder and its state
  folder, the same argv, variables (as a mapping), warnings and model as today.
- The plugins (`opencode_plugin.js`, `opencode_tui_plugin.js`) are not edited.
- No assertion of any existing test changes; only names (the helpers' calls) and the tests
  of the removed path, each line in the build report.
- No schema, CLI, MCP or UI change; no CHANGELOG line; no step numbers or links to
  `docs/epics/` in code, docs or specs.
- Size: net non-test growth in the build report (added, removed, net); past ~400 ask the
  human whether to split per CLI.

## Review Focus

- Every listed place of the interpreter (each plugin hook, the TUI hook, the MCP commands)
  and a kit's text untouched.
- The config's variable equal to the written file; the state folder's "when missing" and
  its warnings at `write_launch`, not at `render`.
- Nothing left that calls a provider's `launch_command`.

## Tests per requirement

| Requirement | Tests | Layer |
|---|---|---|
| Rendering a launch changes nothing | the purity test with `kilo`, `opencode` (user state, server model, read-only, bypass); the state folder not made | unit |
| Materializing a bundle writes what the launch wrote before | the record test with the family's cases (D7), the state folder in their snapshot | unit |
| A renderer without a bundle is refused | `prepare` with a render returning `None` | unit |
| Every provider renders its launch | the four named; a class without `render` not made | unit |
| A variable can hold a written file's text | `write`: equal to the file (a path with a space); a clash or a missing file refused, nothing written | unit |
| OpenCode's and Kilo's remembered state is seeded at materialize | absent after `render`, seeded after `write_launch`; a launch again; the unreadable case's warning | unit |
| A seam refuses a handle of another place (place-handles) | an OpenCode and a Kilo bundle at a test place refused at `materialize`, nothing written | unit |
| (across processes) | the whole integration suite unchanged | integration (CI) |
| (the plugins) | `make test-js` unchanged | js |
| (real CLIs) | smoke for Kilo and OpenCode; the manual check | smoke (CI), manual |
| (the image) | the boundary cell, its list unchanged | container (CI) |

The regression run: `make lint`, `make test`, `make test-js`, then CI's full `make check`,
the smoke and the boundary cell on the pull request.

## Steps

### 0. The record (before any code change, on `main`'s code)

1. `tests/data/launch_bundle/record.py`: the family's cases of D7, each with the user's
   `HOME` and state root pinned in the spec's environment; the agent's state folder in
   their snapshot only (LADO's `temp-dir` and `agent-api-queue` left out); the plugins'
   folder normalised as `<PLUGINS>`; today's `launch_command` through `base.prepare`.
2. Run it; the Claude Code, Codex and fake records unchanged; commit the script and the
   records alone ("Record today's launches of OpenCode and Kilo (LAD-447)").
3. Note `main`'s three integration runs of the day (longest shard each).

### 1. The base

1. `Bundle.file_env` in `write`; its unit tests, red then green.
2. `make lint && make test`; commit.

### 2. OpenCode and Kilo

1. `OpenCodeBundle`, `render`, `write_launch`; `launch_command` removed.
2. The purity, record, state-folder and another-place tests green; the family's tests in
   `tests/test_providers.py` through `agent_helpers.provider_launch`. `make test`,
   `make test-js`; commit.

### 3. The old path

1. `render` abstract; `launch_command`, `renders`, `link_skills`, `prepare`'s fallback
   removed; `runtime._spec`; the stand-ins and `real_clis.with_model`; the old path's tests
   removed; the renderers' test naming four; F1's test.
2. `make test`; the integration files touching the launch with `-m integration`; commit.

### 4. Docs, check, measurements

1. `docs/design/agents.md`, `docs/design/modules.md`, the family's docstring.
2. Push; the pull request with the manual check for `lado-check` and the Mac.
3. CI green (smoke for Kilo and OpenCode and the boundary cell included); three runs for
   the shard's median.
4. The Linux run (checker agent: Kilo and OpenCode on OpenRouter through LADO's model
   servers, the credits checked first), the checklist fixed, then the Mac run (OpenRouter
   through LADO's model servers too); each CLI's launch time on both; the size; all in the
   build report.
