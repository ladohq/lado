## 1. Baseline and the red tests

- [ ] 1.1 The hook's time on `main` before any change, median and p95 of 20 runs, both
  modes, on Linux in LADO's container (plan Task 1). Check: the numbers in the build report.
- [ ] 1.2 The gate's integration test (a turn end lost while the server was down is applied
  once it is back, a message sent meanwhile typed once, at most one notice) and the
  socket-made-again test, in `server` mode, run red on `main`'s code. Check: their red
  output in the build report; committed with `xfail(strict=True)`, removed by 5.3.

## 2. The entry's format and the writer

- [ ] 2.1 `lado/agent_queue.py`: the entry (D2), written whole and renamed, mode 600; the caps
  and the `dropped` count (D3); the strict parse (D11, without the token); the order of a
  batch. Check: `tests/test_agent_queue.py`, red first; `tests/test_lazy_imports.py` green.

## 3. The launch's folder and the client's queueing

- [ ] 3.1 `LADO_AGENT_API_QUEUE` in `server` mode only; the launch makes the folder (700) and
  removes the agent's earlier launches' folders (D1). Check: `tests/test_providers.py`,
  `tests/test_runtime.py`, red first.
- [ ] 3.2 The client queues the event, `/hook/done` and `/errors` after its budget on an
  unreachable server or no answer, never on a refusal or another 5xx; "not queued: no queue
  folder" without the variable (D4). Check: `tests/test_agent_client.py`, red first.

## 4. 503 `event not processed`

- [ ] 4.1 A database failure outside `hooks.handle`, or a failure of `prepare`, keeps no
  effect and no id, is journaled and answered 503 `event not processed`; an error inside
  `handle` keeps today's rule (D9). Check: `tests/test_hook_halves.py`,
  `tests/test_agent_socket.py`, `tests/test_agent_client.py`, red first.

## 5. The server reads, dates and applies

- [ ] 5.1 The reads at the server's start, before a live request of the launch and every 2 s
  in the socket watcher; the per-launch lock; an earlier launch's folder removed (D5).
  Check: `tests/test_agent_socket.py`.
- [ ] 5.2 Applying a batch: dated by its read (D7), each entry once through the live path's
  in-flight and stored ids, a queued event without an answer (D6), the token and launch
  checked and refused entries moved aside (D11), the third failed read moved aside; the
  `server_unreachable` notice with the lost count (D10). Check: `tests/test_agent_socket.py`,
  `tests/test_hook_halves.py`, `tests/test_agent_queue.py`, red first.
- [ ] 5.3 Remove 1.2's `xfail`. Check: both tests green in `server` mode.

## 6. The print by ids

- [ ] 6.1 `hand_over` returns the ids; the answer carries and keeps them; `hook_done`, live or
  queued, marks those ids printed or typed; a kept answer without ids falls back to `since`
  (D8). Check: `tests/test_hook_halves.py`, `tests/test_state.py`,
  `tests/test_agent_socket.py`, red first; the default mode's existing tests unchanged.

## 7. End to end

- [ ] 7.1 `tests/integration/test_server_outage.py`: a message typed during an outage
  confirmed from the queue; a print confirmed from the queue not typed again; a late turn
  end from the queue changes nothing; a full queue told in the notice; the default mode
  without a queue. Check: the file green in both modes (`-m integration`, and with
  `--agent-api server`).

## 8. Documents, measurement, regression

- [ ] 8.1 `docs/design/agent-api.md` (the queue's section, the client and the server as
  built), `docs/design/agents.md` (finding 2, the launch's variable),
  `docs/design/modules.md` and AGENTS.md's layout line (`agent_queue.py`), `docs/cli.md`
  (the event in `lado log`). Check: each true to the code; no epic numbering.
- [ ] 8.2 The hook's timing again on the branch. Check: default mode within 10 % of 1.1,
  `server` mode within 20 % (else a finding for the lead).
- [ ] 8.3 The regression run of the plan: `make lint`, `make test`, the changed integration
  files in both modes, `openspec validate agent-api-hook-queue --strict` and the trial
  archive; `ci-ok` green. Check: each command's result in the build report.
- [ ] 8.4 Live: `make test-live-local`, all four CLIs, in LADO's container. Check: the
  result and its cost in the build report.
- [ ] 8.5 The pull request's manual checklist run word for word on Linux in LADO's container
  before the review, both modes. Check: what ran and what it showed in the build report.
