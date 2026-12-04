Task: LAD-372

## Why

Two delivery rules of the spec keep a message from reaching an agent twice or forever, and
neither is built (`openspec/specs/agent-api`: "The server holds back retyping after its own
start", "An agent whose hooks are refused gets no message typed again"). What they cost
today:

- **A message typed again after an outage.** LADO types a message into an agent's window
  and waits for the agent's prompt-submit hook to confirm it; with no hook after 15 s
  (`runtime.RETRY_DELAYS`) and the agent busy, the sweep (`runtime._plan`) types it again.
  In `server` mode the confirmation travels through `lado server`. When the server is down,
  the hook retries for 10 s and then waits in the launch's queue on disk until the server
  reads it; meanwhile the session loop, a process of its own, sees no hook and types the
  message again. The check of the hook queue on a Mac showed it: a message sent through
  `lado mcp` while the server was down was typed twice, and so was the answer to it. After
  the server's start the same happens when the confirmation is still on its way (a hook in
  its retries, an entry not read yet).
- **A refused agent gets its messages typed again and again.** When LADO's agent key is
  gone or cannot be read (`LADO_HOME/agent-api/keys/`), every hook of every running agent is
  refused (`agent_token.verify`: "unknown key"). The hook does nothing, so no message is
  ever confirmed, and each one is typed into the window up to four times before it fails;
  the refusal is visible only in `hooks.log`, and `errors.jsonl` gets a line for every
  refused request. The check of the token's first stage (S5 of LAD-321's observations)
  showed it with the key removed under a running agent.

Root causes. For the first: the sweep's rule "no hook since it was typed, so the window did
not take it" assumes that a hook which ran reaches LADO at once; in `server` mode it may
arrive late, and nothing tells the sweep that it may still come. For the second: a refusal
is decided in the entry that checks the token and stops there; nothing records that the
launch can no longer confirm anything, so delivery goes on as for a healthy agent.

Options weighed for the hold (`design.md` D1, D2):

- A (taken): the sweep holds back retyping and failing a message to a launch in `server`
  mode while no server runs, and after the server's start while the agent made no request,
  up to 60 s; the retry delays then count from the end of the hold. The server's start time
  is a field of `server.json`, which every process already reads to find the server. No
  write per agent, no schema change. Long-term cost: one read of `server.json` in a sweep
  that has a retry due for a `server`-mode launch; it goes away when the sessions' passes
  move into the server (a later change), where the start is known in memory.
- B: the server writes a hold per agent into `lado.db` at its start. A schema change and a
  write per agent, and it still cannot cover the time the server is down, when nobody
  writes.
- C: hold only after the server's start, as the spec's requirement words it today. The
  duplicate during the outage, which the Mac check showed, stays.

Options weighed for the refused mark (`design.md` D3, D4):

- A (taken): the mark is an event of the agent, `hooks_refused`, which is also the feed's
  notice; it applies to the launch it was written for (no "spawned" event of the agent after
  it). To tell a key gone from a forged key id, each launch records the id of the key its
  token was made with, in the agent's config folder, written anew at each launch. No schema
  change. Long-term cost: a file per launch, and one indexed look at the agent's events
  where a message is handed over.
- B: a column `agents.refused` and a column for the key id. Explicit, but a schema bump for
  facts that one event and one file already hold.
- C: take "no readable key at all in the keys folder" as "the key is gone". No record, but
  as soon as anything makes a new key (a new worker), the running agents whose key went are
  no longer recognised and their messages are typed again as today.

## What Changes

- **No retyping into a `server`-mode launch while the server is down, and for up to 60 s
  after its start.** A message typed before is neither typed again nor failed while no
  server runs; after the server's start it waits until the agent made a request (its
  hook reached the server live or through its queue) or 60 s passed; the usual retry delays
  count from then. A launch in the default mode is not held.
- **A launch whose hooks are refused is marked refused**, in both modes: when a hook names
  the agent's current launch and is refused because LADO's key is gone or cannot be read
  (the token's key id is the launch's recorded one), or, in `server` mode, because its API
  version is not served while its token is valid; also when the server refuses a queued
  entry of the current launch for the same reasons. A token of an invented key id, and a
  refusal of an earlier launch, mark nothing.
