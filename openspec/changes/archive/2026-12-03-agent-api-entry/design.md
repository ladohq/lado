## Context

`lado server` (`src/lado/server/run.py`, `serve`) holds `server.lock`, binds the UI's TCP
port, writes `server.json` and runs uvicorn with the FastAPI app of `server/app.py`; a
`housekeeping` thread does its chores every `telemetry.KICK_EVERY` (10 minutes). The hook's
and `lado mcp`'s server half is `agent_api.py`: `hook_event`, `hook_done`, `mcp_refusal`,
`mcp_tool_set`, `mcp_ready`, each called today in the agent's own process by
`agent_client.py` with the launch's token and a `HookCall` or `McpCall`. The token
(`agent_token.py`) is `v1.<key id>.<payload>.<mac>`, checked by `verify` against a key file
in `LADO_HOME/agent-api/keys/`, without `lado.db`. The agents' temporary folders are
`<parent>/lado-<uid>/<session>/<agent>`; `providers/base.make_temp_dir` refuses a
`lado-<uid>` that is a link, not a folder or another user's.

The protocol is `openspec/specs/agent-api`; its earlier design (archived change
`agent-api-protocol`, D1 to D16) named the headers and the routes. The record
`docs/design/agent-api.md` decided the process model: decision 3 the socket's path, decision
11 a thread per connection on an entry of its own.

## Goals / Non-Goals

Goals: the entry in the server, its path and folder, its rules (size, parsing, version,
token), routes over today's `agent_api`, the socket kept in place while the server runs, and
no connection ever holding up another.

Non-goals: any client (the next part), event ids and their store, `Lado-Wait`, the queue,
marking a launch refused, 503 while stopping, TCP, the tool call and operation routes. See
the proposal's Out of scope.

## Decisions

- **D1. The listener: the standard library, a thread per connection.** A
  `socketserver.ThreadingUnixStreamServer` with an `http.server.BaseHTTPRequestHandler`
  subclass, `protocol_version = "HTTP/1.1"` (keep-alive), `daemon_threads = True`, its
  `serve_forever` in a thread of its own beside uvicorn. Options: (a) **this**; (b) a second
  uvicorn server on the socket (plain handlers share anyio's pool of 40 threads across all
  sessions; async handlers would need `agent_api` made async); (c) a mount on the UI's app
  (refused by the spec). Reason: no dependency, no pool shared by sessions, the record's
  decision 11.
- **D2. One module, `src/lado/server/agent_socket.py`.** It holds the path
  (`socket_path`), the folder's check as the server uses it, the listener (`Entry`: bind,
  serve, replace, close), the periodic check and the routes. `run.serve` calls it; nothing
  else does. It imports `agent_api`, `agent_client`, `agent_token`, `state` and the shared
  folder check; nothing of the UI's app. Reason: the UI's modules stay untouched, and the
  later parts (queue, ids, tool calls) grow in one place.
- **D3. The path.** `socket_path(home, uid, parent="/tmp")` returns
  `Path(parent) / f"lado-{uid}" / f"api-{sha256(str(Path(home).resolve()).encode()).hexdigest()[:12]}.sock"`;
  the server calls it with the default parent only; `parent` exists for unit tests. The path
  is written and used as computed, never resolved: on macOS it stays `/tmp/...` (35 bytes
  with a 3-digit uid, 42 with a 10-digit one) though `/tmp` is a link to `/private/tmp`.
  No length check and no hint about `TMPDIR`: the length does not depend on any setting.
- **D4. One folder check for agents and the server.** `make_temp_dir`'s check of
  `lado-<uid>` moves to `providers/base.own_folder(root: Path) -> None`: make it with mode
  700 when missing (`FileExistsError` ignored, as two makers may race), `lstat`, raise
  `UnsafeTempDir` with `"<root> is a link"`, `"<root> is not a folder"` or `"<root> belongs
  to uid <owner>"`, then `chmod 700`. `make_temp_dir` calls it; its texts and tests stay.
  The server turns `UnsafeTempDir` into a `LadoError` of the text the human chose (see
  "Questions for the human"). Reason: one source of truth for what a safe `lado-<uid>` is.
- **D5. The order at the start.** In `run.serve`, after `server.lock` is taken and the UI's
  token read, and before the UI's port is bound: check the folder, bind the socket. A refusal
  raises before any port is bound and before `server.json` is written. `server.json` gets
  `"agent_api": "<path>"`. The listener's thread starts with the `housekeeping` thread; the
  `finally` of `serve` closes it and removes the socket.
- **D6. Binding without a window.** Bind a new socket at a temporary name in the folder
  (`.api-<h>.<8 random hex>.sock`), `os.chmod` it 600, `listen`, then `os.replace` it onto
  the path, and record the path's `(st_dev, st_ino)`. A socket file left at the path by a
  server that was killed is replaced (`server.lock` proves no other server of this home
  runs). No umask change: it is process-wide and the UI's threads run. Reason: the path is
  never absent or of another mode while a replacement is made, and the identity tells "our
  socket" from a file put there since.
