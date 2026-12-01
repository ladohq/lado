## 1. The spec

- [ ] 1.1 Check each fact `design.md` "Context" names against the code at the branch's base
  (`Provider.hook_limit` of each provider, `agent_client.STARTUP_RESERVE` and
  `QUEUE_RESERVE`, `hooks.MCP_READY_TIMEOUT`, `runtime.RETRY_DELAYS` and `_plan`,
  `mcp_stdio.tool_set` and `cache_key`, `mcp_server.COMMAND_TOOLS`,
  `providers/base.state_path`); a fact found untrue is fixed in `design.md` and, where a
  requirement rests on it, in the spec delta, and named in the build report (AC-2). Check:
  `openspec validate agent-api-protocol --strict`.
- [ ] 1.2 Grep `openspec/specs/` for the spec's nouns (`token`, `queue`, `retype`, `typed
  again`, `tool set`, `cache`, `deadline`, `version`) and confirm every hit is either the
  one-process mode the Purpose names (agent-hook-halves, mcp-front-halves, agent-token) or
  agrees with the delta; a contradiction found is resolved in the delta and named in the
  build report (AC-3). Check: the trial archive of the settings' Checks, green, and
  `openspec validate --specs --strict` in its copy.

## 2. The documents

- [ ] 2.1 `docs/design/agent-api.md`: decision 6's status "the rule decided 2026-12-01; the
  mechanism in the protocol spec" becomes "decided 2026-12-01: a request per tool call
  (`openspec/specs/agent-api`)"; decision 11's "the deadlines open, in the protocol spec"
  becomes "the deadlines decided in `openspec/specs/agent-api`"; the intro's sentence on the
  protocol keeps pointing to the spec. No other row changes (AC-3). Check: every number the
  record and the spec both name is the same (20 s, the socket's path rule).
- [ ] 2.2 `docs/design/agents.md`, "Hook events by CLI": in the three async rows of Claude
  Code, the Limit cell says "none: async (the Agent API's client gives it a notification's
  2 s)"; in "Notes", one item: the protocol (`openspec/specs/agent-api`, "The protocol leans
  on no fact of a CLI nobody checked") relies on none of the rows' "not checked" facts, and
  names which must be checked before the server mode is the default (AC-2). Check:
  `uv run pytest -n0 tests/test_providers.py -k hook_event_table` green (the table's first
  three columns unchanged).
- [ ] 2.3 `grep -nE 'docs/epics|\bS[0-9]+\b|M1-'
  openspec/changes/agent-api-protocol/specs openspec/changes/agent-api-protocol/design.md
  docs/superpowers/specs/2026-12-01-agent-api-protocol-design.md
  docs/superpowers/plans/2026-12-01-agent-api-protocol.md` finds nothing (AC-4).

## 3. Checks

- [ ] 3.1 `make lint` and `make test` green (tests reported as numbers), `openspec validate
  agent-api-protocol --strict` and the trial archive green; `ci-ok` green on the pull
  request (AC-1, AC-5). No manual check and no live run: documents only.

## 4. After the merge

- [ ] 4.1 Close draft pull request #388 with a comment naming where its findings are now
  (`openspec/specs/agent-api/spec.md`, `docs/design/agent-api.md`, this change's pull
  request) and delete its branch `prototype/lad-339-agent-api` (AC-6). Done by the
  integrator after the merge, so it stays unchecked at the archive with this line. Check:
  `gh pr view 388 --json state` is `CLOSED`, `git ls-remote origin
  prototype/lad-339-agent-api` prints nothing.
