## 1. Timings and the red tests

- [x] 1.1 Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only,
  median of 20: a start on demand (from `server_start.start` to the server answering), the
  turn-end hook and `list_agents` in `server` mode. Check: the numbers in the build report.
- [x] 1.2 The negative tests of D4, red on `main`'s code: the started server's parent is
  its starter; a server started by `lado mcp` dies with that process tree; a server killed
  2 s after its start comes back only after the throttle. Check: the command and red
  output in the build report and the pull request, or `xfail(strict=True)` committed first.

## 2. Detachment

- [x] 2.1 The launcher in `server_start` (`__main__`) and `start` through it; `Started`
  by pid (D1, D2). Check: `tests/test_server_start.py` (parent, pgid, sid; a launcher that
  fails is OSError; the server's argv and environment unchanged).
- [x] 2.2 `wait_ready` by pid; `agent_client`'s `started lado server (pid <n>)` with the
  server's pid; every caller of `Started.process` moved (D2). Check:
  `tests/test_server_ensure.py`, `tests/test_agent_client.py` (an ended start refused with
  the log's last line; a lost lock waited past).

## 3. The throttle

- [x] 3.1 The server removes `LADO_HOME/server-start` once it is up (D3). Check: unit test
  of the server's start (stamp gone after ready, kept after a failed start); the
  integration test of 1.2 green.

## 4. End to end

- [x] 4.1 Integration tests green in both modes (`-m integration` for the changed files;
  CI runs `make test-integration` and `AGENT_API=server`): the new ones of D4 and the
  existing start-on-demand, `start_session` and server-stop tests, the `start_session`
  scenario "A server the supervisor's lado mcp started" now asserting no ancestor.
  Check: the commands and counts in the build report.
- [x] 4.2 The smoke per CLI of D4 (`tests/smoke/`). Check: CI's smoke cells on the pull
  request, each provider named.
- [x] 4.3 Live: `make test-live-local` on the four CLIs (the change touches how hooks and
  `lado mcp` start the server); OpenRouter's balance checked first; Claude Code when the
  live token allows, otherwise the reason. Check: the build report, with the cost.
  (Claude Code: 11 passed, 2 skipped by the tests themselves on `main` too: with the live
  token its supervisor's `spawn_worker` and `start_session` are refused as not logged in.)

## 5. Docs and the record

- [x] 5.1 docs/design/agent-api.md, docs/cli.md, docs/design/modules.md, the docstrings
  (D5). Check: read against the code.
- [x] 5.2 BACKLOG.md: the two throttle entries removed; CHANGELOG.md: the line under
  0.52.0, Fixed. Check: the diff. (Also removed: "A server a `lado mcp` starts on demand
  is that `lado mcp`'s child", the detachment's own entry.)

## 6. Manual check

- [ ] 6.1 The checklist in the pull request from its first push, by the step's rules:
  two `server`-mode sessions, the server started by an agent of A, `lado stop` of A, the
  server alive with the same pid in `server.json` and B's long call finished;
  `ps -o ppid=,pgid=,sess= -p <pid>` (pid 1 or launchd); a server killed within 10 s of its
  start: the hook answered, no notice (or one when the hook only queued its event); the
  default mode as before; `cat errors.jsonl` whole; CLI versions at the start and the end.
  Run first on Linux (`lado-check`, Kilo and OpenCode), the checklist corrected, then by
  the human on macOS (Claude Code, `--model haiku`). Check: the reports in the pull request.
  Open: the checklist is in the pull request and was run word for word by the developer in
  LADO's container (Kilo); the lead's run on `lado-check` and the human's on macOS follow.
- [x] 6.2 `make lint`, `make test`, `openspec validate --specs --strict`; `ci-ok` green.
  Check: the build report.
