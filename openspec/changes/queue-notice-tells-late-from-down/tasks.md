## 1. The red tests

- [x] 1.1 The negative integration tests of D7 (1, 2, 3) on `main`'s code, and the
  regression (4) green on main. Check: the command and the red output in the build report
  and the pull request, or `xfail(strict=True)` committed first.

## 2. The fix

- [x] 2.1 The optional `cause` of an entry in `agent_queue` (D2). Check:
  `tests/test_agent_queue.py` (read, missing, a wrong value refused).
- [x] 2.2 `server_start.starting` and the client's `starting` (D3). Check: unit tests with
  a held lock, a kept-down server, a dead started pid, no LADO_HOME.
- [x] 2.3 The retry while a server is starting within the budget (D4). Check: unit tests of
  `_attempts` (a notification answered on its second attempt, its end at 2 s).
- [x] 2.4 The cause written by `_call_hook` and the `hooks.log` line's end (D1). Check: a
  unit test per row of D1's table.
- [x] 2.5 The notice counts `unreachable` and dropped entries only (D5). Check: unit tests
  of the reader's batches; the integration tests of 1.1 green.
- [x] 2.6 A `late` or `starting` entry that waited over a minute counts for the notice
  (D5, the human's condition at the design gate). Check: unit tests at 61 s and a fresh one.

## 3. Docs

- [x] 3.1 docs/design/agent-api.md (the queue's entry, the notice, the client's attempts),
  docs/cli.md (`server_unreachable`), docs/design/modules.md where it describes these
  modules, the docstrings, CHANGELOG.md under 0.52.0 Fixed. Check: `make lint`; each doc
  true to the code.

## 4. End to end

- [x] 4.1 `make test`, the changed integration files with `-m integration` in both modes,
  `openspec validate queue-notice-tells-late-from-down --strict` and the trial archive.
  Check: the numbers in the build report.
- [x] 4.2 The hook's timing: median of 20 successful runs against main in both modes
  (`LC_ALL=C`). Check: the numbers in the build report; over +10 % stops the build.
- [x] 4.3 The live run on four CLIs, OpenRouter's balance checked first, the cost reported;
  over $1 stops and asks. Check: the result and the cost in the build report; a CLI not
  run named with its reason.
- [x] 4.4 CI green (`ci-ok`).
- [ ] 4.5 (The developer's run in LADO's container done; `lado-check` and macOS are the
  lead's and the human's, still to come.) The manual checklist in the pull request from the start, run word for word by
  the developer in LADO's container on a real agent before the review; then on
  `lado-check` (Kilo, OpenCode), the checklist corrected, then the human on macOS (Claude
  Code, `--model haiku`, the CLI's version printed at the start, between passes and at the
  end). In `server` mode, each: the server slow past the hook's budget (its database
  locked, the same way on both systems) gives no "could not be reached" and the events
  arrive; the server stopped and started by a hook gives 0 queued events and 0 notices;
  nothing listening and no start possible gives the notice with its text; the `hooks.log`
  lines of the window printed and the notices counted from `lado log`
  (`server_unreachable`); `cat errors.jsonl` whole. The default mode as before. The UI's
  trial server on a port of its own. Check: the reports of both machines.
