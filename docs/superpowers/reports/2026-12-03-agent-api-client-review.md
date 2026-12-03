# LAD-353 agent-api-client: review report

Pull request #411 `feature/lad-353-agent-api-client` → `main`. Scale: full, review breadth
first. Head reviewed: `d42ed2d1`. The change builds the Agent API's client: a hook and
`lado mcp` reach `lado server` over its Unix socket behind `LADO_AGENT_API=server`
(HTTP/1.1 on the standard library, the address from `LADO_AGENT_API_ADDRESS`), with the
retry budgets per event class, `Lado-Event-Id`, `Lado-Age` and `Lado-Wait`; a light hook
entry (`lado.hook_entry`) that imports only `agent_client` and the standard library;
`POST /errors` and 503 while the server stops on the server's side; and Claude Code's
`SessionEnd` with an explicit 4 s timeout. The default stays `inprocess`.

## Rounds

1. Local, breadth, `origin/main...73e46a59` (the whole pull request): spec, security at
   the boundary, budgets, comments. F1, F2; F3 refuted.
2. Local, precision, `73e46a59..3d270f12`: F2 closed, F1 in part.
3. Local, precision, `3d270f12..29498d68`: F1 closed. External 1, Claude Code GitHub
   Action (13:50:22Z → 13:51:44Z): E1, E2, E3. Not read externally: `error_lines.py`,
   `mcp_stdio.py`, `hooks.py`, `cli.py`, tests and docs (read by local round 1).
4. Local, precision, `29498d68..d42ed2d1`: E1-E3 closed, the lead's defect closed, no
   findings. External 2 (14:16:04Z → 14:17:46Z): no findings, one observation (E4); read
   the whole code delta, not tests or docs.

External rounds used: 2 of 2. Result: converged.

## Findings

- F1 (important), fixed in `3d270f12` and `29498d68`: `POST /errors` queued the client's
  fields for the usage statistics unchecked, against `usage-telemetry`'s spec; the fields
  now must have the scrubbed form's shapes, else 400.
- E1 (important), fixed in `8229cbdf`: the `lado` field of `/errors` was not checked.
- E2 (important), fixed in `8229cbdf`: `where` took any prefix (`secret:ghp_…` passed) and
  `stack` had no bound; now only `hook:<event ≤ 40>`, `mcp:cache`, `mcp:stdio`, at most
  200 frames (`STACK_MAX`). Every event of the four CLIs fits the pattern.
- F2 (minor), fixed in `3d270f12`: a stale line in `telemetry.py`'s docstring.
- E3 (minor), fixed in `8229cbdf`: an attempt of the `lado mcp` front waited 10 s instead
  of the time left.
- The lead's defect, fixed in `d42ed2d1` (red first, 2 failed): a refused
  `LADO_AGENT_API` left the session's temporary folder; the starters now check it first.
- Declined: E4 (minor): `where` is tied to the providers' event names, so a future event
  with `-` or over 40 characters gets a loud 400 and a line in `hooks.log`.
- Refuted: F3 (Kilo and OpenCode without `--limit` losing the session start's answer: the
  MCP wait runs only with `hold_first_turn`, Claude Code, capped at 25 s).

Metrics: 4 local rounds, 2 external, 0 substitute; confirmed locally 2, externally 4;
refuted locally 1, externally 0; 0 findings in code changed by the developer's clean-up
(E2 grew from a pattern the reviewer proposed in round 2).

## Checks at `d42ed2d1`

- CI: 27/27 pass, `ci-ok` pass; the pull request `MERGEABLE`, `CLEAN`.
- `make lint`: green; `tests/test_agent_socket.py`, `test_agent_client.py`,
  `test_runtime.py`: 503 passed.
- `make test` (developer): 6673 passed, 14 skipped; `make test-js`: 39 passed;
  `tests/integration/test_agent_api_client.py`: 4 passed; `openspec validate` and the
  trial archive green.
- Flaky once: `tests/integration/test_session_loop.py::test_a_home_deleted_under_a_running_loop_is_not_made_again`
  (cell `integration (3.10, 3)`, `29498d68`, `Directory not empty` in `rmtree`), passed on
  a rerun.
- Manual check, both modes: the human's Mac with Claude Code, all 8 checklist points
  passed, hook time main 120 ms, default 108 ms, server 61 ms; Linux `lado-check` with
  Kilo and OpenCode, passed on `73e46a59` and again on `d42ed2d1`. Live: `make
  test-live-local` of all 4 CLIs passed, and Codex by hand in server mode.

## Not checked

- An identifier-shaped string (e.g. `ghp_ABC123` as a type or function name in a frame)
  still passes the shape check and may reach the usage statistics when sending is on;
  closing it fully means keeping client errors out of the statistics, a product decision
  left to the human.
- A retry after a cut answer may handle an event twice: event ids on the server are the
  next step.
- The `SessionEnd` smoke test runs in CI's smoke only.
