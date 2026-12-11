## 1. The refusal

- [ ] 1.1 `tests/test_runtime.py` (unit, written first, red): w1 idle, its window gone
  (`_window_closed`), and another hand-over (`runtime.hand_over` in a wrapper, the pass's)
  takes the queue between the queueing and the sender's own `hand_over`: `send_message` from
  the supervisor and `write_as_human` to w1 raise `LadoError` with `agent_helpers.window_closed("w1")`;
  the message stays `sent`, not dropped, and w1 is not stopped.
- [ ] 1.2 `src/lado/runtime.py`: split `_window_closed` so its list part is asked without a
  tmux error (design.md D3); in `_deliver`, a message found `sent` by someone else with the
  recipient's window missing raises `WINDOW_CLOSED` (D1, D2, D4). Update `_deliver`'s
  docstring and the "Someone else may have handed it over" comment.
- [ ] 1.3 `tests/test_runtime.py` (unit): the same race with w1's window listed answers
  `sent`; with `tmux.list_windows` raising `TmuxError`, and with `TmuxMissing`, answers `sent`;
  with the message already `delivered` answers `sent` and `tmux.list_windows` is not called; a
  w1 stopped in between keeps `no running agent` (D5).

## 2. End to end and the regression run

- [ ] 2.1 By hand, not committed: `tests/integration/test_mcp_tool_calls.py::test_a_message_to_a_closed_window_is_refused_with_its_reason`
  with `--agent-api server` 40 times under `-n 8` (`-m integration`; e.g. the node id 40 times
  with `--keep-duplicates`, or a loop of runs with the file alongside for load), on main first
  (red: it fails at least once), then on the branch: 40 of 40 pass. The exact command and both counts go into the build report.
- [ ] 2.2 The regression run: `make lint`, `make test`,
  `uv run pytest -m integration -n auto tests/integration/test_mcp_tool_calls.py tests/integration/test_human_messages.py`,
  `openspec validate refuse-closed-window-after-handover --strict` and the trial archive of
  `.lado/sdlc.md`, Checks.
- [ ] 2.3 The pull request's CI green on its first attempt, no rerun of the integration jobs.

## 3. Documents

- [ ] 3.1 `docs/design/agents.md`, where messages are delivered: the sender's reply `sent`
  for a message handed over in between becomes the refusal when that message is unconfirmed
  and the recipient's window is gone.
- [ ] 3.2 CHANGELOG.md, `## 0.52.0 (unreleased)`, `### Fixed`: one item, e.g. **A message to
  a closed window is always refused.** It no longer answers "sent" now and then, when LADO's
  background pass took the message first.
