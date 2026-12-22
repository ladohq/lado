Task: LAD-431

## Why

A message typed into a Codex agent in the fraction of a second after its turn's end is
lost: Codex never sends it to the model, LADO marks it `delivered`, and the agent stays
`busy` in LADO until a human types in its window. A silent drop (AGENTS.md, No silent
drops).

Symptom: main, run 50811748975, job `smoke macos-latest codex` (LAD-430, evidence in run
task/lad-430's artifact `evidence-lad-430.md`). From Codex's journal
(`sessions/**/rollout-*.jsonl`) and LADO's log:

- 13:37:59.379 the model's last message of turn `…c331` (`done`);
- 13:37:59 the Stop hook ran, LADO set the supervisor `idle`;
- 13:37:59.639 the next input was typed; Codex records it as a user message of the same
  turn `…c331`; its UserPromptSubmit hook ran, LADO set the agent `busy`;
- 13:37:59.642 Codex writes `task_complete` of turn `…c331`; no request with the input
  follows, no Stop ever comes; LADO shows `busy`, Codex its empty prompt.

Cause, confirmed: Codex 0.162.0 runs its `Stop` hook before it closes the turn
(`task_complete` in its journal comes after the hook's process exits). LADO's turn-end hook
makes the agent idle as soon as it runs (`hooks._idle`), so for the rest of the hook's life
and the moment after it LADO shows idle while Codex is still in its turn. A message handed
over in that window by `typed` (a sender's `send_message` to the idle agent, the session
loop's sweep, a requeue) joins the ending turn; Codex closes the turn anyway. Its
UserPromptSubmit still runs and confirms the line (`delivered`), and no Stop follows, so
nothing in LADO's rule for unconfirmed messages (`runtime._plan`) ever types it again.

A message pending when the Stop hook runs is not affected: it goes in the hook's output
(`hook_output`), which Codex takes as the next input. No such loss has been seen with
Claude Code, Kilo or OpenCode (the plugin of Kilo and OpenCode reports `session.idle` once
the session is idle); this change does not check by hand whether Claude Code holds input
typed while its Stop hook runs. They keep the default, and a CLI found to have the same
window later gets its own `turn_open` with no change above `providers/`.

Options weighed:

- A (taken): LADO types nothing into a Codex agent whose journal shows its latest turn
  still open: a provider fact behind `providers/` (`Provider.turn_open`, default never), one
  check on the one path that types a queue in (`runtime.hand_over`, channel `typed`). The
  message waits in the queue; the session loop's sweep (every 2 s) types it in once the
  journal shows the turn closed. A backstop types it in anyway once the agent's latest hook
  is older than `HOOK_OUTPUT_WAIT` (75 s, the Stop hook's limit and 15 s), with one line in
  `hooks.log`. Long-term cost: one provider method of ~40 lines over the journal Codex
  already gives LADO (`failed_turn` reads it), one check in `hand_over`; a Codex version that
  closes its turn before the hook makes the check always pass; a change of the journal's
  format turns into a delay of at most 75 s with a log line, never a loss.
- B: detect the swallowed input afterwards (a busy Codex agent whose journal closed the turn
  that holds the typed line, with no request after it) and type it again. Rejected: a new
  transition of a message from `delivered` back to the queue, the agent shown `busy` for
  seconds, more journal parsing (which user line is which message) and more risk on the
  delivery path of every message.
- C: a fixed pause after a Codex agent's turn-end hook before anything is typed. Rejected:
  it narrows the window and does not close it; the hook's life is not bounded by the pause,
  and a loaded machine (CI on macOS) still loses the message.

## What Changes

- `providers/base.py`: `Provider.turn_open(agent) -> bool`, whether the agent's CLI still
  holds its latest turn open though its turn-end hook ran; False by default.
- `providers/codex.py`: `CodexProvider.turn_open` reads the agent's newest journal backwards
  from its end to its last turn event: True when it is `task_started` (no `task_complete` or
  `turn_aborted` after it); False with no journal, no turn event in it, or any error reading
  it.
- `runtime.hand_over`: for channel `typed`, when the recipient's provider says its turn is
  open and its latest hook (`seen_at`) is younger than `HOOK_OUTPUT_WAIT`, it takes nothing
  (a hook's `become` still sets the status); past that it hands over anyway and writes one
  line to `hooks.log`. The session loop's sweep types the queue in on its next pass.
- Tests: unit tests of `turn_open` (`tests/test_codex.py`) and of the check in `hand_over`
  (`tests/test_runtime*`); an integration test with "fake-codex" (red first): an idle agent
  whose journal shows the turn open gets nothing typed until the test writes
  `task_complete`, then gets the message once.
- Docs: `docs/design/agents.md` (the hand-over: an open Codex turn holds a typed hand-over;
  Hook events by CLI, Codex: the Stop hook runs before `task_complete`),
  `docs/design/modules.md` if its `providers/codex.py` line names the journal's uses,
  CHANGELOG.md (Fixed).

What the user sees: a message to a Codex agent that arrives just as the agent ends its turn
reaches the agent up to 2 s later and is answered, instead of being lost with the agent
stuck "busy".

## Scope

- `src/lado/providers/base.py`, `src/lado/providers/codex.py`, `src/lado/runtime.py`
  (`hand_over`).
- Tests: `tests/test_codex.py`, the unit test of `hand_over`,
  `tests/integration/fake_provider.py` ("fake-codex" takes `turn_open` from Codex's code),
  a new integration test file or one in `tests/integration/test_codex_model_server.py`'s
  neighbourhood.
- Docs: `docs/design/agents.md`, `docs/design/modules.md`, CHANGELOG.md.

## Out of scope

- LAD-430's smoke test, which waits for the journal's `task_complete` itself: fixed in that
  task.
- The human typing straight into a Codex agent's terminal in the same window: LADO does not
  type that; Codex's own behaviour.
- Retyping a message already swallowed (option B): with A nothing is typed into an open
  turn, so nothing is swallowed.
- The other providers: no loss seen (see Why); they keep the default and their path does
  not change.
- Reporting the order of the hook and `task_complete` to Codex upstream: not LADO's change;
  the fix holds whichever order a later Codex picks.
- A `typed` retype into a busy agent by `runtime._plan` (no hook since the paste): it does
  not go through `hand_over` and never meets an open turn after a Stop (the agent is busy
  only after a prompt hook or LADO's own typing).

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change); goes under 0.52.0's Fixed
  before the RC (the human's decision).
- Providers: Codex only; Claude Code, Kilo and OpenCode keep the default (`turn_open`
  False) and the same path.
- Risk to delivery: a Codex agent's typed hand-over may wait up to one loop pass (2 s) after
  its turn's end; a misread journal delays by at most 75 s with a log line; nothing is
  dropped.
- Live tests: the reviewer may ask for `make test-live` on Codex (a change of `providers/`
  and `runtime.py`); the smoke of LAD-430 covers the window on CI.
- Specs: `codex-agent-turns` gets a requirement; `turn-end-hand-over`'s sender requirement
  names the exception.
