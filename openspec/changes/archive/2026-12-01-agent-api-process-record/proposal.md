Task: LAD-341

## Why

The hook and `lado mcp` are split into a client half (`agent_client.py`) and a server half
(`agent_api.py`) that still run in one process. The next stage moves the server half into
`lado server`, behind an Agent API on a socket of its own, and needs a written process model
to build against: which process serves the API and how it is kept up, where the socket
lives, what happens to the session loop (`lado loop`), what `lado server stop` does while
sessions run. A throwaway prototype (draft pull request #388, never merged) ran both halves
over a real socket of `lado server` with agents in Docker containers and found facts the
plan did not have: a socket path inside `LADO_HOME` goes over the Unix limit (104 bytes on
macOS, 108 on Linux), a restart of the server cuts running agents off LADO's tools for
good, tools run with the server's environment, the client half's import of `lado.cli` is
most of a hook's time, and a socket mounted into a container on Docker Desktop is
`root:root 0660`.

Root cause of the gap: the plan (`docs/research/session-isolation-plan.md`, D2 and 6.1;
`docs/research/session-isolation-dev-plan.md`) left these choices to "a decision record"
(its Q-10 put it in `docs/design/agent-api.md`), and nothing in the repository records them
yet; the prototype's findings live only in a session artifact and the draft pull request.

Options:

1. **A design document with a decisions table** (chosen; Q-10 decided it on 2026-11-28):
   each row a decision or an open item with its options, reason, status and source, beside
   the other design documents. Long-term cost: the rows are kept true as the stages build
   them, as every design document is.
2. Put the decisions into the protocol spec at once. Cost: the spec would mix rules the code
   can be checked against with choices no code makes yet, and with items still open; the
   spec is the next change and takes the rules from this record.
3. Leave the findings in the prototype's pull request. Cost: the pull request is closed with
   the protocol spec and its branch deleted; the numbers would leave the repository.

Held against the coming stages and the design principles: the record decides nothing the
plan leaves to M2a (what `lado server stop` does while sessions run stays open, with the
options and the plan's recommendation); it is neutral to the agent CLIs (every row holds
for each of them: the hook's and `lado mcp`'s two halves are the same for all); one source
of truth: the socket's path is written once, by the server, into `server.json`, and given to
agents in a variable, never recomputed beside it.

## What Changes

Documents only; no code, test, API, CLI or schema change; no CHANGELOG line (users see
nothing); a patch, not a minor.

- **`docs/design/agent-api.md`, new**: the process model and its Decisions table (columns:
  #, decision, options, why, status, source), eleven rows, the text in `design.md`:
  1. `lado server` is mandatory (decided, the plan's D2; built in M2a);
  2. how it is kept up: `lado start`, any CLI command that needs it, the hook client and
     `lado mcp` start it on demand, the clients only with their own `LADO_HOME`; in Docker it
     is the container's command (decided);
  3. the socket: `<TMPDIR, else /tmp>/lado-<uid>/api-<12 hex of the SHA-256 of LADO_HOME>.sock`,
     beside the agents' temporary folders, recorded in `server.json`, made again when
     deleted, the same across restarts, refused loudly when over the limit (decided; where
     its parent folder comes from is **open**, decided in M2a);
  4. the session loop's passes move into the server, a thread per session under the same
     lock (decided);
  5. the command `lado loop` goes with the in-process path (decided, the human's answer);
  6. agents keep LADO's tools across a server restart; a call during the outage fails with a
     plain error; the mechanism (recommended: a request per tool call) in the protocol spec
     (the rule decided, the human's answer);
  7. `lado server stop` while sessions run (Q-2): three options and the plan's
     recommendation, **open**, decided in M2a;
  8. tools run in the server with the session's environment and tmux socket, never the
     server process's (decided);
  9. the client half's light entry without `lado.cli`, the socket's path in a variable,
     `LADO_HOME` only to start the server, errors to the
     server (decided; 96.4 against 26.9 ms a hook on the Mac);
  10. the socket in an agent's container: four options, **open**, decided where agents
     first run in a container (M2b);
  11. threads: an entry of its own, a thread per connection, the sessions' passes a thread
     each; the deadlines **open**, in the protocol spec.
- **`docs/design/agents.md`**: one sentence at its start linking the record.
- **`docs/design/modules.md`**: the link in the lines of `agent_client.py` and
  `agent_api.py`.

## Scope

In: the document above and the two links.

Out of scope:

- **Code.** The record decides; the stages build (M2a, M2b). A row that turned out to need
  code now stops the build with a question to the human.
- **The protocol spec** (`openspec/specs/agent-api`): the version handshake, the token on
  every route, the hook's age instead of time stamps, idempotent delivery by message id,
  the event classes and the on-disk queue, the deadlines. It is the next change; rows 6
  and 11 name what it must settle.
- **The threat model**: a change of its own to `docs/research/session-isolation-plan.md`.
- **Deciding Q-2**: the plan gives it to M2a; the record holds the options only.
- **The prototype's findings outside the process model**: a temporary `LADO_HOME` taking
  the human's GitHub login, Docker's build cache, the CLI's configuration pointing at host
  paths, git access from a container. They belong to the stages that run agents elsewhere
  (M2b) or to tasks of their own; none is a choice of the process model.
- **A line in `AGENTS.md`'s Read more**: the map links `docs/design/agents.md`, which links
  the record; the map lists only what an agent needs in any task.
- **A CHANGELOG line**: users see nothing.

## Acceptance

- AC-1: `docs/design/agent-api.md` exists with the Decisions table of eleven rows, each with
  a status (decided, with the stage that builds it; or open, with the stage or document that
  decides it) and a source (the code, the plan, or the prototype with a number).
- AC-2: Row 7 (Q-2) is open, lists the three options and marks the plan's recommendation;
  rows 10 and 11's deadlines are open with where they are decided.
- AC-3: `docs/design/agents.md` and `docs/design/modules.md` link the document, and the link
  resolves.
- AC-4: The document names no step of the epic and links nothing under `docs/epics/`.
- AC-5: `make lint` and `make test` green; CI `ci-ok` green.

## Impact

`docs/design/` only. The protocol spec, M2a's tasks and the threat model build on the
record.