- **What the mark does.** The launch's pending and unconfirmed messages fail at once and
  their senders are told (LADO's usual "not delivered" line); a message sent to it later
  fails at once, and `send_message`'s result says why; nothing is ever typed into its
  window again. The agent shows `waiting` with the reason and the way out. The feed gets
  one notice per launch, an event of the agent: "LADO refuses <agent>'s hooks: <reason>.
  Its messages are not delivered; restart the session: lado stop, then lado start".
  `errors.jsonl` gets one line per launch and reason instead of one per refused request.
- **Agents' own error reports stay on the machine.** An error an agent's client reports
  through `POST /errors` goes to `errors.jsonl` only, no longer to the usage statistics:
  its fields come from the agent's process, and a secret shaped like a type's name would
  pass their shape check.
- **The boundary of a queued turn's dating is pinned by a test** (`design.md` D7): a turn's
  end that reaches the server live in the last milliseconds of its 10 s of retries, after
  its turn's start was queued, may be taken as late; the change records why it is not
  closed here.
- Docs: `docs/design/agent-api.md` (the hold, the mark, `/errors`; its "Not built yet"
  shrinks), `docs/design/agents.md` (delivery: the hold and the refused launch),
  `docs/design/modules.md`, `docs/cli.md` (`lado log`: the new event; `server.json`'s new
  field where it is described). CHANGELOG `### Fixed`: the refused agent, which users see
  in the default mode.

## Scope

In: the hold in the sweep for `server`-mode launches (down, and up to 60 s after the
start); `server.json`'s start time; the refused mark in both modes (hooks live, queued
entries, the version refusal in `server` mode); the launch's key id record; failing the
marked launch's messages and telling the senders; refusing later messages to it; its
`waiting` status with the reason; the feed notice; one journal line per launch and reason;
`POST /errors` kept out of the usage statistics; the boundary test of the dating. Tests at
the unit and integration layers in both modes, a live run, the manual check on macOS and
Linux.

Out of scope:

- Rotating the agent key: a later change; it must never set this mark.
- Starting the server when a client finds it down: a later change. Until then a `server`
  mode launch whose server never comes back keeps its typed messages unconfirmed and
  neither retyped nor failed, which is right: nothing could confirm them.
- The sessions' passes in the server: a later change; the hold is read by the session loop
  in its own process until then.
- Tool calls over the socket: later changes. A refused `lado mcp` call does not mark the
  launch: the spec's rule names hooks, and the tool's refusal already tells the agent the
  way out.
- A notice of the outage in the UI's Activity chat: decided when the server mode becomes
  the default.
- Closing the dating window of a queued batch with the hook's start on the client's clock
  sent on every live request (`design.md` D7, option b): a protocol change for a window of
  milliseconds; recorded, with the test that pins it.
- Launches started before this change have no key id record: their refusals mark nothing
  until their next launch (`lado stop`, then `lado start` is the way out anyway).

## Capabilities

### Modified Capabilities

- `agent-api`: the hold covers the time the server is down and only `server`-mode launches;
  the refused mark's triggers (a queued entry too), its effects (later messages, the
  agent's status, one journal line) and how a key gone is told from a forged id; the
  agents' error reports kept out of the usage statistics.

## Impact

- Code: `src/lado/runtime.py` (`_plan`'s hold, `_sweep_sent`, `_deliver` and `hand_over`
  for a refused launch, the status reason), `src/lado/state.py` (the event kind, the mark's
  query, failing a launch's messages), `src/lado/agent_token.py` (the launch's key id
  record, whether a refusal marks), `src/lado/agent_api.py` (the mark in both modes),
  `src/lado/server/agent_socket.py` (the version refusal, a refused queued entry, `/errors`),
  `src/lado/server/run.py` (`started` in `server.json`), `src/lado/telemetry.py`
  (`record_client` without the statistics), `src/lado/providers/base.py` (the key id file at
  the launch), `src/lado/server/feed.py` if the feed needs the new kind.
- No schema change, no new dependency, no MCP or CLI change. Version: a patch (a fix); the
  unreleased 0.51.0 already holds a minor.
- Tests: unit (`tests/test_runtime.py`, `tests/test_agent_token.py`,
  `tests/test_agent_socket.py`, `tests/test_hook_halves.py`, `tests/test_telemetry.py`),
  integration with the fake agent in both modes (the spec's scenarios), a live run of the
  four CLIs.
