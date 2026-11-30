# LAD-332 mcp-front-server-half: review report

Pull request #381 `feature/lad-332-mcp-front-server-half` → `main`. Scale: full, local
pass at breadth. Head reviewed: `8f56aae7`. `lado mcp`'s front (`mcp_stdio.py`) no longer
imports `lado.state`: its token check, the agent's tool set and `mcp_ready` go through
`agent_client` → `agent_api`, each of which checks the agent token before any read of
state; the MCP SDK sits behind one backend interface (`McpBackend.open(token)`, the
in-thread SDK its only implementation); `lado_home.py` holds LADO_HOME's path and its 700
rule. The agent's and the user's texts, `lado mcp`'s argv and environment are unchanged;
no CHANGELOG line (an invisible change, patch).

## Rounds

1. Local, breadth (spec, tests, silent failures, comments, types, general, AGENTS.md's
   architecture), `origin/main (bf4d0bd1)..8f56aae7`, and the diff read by hand.

External 1, Claude Code GitHub Action (request 16:44:10Z, "Claude finished" 16:45:17Z),
no blocker: the whole Python diff of `src/` read; docs, openspec and tests not read
externally (read locally). Its items are answered on the pull request.

External rounds used: 1 of 2.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | `lado mcp` runs as `python -m lado.mcp_stdio` and `agent_api` imports `lado.mcp_stdio` for `tool_set`, so the module runs twice at start | minor | declined: the module is pure standard library with no shared state; its cost is inside the measured +3 ms; it goes when `tool_set` moves with a remote server half |
| F2 | A `Refused` in `Front._prepare` is journaled as `mcp:cache` too | minor | declined: needs the key file to vanish between `main`'s check and `_prepare` in one process; the refusal is still logged once as `mcp:token`, as the spec asks |
| F3 | `_write` closes the read end only at EOF, where `with sdk:` closed it on an error too | minor | declined: any error there goes through `_guarded` to `die(1)`; the process ends, nothing leaks |
| F4 | Add `close` to `McpStream` for future backends | — | declined: one backend; "Only what is used" |
| F5 | `read_cache` no longer makes `LADO_HOME` | — | refuted: a read needs no folder; `write_cache` still makes it 700 (`lado_home.made()`) |
| F6 | "The front does not load state" is imprecise: the process still loads `state` | — | refuted: the spec and docstring promise only that importing `lado.mcp_stdio` does not; the process loads it through the server half by design (docs/design/agents.md) |

Found on the way: nothing.

## Checks

`make lint` green; `make test` 6483 passed, 14 skipped; integration `test_mcp_start.py`
and `test_mid_turn_messages.py` 6 passed; `openspec validate mcp-front-server-half
--strict` valid, `validate --specs --strict` 97 passed, the trial archive 98 passed; CI
on `8f56aae7` 27 of 27 green including `ci-ok` and the smoke. `tests/test_lazy_imports.py`
(the front does not load `lado.state`) was seen red first. The first `tools/list`, median
of 20 runs: +3 ms against a 30 ms ceiling (from the pull request, not rerun by the
reviewer). By the developer, not rerun by the reviewer: `make test-live-local` on
`3c4e8fe4` green for all four CLIs (the head only adds a check of `tasks.md`).

The manual check of AC-8 (task 6.4) passed on both machines on `8f56aae7`: on macOS by the
human with Claude Code (update under a live session with the same `lado mcp` processes
serving the calls, restart, the way back to 0.49.0, no `agent token refused`, no
traceback, the machine cleaned), and on Linux by the supervisor with Kilo on OpenRouter.
The `no agent token` line of an agent launched by the release appears at its first hook
event after the update, not only at `lado stop`: the documented behaviour of the hook's
halves; only the checklist's wording was imprecise.

## Not checked

- The change touches `lado mcp`'s process (`mcp_stdio.py`, `agent_api.py`), which every
  agent starts; `providers/`, `hooks.py`, `mcp_server.py`, `runtime.py`, `agent_env.py`
  and `tests/live/` are not touched. The live run is the developer's.
- Full `make check` and `make test-integration` ran in CI only.
- `lado update` installs from PyPI only, so it stays an open check until the release
  candidate.
