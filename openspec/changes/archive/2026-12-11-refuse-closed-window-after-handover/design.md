## Decisions

**D1. The check is made in `_deliver`, where it finds its message handed over by someone
else.** After `hand_over` found nothing and the message reads `sent`, `_deliver` looks at the
recipient's window before it answers `sent`. `hand_over`, `sweep` and the hooks stay as they
are: the pass has its own handling, and only the sender's answer was wrong.

**D2. Only an unconfirmed message is checked.** `sent` means typed (or printed) and not yet
confirmed by the recipient's prompt-submit hook, so its window may have closed before it took
it. `delivered` and `read` mean the recipient took it: they answer `sent` without a tmux call.

**D3. "The window is closed" is the one rule of `_window_closed`: tmux lists the session's
windows without the recipient.** The helper is split so both places share it: the list part
(windows listed, the recipient missing) is asked here with no tmux error at hand; a
`TmuxMissing` or windows that cannot be listed tell nothing, and the answer stays `sent`, as
today. No second rule of what a closed window is.

**D4. The refusal is `WINDOW_CLOSED`, the message left as it is.** Same sentence, same 400 at
the server and the same tool error in both Agent API modes; the message stays `sent`, and the
window check stops the agent, drops it and tells the sender, as the sentence promises. No new
state, text or field.

**D5. A stopped session or a stopped agent keeps its own answer.** A stop drops the messages,
so a dropped message never reads `sent` and goes on to the existing `no running agent` / `CUT_OFF`
path; the window look is not reached.

**D6. Tests.** The race is one process's ordering, so the unit layer catches it: in
`tests/test_runtime.py` another hand-over takes the queue between the queueing and the
sender's `hand_over` (its typing failing as in a closed window), and the window list lacks the
recipient. The existing integration test `test_a_message_to_a_closed_window_is_refused_with_its_reason`
is the end-to-end check; a deterministic cross-process repro would need a hook into the pass's
timing that only a test uses, so the acceptance is that test 40 times in 40 in `server` mode at
`-n 8`, run by hand, plus CI green without reruns.
