# LAD-351 agent-api-entry: review report

Pull request #409 `feature/lad-351-agent-api-entry` → `main`. Scale: full, review breadth
first. Head reviewed: `0555890c` (the later `1181d04e` only reverts its `BACKLOG.md`
entry). The change gives `lado server` its own Agent API entry: a Unix socket
`/tmp/lado-<uid>/api-<h>.sock` (600, folder 700, path in `server.json`), a thread per
connection with no lock shared across sessions, version and bearer-token checks before any
read of `lado.db`, a body limit and strict parsing, and four routes over today's
`agent_api`. The server refuses to start on a `/tmp/lado-<uid>` that is a link, a file or
another user's folder (`providers/base.own_folder`, shared with the agents' temp folders),
and recreates a deleted socket within seconds. No client uses the socket yet.

## Rounds

1. Local, breadth, `17a99f07..01a9621a` (the whole pull request): spec, tests, silent
   failures, comments, types, general, architecture against AGENTS.md. External 1,
   Claude Code GitHub Action (request 09:31:08Z, answer 09:32:46Z), read all of `src/`.
   Plus the lead's manual check on Linux. 1 important, 7 minor, 2 refuted.
2. Local, precision, `01a9621a..0555890c`: every fix checked against code and tests, no new
   findings. External 2, Claude Code GitHub Action: read the whole delta of code and tests
   (not `BACKLOG.md`). 0 blocker, 0 important, 4 minor, all declined.

External rounds used: 2 of 2. Result: converged.

## Findings

- E1 (important), fixed in `6bdb5fb8`: reading the launch (`state.get_agent`) was outside
  the 500 guard; a database error left the connection without an answer, with a traceback
  and no journal entry. Now answered 500 and journaled, with a test.
- F1 (minor), fixed in `6bdb5fb8`: deeply nested JSON raised `RecursionError` with no
  answer; now 400 `body: not JSON`.
- F2 (minor), fixed in `6bdb5fb8`: a client gone during its call left a `BrokenPipeError`
  traceback in `server.log`; now closed quietly.
- E2 (minor), fixed in `6bdb5fb8`: numbers of thousands of digits in `Lado-Api-Version`,
  `Content-Length` and `Lado-Age`; now bounded in digits (413 for the length).
- E3 (minor), fixed in `6bdb5fb8`: `request_queue_size` raised from 5 to 128.
- C1 (minor), fixed in the pull request's description: the checklist's clean-up step did
  not remove the trial session's folder before `rmdir /tmp/lado-<uid>`.
- Declined (minor): E4 (`close` racing `replace`, a temporary socket left by a kill between
  bind and rename; the next start replaces it), E5 (no test of `replace` during a request),
  F3 (the integration "reads nothing" test proves no write; no read is proved by the unit
  fixture), E6 (retries with an old token fill the error journal; the client's step),
  N1 (leading zeros counted as digits), N2 (no catch-all in `handle_one_request`),
  N3 (a possible ECONNRESET in the 413 case of a test, not reproduced), N4 (a test comment).
- Refuted: E7 (the `socket_path` docstring is right about the returned path), C2 (405 on
  the UI port is the UI's own answer, as the spec requires).
- Found on the way: the flaky Codex smoke test of a hook killed at its limit (LAD-350's
  test, not touched here); tracked as LAD-352 with a pull request of its own.

Metrics: 2 local rounds, 2 external, 0 substitute; confirmed locally 3, externally 11,
by the manual check 1; refuted externally 1, by the manual check 1; 0 findings in code
changed by the developer's clean-up.

## Checks at `0555890c`

- `make lint`: exit 0
- `uv run pytest -n auto tests/test_agent_socket.py tests/test_temp_dirs.py`: 128 passed
- `test_a_client_gone_during_its_call_leaves_no_trace` alone, `-n0`: 3 of 3 green
- `uv run pytest -m integration -n auto tests/integration/test_server_process.py`: 15 passed
- `openspec validate agent-api-entry --strict`: valid; trial archive: 99 passed
- CI: 27/27 pass, `ci-ok` pass
- `make test` (developer): 6595 passed, 14 skipped

## Not checked

- The manual check on macOS: the human, by the pull request's checklist.
- Another user's folder on Linux live (no sudo on the check host); covered by unit tests.
- No live run, by the brief; `src/lado/providers/base.py` changed (`own_folder`,
  `UnsafeTempDir.kind`) without changing how LADO talks to the agent CLIs.
