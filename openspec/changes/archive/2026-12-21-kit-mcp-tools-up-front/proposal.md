Task: LAD-402

## Why

Claude Code 2.1.346 and later hide the tools of an agent's MCP servers behind its tool
search: the model's request carries `ToolSearch` and a list of the deferred tools' names,
not the tools themselves, and the model has to load a tool by search before it can call
it. LADO's own server is not affected, as LADO marks it `alwaysLoad`; a kit's MCP servers
are written into the agent's `--mcp-config` file without that mark, so their tools are
deferred. A strong model finds them by name; a weak one may never search and works as if
the kit gave it no tools, which LADO's `alwaysLoad` for its own tools was made to prevent.

Symptom: the Claude Code smoke
`tests/smoke/test_hook_waits.py::test_claude_code_kills_an_elicitation_hook_at_its_limit_and_shows_the_form[claude]`
fails on 2.1.346 (passes on the pinned 2.1.295): the fake model calls `mcp__probe__ask`
only when the request offers it, the request offers `ToolSearch` instead, so the model
answers on text and the Elicitation hook never runs.

Cause, confirmed by hand on a fake model endpoint (tests/fake_endpoint.py's 401 endpoint,
`claude -p --mcp-config <file> --strict-mcp-config`, one stdio server with one tool):

| Claude Code | server in `--mcp-config` | tools of the first request |
|---|---|---|
| 2.1.295 | no mark | 24, `mcp__kit__ask` among them |
| 2.1.346 | no mark | 12: `ToolSearch`, `DeferredToolPlaceholder`; `mcp__kit__ask` only named in the prompt's list of deferred tools |
| 2.1.346 | `alwaysLoad: true` | 13: `mcp__kit__ask` among them |
| 2.1.346 | no mark, `ENABLE_TOOL_SEARCH=false` | 24, `mcp__kit__ask` among them |
| 2.1.353 | no mark | as 2.1.346 |

So the tool is not dropped silently (its name is in the prompt), but it is hidden from a
model that does not search, and `alwaysLoad` on the server brings it back.

Options weighed (long-term cost):

- A (taken): LADO marks every kit's MCP server in a Claude Code agent's `--mcp-config`
  `alwaysLoad`, as it marks its own. One line in `providers/claude.py`; no new kit field;
  the kit's tools reach the model as they did before 2.1.346. Cost: a kit with a large
  server spends that context up front, which its author chose by giving the agent the
  server.
- B: a per-server field in kit.yaml (load up front or deferred). Rejected for now: no kit
  needs the choice (AGENTS.md, only what is used), and a field once published stays.
  Option A leaves room for it later.
- C: `ENABLE_TOOL_SEARCH=false` in the agent's environment. Rejected: it switches the
  search off for the built-in tools and the repository's own `.mcp.json` servers too,
  which are the human's configuration, not LADO's.
- D: change nothing, document that the tools are found by search. Rejected: a weak model
  misses them, the reason LADO marks its own server.

Held against the design principles: neutral core (the change is inside
`providers/claude.py`; Codex, Kilo and OpenCode have no tool search of this kind and their
configs stay as they are); no silent drops (the kit's tools reach the model; where they
still cannot, a server that connects after the first turn starts, they stay named and
searchable, and docs/design/agents.md says so); one source of truth (the kit's `mcp:` stays
the only list). ROADMAP: no coming stage depends on deferred kit tools.

## What Changes

- `providers/claude.py` `launch_command`: every server of the agent's `--mcp-config`
  file gets `alwaysLoad: true`, the kit's as LADO's; the `timeout` stays LADO's alone. The
  comment says why, with the versions checked.
- The Elicitation smoke gives `tests/smoke/form_mcp.py` to the agent as a kit's MCP server
  instead of through the repository's `.mcp.json`, so it passes on 2.1.295 and on 2.1.346+
  through LADO's own config, and so proves end to end that a kit's tool reaches the model
  up front.
- Docs: docs/design/agents.md (the `alwaysLoad` paragraph: a kit's servers too, and what a
  late server means; the Elicitation row of the hook table), CHANGELOG.md (Fixed).

What the user sees: an agent of Claude Code 2.1.346 or later sees the tools of its kit's
MCP servers from the first turn, as on older versions, instead of having to find them by
search; a weak model no longer works as if the kit gave it no tools.

## Scope

- `src/lado/providers/claude.py` (`launch_command`).
- Tests: `tests/test_providers.py` (unit), `tests/smoke/test_hook_waits.py` (smoke).
- Docs: `docs/design/agents.md`, CHANGELOG.md.

## Out of scope

- The repository's own `.mcp.json` servers: the human's configuration; Claude Code loads
  them as it decides, and LADO does not rewrite that file.
- A kit's server that connects after the first turn starts: Claude Code defers its tools
  with `alwaysLoad` or without, and LADO cannot wait for a server that is not its own
  (the session-start hook waits for LADO's server only). Its tools stay named and found
  by search; documented, not changed.
- Raising the pinned Claude Code (`TESTED_VERSION`, `scripts/smoke_ci.py`, 2.1.295): only
  after a green live run on the new version, and the live tests are red for other reasons
  now; a task of its own after the 0.52.0 RC.
- A kit.yaml field for the choice (option B), `ENABLE_TOOL_SEARCH` (option C).
- Codex, Kilo, OpenCode: no change.

## Impact

- Version: patch (a fix; no CLI, MCP tool, kit field or schema change).
- Providers: Claude Code only; the others unchanged.
- Live tests: not needed; the smoke on the pinned version runs in CI, and the developer
  runs the changed smoke by hand on 2.1.346 or later.
- Specs: a new capability `kit-mcp-tools` with one requirement.
