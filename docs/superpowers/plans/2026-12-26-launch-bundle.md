# An agent's launch as render and materialize: implementation plan

**Goal:** Claude Code's launch is a pure `render` returning a `Bundle` and a
`materialize` that writes it where the agent runs and then settles Claude Code's config;
the tests' fake providers render too; Codex, OpenCode and Kilo keep `launch_command`
behind the same entry; nothing a user sees changes.

**Architecture:**
- `src/lado/providers/base.py`: `LADO`, `Text`, `Json`, `Bundle`, `write`, `prepare`,
  `renders`, `Provider.render`, `Provider.materialize`; `launch_command` no longer
  abstract; the interpreter parameter of `hook_argv`, `hook_command`, `mcp_server` (D2,
  D3, D5, D7).
- `src/lado/interpreter.py`, `src/lado/mcp_exec.py`, `src/lado/kits.py`: the interpreter
  parameter (D3).
- `src/lado/providers/claude.py`: `render` from `launch_command` (D4, D8).
- `src/lado/runtime.py`: `_spec`, `_launch_command`, `_before_window`, `_start_session`,
  `spawn_worker` (D6).
- `tests/integration/fake_provider.py`, `tests/integration/fake_agent.py` (D9).
- Docs: `docs/design/agents.md`, `docs/design/modules.md` (D13).

**Tech stack:** Python 3.10+ standard library; pytest (unit, integration with the fake
agent).

**Spec:** `openspec/changes/launch-bundle/` (proposal, design.md D1-D13, the delta
`launch-bundle`) and `docs/superpowers/specs/2026-12-26-launch-bundle-design.md`.

## Global Constraints

- The same files, bytes, links, argv and variables as today, and the same edits of
  Claude Code's config in the same order (files, then the CLI's config, then the window).
- `codex.py`, `opencode_family.py`, `kilo.py`, `opencode.py` and the plugins are not
  edited beyond what the interpreter parameter's default leaves unchanged (nothing).
- No assertion of any existing test changes; only the names D10 lists, each line in the
  build report.
- No schema, CLI, MCP or UI change; no CHANGELOG line; no step numbers or links to
  `docs/epics/` in code, docs or specs.
- Size: net non-test growth in the build report (added, removed, net); past ~600 ask the
  human.

## Review Focus

- `render`'s purity: no `config_dir`, `mkdir`, `write_text`, `symlink_to`, `rmtree` or
  process in `ClaudeProvider.render` and the fakes' `render`, nor in what they call.
- The placeholder: every place LADO's interpreter reaches a rendering provider's files
  carries `${LADO}`, resolved once in `materialize`; the shell form quoted as
  `shlex.join` did; never in a variable.
- `_before_window`: `materialize` where `first_hook_blocker` was; the login hold, the
  window command and `_keychain_warnings` on the returned `Launch`; the rollback
  unchanged.
- The providers that do not render: their files written by `launch_command` at the same
  point as before.

## Tests per requirement

| Requirement | Test | Layer |
|---|---|---|
| Rendering a launch changes nothing | `tests/test_launch_bundle.py::test_render_writes_nothing[claude, fake, fake-claude, fake-codex]` (snapshots of `LADO_HOME`, HOME, `CLAUDE_CONFIG_DIR`, the temporary parent; failing process stand-in); `test_render_leaves_claude_config` | unit |
| Materializing a bundle writes what the launch wrote before | `test_materialize_matches_record[<case>]` against `tests/data/launch_bundle/`; `test_launch_again_without_skills`; `test_placeholder_forms`, `test_placeholder_in_variable_refused`, `test_relative_path_escape_refused` | unit |
| The CLI's config is settled at materialize | `test_trust_recorded_at_materialize`; `tests/test_runtime.py`'s trust tests unchanged | unit |
| Providers that do not render keep their launch | `test_rendering_providers`; `tests/test_codex.py`, the OpenCode/Kilo tests in `tests/test_providers.py`, `make test-js` unchanged | unit, js |
| (across processes) | the whole integration suite on the fakes' render and materialize | integration (CI) |
| (real CLI) | smoke for Claude Code; the manual check | smoke (CI), manual |

The regression run: `make lint`, `make test`, the changed integration files with `-m
integration`, then CI's full `make check` and smoke on the pull request.

## Steps

### 0. The record (before any code change)

1. Write `tests/data/launch_bundle/record.py`: for each case of D10 it starts a test
   home (`LADO_HOME`, HOME, `CLAUDE_CONFIG_DIR` and the temporary parent in a temporary
   folder), calls today's `ClaudeProvider.launch_command` and `FakeProvider.launch_command`
   and writes `<case>.json`: each file under the agent's folder (path, mode, text), each
   link (path, target), argv, env, with the test home → `<HOME>`, `sys.executable` →
   `<PYTHON>`.
2. Run it on `main`; commit the script and the records alone ("Record today's launches of
   Claude Code and the fake agent (LAD-441)").
3. Note `main`'s three integration runs of the day (longest shard each).

### 1. The base

1. Types, `write`, `prepare`, `renders`, `render`, `materialize` in `providers/base.py`.
2. The interpreter parameter in `interpreter.run_module`, `hook_argv`, `hook_command`,
   `mcp_server`, `mcp_exec.wrap`, `ResolvedAgent.mcp_servers` (default `sys.executable`).
3. `tests/test_launch_bundle.py`: the placeholder and refusal tests, red then green.
4. `make lint && make test`; commit.

### 2. Claude Code

1. `ClaudeProvider.render`; remove its `launch_command`.
2. The purity, record and trust tests green; `make test` (with the names of step 5
   changed in the same commit where a test would otherwise call the removed method).

### 3. The runtime

1. `_spec` with `python=base.LADO` for `renders(agent_cli)`; `_launch_command` →
   `base.prepare`; `_before_window` → `materialize`; callers use the returned `Launch`.
2. `make test`; `uv run pytest -m integration -n auto tests/integration/test_agents.py`.

### 4. The fake providers

1. `render` for each fake provider; the fake agent makes its log folder.
2. The fakes' purity and record tests; the integration files that use `FakeClaudeProvider`
   and `FakeCodexProvider` with `-m integration`.

### 5. The tests' names

1. `launched` in `tests/agent_helpers.py`; the calls in `tests/test_providers.py`,
   `tests/test_project_variables_core.py`; the patch in `tests/test_runtime.py`;
   `with_model` in `tests/real_clis.py`.
2. `test_rendering_providers`.

### 6. Docs, check, measurements

1. `docs/design/agents.md`, `docs/design/modules.md`.
2. Push; the pull request with the manual check for `lado-check` and the Mac.
3. CI green (smoke for Claude Code included); three runs for the shard's median.
4. The Linux run (checker agent), the checklist fixed, then the Mac run; the launch time
   on both; the size; all in the build report.
