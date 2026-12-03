## 1. The folder check

- [x] 1.1 `providers/base.own_folder` (D4) with its tests in `tests/test_temp_dirs.py`;
  `make_temp_dir` calls it. Check: `uv run pytest -n0 tests/test_temp_dirs.py`, the new
  tests red first, all green after.

## 2. The entry

- [x] 2.1 `server/agent_socket.py`: `socket_path`, `Entry` (open, ours, replace, close) with
  a 404-only handler; `agent_client.API_VERSION = 1` (D2, D3, D6, D8). Check: the path and
  socket tests of plan Task 2 in `tests/test_agent_socket.py`, red first.
- [x] 2.2 The request checks in the order of D9, the four routes of D11, errors and logs of
  D12, the read timeout of D13. Check: plan Task 3's tests, red first.
- [x] 2.3 No connection holds up another: a half-sent request, a waiting call, the read
  timeout (plan Task 4). Check: the three tests; a test that needs a shared lock to pass
  stops the build with a finding for the lead.
- [x] 2.4 The periodic check `check` / `watch` (D7). Check: plan Task 5's tests, red first.

## 3. The server

- [x] 3.1 `run.serve` opens the entry before the UI's port, writes `agent_api` to
  `server.json`, runs `watch`, closes the entry at its end; the refused start's text (D5,
  D14). Check: the integration tests of plan Task 6 in
  `tests/integration/test_server_process.py` (run red first, `-m integration`), the unit
  test of the refused start.
- [ ] 3.2 The start's time: median of 5 on main and on the branch, in the build report;
  more than 200 ms slower stops the build. Check: the numbers.

## 4. Documents

- [ ] 4.1 `docs/design/agent-api.md`, `docs/design/ui.md` ("Server"),
  `docs/design/modules.md`, AGENTS.md's Layout, `docs/cli.md` (`lado server`), and
  `docs/install.md` only if it lists LADO's files in `/tmp`. Check: read them;
  `tests/test_agents_md.py` green.
- [ ] 4.2 CHANGELOG.md: the approved line under `## 0.51.0 (unreleased)`. Check: read it.

## 5. Checks

- [ ] 5.1 `make lint`, `make test`, the changed integration files with `-m integration -n
  auto`, `openspec validate agent-api-entry --strict`, the trial archive. Check: exit
  statuses read from logs.
- [ ] 5.2 The pull request with the manual checklist (plan, "The pull request's manual
  check"); `ci-ok` green. Check: `gh pr checks`.
