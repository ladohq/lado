# LAD-338 mcp-front-ends-with-input: review report

Pull request #393 `hotfix/lad-338-mcp-front-input-end` → `main`. Scale: hotfix, review
precision, widened to a broad pass in round 1: the diff rewrites the threads and locks of the
`lado mcp` front (`Front._read`, `_handle`, `_passes`), which every agent tool call goes
through. Head reviewed: `54575e07`. Cause: the front did not end when its client closed its
input; it waited for the SDK's load, a read or write of `lado.db`, or a tool call in progress.
On Linux, Kilo's exit brings SIGHUP and hid it; on macOS the end of the input is the only
signal, so a `lado mcp` outlived its agent. The front now ends with code 0 at the end of the
input in every state, after finishing a line to the client and a cache file it writes.

## Findings

| ID | Source | Finding | Verdict | Fate |
|---|---|---|---|---|
| F1 | external + spec | Unit tests did not tell an end by `die` from `run()` returning; two states passed on the old code | confirmed, important | fixed in `54575e07`: `_Client.how`, all five state tests assert `die`, all five fail on the old front |
| F2 | external + spec | "Finish the line and the cache file first" had no test | confirmed, important | fixed in `54575e07`: one test per lock; removing either lock fails exactly its test (checked by the reviewer) |
| F3 | local: comments | `docs/design/agents.md` pointed at a run artifact `probe-macos.md` not in the repository | confirmed, minor | fixed in `54575e07`: the probe described inline |
| F4 | local: comments | The PR description named CI on `c49fca3b` | confirmed, minor | fixed: names `54575e07`, run 46657778941 |
| F5 | external | `_journal` under `_cache_lock` would touch SQLite | refuted | `telemetry._journal` writes files only |
| F6 | external | A client that closes its input and then reads answers loses them | refuted as a defect | the approved option A and the spec's scenario |
| F7 | external | `die(0)` waits on a live client that does not read stdout; a timeout proposed | confirmed as behaviour, minor | declined: the spec requires the line finished; a timeout is a cure by time; the wait ends with the client (EPIPE) |
| F8 | external | The integration test "during the start" does not hold the SDK's load and passes on the old code | confirmed, minor | declined: the held load is covered by a unit test; the integration test proves `os._exit` ends the real process |

## Rounds

1. Local broad pass (spec, tests, silent failures, comments, general) over
   `3ef0399a..57f49cd2`, with the new tests run red against `origin/main`'s
   `src/lado/mcp_stdio.py` (unit: 3 failed; slowed call: 20.07 s). External 1, Claude Code
   GitHub Action: read `mcp_stdio.py` and the tests; docs, CHANGELOG and openspec read locally.
2. Local precision pass over `57f49cd2..54575e07`: no new finding. External rounds used: 1 of 1.

Metrics: 2 local rounds, 1 external; confirmed 2 local (F3, F4) and 4 external (F1, F2, F7,
F8); refuted 2 external (F5, F6).

## Checks

- On `57f49cd2`: front and lazy-import tests 39 passed; `test_mcp_start.py` with
  `-m integration` 7 passed; `make lint` green; openspec valid.
- On `54575e07`: `uv run pytest -n0 tests/test_mcp_stdio.py tests/test_lazy_imports.py`
  41 passed.
- CI run 46657778941 on `54575e07`: 27/27, `ci-ok` and `smoke macos-latest kilo` green.
- Flake outside the diff: `integration (3.10, 3)`,
  `tests/integration/test_session_loop.py::test_a_home_deleted_under_a_running_loop_is_not_made_again`
  (`FileNotFoundError: 'lado.db-shm'` in `rmtree`), green on rerun; a task for it is the
  human's decision.

## Residual risk

- The manual check after `lado stop` (AC-6: macOS by the human, Linux with Kilo by the
  supervisor) was not done before the archive (`tasks.md` 4.4).
- Live tests run locally only: Claude Code 6 passed, Kilo 5 passed on Kilo 7.8.40 (CI pins
  7.8.8); `live.yml` not run; Codex and OpenCode not run live.
- F7: `lado mcp` waits to end while a live client does not read its stdout.
- `src/lado/mcp_stdio.py` changed (every agent tool call); none of `providers/`, `hooks.py`,
  `mcp_server.py`, `runtime.py`, `agent_env.py`, `tests/live/` changed.
