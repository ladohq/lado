# The Agent API protocol: design

Task: LAD-342. Change: `openspec/changes/agent-api-protocol/` (proposal, the spec of the new
capability `agent-api`, `design.md` D1 to D16). Documents only.

## 1. The problem

The hook and `lado mcp` have a client half and a server half in one process. The server
mode moves the server half into `lado server` (`docs/design/agent-api.md`), and from then on
the halves have different lifetimes, clocks and versions. Nothing yet says how they talk.
The throwaway prototype (draft pull request #388) showed the price of no rules:

- after a restart of the server every running agent lost LADO's tools until its own
  restart (one long-lived stream per `lado mcp`, and no CLI starts its MCP server again);
- a message typed while the server was down was typed again 15 s later, because the hook
  that confirms it never reached the server and the sweep took "no hook" for "the text was
  lost";
- the container's clock is not the host's;
- no version is checked anywhere;
- a hook without a token passed as an agent of an earlier LADO.

## 2. What is written

One capability spec, `agent-api`, 24 requirements in five groups:

| Group | Requirements |
|---|---|
| Entry and handshake | HTTP and JSON on an entry of its own; strict parsing within a size cap; the version first; the way back stops the session |
| Who may call what | the token before any read; the token alone decides the tool set |
| Hook events | an id, processed once; the age, never the clock; "needs an answer" retries within the CLI's deadline; a notification never waits; no unchecked CLI fact relied on; the on-disk queue; its strict replay |
| Delivery | receipts apart from the answer; no retyping after the server's start; refused hooks get nothing retyped; the feed's notice of an outage |
| Tools, deadlines, errors | a tool call is one request; a call cut by a restart is never made twice; the server owns the tool set and list; long operations; deadlines on both sides; the client's address and start of the server; failures told |

## 3. Options weighed

Where the protocol lives: one new capability (taken), changes to the three capabilities of
today's one-process mode (they would describe code not built), or the record (no scenarios).
The details of each choice are `design.md`'s decisions; the main ones:

- **Tool calls** (D12): one request per call (taken) against a long-lived stream (the
  prototype's failure) or a reconnecting stream (a call in flight is ambiguous).
- **Retries** (D7): a 10 s cap within each CLI's limit (taken) against retrying up to the
  CLI's limit (an agent frozen up to 10 minutes) or no retry (every short restart delays
  every turn's end).
- **Receipts** (D10): the prompt's text mapped to ids on the server (taken) against an id in
  every typed line (changes what every agent and the human see).
- **Version** (D2): an integer header, the server serving its own and the previous version
  (taken), against a path prefix or a negotiation request per call.

Held against the design principles: the same rules for every CLI, the CLIs' differences only
in their hooks' limits; no silent drop (a full queue, a bad entry, a refused token, an
unreachable server are each told); one source of truth (the address in a variable, the tool
list from the server's code); nothing for a client that does not exist.

## 4. What the human decided (question #9581, 2026-12-01)

1. One pull request for the whole spec.
2. The transport as the plan proposed it: HTTP/1.1 and JSON on a Unix socket, the three
   headers, a client of the standard library; TCP with the token as the fallback.
3. During an outage: messages late, never lost or twice; one feed notice per agent and
   outage; a tool call retries 10 s, then a plain error, and the next call after the server
   is back works; a long operation cut by a restart tells the agent to check first.
4. A refused token: the message is not typed again, it fails at once and its sender is told;
   one feed notice per launch with the way out.

## 5. Test layers for the build

The build of the server mode tests each requirement at the lowest layer that catches it
(AGENTS.md, Testing):

| Requirement | Layer |
|---|---|
| HTTP and JSON on an entry of its own | integration: a UI route on the socket is 404; unit: the client's imports |
| Strict parsing within a size cap | unit: the handlers with a fake request (oversize, unknown field, malformed JSON) |
| The version first | unit: previous, newer, missing version; integration: a `lado mcp` of the previous version |
| The way back stops the session | unit: an earlier argv refused; documented in `docs/design/agents.md` |
| The token before any read | integration: no token and a wrong token over the socket on every route, `lado.db` untouched |
| The token alone decides the tool set | unit: each tool set and a command tool for a read-only role; integration: a key removed mid-session |
| An id, processed once | unit: the store; integration: an answer lost and the id sent again |
| The age, never the clock | unit: a skewed clock |
| "Needs an answer" retries | unit: budgets per CLI; integration: the server killed in a turn, the turn ends, the agent stops as with no messages |
| A notification never waits | unit: one attempt within 2 s or the CLI's limit less the reserves, then the queue |
| No unchecked CLI fact relied on | smoke and live runs per CLI before the default; the table's rows updated |
| The on-disk queue | unit: files, caps, the dropped count, no `LADO_HOME` |
| Its strict replay | unit: malformed, oversize, another agent's entry; the queue applied before a launch's live request; integration: an outage without a restart (the socket removed) |
| Receipts apart from the answer | integration: a message typed during an outage, delivered once |
| No retyping after the start | integration: the prototype's outage run as a test, no duplicate |
| Refused hooks | integration: the key removed, a message fails at once, one notice |
| The feed's notice | integration: one notice per agent and outage; none without an outage |
| A tool call is one request | integration: a call during an outage fails with the error, the next works |
| A cut call never made twice | unit: started id without an answer gets the restart error; integration: the server killed inside `send_message`, the message sent once |
| The tool set and list from the server | integration: no cache folder; a front without a server exits in 10 s |
| Long operations | unit: 200 within 2 s, 202 and polling; integration: a restart during a spawn |
| Deadlines on both sides | unit: the client's timeouts; integration: the session-start wait inside one request, past the 10 s cap |
| The address and the server's start | integration: no `LADO_HOME` starts nothing; a host hook starts its home's server |
| Failures told | integration: a client's error in the server's journal; a 401 a tool call shows |

## 6. The manual check

None: documents only. The reviewer checks the spec against the record and the plan's
questions; CI's `ci-ok` covers the unchanged code.
