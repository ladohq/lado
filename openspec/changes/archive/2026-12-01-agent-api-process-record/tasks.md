## 1. The record

- [x] 1.1 Write `docs/design/agent-api.md` with the text of `design.md`, "The document",
  whole. Before committing, check each fact a row names against the code at the branch's
  base: `loop.take_lock`, `loop.ensure`, `loop.start`, `server/run.start_background`,
  `providers/base.temp_path` and `make_temp_dir`, `hooks.MCP_READY_TIMEOUT` (20 s), the
  image's command in `docker/Dockerfile`; a fact found untrue is fixed in the row and named
  in the build report (AC-1, AC-2). Check: every relative link of the file resolves
  (`docs/design/agents.md`, `docs/research/session-isolation-plan.md`,
  `docs/research/session-isolation-dev-plan.md`); `grep -nE 'docs/epics|\bS[0-9]+\b|M1-'
  docs/design/agent-api.md` finds nothing (AC-4).

## 2. The links

- [x] 2.1 `docs/design/agents.md`: after the intro paragraph, one sentence: the server half
  of the hook and of `lado mcp` moves into `lado server`, the client half reaches it from a
  light entry of its own, and the process model
  (the mandatory server, the Agent API's socket, the session loop) is
  [agent-api.md](agent-api.md). `docs/design/modules.md`: in the lines of `agent_client.py`
  and `agent_api.py`, "(their move into `lado server`: [agent-api.md](agent-api.md))" or
  the like in the file's style (AC-3). Check: the links resolve from `docs/design/`.

## 3. Checks

- [x] 3.1 `make lint` and `make test` green (`tests/test_agents_md.py` among them), tests
  reported as numbers; `openspec validate agent-api-process-record --strict`; CI `ci-ok`
  green on the pull request (AC-5). No manual check and no live run: documents only.
