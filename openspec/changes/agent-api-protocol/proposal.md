Task: LAD-342

## Why

The hook and `lado mcp` are split into a client half (`agent_client.py`) and a server half
(`agent_api.py`) that still run in one process, and `docs/design/agent-api.md` records the
process model the server half moves into: `lado server`, behind an Agent API on a socket of
its own. What is missing is the protocol between the halves, the contract the server mode is
built against: how a client and a server of different versions meet, what the token
permits, how a hook event that cannot reach the server is kept and replayed, how messages are
delivered without duplicates, how a tool call survives a restart of the server, deadlines on
both sides, and what the agent and the human see when any of it fails.

Root cause of the gap: until now both halves shared one process, one clock and one lifetime,
so none of these questions could arise; the plan (`docs/research/session-isolation-plan.md`,
6.1; `docs/research/session-isolation-dev-plan.md`, the protocol spec's item) named them and left them to this
spec. A throwaway prototype (draft pull request #388) ran both halves over a real socket and
showed what breaks without the rules: after a restart of the server every running agent lost
LADO's tools for good; a message typed while the server was down was typed again 15 s later;
the container's clock differs from the host's; nothing checked the versions; a hook without
a token passed as an agent of an earlier LADO.

Options for where the rules live:

1. **One new capability `agent-api` with the whole protocol** (chosen). Long-term cost: one
   spec of 24 requirements that the server mode's changes build against and keep true;
   while the server mode is not built, its Purpose says which capabilities describe the
   one-process mode.
2. Modify `agent-hook-halves`, `mcp-front-halves` and `agent-token` now. Cost: they describe
   the code that runs today; rules for a mode not built yet would make them untrue until the
   last part of it is built, and the protocol would be spread over three specs.
3. Keep the protocol in `docs/design/agent-api.md`. Cost: a design document has no
   scenarios to build and test against, and the record holds decisions, not rules.

Held against the coming stages and the design principles: neutral core (every rule holds for
Claude Code, Codex, Kilo and OpenCode, and where a CLI differs, in its hooks' limits, the rule
names the difference, never a kit or a role); no silent drops (a full queue, a refused entry,
a refused token and an unreachable server are each told to the journal, the feed or the
agent); one source of truth (the socket's address is given in a variable, never computed by
the client; the tool set and tool list come from the server's code, with no cache beside
it); only what is used (no route or field without a client that needs it). The runner's
channel and the threat model are later stages and are left out.

## What Changes

Documents only: no code, test, API, CLI or schema change; no CHANGELOG line (users see
nothing); a patch, not a minor.

- A new capability spec `agent-api`, 24 requirements with scenarios: the entry (HTTP/1.1 and
  JSON on a Unix socket, TCP with the token as the fallback), strict parsing, the version
  handshake and the way back, the token before any read and what it permits, event ids and
  "processed exactly once", the hook's age, retries per event class against each CLI's
  deadline, the facts of CLIs nobody checked, the on-disk queue and its replay, message
  delivery (receipts apart from the hook's answer, idempotent by message id, no retyping
  after the server's start), refused tokens, the feed's notice of an outage, tool calls as
  one request each and never made twice across a restart, the tool set from the server, long operations, deadlines on both sides,
  the client's address and start of the server, errors.
- `docs/design/agent-api.md`: decisions 6 and 11 point to the spec for the mechanism and
  the deadlines, now decided.
- `docs/design/agents.md`, "Hook events by CLI": the async rows' limit says what the client
  counts for them, and the notes name the "not checked" rows the protocol leans on none of.
- Draft pull request #388 closed with a comment naming where its findings are now, and its
  branch `prototype/lad-339-agent-api` deleted, after this change is merged.

## Scope

- `openspec/changes/agent-api-protocol/` (this change), archived into
  `openspec/specs/agent-api/spec.md`.
- `docs/design/agent-api.md`, `docs/design/agents.md`.
- `docs/superpowers/specs/2026-12-01-agent-api-protocol-design.md`,
  `docs/superpowers/plans/2026-12-01-agent-api-protocol.md`.
- Pull request #388 and its branch.

## Out of scope

- Any code: the server mode is built in the plan's next stage, against this spec.
- The runner's channel: a later stage with a channel of its own.
- The threat model: the next step of the plan; this spec names what it must weigh (a forged
  token of a current launch can make its messages fail, `design.md` D9).
- The record's open items, referred to and not decided: what `lado server stop` does while
  sessions run (Q-2, decision 7), the socket inside an agent's container (decision 10), the
  source of the socket's parent folder (decision 3).
- The rotation of LADO's key: open, decided when the server mode is built (`design.md`,
  open items).
- Moving the hook's entry `hooks.main` out of `hooks.py`, which loads LADO's state: open,
  decided with the client's light entry (record, decision 9).
- Questions Q-1 to Q-9 of the plan: none of them is decided here.

## Acceptance criteria

- AC-1: `openspec/specs/agent-api/spec.md` after the archive has a Purpose and 24
  requirements, each with at least one scenario; `openspec validate --specs --strict` and
  the trial archive are green.
- AC-2: Each item of the task's brief is a requirement or an open item of `design.md` with
  its reference: version and handshake with the way back; token and what it permits; event
  ids; retries against each CLI's deadline; the two classes with the table's "not checked"
  rows and the async rows' deadline; the on-disk queue; message delivery (receipts,
  idempotence, no retyping after the start); tool calls across a restart with the tool set
  on the server and no front cache; long operations; deadlines on both sides with
  `session_start`; the hook's age; the socket entry and a client without `LADO_HOME`;
  errors, the refused token and the client's errors in the journal; key rotation and
  `hooks.main` as open items; the transport confirmed.
- AC-3: `docs/design/agent-api.md` and the spec do not contradict each other: decisions 6 and
  11 point to the spec, and every number both name is the same (20 s MCP wait, the socket's
  path rule).
- AC-4: No step number of the plan's epic and no link to the epic's folder in the spec,
  `design.md`, the design document or the plan (the grep of task 2.3); every rule holds for
  any agent CLI and kit.
- AC-5: `make lint` and `make test` green, `ci-ok` green on the pull request.
- AC-6: Pull request #388 is closed with a comment that names the merged spec and the
  record, and its branch is deleted.

## Impact

- Users: nothing changes.
- Code: none.
- Specs: a new capability `agent-api`.
