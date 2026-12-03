# The Agent API's entry in lado server: design

Task: LAD-351. Change: `openspec/changes/agent-api-entry/` (its proposal, the delta of
`agent-api`, and `design.md` with decisions D1–D16). This document puts them together for a
reader new to the work.

## 1. The problem

An agent's hook and its `lado mcp` already run as a client half (`agent_client.py`) and a
server half (`agent_api.py`), but both halves still run in the agent's own process, which
opens `lado.db`, the tmux server and the key files itself. The Agent API moves the server
half into `lado server`, so that agents stop touching LADO's files; the protocol is
`openspec/specs/agent-api`, the process model `docs/design/agent-api.md`.

Root cause of the gap this change closes: `lado server` has only the UI's TCP port, and the
spec forbids the Agent API there. Nothing in the server listens for agents, checks their
version or token, or calls `agent_api`.

What a user sees: nothing while no client uses the entry, except one new refusal: the
server no longer starts when `/tmp/lado-<uid>` is a link, a file or another user's folder,
and names the path and the way out.

## 2. What is built

```
lado server (one process per LADO_HOME, server.lock held)
 ├─ uvicorn: the UI's app on 127.0.0.1:<port>             (unchanged)
 ├─ housekeeping thread, every 10 min                      (unchanged)
 ├─ Agent API listener: /tmp/lado-<uid>/api-<h>.sock, 600, folder 700
 │    accept ──> a thread per connection (HTTP/1.1, keep-alive, 60 s read timeout)
 │       404 route? ─ 409 version? ─ 401 token present / made by LADO's key?
 │       ─ 413 size? ─ 400 body? ─ 401 current launch? ─ agent_api.* ─ 200 JSON
 └─ socket check thread, every 2 s: folder still ours? socket still ours? else make again
server.json: {url, host, port, pid, version, agent_api: "/tmp/lado-<uid>/api-<h>.sock"}
```

Routes over today's server half: `POST /hook/event`, `POST /hook/done`, `GET /mcp/tools`,
`POST /mcp/ready`. The session, agent and launch come from the token alone.

## 3. Options weighed

The listener:

| Option | Long-term cost |
|---|---|
| A (taken): the standard library's threading Unix-socket server with its HTTP handler, a thread per connection | a small HTTP layer of our own (headers, cap, JSON errors) that the later parts extend route by route; no dependency |
| B: a second uvicorn server on the socket | plain handlers share anyio's pool of 40 threads across all sessions, so one session's stuck calls can stop the others (against the epic's isolation rule); async handlers would need `agent_api` rewritten |
| C: a mount on the UI's FastAPI app | refused by the spec: no UI route on the entry, no Agent API route on the UI's port; and the same shared pool as B |

The socket kept in place while the server runs:

| Option | Long-term cost |
|---|---|
| A (taken): a thread that checks every 2 s and makes the socket again | an `lstat` every 2 s; an outage after a cleaner of at most 2 s, inside the client's 10 s of retries |
| B: `housekeeping`'s 10-minute tick | an outage of up to 10 minutes, every hook in it queued |
| C: stop the server when the folder fails | the UI lost for a fault of the socket's folder only |

Held against ROADMAP.md and AGENTS.md:

- **The coming stages.** The entry is what the client's transport, the queue, event ids,
  the tools and the session passes in the server are built on; the route table grows there.
  TCP and the socket inside a container (M2b) reuse the same handler on another listener.
- **Neutral core.** Nothing here knows a CLI: the hook's native event and payload pass
  through to `agent_api`, which parses them by provider as today. Every provider's agents
  get the same entry.
- **One source of truth.** One folder check for agents' temporary folders and the socket
  (`providers/base.own_folder`); the version in `agent_client.API_VERSION`, which client and
  server share; the identity from the token, never from a second field.
- **No silent drops.** A refused start names the path and the way out; a folder that fails
  while the server runs is written to `server.log` and the error journal; every refusal of
  a request has a status and a fixed reason; no fallback to another folder.
- **Only what is used.** Four routes, the ones today's server half has; the later routes
  and headers come with their clients.

## 4. Decisions in short

The full list is `design.md`. The ones a reviewer meets first:

- The listener is the standard library's, a thread per connection, no lock (D1, D13).
- The path is computed and kept as `/tmp/...`, never resolved; no length check (D3).
- The folder check is shared with the agents' temporary folders (D4).
- The socket is bound at a temporary name and renamed into place; its identity tells ours
  from a file put there since (D6).
- The order of checks: route, version, token present and signed, size, body, current
  launch, call; nothing is written before the call, and nothing of `lado.db` is read before
  the token is verified (D9).
- `Lado-Age` gives the server the hook's start on its own clocks (D11).

## 5. Tests

| Requirement | Layer | Test |
|---|---|---|
| One fixed path per LADO_HOME under /tmp | unit; integration | `test_agent_socket.py`: shape, length with a long home and `TMPDIR`, two homes; `test_server_process.py`: 600 in 700, `server.json`, removed at stop |
| Refused start on a folder not the user's own | unit; manual | `test_agent_socket.py` with a parent under `tmp_path`: link, file, another owner (patched `getuid`), nothing changed, the texts; `test_temp_dirs.py` unchanged; the manual check on both systems |
| A removed socket made again | unit; integration | one tick after removal; a link in place of the folder logged once over three ticks; `test_server_process.py`: removed under a running server, answered within 5 s |
| A connection never holds up another | unit | a half-sent request and a call held in `agent_api` (patched to wait on an event) while a second connection is answered within 1 s |
| HTTP and JSON on an entry of its own | unit; integration | unknown route and a UI path 404 on the socket; `/hook/event` on the UI's port not served by the Agent API |
| Version first | unit | none, `1.0`, `0`, `2`, `-1` 409 naming `[1]`; with `API_VERSION` patched to 2, versions 2 and 1 served, 3 refused naming both |
| Token before any read | unit; integration | no header, `Basic`, malformed, forged, unknown key, another launch; `state` patched to fail for (3) and (4); integration: no token 401 and `lado.db` unchanged |
| Strict parsing within a cap | unit | 413 with a declared length over 8 MiB and no body sent; broken JSON, a list, an unknown field, a wrong type, a bad `Lado-Age` 400 naming the field |
| Routes call `agent_api` | unit | a hook event with `fake_tmux` and a real agent row gives `agent_api.hook_event`'s answer; `/mcp/tools` the tool set; `/mcp/ready` the event |
| Default mode unchanged | integration; CI | the whole integration suite through `ci-ok` |

The negative tests are run red first: the integration test of the socket's mode (no socket
yet) and the unit test of no token (no listener yet).

## 6. Manual check

On the branch's wheel (`make dist`), a trial `LADO_HOME`, its own tmux socket and UI port,
by LAD-321's rules: the socket's path and modes; the refusal on a link, a file (and on
Linux `lado-check`, a folder of another user made with `sudo`); a session that runs as
before in the default mode; on macOS the path in `server.json` under `/tmp` and reachable
(`curl --unix-socket`); the cleanup returns the machine to its state before. The human runs
it on macOS from the pull request's checklist; the lead runs it on `lado-check`.

## 7. Not in this change

The client and its switch, event ids and their store, `Lado-Wait`, the queue, marking a
launch refused, 503 while stopping, TCP, the tool call and operation routes, `lado doctor`'s
check: see the proposal's Out of scope.