- **D7. The periodic check: every 2 s in a thread of its own.** `CHECK_EVERY = 2`. Each
  tick: `own_folder(folder)`; then `lstat` the path and compare its identity with the
  recorded one. Gone or another file: bind anew (D6), start the new listener's thread, then
  `shutdown` and `server_close` the old one (connections it accepted finish in their own
  threads). A folder that fails: the UI keeps serving, the listener stays as it is (its file
  is unreachable), and the failure's text is written to `server.log` (stderr) and the error
  journal (`telemetry.record("server:agent-socket", ...)`) only when it differs from the
  last tick's, and once when it clears ("made the Agent API's socket again"). Options:
  `housekeeping`'s 10-minute tick (an outage of up to 10 minutes after a cleaner); a stop of
  the whole server (the UI lost for no fault of its own). Reason: an `lstat` every 2 s costs
  nothing, and the client's retries (10 s) outlast it.
- **D8. Version.** `agent_client.API_VERSION = 1` (the client needs it and must not import
  the server). The server serves `{API_VERSION, API_VERSION - 1}` without 0, so `(1,)`
  today. The header is read as `[0-9]+` only (`1.0`, ` 1`, `-1`, empty: unknown). Every
  answer carries `Lado-Api-Version: 1`; a 409's body is `{"error": "unsupported version",
  "versions": [1]}`. Unit tests of the previous version patch `API_VERSION` to 2.
- **D9. The order of the checks.** For every request: (1) the route: an unknown method and
  path is 404, nothing read; (2) the version: 409; (3) `Authorization`: missing or not
  `Bearer <token>` is 401 `"no agent token"`, no file read; (4) `agent_token.verify`: 401
  with its fixed reason (`malformed`, `unknown version`, `unknown key`, `bad signature`),
  only the key file read; (5) `Content-Length`: missing on a route with a body, or
  `Transfer-Encoding` present, 400 `"Content-Length required"`; over the cap 413; (6) the
  body: not UTF-8 JSON, not an object, a field missing, unknown or of the wrong type, and a
  bad `Lado-Age`: 400 naming the field; (7) the launch: `state.get_agent(session, agent)`
  with another instance than the token's is 401 `"another launch"`; no row goes on as
  in-process (a hook gets no answer, the tool set is `none`); (8) the route's call. Nothing
  before (8) writes any state. Reason: the spec's "before any read of `lado.db`" for (3) and
  (4), the version "whatever the token", and the size before the body.
- **D10. Identity from the token alone.** No header or body field names a session, agent,
  launch, role or tool set; the handler builds `HookCall` and `McpCall` from the token's
  claims and passes the token on to `agent_api`, whose own check then passes. The later part
  that marks a launch refused reads the launch from the token's payload when its key is
  gone. Reason: the spec's "the token alone decides"; a second source of the identity would
  have to be checked against the first.
- **D11. Routes and bodies.** The cap is 8 MiB (`MAX_BODY`), above any hook payload LADO
  has seen (a CLI's tool output, a fingerprint of a large worktree).
  - `POST /hook/event`, header `Lado-Age` (seconds, a finite float ≥ 0, required), body
    `{"native": str, "payload": str, "snapshot": null | {"fingerprint": F} | {"failed":
    str}}`, `F` the shape `fingerprint.take` returns (`head` and `branch` str or null,
    `main` null or [str, str or null], `refs` and `files` objects of str to str). The call's
    `began` is `time.monotonic() - age`, `started` `time.time() - age`. Answer 200
    `{"answer": null}` or `{"answer": {"output", "provider", "where"}}`.
  - `POST /hook/done`, `Lado-Age` as above, body `{"native": str, "answer": null |
    {"provider": str, "where": str}, "failure": null | str}`; `failure` becomes a
    `ClientFailure(text)` exception for `agent_api.hook_done`. Answer 200 `{}`.
  - `GET /mcp/tools`, no body: 200 `{"tool_set": str}` from `agent_api.mcp_tool_set`. The
    protocol's tool list with schemas joins this answer with the tools' part.
  - `POST /mcp/ready`, body `{}`: `agent_api.mcp_ready`, 200 `{}`.
  `Lado-Event-Id` and `Lado-Wait` are not read yet; HTTP ignores headers it does not know.
- **D12. Errors and logs.** Every answer but 200 is `{"error": "<fixed reason>"}` (a 400
  names the field). An unexpected exception in a route is 500 `{"error": "internal
  error"}`, journaled as `agent-api:<route>`, its trace to `server.log`, never to the client.
  The handler's own request log is off (`log_message` writes nothing): a request line holds
  no token, but nothing of a request goes to `server.log` but errors. A refused token (3,
  4, 7) writes one line to `hooks.log`, `agent-api <route>: agent token refused: <reason>`,
  through `telemetry.bounded_append` as `agent_token._log` does; (4) and (7) are journaled
  as `agent_token.refusal` journals them. Never the token's text.
- **D13. Connections.** A connection's socket gets a 60 s timeout while a request is read
  (`timeout = 60` of the handler): a client that stops sending frees its thread then. The
  route's call has no timeout of the listener's: the protocol's `Lado-Wait` bounds it in its
  part. No lock of the listener's; `state`'s SQLite connections are what calls share, as in
  one process today.
- **D14. Stop.** `serve`'s `finally` stops the check's thread, `shutdown`s and
  `server_close`s the listener, and removes the path when its identity is still the
  recorded one. Connections in flight end with the process, as the UI's requests past
  `SHUTDOWN_GRACE`.
- **D15. Docker.** Nothing changes: the container's `/tmp` is its own, the server is its
  command, and the folder is made by its user.
- **D16. Release.** A minor: the server has a new entry and a start it now refuses. No schema
  change, no dependency.

## Questions for the human

Asked as one card (question #10055, 2026-12-03); the human took every recommendation.

1. The scale: full.
2. The refused start's texts, the line `lado server` exits with (and `lado ui` shows after
   "the LADO server ended as it started"), `<root>` being `/tmp/lado-<uid>`:
   - a link: `cannot open the Agent API: <root> is a link; LADO uses only a folder of your
     own there: remove the link and start the server again`;
   - not a folder: `cannot open the Agent API: <root> is not a folder; LADO uses only a
     folder of your own there: remove the file and start the server again`;
   - another owner: `cannot open the Agent API: <root> belongs to uid <owner>; LADO never
     uses another user's folder: ask that user or the machine's administrator to remove it,
     then start the server again`.
   No setting changes the path: removing what is there is the only way out.
3. A folder that fails while the server runs: the UI keeps serving, the Agent API is
   unreachable, the server tries again every 2 s, and `server.log` and the error journal get
   one line per change of the failure, not per tick (D7). No feed notice yet: no client uses
   the socket; the notice of an unreachable server comes with the queue.
4. A minor release, and this CHANGELOG line under `### Improved`:
   `**The LADO server refuses a temporary folder that is not yours.** lado server (and lado
   ui, which starts it) now keeps a folder /tmp/lado-<uid> for its agents' connection and
   stops with its path when that path is a link, a file or another user's folder: remove it
   and start again.`

## Risks / Trade-offs

- A listener of our own (D1): the HTTP framing is the standard library's, our code only
  reads headers and bodies by its rules; tests cover each refusal.
- The 8 MiB cap is a first guess; a larger hook payload is refused 413 and, once the client
  exists, logged and lost for a notification. The client's part measures it.
- `/tmp/lado-<uid>` is shared with the agents' temporary folders where their parent is
  `/tmp`: an agent could remove the socket. Agents run as LADO's user and can do worse
  today; the periodic check makes it again.
- A server that refuses because of a stale foreign folder also loses its UI, although no
  client uses the socket yet: the human chose a refused start over a silent fallback.

## Test layers for the build

- Unit (`tests/test_agent_socket.py`, a real listener on a socket under `tmp_path`'s short
  parent, `agent_api` calls patched where only the entry is tested): the path's shape and
  length (long `LADO_HOME`, long `TMPDIR`); the folder check (link, file, another owner);
  each version case; no, malformed, forged, another launch's token; unknown route, a UI path;
  413 with a declared length over the cap and no body sent; 400 for broken JSON, a non-object,
  an unknown field, a wrong type, a bad `Lado-Age`; nothing written by any refusal (no
  `lado.db` opened for 404, 409, 401 of (3) and (4)); a hook event through the socket with
  `fake_tmux` gives `agent_api.hook_event`'s answer; the socket removed and made again by one
  tick; the folder made a link: one log line over three ticks, the socket made again after
  it is fixed; a half-sent request and a waiting call do not delay a second connection.
- Unit (`tests/test_temp_dirs.py`): `make_temp_dir`'s tests pass unchanged over `own_folder`.
- Integration (`tests/integration/test_server_process.py`, the real `lado server`): the
  socket 600 in a folder 700 and named in `server.json`; a UI route on the socket 404 and
  `/hook/event` on the UI's port not the Agent API; no token 401 and `lado.db`'s mtime and
  the agents' rows unchanged; the socket removed and answered again within 5 s; the start
  and `lado server stop` remove nothing but the socket file. The refused start on a link,
  a file or another user's folder stays at the unit layer: the real `/tmp/lado-<uid>` is
  shared by every test of the machine, and the manual check runs it on both systems.
- The negative tests first red: the integration test of the socket's mode and the unit test
  of no token are written and run before the listener exists, and fail.
- Manual (the pull request's checklist): macOS by the human, Linux on `lado-check`.
