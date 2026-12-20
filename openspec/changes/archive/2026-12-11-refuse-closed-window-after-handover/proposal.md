Task: LAD-386

## Why

`tests/integration/test_mcp_tool_calls.py::test_a_message_to_a_closed_window_is_refused_with_its_reason`
fails now and then in `server` mode: after `kill-window` of the supervisor, w1's `send_message`
to it answers `sent`, not the refusal. Seen in CI on PR #435 (run 48498885604, "integration
(3.10, server, 2)"); reproduced 3-4 times in 40 at `-n 8` (LAD-387's developer).

Cause: a sender queues the message and commits, then takes the queue of an idle recipient
itself (`runtime._deliver` → `hand_over`), and a failure of that typing is refused with
`WINDOW_CLOSED`. The session's pass (`runtime.sweep`; in `server` mode run by `lado server`,
in the default mode by `lado loop`) can take the queue of the idle recipient between the two.
Its typing then fails in the pass, and the sender's own `hand_over` finds nothing; `_deliver`
sees the message `sent` ("Someone else may have handed it over") and answers `sent`, though
nothing reached the closed window. Later the window check stops the recipient and its
dropped messages are reported as not delivered, so the sender learns it late. The race is
there in both modes; `server` mode only meets it more often. It also hits the human's
messages from the UI, which take the same `_deliver`.

Options weighed:

- A (taken): when `_deliver` finds its message handed over by someone else and not confirmed
  by the recipient, it asks tmux whether the recipient's window is there, and refuses with
  `WINDOW_CLOSED` when it is not. The sender always gets the truth; one tmux call, only on this
  rare path; the message is left to the window check as the refusal promises. Same for every
  provider and both modes.
- B: the test waits until LADO marks the supervisor stopped, or accepts `sent` followed by the
  "not delivered" notice. No product change, but the product keeps answering `sent` for a
  message that reached no window; the next test or user meets it again.
- C: the pass leaves the queue of an agent whose window is gone. It would need a window look
  on every pass for every idle agent (the window check's job, which waits two looks on
  purpose), and the sender's answer would still depend on timing.

## What Changes

- A message to an agent whose window is closed is refused with the same sentence also when
  the session's pass took it from the queue before the sender could type it, as long as the
  recipient has not confirmed it. Holds for an agent's `send_message`, the human's message from
  the UI and every other sender through `_deliver`, in both Agent API modes.
- A message handed over by someone else whose recipient's window is there, or whose windows
  cannot be listed, still answers `sent`, as today.

## Scope

In: `src/lado/runtime.py`, `tests/test_runtime.py`, `docs/design/agents.md`, CHANGELOG.md.
No API model, schema, provider or `web/` change.

## Out of scope

- The pass's typing into the closed window and its journal line: the BACKLOG entry "The
  session loop journals a message typed again into a closed window" stays its own fix; this
  change only makes the sender's answer true.
- Dropping or failing the message at the refusal: the window check stops the agent and tells
  the sender, as the refusal's sentence promises; doing it here would make a second path.
- Changing the test to accept `sent` (option B): the product's answer is what is wrong.

## Impact

Patch-level fix: a line under `### Fixed` of `## 0.52.0 (unreleased)`. Nothing below
`runtime.py` knows a provider. One extra `tmux list-windows` only when another process handed
the message over and the recipient has not confirmed it.
