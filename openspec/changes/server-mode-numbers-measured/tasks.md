## 1. The first measurements and the red tests

- [x] 1.1 The server's answer to a launch's first requests after a cold start (D3): 20
  starts in LADO's container, `server` mode, Kilo and the fake agent; the slow part named
  (SDK load, the agent's SDK server's build, or other). Check: the table in the build
  report; a cause that needs more than a moved load stops the build (ask the human).
- [x] 1.2 The numbers of D2 in LADO's container (median and slowest of 20 successful
  runs). Check: the table in the build report; a change of more than twice stops the build
  (ask the lead).
- [x] 1.3 The negative tests, red on `main`'s code: the server has loaded the SDK before
  it serves; each number the measurement changes pinned at its new value. Check: the
  command and red output in the build report and the pull request, or `xfail(strict=True)`
  committed first.

## 2. The fix and the numbers

- [x] 2.1 The false notice's cause removed as D3 decides (for the SDK: loaded in
  `server/run.serve` before it serves). Check: the unit test of 1.3 green; the server's
  start time before and after in the build report.
- [x] 2.2 Each changed number in its constant, `docs/design/agent-api.md` and a MODIFIED
  requirement of this change's delta (copied whole), with its unit test (D2). Check:
  `openspec validate server-mode-numbers-measured --strict`; the unit tests.
  No number changed: each kept by D2's rule, so no constant, requirement or unit test of a number changed.
- [x] 2.3 The integration test: a session started in `server` mode on a cold server gets
  no `server_unreachable` and an empty queue (the delta's "A session started with a running
  server"). Check: `uv run pytest -m integration -n auto <file>` and the same with
  `AGENT_API=server`.
  The test passes on `main`'s code too in LADO's container: there the answer is fast with or without the early load; the slowdown it guards against is measured, not raced, in 1.1.

## 3. The hook table

- [x] 3.1 `hook_waits` on the installed CLIs (Claude Code 2.1.295, Codex 0.162.0, Kilo
  7.8.40, OpenCode 1.18.35) in LADO's container (D4). Check: its output in the build
  report; each row's version and date updated, a changed behaviour named.
  Claude Code on macOS: the human's run of the checklist (step 7).
- [x] 3.2 Kilo's and OpenCode's `chat.message` past 15 s: the handler sleeping 180 s, by
  hand (D4). Check: the row has no "not checked"; the times in the build report.
- [x] 3.3 A late turn's end caused by hand on Claude Code and on Kilo or OpenCode (D5).
  Check: `hooks.log`'s late line and the agent's status in the build report; the table's
  Notes say how it was caused.
  Deviation: the smoke's slow hook sleeps before LADO's hook marks its start, so it cannot make an end late; the late end was made by holding LADO's database for 1.5 s while the turn ended and the next prompt was typed (Kilo, OpenCode), and for Claude Code by also stopping the `StopFailure` hook's process until the next prompt's hook ran.

## 4. The decision measurements

- [x] 4.1 CPU at rest (0, 1, 5 sessions), a simple tool call in both modes, `list_models`,
  `spawn_worker`'s model check and extra time, `flow_start` and Finish in the UI,
  `start_session`, the retype after a killed server (D6). Check: each with its earlier
  figure and a decision in the build report; a proposed task asked with `ask_human`, made
  only on the human's yes.
  In LADO's container, medians of 20: the CPU at rest, a simple call in both modes, `list_models`, `spawn_worker`'s extra time, `flow_start` and `start_session` in both modes, the UI's Finish, each CLI's model check (its list of models), the retype of a message never confirmed (75.2 s); the retype after a kill during a call with Kilo by the manual checklist (step 7, three rounds at a git hook's mark). In the container all accepted. On `lado-check` by the lead's checklist run (steps 2 to 4 and 7): the model check and `lado server`'s start accepted; the CPU at rest with 1 and 5 sessions, `list_agents` and `list_models` (median 7.9 s, past the design's 5 s) past the rule: the human's answer, tasks LAD-399 (a cache of `list_models`) and LAD-400 (the CPU at rest), `list_agents` accepted. On macOS by the human's checklist run: the CPU at rest past the rule too (LAD-400), the rest within.
- [x] 4.2 The default mode against `main`: a hook and a simple call, median of 20. Check:
  within 10 % or the build stops for the human.

## 5. Docs, checks and the manual runs

- [x] 5.1 `docs/design/agents.md` (the hook table, its Notes) and
  `docs/design/agent-api.md` (the numbers with their measurement); CHANGELOG's `### Fixed`
  line under `## 0.52.0 (unreleased)` (D8). Check: the diff; no step numbers or epic paths
  in them.
- [x] 5.2 `make lint`, `make test`, the changed integration files in both modes, the trial
  archive. Check: the outputs in the build report; CI's `ci-ok` green.
  `ci-ok` green on head 7f60dc55 (33 checks passed).
- [x] 5.3 Live (`make test-live-local`, 4 CLIs) when a number of the hooks or a timeout
  changed, after the OpenRouter balance is checked. Check: the result and cost in the build
  report, or why it was not needed.
  Not needed: no number of the hooks and no timeout changed.
- [x] 5.4 The manual checklist in the pull request from its first push, run word for word
  by the developer in LADO's container on a real agent, then by the lead on `lado-check`
  (Kilo, OpenCode), fixed, then by the human on macOS (Claude Code, with `hook_waits` for
  Claude Code). Check: the outputs in the pull request; `cat errors.jsonl` whole each time.
  Run by the developer in LADO's container on Kilo, by the lead on `lado-check` (Kilo 7.8.40, OpenCode 1.19.6; four fixes of the checklist), by the human on macOS (Claude Code 2.1.345; three fixes of the checklist). Step 8's Elicitation test failed on Claude Code 2.1.346, which the CLI updated itself to: it fails the same on `main` and passes on 2.1.295, so a change of the CLI, reported to the lead.
