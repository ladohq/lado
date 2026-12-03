# The Agent API's client: design

Task: LAD-353. Change: `openspec/changes/agent-api-client/` (its proposal, the deltas of
`agent-api`, `agent-hook-halves` and `hook-event-classes`, and `design.md` with decisions
D1–D16). This document puts them together for a reader new to the work.

## 1. The problem

`lado server` listens for the Agent API on its socket, but no agent reaches it: the hook and
the front of `lado mcp` call the server half (`agent_api`) in their own process. Until a
client speaks the protocol, nothing of the server side can be tried end to end.

Root causes this change removes:

- **No client transport.** `agent_client`'s calls import `agent_api` and run it in place;
  there is no switch, no address and no budget per class.
- **A heavy hook process.** Every hook runs `python -m lado.cli hook ...`, which imports the
  whole CLI before `hooks.main`; the record measured 85-96 ms for a hook against 22-27 ms for
  the client alone.
- **The client cannot know its budget.** The hook's argv carries the CLI's limit only for a
  read-only agent's turn hooks, and never the event's class.
- **A limit that is not true.** Claude Code waits for its `SessionEnd` hook 1.5 s (no
  `timeout` written), while LADO's `hook_limit` says 600 s.

What a user sees: in the default mode only faster hooks. With `LADO_AGENT_API=server`
(a test switch until the default flips) agents work through `lado server`.

## 2. What is built

```
agent CLI ── runs ──> python -m lado.hook_entry <event> --session --agent --instance
                         --class needs_answer|notification [--limit s] [--read-only cwd repo]
   hook_entry.main: stdin, fingerprint (read-only), agent_client.hook_event, print, hook_done
                         │
          LADO_AGENT_API unset/inprocess                 LADO_AGENT_API=server
                         │                                          │
             agent_api in this process           HTTP/1.1 over LADO_AGENT_API_ADDRESS
             (as today)                          Authorization, Lado-Api-Version: 1,
                                                 Lado-Event-Id, Lado-Age, Lado-Wait
                                                              │
                                    lado server: agent_socket ── 503 while stopping
                                      /hook/event /hook/done /mcp/tools /mcp/ready /errors
                                                              │
                                                       agent_api (unchanged)
```

Budgets (from the hook's start; deadline = `--limit` − 0.5 s − 1.0 s):

| Call | Attempts | Each attempt's timeout | After the budget |
|---|---|---|---|
| hook, needs an answer | while unreachable, backoff 0.1→1 s, until min(deadline, 10 s) | what is left to the deadline; 10 s without a limit; session start ≤ 25 s | print nothing, exit 0, "not queued: no queue yet" |
| hook, notification | one | min(2 s, deadline − now) | exit 0, logged |
| `/hook/done` | one | min(2 s, deadline − now) | logged |
| front of `lado mcp` | while unreachable, up to 10 s | 10 s | the call fails; at the start `lado mcp` exits |
| `/errors` | one | 2 s | logged |

Answers: 200 done; 503 or no connection → unreachable; 400, 401, 404, 409, 413 → refused,
logged, never retried; any other 5xx → the server's failure (G1), logged, never retried or
queued.

## 3. Options weighed

- **Transport** (D1): in `agent_client`, per call (taken) / a module per mode / an HTTP
  library. One place for headers and budgets; the standard library only.
- **Entry** (D6): a new `lado.hook_entry` (taken) / a fast path in `lado.cli` / one entry for
  the hook and `lado mcp`. `lado.mcp_stdio` is already the front's light entry.
- **Budget's facts** (D7): in the argv (taken) / a table in the client / asked of the server.
  The providers stay the one source of the class and the limit.
- **Address** (D3): `socket_path`, the function the server binds with (taken) /
  `server.json`. Both give the same path; only the first exists before the server runs.
- **G1** (D8): as a refusal (taken) / as unreachable / one retry. A failure that repeats
  would spend every budget and, with the queue, replay; today's in-process error ends the
  hook empty too.
- **`SessionEnd`** (D14): an explicit 4 s `timeout` (the human's choice, see the artifact
  `design`) / the truthful 1.5 s, which leaves the notification no time.

## 4. Against the roadmap and the design principles

- **Neutral core.** The transport, budgets and entry are the same for every provider; the
  class and limit come from each provider through the argv. Claude Code's timeout is in
  `providers/claude.py`. Works for Claude Code, Codex, Kilo and OpenCode alike.
- **One source of truth.** The class and limit from the providers only (D7); the socket's
  path from the server's own function (D3); one scrubber of errors (D11).
- **No silent drops.** An unknown `LADO_AGENT_API` refuses the launch; a `server`-mode
  client never falls back; every outcome but 200 is a line of `hooks.log`; what would be
  queued says it was not.
- **Only what is used.** No queue, no event store, no automatic start yet: each has its own
  part and is named in Out of scope.
- **The coming stages.** The next part (event ids on the server, `Lado-Wait`) needs no
  change of the client: it sends both headers now. The boundary stage takes `LADO_HOME`
  away from the agent: the client's log then moves (out of scope here), the address
  already comes from a variable.

## 5. Tests per requirement

| Requirement | Layer | Test |
|---|---|---|
| The client's mode is chosen at the launch and never falls back | unit, integration | `agent_env` both modes and the refusal; `mode()`; the integration run in `server` mode |
| A 5xx other than 503 is never retried | unit | G1 for 500 and 502 in both classes |
| A stopping server answers 503 | unit | `Entry.stopping()` |
| A notification never waits (Claude Code's exit) | unit, smoke | the attempt's timeout from `--limit 4`; the smoke of `SessionEnd` |
| The client reaches the server by the socket's path | unit | no address; the address from `agent_env` |
| Every failure tells (`/errors`) | unit, integration | the route; a client's error in the journal |
| The hook starts through a light entry | lazy import, unit, measurement | the imports; the argv; the timing |
| The halves in two modes | integration | a turn end through the socket |
| A read-only agent's turn hooks | unit | the argv tests |
| The previous argv | integration | a hook through `lado.cli` |
| The class in the argv | unit | the argv's `--class` |

The regression run: `make test`, the integration files changed and the full integration
suite in CI, `make test-js`, the smoke in CI, the live runs of the four CLIs, and the manual
check on the human's Mac and on `lado-check` in both modes.
