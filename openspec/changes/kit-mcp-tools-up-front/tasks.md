## 1. Red first

- [x] 1.1 Unit, `tests/test_providers.py::test_claude_gets_skills_and_kit_mcp`: the kit's
  server `db` gets `alwaysLoad: true` (and no `timeout`, which stays LADO's); the rest of
  its entry as before. Check: red on `main`'s code; command and output in the build report.
- [x] 1.2 Unit, same file: a Codex, a Kilo and an OpenCode agent with the same kit's server
  get a config with no `alwaysLoad` (or any new key) in it. Check: green before and after.

## 2. The fix

- [x] 2.1 `providers/claude.py` `launch_command`: `alwaysLoad: true` on every server of the
  `--mcp-config` file, the `timeout` on `lado` alone; the comment names the versions
  checked by hand (2.1.346 and 2.1.353 defer a server without the mark, the mark brings its
  tools back) and the late server's limit. Check: 1.1 and 1.2 green.

## 3. The smoke

- [x] 3.1 `tests/smoke/test_hook_waits.py::test_claude_code_kills_an_elicitation_hook_at_its_limit_and_shows_the_form`:
  `form_mcp.py` reaches the supervisor as a kit's MCP server (an installed kit, as
  `tests/smoke/test_smoke.py::test_a_kits_mcp_server_sees_the_project_s_variable` does,
  server named `probe` so `FORM_TOOL` stays `mcp__probe__ask`), not through the
  repository's `.mcp.json`; its docstring says so. Check: the test passes with the pinned
  Claude Code 2.1.295 (`make test-smoke PROVIDER=claude` or the node id with `-m smoke`),
  and by hand with Claude Code 2.1.346 or later on PATH (installed into `$TMPDIR` with npm);
  both results, with the versions, in the build report. If the smoke cannot run here, say
  so: CI runs it on the pinned version.

## 4. Docs and the regression run

- [x] 4.1 `docs/design/agents.md`: the paragraph on agents talking through LADO's tools
  (the `lado` server has `alwaysLoad`) says a kit's servers have it too and why
  (2.1.346+ defers MCP tools), and the one on the first turn says a kit's server that
  connects late stays deferred and searchable; the hook table's Elicitation row names the
  kit's server instead of `.mcp.json`. CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed:
  a Claude Code 2.1.346+ agent sees its kit's MCP tools from the first turn instead of
  only through search. Check: read against the code.
- [x] 4.2 The regression run: `make lint`, `make test`, `openspec validate
  kit-mcp-tools-up-front --strict` and the trial archive (settings, Checks), its copy's
  placeholder Purpose replaced as in 4.3. Check: the numbers in the build report.
- [ ] 4.3 At archive (integrator): the `## Purpose` of the new
  `openspec/specs/kit-mcp-tools/spec.md` replaces the placeholder `openspec archive`
  writes, or `openspec validate --specs --strict` fails: `The MCP servers a kit gives an
  agent reach its model as tools it can call from the first turn, whatever the agent CLI's
  own way of loading MCP tools.` Check: `openspec validate --specs --strict` passes.
