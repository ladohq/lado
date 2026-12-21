Task: LAD-428

## Why

`tests/integration/test_agents.py::test_a_message_sent_while_the_supervisor_starts_is_delivered`
failed once on main (CI run 50778568301, integration 3.13 inprocess 1) at
`assert reply.startswith("queued; supervisor is starting")`: the reply was `sent`. A rerun
passed.

Cause, checked against the code: a test race; the reply is true in every order. The test
starts the session (`runtime.start_session`, which returns with the supervisor `starting`),
checks the status, then sends. Nothing holds the fake agent meanwhile: it launches in its
own process and runs its session-start hook whenever it gets there. Two orders give `sent`:

1. The hook runs before `send_message` queues the message: the supervisor is already idle,
   and `runtime._deliver` types the message in itself (`hand_over` → `sent`).
2. The hook runs after the queueing and before `_deliver` reads the message back: the hook
   takes the queue as the agent's first input, the message is no longer pending, and
   `_deliver` says `sent` (the "someone else may have handed it over" branch).

In both the message did reach the supervisor, as the test's later checks (delivered, in its
inputs) confirm on the same failed run; only the test's premise "the supervisor is still
starting when the message is sent" did not hold. So the sender was not misinformed: `sent`
says the message went in, `queued; … is starting` says it waits, and each is what happened.
The status check before the send can race the same way (only by luck it passed).

### Options weighed

- A (taken): hold the fake agent's session start with its existing switch
  `FAKE_AGENT_START_HOLD` (a file whose existence lets the hook run), as the tests of
  `test_session_loop.py` already do for a worker that must stay `starting`. The test sends
  while the supervisor is held `starting` for certain, checks the reply
  `queued; supervisor is starting`, then creates the file and waits, bounded, for the
  delivery as now. Long-term cost: none; no blind wait, the order is made, not hoped for;
  the test keeps covering what it is named for (a message to a starting agent goes in with
  its session-start hook).
- B: accept either reply (`sent` or `queued; …`). Weakens the test: in the `sent` order it
  no longer checks the session-start delivery it is named for. Long-term cost: a test that
  passes without testing its subject.
- C: a product change so the reply is decided under one lock with the hook. No user-visible
  defect to fix (each reply is true), and a wider diff in `runtime.py`/`hooks.py`, which
  reviewers treat as risky. Long-term cost: complexity for no behaviour gain.

## What Changes

- `test_a_message_sent_while_the_supervisor_starts_is_delivered`: sets
  `FAKE_AGENT_START_HOLD` to a file under the test's `tmp_path` before the start, sends
  while it is missing, asserts the status `starting` and the reply
  `queued; supervisor is starting`, then creates the file; the waits for the delivery, the
  inputs, idle and the tmux session stay as they are. Its docstring says why it holds.
- Patch-level only, and not a release item of its own: a test only, users see nothing, so
  no CHANGELOG.md line, no API, schema, MCP, CLI or UI change.

## Scope

- `tests/integration/test_agents.py` (this one test), and `BACKLOG.md` for findings on the
  way.

## Out of scope

- Any change in `src/` (Option C): both replies are true; the product is not at fault. If
  the build finds the held test getting `sent`, it stops and says so: that would be a
  product defect and a task of its own.
- Accepting either reply (Option B), longer timeouts, retries inside pytest.
- `FAKE_AGENT_START_KEEPS`: not needed; nothing is typed into a `starting` agent's window,
  so the flush on release loses nothing.
- Other tests with the same premise: checked; `test_session_loop.py`'s `starting` checks
  already hold the start, and `test_agents.py`'s forged-token test asserts `starting` after
  a hook that is refused, so nothing moves it.

## Acceptance criteria

- AC-1: the test holds the supervisor's session start with `FAKE_AGENT_START_HOLD`, sends
  while held, asserts `starting` and the reply `queued; supervisor is starting`, releases,
  and waits, bounded, for the delivery; no sleep added.
- AC-2: a probe (temporary, uncommitted) between `start_session` and `send_message` makes
  the old test fail at the reply with `sent` (a wait until the supervisor is idle), and the
  new one still pass (a pause of 2 s, during which the held supervisor stays `starting`),
  in both agent-API modes.
- AC-3: 20 runs of the test in each mode (`--agent-api inprocess`, `--agent-api server`,
  marker `integration`) under CPU load, all green; the build report gives the counts and
  the load.
- AC-4: `make lint`, `make test`, the changed integration file with `-m integration`, and
  CI (`ci-ok`) green; the pull request's description gives the cause as in Why.

## Impact

- One test file; `BACKLOG.md` for findings on the way.
- Version: none of its own (patch level; test only).
- Providers: none; the fake agent only.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.
