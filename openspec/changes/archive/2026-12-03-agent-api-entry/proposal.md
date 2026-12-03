Task: LAD-351

## Why

The hook and `lado mcp` already run as a client half and a server half
(`agent_client.py`, `agent_api.py`), but both halves still run in the agent's own process,
which opens LADO's files itself. The Agent API (`openspec/specs/agent-api`,
`docs/design/agent-api.md`) moves the server half into `lado server`; nothing of it is built
yet: the server listens only on the UI's port. This change builds the server's entry: the
socket, its folder, the version handshake, the token check and strict parsing, with routes
that call today's `agent_api` functions. No client uses it yet, so agents behave as before.

Why a socket of its own and not a route of the UI's app: the spec keeps the two apart (no UI
route on the Agent API's entry, no Agent API route on the UI's port), and the UI's app runs
its plain handlers on a shared pool of threads, where one session's slow call could hold up
another's. The path is the record's decision 3 (Q-12, decided 2026-12-02): always under
`/tmp`, one per `LADO_HOME`, a fixed length whatever `LADO_HOME` and `TMPDIR` are.

Options weighed for the listener (`design.md` D1):

- A (taken): the standard library's threading Unix-socket server with its HTTP/1.1 request
  handler, a thread per connection, beside uvicorn in the same process. No dependency, no
  shared pool: a connection holds only its own thread. Long-term cost: a small HTTP layer of
  our own (headers, the size cap, JSON errors), which the later parts of the Agent API grow
  route by route.
- B: a second uvicorn server on the Unix socket with an app of its own. Reuses the ASGI
  stack, but plain handlers share anyio's pool (40 threads by default) across every session:
  a session that hangs 40 calls stops all others, against the epic's rule that one session
  never slows another; async handlers would need every `agent_api` call made async.
- C: a mount on the UI's FastAPI app. Refused by the spec (no UI route on the entry, no Agent
  API route on the UI's port).

## What Changes

- `lado server` listens on `/tmp/lado-<uid>/api-<h>.sock` (`<h>`: the first 12 hex digits of
  the SHA-256 of the resolved `LADO_HOME`), the socket 600 in the folder `lado-<uid>` 700,
  beside the UI's port; the path is in `server.json` as `agent_api`. The parent is always
  `/tmp`; the starter's `TMPDIR` is not used.
- The folder is checked as the agents' temporary folders are (not a link, a folder, the
  user's own), by one check both share. A folder that fails it stops the server at its
  start, naming the path and the way out; nothing listens and no `server.json` is written.
- A thread of the server checks the socket every 2 s and makes it again when a cleaner of
  temporary files removed it. A folder that fails the check while the server runs leaves the
  UI serving, writes one line to `server.log` and the error journal per change, and is tried
  again.
- The protocol's entry rules: HTTP/1.1 with JSON bodies; the size cap before any read of the
  body (413); strict parsing of known fields and types (400 naming the field); the integer
  `Lado-Api-Version`, the server serving its version and the one before it when there is
  one, 409 naming them otherwise; `Authorization: Bearer <token>` on every route, 401 with a
  fixed reason before any read of `lado.db` when it is missing or LADO's key did not make it,
  and 401 "another launch" when its launch is not the agent's current one. The session,
  agent and launch come from the token alone.
- Routes that call `agent_api`: `POST /hook/event`, `POST /hook/done`, `GET /mcp/tools` (the
  tool set), `POST /mcp/ready`. Every other path is 404.
- A connection never holds up another: no lock in the listener, a thread per connection.
- `docs/design/agent-api.md`, `docs/design/ui.md` ("Server"), `docs/design/modules.md`, and a
  CHANGELOG line for the refused start.

## Scope

In: the listener, the path and its folder check, the periodic check, the four routes, the
entry's rules (size, parsing, version, token), `server.json`'s field, docs, CHANGELOG.

Out of scope:

- The client's transport and the switch `LADO_AGENT_API=server` in the hook and `lado mcp`:
  the next part of the Agent API; until then no agent reaches the socket.
- Event ids (`Lado-Event-Id`) and their store, `Lado-Wait`, the on-disk queue: they need a
  schema step and the client; their own parts.
- Marking a launch refused (a 409 or 401 with the launch's token valid, the feed's notice):
  the part on refused hooks; here a refusal changes nothing.
- 503 while the server stops: the client that retries on it comes first.
- `POST /mcp/call`, `GET /operations/<id>`, `POST /errors`: with the tools and the client's
  error journal; 404 until then.
- TCP and the socket inside an agent's container: decided where agents first run in a
  container (the record's decision 10).
- `lado doctor`'s check of the server: with the automatic start of the server.
- Removing a socket file a killed server left: the next start replaces it, and the systems'
  cleaners of `/tmp` remove it; `lado server stop` and a normal exit remove it.

## Capabilities

### Modified Capabilities

- `agent-api`: the entry's version rule for the first version, the token rule's order of
  reads; new requirements for the socket's path and folder, the refused start, the socket
  made again, and connections that never hold each other up.

## Impact

- Code: `src/lado/server/agent_socket.py` (new), `src/lado/server/run.py` (`serve`),
  `src/lado/providers/base.py` (the folder check shared with `make_temp_dir`),
  `src/lado/agent_client.py` (`API_VERSION`).
- Tests: `tests/test_agent_socket.py` (new, unit), `tests/test_temp_dirs.py`,
  `tests/integration/test_server_process.py`.
- No schema change, no new dependency. A minor release: a new entry of the server and a
  start it now refuses.
