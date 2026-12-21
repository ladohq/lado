# LADO web UI: design

Status: draft, agreed with the human on 2026-10-03 (ROADMAP.md). Each UI task's
design starts from this file and updates it; what is decided here holds for every task.

## Goal

A local web UI (`lado ui`) that shows what a session's agents do and lets the human act:
answer gates, write to any agent, see who waits for them, and later watch an agent's
terminal. The agents keep running in tmux; tmux, `lado answer` and the popup stay. The UI adds
a surface, it takes nothing away.

## Principles (every UI task is reviewed against them)

1. **The UI talks only to LADO's API.** No local paths, no reading files or the database
   from the UI, no "the server is on this machine". The server's address is configured, not
   assumed. This keeps a later remote or cloud setup (LADO on a server, workers in the
   cloud, or both) open.
2. **Authentication is its own layer** (`lado/server/auth.py`, the only place that checks
   it). Now: a token of the LADO_HOME, kept until `lado server --new-token`, checked on
   every API request (and later every WebSocket): a cookie named after the server's port
   (`lado_token_<port>`, so two LADO servers on one machine do not log each other out) or
   `Authorization: Bearer <token>`. A connection that changes something is also checked
   for its Origin (`Guard.check(conn, changes=True)`, for any HTTP connection: the
   terminal's WebSocket, the composer, answers to questions and gates): only a page of the
   server itself, whose Origin's authority (host and port, the scheme aside) is the
   request's own `Host` (a request with an Origin and no Host is refused); no Origin only
   with a Bearer token (a client that is not a browser). The server does not know the names
   it is reached by (`--host 0.0.0.0`, an SSH tunnel to another local port, a TLS proxy that
   keeps the Host), so it compares the two headers instead of a list; a page of another
   name that resolves to it (DNS rebinding) passes this check but has no cookie. Later the
   layer can be replaced by a real login for a remote host without touching the rest.
3. **One change feed: "changes after id N".** The UI learns about changes from one stream,
   never by polling lists. SQLite triggers write every insert, update and delete of the
   tables the UI shows (sessions, agents, messages, runs, gates, notes, kits,
   marketplaces; of events, the flow runs' new ones) to the journal
   `changes` in the writer's own transaction, so a write by any process (CLI, hooks, MCP
   server, session loop) reaches the UI, and no code path can forget to report one. What
   the UI shows but no table keeps (a session's `tmux_gone`) is derived: the server
   computes it and sends its changes itself (the table of derived fields, Server below).
   Where the server gets changes from sits behind one interface (`server/feed.py`), so
   remote workers can later send events over the network instead of writing a local
   SQLite.
4. **An agent's terminal is the runtime's.** The terminal stream comes from where the agent
   runs (a local tmux window today, another host later); the UI sees one WebSocket. An
   agent without a terminal (ACP) simply has none.
5. **The human's actions go through the core.** Answering a gate calls `runs.answer`, a
   message from the human goes through the same queue and delivery as agents' messages
   (sender `human`). No logic of its own in the UI.
6. **Events, not screens; no silent drops.** As in AGENTS.md: the UI never reads a
   terminal to learn a status, and an action that fails says so.

## Decisions

| # | Question | Decision | Why |
|---|---|---|---|
| D1 | Frontend stack | React + TypeScript + Vite | Agents write it best; xterm.js and a later desktop shell fit; the built bundle ships in the wheel, users need no Node |
| D2 | Server | FastAPI on uvicorn (Starlette, uvicorn and pydantic already come with `mcp`) | Typed requests, an OpenAPI schema from which the UI's TypeScript types are generated: one contract for the UI and later remote clients |
| D3 | Realtime | Server-Sent Events for the change feed (resumable from the last id); a WebSocket only for terminals | One transport per job; no second channel with other topics |
| D4 | Who the human writes to | Revised again 2026-10-03 (D7): the human writes in the session's Activity chat, to the supervisor by default, through LADO's message queue (sender `human`); to another agent only through the same queue | One way to write; nothing typed raw into a working agent |
| D7 | How the human and the agents talk | A chat in Activity, not the supervisor's terminal: the human is a participant of LADO's messages; agents write to `human` with `send_message`, ask with options through `ask_human`; flow gates are cards in the same feed; the terminal stays beside it for watching and stepping in | Works with any provider, over ACP and in the cloud; the human's draft never mixes with agents' messages; gates and questions where the talk is |
| D5 | API layout | Everything under `/api`, the bundle served by the same server | No dev proxy that must mirror every route |
| D6 | Desktop app | Later (task 9); the browser first | A bundled server is heavy; the browser covers the need |

## Server

Decided in task 1 (2026-10-03). One UI server per `LADO_HOME`, the same for the browser, the
later desktop app and a later cloud setup; the UI is its client.

- `lado server` runs it in the foreground; `lado ui` starts it in the background when none
  runs (a process of its own, like the session loop), waits until `/api/health` answers
  (on a timeout it names the log) and opens the browser on the link (`--no-open` prints
  it). `lado server stop` ends it (in `server` mode not while sessions started in that mode
  run, without `--force`: docs/cli.md). A `lado ui --port N` while the server runs on
  another port restarts it on port N outside a container, and is an error naming its
  address in one.
- Beside the UI's port the server listens on the Agent API's socket,
  `/tmp/lado-<uid>/api-<h>.sock` (`server/agent_socket.py`, [agent-api.md](agent-api.md),
  "The entry as built"), opened before the port and named in `server.json` as `agent_api`;
  no UI route is reachable on it, nor an Agent API route on the port. A `/tmp/lado-<uid>`
  that is a link, a file or another user's folder stops the start before the port is
  taken, with its path and the way out (`lado ui` shows that line).
- Versions: an upgrade (`uv tool upgrade lado`) leaves a running server on its old Python
  code while it reads the new bundle from disk, so the page would get an API it does not
  know. `lado ui` therefore restarts a server whose version (`server.json`) is not its own:
  it stops it, starts a new one on the same port and says so on stderr (`lado: restarted the
  LADO server: <old> -> <new>`); when the stop fails, it exits with an error naming
  `lado server stop --force`. The bundle knows the version it was built for (`__LADO_VERSION__`,
  taken from `pyproject.toml` by `web/vite.config.ts` at build time) and compares it with
  `/api/health`'s each time the change feed opens: when they differ, every page shows a
  banner (`role="alert"`) that names both versions and offers to reload the page (a
  Reload button): mostly the tab is the old one, opened before an upgrade. The tab keeps
  the server version it reloaded for (`sessionStorage`); when the versions still differ
  after that reload, the banner says to run `lado ui`, which restarts the server on its
  version. A list a
  page cannot load (e.g. a 404 from an older server) shows the API's error, never an empty
  page.
- A newer LADO: `GET /api/update` (`UpdateInfo`: `current`, `latest`, `available`,
  `released`, `checked_at`, `error`; `running`, an update holds `update.lock`;
  `can_update` and `why_not`, from `self_update.refusal`, the CLI's too; `by_hand`, the
  commands without an installer, empty in a container; `container`,
  `update.in_container`; `last`, the latest `update-result.json`) gives what the
  daily update check found (`lado.update.check`, the rule `lado ls` and `lado doctor`
  share; a plain `def`, so its look at PyPI holds up no other request). Asked each time the
  change feed opens; a newer version marks `live` (System panel, below); no line under the
  top bar. `POST /api/update/check` (under `Guard.changes`: it goes to the network) looks
  now, past the day's cache (`check(force=True)`). `GET /api/update/plan` is the plan
  `lado update` prints (`UpdatePlan`, `self_update.plan`; 409 when no version is newer; a
  plain `def`). `POST /api/update {to}` (under `Guard.changes`) starts a detached `lado
  update --yes <to> --id <id>` of the server's own LADO (`self_update.start_detached`,
  its own process group) and answers 202 with that id, the time and update.log's path; 409
  when `refusal` says no (asked first, before PyPI) or `to` is not the plan's version. The
  update stops this server
  within seconds and starts it again, on the same host and port. `GET /api/health` has
  `started_at`, the server's start, kept in its memory only: a restart shows also when the
  version stayed the same (a rollback). `GET /api/system` (`SystemInfo`) is the system
  panel's facts (`doctor.system_info`, from what `lado doctor` checks) and `report`
  (`doctor.report`): Markdown to paste into an issue, with no server address, home path,
  repository path, session name, token or message, only "open to the network",
  "loopback only" or "in a container" and "LADO_HOME set" or "default home".
- Host (decided 2026-10-04): 127.0.0.1 by default; `--host` takes any IPv4 address or name
  (`lado server`, and `lado ui` for a server it starts), e.g. `0.0.0.0` to open the UI of a
  remote host from another machine. An IPv6 address is refused (not supported yet). A
  non-loopback address prints a warning on stderr (so in `server.log` too) that the server
  is open to other machines and the token travels unencrypted: plain HTTP, a risk taken
  knowingly until TLS and a real login come. What the server reports is decided by the
  address it took (`run.Listening`): a loopback one is reached by itself, `0.0.0.0` locally
  on `http://127.0.0.1:<port>`, another address by itself. From other devices (the link
  of Open on another device, below; decided 2026-10-18, LAD-94) one rule, the
  share-access spec's table: `LADO_PUBLIC_HOST` when set (a host name or IPv4 address;
  another value warns at the start, `lado: warning: LADO_PUBLIC_HOST is not a host name or
  address: …`, and counts as unset), else for `0.0.0.0` this machine's address in its
  network (`run.network_address`: the source address of a UDP route, found at each answer;
  without one the hostname), for another address that address, for loopback none. Both
  settings come only from the server's environment, nothing is kept on disk.
  Only a busy port (`EADDRINUSE`) moves on to the next one (for `0.0.0.0` also one busy on
  127.0.0.1: macOS would let both take it, and the local link would reach the other); an
  address not on this machine,
  a name that does not resolve or a port it may not take is an error `cannot listen on
  <host>:<port>: <reason>`. `lado ui --host H` while the server listens on another address
  (names resolved: `localhost` is 127.0.0.1) restarts it on H and its port, saying so on
  stderr (`lado: restarted the LADO server on <H>:<port> (it ran on <host>:<port>)`), with
  the start's throttle written before the stop so that no agent's hook starts one on LADO's
  default address in between (docs/cli.md); in a container it is an error naming its
  address, as the container's `.env` sets it; without
  `--host` it takes the running server wherever it listens, and for a non-loopback one
  prints the warning and, after the local link, `From another machine: <link>`, the link
  the server gives (`GET /api/access` with the token, so the server's environment decides,
  not the shell's; an older server without it: no line). The
  restart of a server of another version keeps its host and port. In a container
  (`LADO_CONTAINER`, decided 2026-10-14, LAD-63) the address does not decide who reaches
  the server, the port's publication does, which the container learns only from
  `LADO_LISTEN` (compose publishes the port on it and passes it in, LAD-94): a non-loopback
  one prints the warning naming `LADO_LISTEN:<port>`, a loopback one nothing; unset or not
  an IPv4 address, a note (`lado: note: ...`, `run.CONTAINER_NOTE`, also in `server.log`)
  naming the address inside the container, that the publication decides
  (`127.0.0.1:<port>:<port>`: this computer only), and that a link published to other
  machines carries the token unencrypted. The container cannot learn the host's name:
  `LADO_LISTEN=0.0.0.0` without `LADO_PUBLIC_HOST` has no link (`no-address`). `lado ui`
  there opens no browser: it prints the local link (with `--no-open` that one line only,
  the `From another machine` line then on stderr) and, without `--no-open`, `Open it in
  your browser on the host.`; the issue report's server line says `in a container`.
- Port: 8000, or the next free one up to 8020; `--port N` takes exactly N (busy: an error;
  0: any free port, as the tests use). A port is busy whether the kernel says so at bind or
  at listen: Linux lets two servers starting at once bind one port with `SO_REUSEADDR`, and
  the one that listens second gets `EADDRINUSE` and moves on (`run.bind`).
- One per `LADO_HOME`: the server holds an exclusive flock on `LADO_HOME/server.lock` and
  writes `LADO_HOME/server.json` (url, host, port, pid, version, agent_api, started: its
  time before it read the hooks' queues at its start; `url` reaches it from this
  machine, `host` is the address it listens on, 127.0.0.1 in a file of an older LADO
  without it; the health check, `lado server stop` and `lado ui` use `url`). The file
  counts only while the
  lock is held; with the lock free it is stale and removed, and `lado server stop` kills
  nobody. A second server refuses and names the first one's address.
- Token: `LADO_HOME/server-token` (owner only), made on the first start, replaced with
  `lado server --new-token`, or in the running server by `POST /api/access/new-token`
  (`Guard.changes`; LAD-94), swapped in the `Guard` at once (`Guard.renew`). An empty or
  whitespace-only file counts as missing and gets a new token, and the file is written
  atomically (a temporary file in `LADO_HOME`, then a rename: a reader sees the old token
  or the new one), so a failed write (a full disk) leaves the old file and stops the command
  with `cannot write the UI server's token to <path>: <reason>`; an empty token (Bearer,
  `?token=`, cookie) is always 401. After a new token every open event stream ends
  (`Hub.end_streams`) and every terminal socket closes with 4500 (`terminals.close_all`),
  so each reconnects and is checked against the token its browser has (a stream or
  terminal checked before the swap checks again once subscribed or registered, so none
  escapes); the answer sets the asking browser's cookie and is the new `AccessInfo`. Others
  get 401, a terminal 4401. `GET /api/access` (under the token, `no-store`, no CORS) is
  `AccessInfo`: `link` (`http://<address>:<port>/?token=<token>`, or null), `reason`
  (`loopback`, `no-address`, `unknown`), `port`, `container`, `listen` (`LADO_LISTEN` in a
  container) and `note` (the container note for `unknown`); without a link it holds no
  token. The link `<url>/?token=<token>` (`url` from server.json) sets the
  cookie (HttpOnly, SameSite=Strict, Path=/) and redirects (303) to `/`, so the token leaves
  the address bar. Every page of the UI takes `?token=` the same way (decided in task 2):
  `/sessions/lado/activity?token=…` sets the cookie and redirects to
  `/sessions/lado/activity` with the other query parameters kept, so a link from a
  notification leads straight to its page. The redirect
  is the path as it was sent, still encoded (`%2F` in a run's name stays), and a path on
  this server (leading slashes become one: `//host/x` goes to `/host/x`). A wrong token is
  401. `/api/health` needs no token.
- Pages and files (task 2): the bundle's files are at its top (`/favicon.svg`) or under
  `/assets/`. A path under `/assets/`, or one at the top with a file extension, is a file,
  served as it is or 404, never the page: an open tab that asks for a file an upgrade
  removed must not get HTML instead of JS. Deeper down a dot belongs to a name
  (`/sessions/a.b` is a page). `/api/<unknown>` is a JSON 404. Every other path gets
  `index.html`, and the UI's router shows the page or Not found.
- Endpoints that start or end processes (Launch and session control): `POST /api/sessions`
  (start), `POST /api/sessions/{name}/resume`, `POST /api/sessions/{name}/stop` and
  `DELETE /api/sessions/{name}` (forget) change state like the composer and are guarded
  the same way (`Guard.changes`: the token and the server's own Origin). The lookups the
  New session window makes (`GET /api/folders`, `/api/folders/recent`,
  `/api/repos-folder`, `/api/kits`,
  `/api/providers`, the stop and forget previews) need the token; `/api/providers` runs
  each CLI's `--version` on every request.
- Data only through `lado.state` and `lado.runtime`, no SQL in the server but the journal's
  read-only reader (`feed.Journal`, The change feed below). The server never
  migrates `lado.db`: every data endpoint first reads the schema version read-only and
  answers 503 for another one (older or newer), and `state.connect()` refuses another one
  itself (`state.SchemaError`, also a 503), so a change after that check migrates nothing.
- What the core refuses (`runtime.REFUSALS`: a `LadoError`, an `ArtifactError`, a `KitError`,
  a missing tmux) is a 400 from one exception handler, its `detail` the refusal's text
  (`runtime.refusal_reason`: its message, then each note of an undo that failed on a line
  of its own), and goes to no journal; nor does the feed's pass that meets a missing tmux
  (a start with no tmux, read between its insert and its undo), which only logs it; the
  feed journals its other errors, the core's other refusals among them. A route whose
  refusal has a shape of its own answers it first (a taken name 409 `Taken`, an unknown
  session or project 404, a kit's `Refused`, a model's 409 `ModelRefusal`). Any other exception, a tmux failure other than a missing
  tmux among them, is LADO's defect: 500 "Internal Server Error" and a line in
  `errors.jsonl` (`telemetry.record`, by its route's template).
- The API's OpenAPI schema is the contract: `web/openapi.json` and the UI's TypeScript
  types (`web/src/api.gen.ts`) are made from it by `make web-types` and committed; a unit
  test and `make web` fail when they are stale.
- The bundle (`web/`, built by `make web` into `src/lado/server/static/`, git-ignored)
  ships in the sdist and the wheel; `make dist` checks both, in CI on every PR and before
  a release. Without a bundle the server and `lado ui` warn and name `make web`; the API
  works.
- A server started in the background writes its output and request errors to
  `LADO_HOME/server.log` (owner only; no access log, which would hold the login link's
  token). When it ends while `lado ui` waits for it, `lado ui` says so at once with its
  last log line (no exit code: the server is no child of `lado ui`'s, which watches its
  pid). A stopping server ends every open event stream first (an
  event stream never ends by itself; a stream opened during the shutdown ends at once),
  then waits at most a second for the other open requests: a stop with a tab open is as
  fast as one without, and the browser reconnects as after any end of its stream.

### The change feed

Decided in the live updates task (2026-10-03).

- **The journal**: `changes(id, kind, session, key, op)` in `lado.db` (from schema 12), written
  by triggers on the six tables. `kind` is the table, `key` the row in its session (an
  agent's or run's name, a message's, gate's or note's id, `''` for the session). An update
  of an agent that changes `seen_at` (every hook sets it, alone) is no change. The journal
  keeps the latest `state.CHANGES_KEPT` (100 000) changes: each insert drops the older
  ones, in the writer's transaction; the server only reads. From schema 14 (the Layout
  task) `events` is in it too, key its `id`, but only inserts and only a flow run's events
  (`WHEN NEW.run IS NOT NULL`, `state.RUN_EVENT`): an agent's `status` event would double
  the journal, as its `agents` row is recorded already. A trigger's condition stays in
  `lado.db` as the trigger was made (`state.JOURNAL_WHEN`).
- **The source** (`server/feed.py`, `Source`): "the changes after position N", "the latest
  position". Now `Journal`, which reads `lado.db` read only and creates nothing (no
  `lado.db` yet: no changes, the stream waits). One hub per server reads it every 0.25 s
  while a stream is open, off the event loop, and hands each batch to every stream. A
  batch keeps one change per row (kind, session, key) with its latest id. Before each
  batch it checks the schema version; another one ends the open streams, and a new one is
  answered 503. A read that fails is written to the log once with its traceback, then only
  counted (the session loop's rule); after 3 failing reads in a row the open streams end,
  and a new one is answered 503 with the error while the source cannot be read, so the UI
  shows why instead of a stream that stays open with nothing in it.
- **`GET /api/events`** (Server-Sent Events, behind the token; 401 and 503 as the REST
  API): `id: <journal id>`, `event: change`, `data: {kind, session, key, op, item}`.
  **`item` is the row as it is now, in the form of its REST model, or null when the row is
  gone, whatever `op` says**; the UI uses only `item`. A kind without a REST model yet
  (runs, notes until their tasks) has a null item; an agent's is its
  `AgentInfo`, as `GET /api/sessions/{name}/agents` gives it, a message's its
  `MessageInfo` (any message: each window of the store takes those its filter takes), a
  run event's its `RunEventInfo`, a gate's its `GateInfo` (`models.gate_info`, as
  `GET /api/sessions/{name}/gates` gives it: a closed gate's item replaces the open one's,
  it is never null), an artifact's its `ArtifactInfo` (`artifacts.of_artifact`, with its
  latest record). One table in `feed.py`, `ALSO`, says which change also
  changes another item: a change of `agents`, `gates` or `messages` also sends the
  session's (it counts its agents and what waits for the human in it, `waiting`); another,
  `OWNER`, the one item a row belongs to: a new `artifact_records` row sends its
  artifact's item (its new latest record). Each
  session item asks tmux for its status (`runtime.session_status`); a batch is collapsed
  first, so that is once per session in a batch. A comment line every 15 s keeps a quiet
  stream open. An item that cannot be built in full is sent without what failed, with the
  problem named (`problem` of a run whose flow snapshot cannot be read, `runs.SnapshotError`:
  no `states`; of its open gate: no `reads`), and the error is logged once per message, so
  one bad row never stops the feed or a list endpoint.
- **The start of a stream**: the position is the `Last-Event-ID` header (the browser's own
  reconnect) or else `?after=N`. Without a position, or with one the journal no longer has
  (dropped, or ahead of it), the stream starts with `event: reset` whose `id` is the latest
  position, taken before it is sent; the UI loads its data on reset (the first load and
  the load after a gap are one path) and gets every change after it. With a position the
  journal has, the stream sends what came after it, then the current value of every
  derived field.
- **Message windows** (feature/chat-paging, 2026-10-05): a session's messages grow without
  end (5 MB for session `lado` on 0.18.0), so no page loads them whole. `GET
  /api/sessions/{name}/messages` takes the kind (`with=human`, `agent=<name>`: from and to
  it), id cursors (`before`, `after`), times (`since`: from the start of its second;
  `until`: to the end of its second, so a time with milliseconds keeps a row of the same
  second; ISO 8601, another value 422) and `limit` (the latest n; without it every message
  that matches), all in SQL (`state.MessageFilter`, `state.message_page`; no index: `ORDER
  BY id DESC LIMIT` walks the rowid). It answers `MessagePage {items (oldest first),
  earlier}`: whether messages of the kind and times (cursors aside) come before the first
  item. The store (`live.ts`) keeps windows by session and filter (`watchMessages`): the
  latest page when one opens; `loadEarlier` (the page before its first message, one at a
  time); `loadUpTo` (from a message id or a time up to the window, one request). A
  window's `from` is the time from which it holds every message of its kind (null when it
  holds all). The feed's rule (`matches`, the server's filter in the browser; one case
  table, `web/src/messageFilter.cases.json`, checks both): a change the filter takes is
  added after the last item, put in its place inside the window, and left out before it
  while earlier ones are not loaded; one it does not take, or null, leaves it. While any
  load into a window runs, its changes wait and are applied after the last one, as a whole
  list's are. On `reset` a window loads again from its first message (`after=<first - 1>`),
  so it keeps what the human scrolled back to. Other lists (agents, events, gates, runs,
  notes) stay whole; notes are next (BACKLOG.md).
- **Derived fields**: the hub computes them every 3 s and sends a change when one differs
  from its last value. Such a synthetic change has no `id:` line: the browser keeps its
  position, and no journal id is taken or repeated. The snapshots after a resume make sure
  a change while no stream was open is not lost; they are idempotent. Every field the UI
  shows that no table holds belongs in this table (`feed.DERIVED`):

  | Field | Computed by | From |
  |---|---|---|
  | `sessions.status` (`tmux_gone`, `loop_down`; not of a stopped session) | `runtime.session_status` | tmux, the session loop's lock |

- **The UI**: the shell opens one `EventSource` per browser tab and keeps the store
  (`web/src/live.ts`) the sections read; a section opens no stream of its own and never
  polls. A change that comes while a reset's load runs is applied after it. The browser
  reconnects by itself only after a network error; when the server refused the stream
  (401, 503), the shell asks the stream's own address why (`api.ts`, `probeStream`: only the
  answer's head; the rest of the API may work while the feed does not), shows it, and
  opens a new stream after
  3 s from the latest journal id it got (`?after=`); after a 401 it shows how to get in and
  stops. `LOST_AFTER_MS` (2 s) after the stream goes the store says `lost`, which the top
  bar's mark and every button that writes read (A lost connection, below): a shorter drop
  changes nothing on the screen. A load that fails keeps what the page shows, its error only
  with nothing to show, since a failed reload would take the open gates and their comments;
  whatever failed loads again when the stream opens after a drop, as a resumed stream sends
  no reset.

### Terminal

Decided in the agent terminal task (2026-10-03).

- **The core** (`lado/terminal.py`): `open(session, agent, mode)` gives a `Terminal` (read
  its output, write input, resize, follow the window's size, close; blocking, so the server
  reads it in a thread), which raises `NoTerminal` with the reason when there is none (unknown agent, session stopped, window gone; later an agent over ACP).
  `ended()` tells whether a terminal that ended is gone for good. tmux commands only in
  `tmux.py`; in `server/` only the endpoints (`terminals.py`: the socket's protocol).
- **A viewer per terminal**: a tmux session of its own whose only window is the agent's,
  linked in (`link-window`), and one `tmux attach` client to it on a pty. The order:
  `new-session` together with its labels in one tmux call (`@lado-viewer 1`,
  `@lado-home <LADO_HOME>`, `@lado-session <session>`: it never exists without them), then
  `link-window`, then its own shell window is killed, then its settings: `prefix None`,
  `prefix2 None`, `status off`, `key-table lado-viewer` (a table of its own, only the wheel
  bound; tmux's own tables are not changed), `mouse on` only in control. A viewer cannot
  reach another agent's window. When the agent's window is gone (`lado stop` killed the
  session already) the link fails: `NoTerminal`, and the viewer is removed.
- **Never a read-only client**: with a read-only client attached, tmux takes it for the
  client of LADO's own commands and refuses `send-keys` ("client is read-only"), so no
  message would be delivered. View is enforced by the server (it never writes to a view's
  pty) and the UI (it sends no input in view).
- **Stop and cleanup**: `lado stop` kills the session's tmux session first, marks it
  stopped, then kills its viewers (they hold the agents' windows); a start after the tmux
  session is gone kills them too. A viewer's client then ends, and its socket closes for
  good with `session "<name>" is stopped`. `kill-window` (finishing a worker) closes the
  window in every session, so its viewer ends with it. The server, as it starts, removes
  the viewers of its LADO_HOME a server that died left. Viewers are found only by their
  labels, never by name: a LADO session named `lado-view-x` and another LADO_HOME's
  viewers stay.
- **The socket**: `/api/sessions/{name}/agents/{agent}/terminal?mode=view|control`.
  Another Origin is refused before the upgrade (Principle 2); without the token the socket
  opens only to say why. From the server: the output as binary frames, `{type: "size",
  cols, rows}` (first, and in view when the window's size changes) and `{type: "error",
  reason}`; from the browser `{type: "input", data}` and `{type: "resize", cols, rows}`,
  only in control (in view, and for a frame it does not know, an error frame; the socket
  stays open). Backpressure: the pty is read again only after the last output was sent.
  Close codes: 44xx for good with the reason (4401 no token, 4400 unknown mode, 4404 no
  terminal), shown, no reconnect by itself; 45xx for now (4500 the terminal closed, 4503
  lado.db of another schema), the UI opens a new socket after 2 s.
- **Reconnect** (the UI polish, 2026-10-03): a terminal closed for good shows
  **Reconnect** beside its reason, which opens a new socket in the same tab (the
  supervisor's tab cannot be closed, so it would stay dead otherwise). It also opens again
  by itself when its agent comes back or changes in the session's agents (the panel
  follows them on every tab): a resumed session's supervisor, not ready at first, is live
  with no reload. The agent as it was at the close is kept, so an agent that
  still has no terminal is not asked again until it changes. Reconnect always opens in
  view. The reason shows once: the error frame the server sends before such a close is
  not shown again as a notice beside it (a notice with another text still shows).
- **A stopped session's terminal** (LAD-196, LAD-189 spec §5, frame g5-term): each tab shows
  `Viewing` and, on `--term-ground` in mono 13, muted in both themes (`--term-ink` 65 % into the
  ground; `--muted` follows the page's theme, not the terminal's dark ground), "Agent not
  running — resume the session to start it" (`StoppedTerminal`, `data-link="stopped"`). No socket opens, as it could only fail,
  so there is no Reconnect and no Take control. A stop ends control and Expand, closes a phone's
  terminal and drops the terminals made; when the session runs, the tab shown in the open panel
  makes its terminal again, by itself. A session whose tmux session is gone keeps the bar above.
- **Connection** (task feature/terminal-control-bar, 2026-10-11): the bar names the
  socket's state only while it is not open: `connecting…` and `reconnecting: <reason>`
  with a small turning ring (still under `prefers-reduced-motion: reduce`), `closed:
  <reason>` with Reconnect. While it is open the status (`role="status"`, kept in the page)
  is empty: no `live`, which is the change feed's word in the top bar. `.term` carries
  `data-link` (`connecting`, `open`, `retrying`, `closed`). **Take control** is disabled
  (`No connection to the terminal yet`) while the socket is not open, and gone when it is
  closed for good.
- **Modes**: every terminal opens in view, the supervisor's too (the Layout task: the human
  writes to agents in the chat, and a window is never resized without the human's own
  step); **Take control** asks first in a modal dialog (`<dialog>`, Esc is Cancel and gives
  the focus back to the button: Look, Windows; its `--scrim` backdrop over the whole page, the
  terminal too) with
  **Don't ask again**, remembered in the browser (`lado.askControl`) for every agent; there
  is no setting for it, and the button's tooltip always has the explanation. Without
  browser storage it asks every time. **Release** goes back. Control is the state to see
  and ends by itself (task feature/terminal-control-bar, 2026-10-11; mockup artifact
  `feature/terminal-control-bar/mockup-terminal.html`, variant C, with the human's text):
  view shows an eye and `Viewing` in muted ink, Take control a keyboard; in control the
  bar is on `--action-ground` and says `You're typing into <agent>` in `--action` (on a
  narrow panel only the name is cut, the whole text in its title), Release is ringed in
  `--action`, the screen has a 2 px inset `--action` frame, and the agent's tab a keyboard
  (`In control`), seen from any tab. Blue, never orange: orange is what waits for the
  human. The panel (`TerminalPanel`) is the one owner of which agents are in control; it
  goes back to view, silently and exactly as Release, when the page is hidden
  (`visibilitychange`), when the panel is folded, when its tab is closed, after 10 minutes
  without input to it (`IDLE_MS`; any data the terminal sends in control, from Take
  control on), and when its socket goes from open to retrying or closed (not while the new
  control socket connects). The Take control dialog closes when the socket leaves open.
  The human's unsent draft in the agent's CLI is not covered (ROADMAP.md, ACP runtime). In control tmux
  sizes the window by the client active last (`window-size latest`, tmux's default): the
  human's `lado attach` sees the window resized when the browser is the latest, and the
  other way round. In view the client never sizes it: its pty always has the window's size,
  which the server reads from tmux every second (`#{window_width}x#{window_height}`, tmux's
  state, not the screen) and sends as a new `size`; xterm.js takes it, and its font shrinks
  from 13 px until the whole window fits the panel (the fit addon tells how many cells fit);
  below 8 px the panel scrolls, kept at the bottom, where the live lines are. tmux's ignore-size flag also keeps a view out while
  another client is attached.
- **Scrolling in view** (task feature/terminal-scroll-hint, 2026-10-10): xterm.js keeps no
  scrollback, and nothing in view scrolls the agent's CLI. The wheel up first scrolls the
  panel itself while it can (a window too big for it at 8 px); once the panel is at its top
  (or has nothing to scroll), a callout under **Take control** in the bar, its arrow at the
  button, says "Scrolling works after Take control." (`role="status"`), and the button is
  ringed (`.attention`) while it shows. Each wheel up keeps it 4 s more (`HINT_MS`), never
  a second one; it closes on its timer, on pressing Take control, on another mode, or when
  another tab is shown. Esc, a click elsewhere and the mouse leaving do not close it. The
  wheel down does nothing. It replaced a read-only History layer over the terminal (tmux's
  history), which full-screen CLIs never filled. In control the wheel goes to tmux: into
  copy-mode for a CLI that does not read the mouse (visible in the human's tmux too; LADO's
  next delivered message leaves copy-mode, `tmux.send_text`), and to the CLI itself when it
  reads the mouse (its own scrolling). Only shown: statuses still come from hooks.
- **What each CLI does** (tmux 3.7): Claude Code 2.1.296 runs full screen by default
  (checked 2026-10-10: every agent window `#{alternate_on}` 1, `#{history_size}` 0, with no
  `"tui"` setting) and reads the mouse: the wheel in control goes to the CLI. Kilo 7.8.1
  runs full screen and reads the mouse too (checked 2026-10-03). The fake agent writes to
  the main screen: the wheel in control scrolls in copy-mode. Codex CLI and OpenCode: not
  checked.
- **Tabs** (the human's additions to the UI polish, 2026-10-03): left of its agent's name
  a tab shows the agent's status as the team chip's dot, smaller (`StatusDot`, one
  component, `dot-small`), from the session's agents list, live; an agent not in the list
  shows as stopped; the tab's accessible name has the status too. The collapsed strip, 32 px
  wide, holds **Show the terminals**, a button of 24×24 per agent of the session (not per
  open tab; decided in LAD-189's spec, F26), then the caption Terminals: a button has the
  agent's avatar colour and its mark, as in the session's head (`D2`), its status dot of 8 px in
  its corner on a ring of 1.5 px in `--panel`, the agent's popup, the
  name `Open <agent>'s terminal`, and opens the panel on that agent; the buttons scroll, the
  caption stays. Many tabs stay on one line: a name is cut with an ellipsis down to about
  72 px (a shorter name stays whole), then the row scrolls sideways (the wheel too) under a
  thin bar; the supervisor's tab stays at the left (sticky), the tab selected here or by a
  chip scrolls into view, and Expand and Collapse at the right never move. The whole name
  is in the tab's tooltip (below), not in a `title`. The tabs look as every tab of the UI
  (Look, Tabs).
- **Focus** (2026-10-05, task feature/sessions-list-collapse): after **Collapse
  terminals** the focus is on the strip's **Show the terminals**, after it or an agent's
  button on Collapse terminals, as for the session list's strip (`Splitter.useStripFocus`).
  Only those buttons move it: a page that opens collapsed, or a chip that opens the panel,
  leaves it where it is.
- **Expand**: the panel's **Expand terminal** shows it over the whole content (the rail
  and the top bar stay; `position: absolute; inset: 0` in the content, so no widths are
  written twice), with the same terminals and
  sockets, the mode kept; **Restore terminal** puts it back, and so does Esc, except in a
  terminal the human controls: there Esc goes to the agent. Not remembered.
- **Needs tmux 3.2** (`attach -f ignore-size`); `lado doctor` warns before it, and
  `terminal.open` refuses with the reason.

## Structure

Decided with the human in task 2 (2026-10-03): a frame for all the sections to come, all of
them visible from the start; a section not built yet is a placeholder. The work is in
Sessions for now. The UI's texts are in English.

- **Rail** on the left, top to bottom: Home, **New session** (a button that opens the New
  session window: Launch and session control, below; Launch until LAD-239), Needs you,
  Sessions, Projects, Kits
  (one page for the kits and their marketplaces: Kits below); Help (a question mark: Help,
  below) and Settings (a cogwheel) apart at the bottom. A button collapses it to icons (each with its
  name as tooltip and accessible name; the button has `aria-expanded`). The browser
  remembers the choice and it wins; with none the rail follows the window, collapsed below
  1600 px (LAD-193). It is as high as the visible window (`100dvh`: a tablet's browser bars take
  some of `100vh`, which hid Help and Settings at its bottom). On a phone the rail
  is a drawer that Menu opens (Phone layout, below).
- **Top bar**: the page's title on the left, or on a session's page the session's head
  (Session head, below); on the right the change feed's link (`live`, or `reconnecting…`
  on the warning ground: A lost connection, below), with the server's address in its tooltip
  ("The LADO server this page talks to: <host>"). `live` is a button (`aria-haspopup`, `aria-expanded`) that opens the
  system panel (System panel, below); while a newer LADO is out, `↑ X.Y.Z` is beside it
  (mockup M2) and its tooltip says so. A page draws its head there through `Shell.useTopBar`, a slot of the
  top bar it fills with a portal; the Shell draws its own title only while no page claims
  the bar. Sticky at the window's top, z-index 10: over the session's splitter and the
  expanded terminals, so what drops from it (the copy notes, the Stop popover) shows over
  them, and under a phone's fixed terminals, the artifact panel and the lightbox. Its content sets its height (at least 52 px).
- **Bare pages** outside the Shell: `/view/<session>/<record>`, one record alone
  (Artifacts, The artifact's tab, below); no rail, top bar, feed or Needs-you title. A
  later bare page follows this one.
- **Sessions** (the Layout task, 2026-10-03): three columns under the top bar, each the
  window's height. The **list** on the left: "+" in its head (it opens the New session
  window, as the rail's New session), the
  search by name, and the sessions in groups: **Needs you** (something waits for the
  human: `SessionInfo.waiting`, counted by the server: open gates, open questions, agents
  in `waiting`), **Running**, and **Stopped** at the bottom. Nothing in a stopped session
  counts as waiting (its waiting is all zeros), though its gates stay open and `lado ls`
  shows them: nothing in it can be answered until it is resumed. The groups (decided
  2026-10-05, task feature/session-list-groups; mockup
  `.lado/mockups/session-list-groups/index.html`, variant C2,
  https://claude.ai/artifact/36B8Z5KWxKWhyMPcyswL5M version 3) look and work alike: each
  is under the one group heading of every list (`GroupHead.tsx`, List and page below), a
  band of its tone, Needs you `human` (`--human` on `--human-ground`), Running `done`
  (`--done` on `--done-ground`), Stopped `neutral` (`--muted` on `--raised`), the name in
  small capitals and the count on the right in the group's colour, a chevron on the left;
  the Stopped band ends with a bin, Forget stopped sessions… (Launch and session control,
  below), a button of its own. The rest of the band is a button (`aria-expanded`,
  `aria-controls` naming the group's list, which stays in the page folded or not; Enter
  and Space as any button) that folds and
  opens its group; a folded group keeps its count, and a group without sessions is not
  drawn, heading and all. Each group's state is remembered in the browser by its id
  (`lado.sessionGroups`: `{"needs-you", "running", "stopped"}`, each `open` or `folded`);
  by default Needs you and Running are open and Stopped folded. The older key of Stopped
  alone (`lado.stoppedSessions`) is only where Stopped starts while `lado.sessionGroups` is
  not stored, and never read after. While the search has text every group with a match is
  shown open, its heading is off (`disabled`: a click would change what is remembered and
  nothing seen), and nothing remembered changes. The open session is always seen: in a folded
  group (the human folded it, or the session moved there, e.g. stopped into Stopped) its
  row alone shows under the heading; going to a session never opens a group nor changes
  what is remembered. The rows look alike in every group (no dimmed stopped ones, no
  orange in Needs you): the open row and the one under the pointer or focus get a stripe
  of their group's colour on the left. Each shows a line under its name: what waits, else
  its run time (Running, below) or its stopped text (Stopped); the status of a session whose tmux session is gone or whose loop does not
  run, in words in `--danger` after a full `--danger` dot, the dot of that trouble in the
  session's head (LAD-229; it was `--muted` after a ring), and on hover or keyboard focus of the row ⋯ with the entry's menu, Copy link and
  Open in new tab; the session's own actions are in its head (Launch and session control,
  below). A row shows no tooltip on hover or keyboard focus (LAD-264, which removed the
  session's card of LAD-223: it covered the chat and repeated Details): the row shows the
  whole title, wrapped when long, and the session's facts are in Details, opened by the title
  in the session's head. A project's rename touches its sessions
  (`state.set_project_title`), so the feed brings the new title, and the head asks its
  Details again. A Running row (a session whose status is `running`
  and in which nothing waits) also says whether its agents work now (decided 2026-10-08
  in feature/session-activity; mockup artifact
  `feature/session-activity/mockup-list.html`, variant A without the word "working"): a
  dot before its name, a full `--done` dot with a soft pulse (none under
  `prefers-reduced-motion: reduce`) while some agent works, else a ring in `--muted` (the
  team chips' busy and idle shapes), its accessible name `working` or `idle`. Its line
  says what the human can use (decided 2026-10-11 in feature/session-row-line; mockup
  artifact `feature/session-row-line/mockup-list.html`, the right column; the agents' count
  left the line with LAD-223, a number the human never used): how long the session ran,
  `ran <run time>` (`ran 1 d 8 h`), the
  run time the head's, made by the one function `ranText` (Sessions.tsx; `ChatText.duration`,
  exact) and counted on by the minute on the head's clock (`useNow`, `TICK_MS`). A row in
  trouble with nothing waiting says the same; one in which something waits says what. A
  Stopped row's line is its stopped text, as its head says it
  (`stopped 5 h ago · ran 3 h 2 min`). Its icon in the strip has the same dot,
  small, in its corner, with `working` or `idle` in its accessible name. Which mark a
  session has, and its words, is one rule, `sessionMark` (Sessions.tsx; decided
  2026-10-19, LAD-108, mockup artifact `task/lad-108/mockup-head-status.html`): stopped,
  tmux gone or loop down by its status; else needs you when something waits; else working
  or idle. The row, the strip's icon, the icon's tooltip and the session's head all take it. The
  group is not the mark: a session in trouble in which something waits is in Needs you,
  its strip icon `<name>, needs you`, while its head's dot says the trouble. The
  rule of working is the
  core's (`state.working_agents`, a count): the agents in `busy`, `starting` or
  `background` (its turn ended, work it started still runs; the human, 2026-10-09,
  feature/background-status) work. Its known
  limits: a Claude agent the human interrupted with Esc stays `busy` until the human's next prompt,
  so its session shows working; an agent's planned resume after a temporary
  API error shows idle until it fires; a background task Claude Code still lists after it
  ended (killed in `/tasks`) keeps its agent `background`, and the session working, until
  the agent's next turn's end, which any message to it brings (no timer: docs/design/agents.md). The **session**
  in the middle: its head is the top bar's line (task feature/session-head, 2026-10-05; in
  the top bar since feature/session-head-topbar, 2026-10-08; 48 px, `--head-h`, since
  LAD-192), then the
  tabs **Activity | Agents | Flows |
  Artifacts** (their look: Look, Tabs; its gates come as cards in the feed): Activity is the
  feed (The human in the session, below), Agents the agents and what each does (Agents
  below), Flows the runs (Flows below), Artifacts the documents the agents write
  (Artifacts below). The head, one line of the top bar, left to right: the status as a dot,
  the project, the title (`h1`, the browser tab's title too), how long the session ran; on
  the right its actions (Launch and session control, below), a thin line and the feed's
  link; the facts are in Details (Session head, below). The dot is the list's mark (`sessionMark`, since
  LAD-108, 2026-10-19), with no word, its name and tooltip the mark's words: needs you
  the orange diamond of a waiting agent (`needs you · 1 question`); working the row's
  full `--done` dot with its pulse (`running · 2 of 3 agents working`); idle the row's
  `--muted` ring (`running · idle`); stopped `--muted`, the run time saying
  "stopped"; tmux gone and loop down `--danger`, their status in words in `--danger`
  after the name. The run time is
  the server's (`SessionInfo.ran_seconds`, `running_since`: `runtime.session_time`, stops
  and the time after its tmux died left out); while it runs the UI adds the time since
  `running_since` and counts on each minute ("2 h 14 min"); a stopped session says
  `stopped 5 h ago · ran 3 h 2 min` (from `stopped_at`), one whose tmux is gone `ran …`.
  One formatter (`ChatText.duration`) says every duration: exact to the next unit here,
  roughly (its largest unit) for `since` in Agents and Flows. In a narrow window (up to
  1100 px) the link keeps its dot (its word for the ear only). The Activity chat (its feed and composer) is at most 860 px wide and
  stands in the middle of a wider column (the terminals folded), as much room on each
  side; an agent's composer (Agents) stays at its page's left edge. The **terminal panel** on the
  right, on every tab (Terminal above), is always there, so the page never jumps (the UI
  polish, 2026-10-03): its first tab is the supervisor's, pinned (no ×), shown when the
  page opens; a team chip or Open terminal adds an agent's tab or selects it, and the
  others close with ×, the supervisor's then shown. A tab's socket opens the first time
  it shows in the open panel, then a hidden tab keeps it and a closed tab closes it. The
  price: each session page opened with the panel open makes one viewer (a tmux session) on
  the server, closed with the page. **Collapse terminals** leaves a strip (Terminal, above)
  that opens it again; collapsed, its terminals keep their sockets
  but are hidden, so nothing is resized, and go back to view (folded control is
  forgotten control, Terminal, Modes), and a panel collapsed when the
  page opens, or about to fold before the page is measured, opens no socket until it shows.
  A chip opens a collapsed panel. Collapsed is remembered in the browser (`lado.terminals`).
- **The list collapsed to a strip** (decided 2026-10-05, task
  feature/sessions-list-collapse; mockup `.lado/mockups/sessions-list-collapse/index.html`,
  https://claude.ai/artifact/TTZcaWXnyooRPxyYBqEB3g version 2): **Collapse sessions** in
  the list's head, after "+", with Collapse terminals' icon mirrored, folds the list to a
  strip of 48 px, `nav "Sessions"`, and the session gets the room (no edge to drag; the
  list's width stays remembered for when it opens). On the strip, in order: **Sessions**
  (read from the bottom up; it opens the list), "+" (New
  session), and a column of icons that scrolls while the two buttons stay: one per session
  not stopped (`live.isLive`), Needs you first, then Running, as the open list orders them,
  with a line between the two when both have sessions. An icon is a link to the session at
  the row's address (`aria-current` as the row's): a badge in the mono font in a neutral
  square. A title (or a name without one) that starts with `<word>-<number>` gives that
  number's last 3 digits, whatever follows (`lad-189 (session UI review)` 189); else two
  letters, the first of its first two words (split at `-`, `_`, `.`, `/`, space) or else its
  first two (`crm-api` CA, `lado` LA). A later badge alike in the strip gets a mark (`154·2`,
  at 10 px so that it fits). The open session's icon is scrolled into view. One that needs the
  human is marked by colour (`--human` on `--human-ground`, no count) and the waiting diamond on
  its corner, where the others have their dot, and its label says `<name>, needs you`. On hover or keyboard focus an icon shows a short
  tooltip (`SessionTip` in the UI's `Tooltip`; LAD-264, mockup artifact
  `task/lad-264/mockup-session-tip.html`): the title in bold with the name after it in
  `--muted` (or the name), then the state line with the icon's mark, hidden from a screen
  reader as the word stands next to it: `<n> of <m> agents working` in the group's colour,
  `idle` in `--muted`, `Needs you: <what waits>` in `--human`, a trouble's status in
  `--danger`; under a trouble what waits, on a line of its own. Nothing else: the project,
  the run time, the folder, the kits, the CLI and the mode are in Details. The strip has no
  icon of a stopped session, so no tooltip of one. It is as wide as its text, at most the
  tooltip's 320 px; it opens right of the icon (`side="right"`), level with it, so that it
  covers no other icon, and moves only as far as the window asks. It stays a tooltip: no
  pointer events, it goes when the pointer leaves the icon, even towards it, and Esc closes
  it. While the list loads the column is empty and `aria-busy`; when
  `/api/sessions` fails, an alert icon in `--danger` takes its place with the error in its
  label and tooltip, the open list's text; Sessions and "+" work either way. Collapsed is
  remembered with the width (`lado.sessionsList`, `{ width, collapsed }`; a value stored
  before it could collapse is open). After Collapse sessions the
  focus is on Sessions, after Sessions on Collapse sessions, only after those buttons (not
  when a page opens collapsed).
- **601 to 900 px** (LAD-193, spec §2, frame g2-768): a session's page stands still, as a wide
  window does (The window never scrolls, below). Top to bottom: the top bar, the session strip
  as a row of 48 px (Sessions, "+", then the icons in a row that scrolls sideways), the tabs,
  the feed, the waiting card and the composer; the terminals' strip stays on the
  right. Both columns start folded whatever is stored, and what opens is written nowhere, so
  a wide window's choice stays. Sessions opens the list as a panel of 300 px over the session,
  on its left under the row; choosing a session, Esc, a click beside it and Sessions close it,
  the focus back on Sessions (not after a choice; what takes the focus by the press keeps
  it). The terminals open over the session on the right, `min(560px, 100% − 48px)` wide; Esc
  folds them to the strip with the focus on it, in control Esc stays the terminal's. Neither
  moves the session under it. A window too low for the card and the composer (460 px or less)
  hides the composer while a card shows.
- **A touch screen wider than a phone**: the app is as high as the part of the window the human
  sees, as on a phone (`usePhoneViewport`, `(pointer: coarse) and (min-width: 601px)`), since no
  page scroll brings the composer above the keyboard: a session's page at 601 to 900 px, every
  page above, where `100dvh` is taller than the visible part on iPadOS 26 Safari. Other pages at
  601 to 900 px scroll as before. Here it is tested with a faked height; the iOS Simulator is the
  human's check.
- **List and page** (task feature/flows-list, 2026-10-04, boards 14–15 of the canvas; one
  component, `ListPage.tsx`, for every tab with a list: Agents (Artifacts is a table of its
  own, Artifacts below); since task
  feature/flows-list-states, 2026-10-07, Flows has an overview of its own, Flows below,
  which shares the list's group, `ListGroup`, and its search's filter, `filterGroups`):
  the tab's list of items and the page of the one its address names. In a column of 900 px
  or wider the list is on the left (240–300 px) and the page on the right, each scrolling
  by itself; an address without an item goes (replaced) to the tab's default item. In a
  narrower column (the terminals open) the address without an item shows the list over
  the whole column, with no redirect, and an item's address shows its page alone, under a link back to the list (`‹ All runs (2 open, 39 ended)`, `‹ All
  agents`), which comes back with its search and its scroll as they were. Until the
  column is measured neither is drawn. Above the list a search (`Find a run`), any case,
  by the texts each tab names, over every group at once; while it has text each group
  shows every match, a group with an `empty` text and no match says "No match", and with
  none anywhere it says `No run matches “…”`. No group folds (decided 2026-10-05, task
  feature/flows-tab-redesign): each is open under its heading, the one of every list
  (`GroupHead.tsx`, since task feature/session-list-groups): a band of the group's tone
  (`Group.tone`: `human`, `done` or `neutral`, the default), its name in small capitals
  and how many rows it has now, no chevron; the session list's groups and the Flows
  overview's use it with folding (`ListGroup`'s `fold`). A group's rows are list rows or,
  in an overview, cards (`Group.look`: `row`, the default, or `card`). The groups are apart by a
  gap. A group may say why it is empty (`empty`: "No active runs"; without it an empty
  group is not drawn, as Agents' one group without a heading, `heading: false`), show its
  rows under their local day (`days`: Today, Yesterday, a date; a row has the time) and
  its first N (`first`) and then **Show N more**. The selected item is always seen and
  marked (`aria-current`), also past the first N; items are picked by key. The page is a
  size container: its own layout goes by its own width (`@container`), not by the
  column's.
- **Columns**: the list and the panel are resized on their edges with one component
  (`Splitter.tsx`: a `separator`, dragged, the arrow keys, a double click for the default
  width; a wide grip with a `col-resize` cursor and a line on hover and focus), within
  bounds (list 200–480 px, panel 280–1200 px), and remembered in the browser
  (`lado.sessionsList`, `lado.terminals`). With no width set on its edge the panel is 40 % of
  the session's area (the page beside the rail and the list), 360 to 640 px; a double click
  takes its width away (a stored 480 px is an older LADO's default, no width of the human's).
  **What shows** is one pure rule, `columns.ts`'s `fitColumns` (LAD-193): above 900 px the
  chat keeps 420 px (`--chat-min`). Short of room terminals the human did not open fold first;
  opened by the human (stored open, or a terminal in control) the list folds instead, unless
  the list was opened last (`lado.lastColumn`, so a reload shows what the human left; taking
  control counts as opening the panel last, unstored); then a
  panel the human opened narrows to its least 280 px, its width
  kept, then folds, and a terminal in control then goes back to view with no message of its own
  (the human's decision, LAD-193). The rail never folds by
  itself. A fold for room is derived, never stored: the column comes back when it and 420 px
  fit, the list before the terminals, to what the human chose. A stopped session's terminals
  are folded whatever is stored (`stoppedPanel`, LAD-196), a view of the choice, stored nowhere:
  what the human opens or folds there lasts in memory while the session shows and writes neither
  `lado.terminals` nor `lado.lastColumn` (a width set on the edge does), and with Resume, a
  reload or another session the stored choice shows. The list's edge stops where the
  chat keeps 420 px beside terminals that stay (`listMax`), so a drag never folds the list under
  the pointer. `useSessionColumns` in
  `Sessions.tsx` is the one writer of both keys. A drag captures the pointer, so it goes on
  over an iframe and ends on the release or a cancel. The artifact panel's edge is the
  same component (Artifacts, The panel), and so is the edge above the waiting card in a
  session's chat (The waiting card, Height): `edge="top"`, horizontal, a `row-resize`
  cursor, ↑ / ↓, the pointer's y, its grip's dots in a row (since LAD-54), and the
  recommendation's splitter in that card (LAD-266). A splitter's `title` ("<name>: drag, or
  double-click for the default width") is its hint; `hint={false}` leaves it out where the
  name alone is enough, for a screen reader (the waiting card's two splitters).
- **The window never scrolls** on a wide window: `html` and `body` do not scroll or bounce
  (`overflow: hidden`, `overscroll-behavior: none`) and the frame is the window's height;
  only regions inside scroll (the session list, the feed, the session's column, a page's
  content, a terminal), each without passing its scroll on. At 601 to 900 px a session's
  page does the same (the rules key on `.sessions`); every other page scrolls there, as before.
  `/sessions` with no name says "Select a session" (nothing is selected for the human); a
  name `/api/sessions` does not know says "Session <name> not found" with a link to the
  list, and the address stays as it was.
- **Needs you** (`/needs-you`, the task Needs you and notifications, 2026-10-03): what
  waits for the human in every session not stopped (`sessions.stopped_at IS NULL`, so
  `tmux_gone` and `loop_down` count; the server and the UI apply the one rule), oldest
  first, by session, each session's name a link to its chat and beside it "In the chat"
  (also to its chat); then the session's open questions and gates as the chat's waiting
  card (The waiting card, LAD-28; before, a card per item with its own link), answered in
  place. The card is whole (LAD-194, the human's decision of 2026-11-05 after a check on an
  iPhone; LAD-266): no limit on its report or its recommendation, no fade, no splitter, no
  Expand; the page scrolls, the footer right under the report, and the browser leads the
  keyboard, so the buttons under a field may lie under it until the human scrolls. A chip in a
  card opens the artifact panel over Needs you (`?view=<record>&session=<name>`,
  `paths.VIEW_SESSION_PARAM`; Artifacts, The panel), so the cards and their picks stay as they
  were (LAD-48; before, it went to the session's Activity tab
  and the picks not sent were lost); then the agents in `waiting` with their role, since when, and why (`status_reason`, or
  "waits for you in its terminal" when LADO knows no reason), with **Open terminal**
  (`/sessions/<name>/activity?terminal=<agent>`: the panel opens that agent's tab and
  drops the parameter from the address, replaced, so Back and a reload do not open it
  again; an agent the session does not have is named in a line). A notification links to
  its item in the chat (`#gate-<id>`, `#message-<id>`, `waiting.ts`): the chat shows its
  tab of the waiting card. Nothing waiting: "Nothing waits for you". The list is
  `GET /api/waiting` (`WaitingItem`: session, kind, key, since and the gate, question or
  agent in the form of their own endpoints), built from `state.waiting_items`, which is
  also what `SessionInfo.waiting` counts: the count and the list cannot differ. The live
  store keeps it as its list `waiting` (`watch("waiting")`): an item has no row of its
  own in the journal, so the store loads it whole again on `reset`, on every change of
  any session's gates, agents or messages, and when a session stops or comes back; one
  load at a time, one more for all changes that came meanwhile. A count is never the
  trigger: one item in place of another keeps it. Answered here, in the chat or with
  `lado answer`, an item goes without a reload. **The count**: the sum of the
  not-stopped sessions' `waiting`, from the live session list, as a badge on the rail's
  Needs you (also collapsed; its accessible name `Needs you, <n> waiting`), and first in
  the tab's title while above zero: `(<n>) <page> · LADO`. A gate has no page of its
  own: it is a tab of its session's waiting card.
- **Settings**: a page per section beside the list of their names: General (theme;
  browser notifications), Agent CLIs, Model servers, Git servers and Statistics (Settings,
  below).
- **Placeholders**: one component, with the section's name, one sentence on what it will
  hold, and a link to the plan item that builds it. A placeholder is allowed only when its
  section has an item in ROADMAP.md or in Tasks below: they are Tasks here. Projects was
  one before 0.43.0 (Projects, below).
- **Addresses**: `/` Home, `/needs-you`, `/sessions`, `/sessions/<name>/<tab>` (tab:
  activity, agents, flows, artifacts; without one, activity), a flow run's page
  `/sessions/<name>/flows/<run>` (Flows below), an agent's page
  `/sessions/<name>/agents/<agent>` (Agents below; another tab has no pages),
  `/projects`, a project's page `/projects/<id>` (Projects below),
  `/kits`, `/kits/<tab>` (installed, available, updates; without one, installed),
  `/settings`, `/settings/<section>` (Settings below), `/report`; `/marketplace` of earlier
  versions goes (replaced) to `/kits`, the old addresses of Settings to its pages. Anything
  else is Not found with a link to Home.
  Opened directly or reloaded, each works (the server's page fallback, Server above).
  Routing: react-router in declarative mode.
- **Encoding rule**: every name in an address is one segment, encoded whole with
  `encodeURIComponent` (session names are free text, run names hold `/`); a run's address
  is `/sessions/<name>/flows/<run, encoded whole>` (`runPath`), an agent's `agentPath`.
  `web/src/paths.ts` makes
  them.
- **Without the token** the shell, one place, shows the server's own `detail` (open the
  link `lado ui` prints) instead of the page; no section knows about 401.
- **Theme**: system (follows `prefers-color-scheme`), light or dark, chosen in Settings →
  General,
  applied at once and remembered in the browser (without browser storage: system). The
  colours are tokens in one file, `web/src/tokens.css` (Look below); components use only
  the tokens, and a unit test fails on a colour written anywhere else.

### The human in the session (decided 2026-10-03, D7)

Settled after reading how another orchestrator does it: its feed shows the human's messages
and cards the orchestrator creates with tools; the orchestrator's own terminal text never
reaches the feed. LADO takes the model and builds it on what it has:

- **The human is a participant of LADO's messages** (`human`): agents write to it with
  `send_message(to="human")` (summary and body, as to any agent); the human writes from the
  composer to the supervisor by default, through the same queue, delivery confirmation and
  retries (no raw paste into a working agent). No second notification system.
- **Questions with options**: an `ask_human` tool (a question, optional choices, an optional
  free answer). The answer, or that the human dismissed it, comes back to the agent as a
  normal message; a dismissal is never silent, and carries what the human typed as its
  comment.
- **Flow gates** are cards in the same feed, answered through `runs.answer` (the flow engine
  opens them, an agent cannot forget to). Built (Gates task, gates in the chat): the server
  lists a session's gates (`GET /api/sessions/{name}/gates`, `GateInfo`: the question, the
  options, the note that led to the gate with its attachments and, only while it is open,
  the full names of the artifacts its state reads but those the note carries, `reads`;
  closed, `closed_by_event`, the id of the run's event its closing wrote, a `flow` move, a
  `flow_set` or a `flow_cancel`, which the core stores in the closing's transaction,
  `gates.closed_event`, since LAD-85; and `answer_attachments`, the files the human's
  answer gave the next step, the attachments of the note it kept, `gates.answer_note`,
  schema 31, LAD-86) and takes the human's answer
  (`POST …/gates/{id}/answer {option, comment, artifacts?}`, guarded like the composer,
  through `runs.answer_text`, the one text `lado answer` prints too; `artifacts` are the
  full names of the files uploaded for it, attached to the next step's note, which its
  agent reads as `Artifacts: /<name>`; at a loop limit Cancel run, which has no next step,
  sends them with LADO's message about the cancel to the supervisor; what the core refuses
  is 400 with its reason; an answer that ends the run runs the run's git on the session's
  agents' environment, as the Finish button does, and a session started by an earlier LADO
  is refused then with "restart it: lado stop <name>, then lado start", the gate still
  open). An **open gate** is a quiet line of the feed where it opened (the flag
  avatar, "Gate #id run · state waits: <question> ↓", the time) and a tab of the waiting
  card above the composer (The waiting card, below; since LAD-28, 2026-10-13: before, a row
  of the feed with its card). The tab shows its panel (`GatePanel`, also the whole card of
  a run's page in Flows): the question in its head, the note before the gate (its summary in bold, its body
  whole, as the report scrolls; LAD-266, before: more than 20 lines behind Show more), then one row of chips: the note's, then the
  artifacts the gate reads but the note does not carry, by their titles (LAD-266; before,
  under a muted "It reads", a line each with its size and "title — summary"); "<name>: no
  record yet"; the name alone while the session's artifacts are not loaded: the latest record
  comes from the feed's artifacts, so a write while the gate is
  open shows at once, and the note's chip of an artifact written since says "changed
  since" (docs/design/artifacts.md, Flows), the supervisor's recommendation (below), an
  optional comment for the next step, which takes files as the composer does (LAD-86,
  mockup `task/lad-86/mockup-gate-files.html`: the composer's frame with the paperclip at
  its left, the chips above the text, paste and a drop on the field; The waiting card,
  Fields), and a button per option (Approve / Reject, Continue / Cancel run at a loop
  limit; the recommended one primary, else the first; on the tab, in its Send row); a
  choice gate's own options are pills above the comment, as a question's choices
  (`ChoicesFrame`), a click picks one (the recommended one ahead, with its ✓) and Send
  answers with it, off with "Choose an answer first" until one is picked, so a slip of the
  pointer sends nothing (the human's decision of 2026-11-10, LAD-266); the waiting card keeps
  the pick by the gate's id across its tabs and its minimizing, as the comment, then "<n> file(s), <size>" while files are attached. A button
  uploads the files not uploaded yet, then answers with the comment and their names; a
  failed upload stops the answer, its chip red with the reason, and says "Remove it, or
  answer again to try it again"; a comment of files only is an answer too. The buttons are
  off while the answer is sent and in a stopped session (it says to resume it); a refusal
  shows on the panel. The
  tab goes only when the feed brings the closed gate, wherever it was answered
  (the popup, `lado answer`, another tab). A **closed gate** (LAD-85, 2026-10-16, mockups
  `task/lad-85/mockup-gate-comment.html` A, `mockup-gate-expanded.html` 2 and
  `mockup-gate-line.html` 2) is a folded card, 8 px left of the text's column, whose head
  is one button the card's width (`GateLine`, `.gate-head`: the panel's ground and a
  frame, `--raised` on hover): a chevron that turns up while it is open, the flag avatar,
  "Gate #id" in 600, "run · state" muted, the answer's chip (by the move that closed it:
  its direction's colour and icon, as on the move's line; without that move, `overridden`
  by `lado flow-set`, `cancelled`, or an older gate, the word on the neutral ground), "by
  you" or "by <agent>" and the time, last (LAD-136: the chevron first, as an agents'
  folded message has it; the frame reaches past the feed's edge by the head's padding and
  border, so the time ends on that edge). Its accessible name is the title sentence
  "Gate #id · run · state: <answer> by <who>" (`gateTitle`, also the title on a run's page
  in Flows), with `aria-expanded`; Enter and Space open and fold it. No comment under it,
  whoever closed it: the comment stands once, under the move it made, and an override's
  or a cancel's reason is on its event's line (before LAD-85 the comment showed under both).
  A click opens it down in the same frame (`.gate-closed-card`), read only, without the
  artifacts it read, which are not kept as they were when it was answered: the question;
  the answer in the look of the human's reply in a question's card (`.question-answer` on
  the human's ground; a gate closed by an agent `.dismissed`, on `--raised`): the small
  avatar, "You" or the agent, the chip, "→ <state>" when the move is in the feed, the time
  and the comment in full (`breaks`), then the answer's files as chips only, no previews
  (LAD-86: the card is compact, the move's line shows them); then a folded line each (`<details>`, its label in
  small capitals in a fixed column, its head cut on one line), none opened with the card:
  **Note** (the note's summary in bold, "· N artifacts"; opened, its body's first 6 lines,
  `CLOSED_NOTE_LINES`, with Show more, and its chips) and **Supervisor** ("recommended
  <option>", named as the buttons, "· you agreed" or "· you answered otherwise", the lead's
  "· disagreed with <agent>" in orange; opened, its text; without an option "Supervisor's
  recommendation"). The card stays where the gate opened, often far above the bottom; the **human's answer** is
  where it was given as one line, the run's move it made (a `flow` event of `human`), with
  the answer's comment under it and then its files, the images previewed and every file a
  chip, as the human's own message shows them (LAD-86, mockup
  `task/lad-86/mockup-feed-files.html`; files only, the files alone) (Flow events in Look of the feed; since
  feature/chat-message-text, 2026-10-07: no row of its own besides). On the open page it
  shows at the bottom as soon as the feed brings the event, and the feed scrolls to it as
  to a new message. The composer does not answer gates; no hint over it names them (the
  hint "Gate #id waits: answer on its card" went with LAD-28: the waiting card stands
  there).
- **A forgotten reply is caught, not hoped for**: when the supervisor ends a turn that a
  human message started and wrote nothing to `human`, LADO reminds it once; when the turn
  after the reminder writes nothing to `human` either, the feed says "replied only in its
  terminal" (the terminal is beside the feed).
- **Layout**: the session page has the chat in the middle of Activity, the team (agents
  with their status) as chips above it, and the selected agent's terminal on the right
  (taking the place of the terminal panel at the bottom); the tabs stay Activity, Agents,
  Flows (which the other orchestrator lacks), Artifacts. The session list gets "+" (Launch)
  and its stopped sessions folded in a group at the bottom.
- The supervisor's role says to talk to the human only this way (lado-dev and the built-in
  `default` kit).

Built in the chat task (2026-10-03):

- **Core**: `human` is a recipient without an agent: a message to it is `delivered` at once
  and typed into no window (`runtime.post`). It is sent only by the server's API
  (`runtime.write_as_human`): an agent's MCP tools always send as the agent, and `human`
  and `lado` are names no agent may take (`state.RESERVED`, checked by `spawn_worker`).
  The human's text: its first line, cleaned of hidden characters (`lado.text`: control
  characters, tabs and line or paragraph separators made spaces, format characters such
  as bidi controls and zero-width spaces removed, but the zero width joiner), is the
  summary, cut to 200 characters with "…"; the whole text is the body when the summary is
  not exactly it (more lines, cleaned or cut); over 8000 characters it is refused. It goes
  through the queue, confirmation and retries like an agent's; if it fails, `lado` tells
  the human in one line.
  Messages to `human` are never dropped: stop, finish and `drop_undelivered` leave them as
  they are and do not count them (`state.UNRECEIVED`).
- **Questions**: `ask_human(question, details, choices, free_answer)`, for every agent; at
  most 6 choices of at most 160 characters each, no duplicates; no choices and no free
  answer is refused. A question is a message of kind `question` to `human` with its
  `choices`, `free_answer` and `question_state` (`open`, `answered`, `dismissed`,
  `closed`, `stopped`). The answer (`Answer to #<id>: <choice or the first line>`, the rest in the
  body) or the dismissal (`Dismissed #<id>`, the human's comment as its body when they
  wrote one; feature/question-answer, 2026-10-10) is a message from `human` to the agent with
  `reply_to` and `choice`, queued in the transaction that sets the question's outcome and
  `answered_by`; a question not `open` refuses both. The replies to several open questions
  of one agent are taken together (`runtime.answer_questions`, LAD-28): each checked first,
  all queued and closed in one transaction, the agent's queue taken once, so an idle agent
  gets them in one hand-over and starts one turn; one wrong reply refuses the whole call
  with nothing changed. A reply may carry the files the human uploaded for it (LAD-86):
  attached to its message, checked first (at most 10, every name found, else the call is
  refused whole); an own answer of files only is an answer, its summary
  `Answer to #<id>: <n> file(s): <names>`. `lado answer` and the popup attach none. When the agent is forgotten
  (`runtime.close_worker`: finish, a run's end or cancel, a failed spawn), its open
  questions are `closed` in the same transaction; every stop of the session makes the
  session's open questions `stopped` (docs/design/agents.md).
- **Where the human asked**: LADO's instructions to every agent say the human does not see
  its terminal, to answer `[from human] …` that needs an answer with
  `send_message(to="human")` or `ask_human`, and only text typed into its window without
  `[from human]` in the window; the human's line itself ends with ` (reply with
  send_message(to="human") or ask_human)` (LAD-274). The forgotten-reply check: at a turn's
  end, before the queue is handed over, each message from `human` to the agent in
  `delivered` or `read` that is not an answer or dismissal and has no `reply_state` yet gets
  `replied` (the agent wrote to `human` after it got it: compared by when each was handed
  over, `sent_at`, not by id, as the human's message is queued before it is handed over) or
  `reminded`, with one reminder from `lado` to the agent; a `reminded` one becomes
  `replied` or `missing` at the first clean turn's end after the reminder was handed over
  and confirmed. The API gives `reminded` as `null`, so the chat shows no note until the
  verdict.
- **Schema 13**: `messages` gets `kind`, `choices`, `free_answer`, `question_state`,
  `answered_by`, `reply_to`, `choice`, `reply_state`; their changes reach the feed through
  the `messages` triggers.
- **API**: `GET /api/sessions/{name}/messages?with=human` (`MessageInfo`, oldest first);
  `POST /api/sessions/{name}/messages` `{to?, text}` (default to the supervisor);
  `POST /api/sessions/{name}/answers` `{answers: [{question, choice?, text?, skip,
  artifacts?}]}`, the replies of a tab of the waiting card, all to one agent (`skip`: a
  dismissal, `text` its comment; LAD-28, replacing `…/questions/{id}/answer` and
  `…/dismiss`; `artifacts`, the full names of the files uploaded for a reply, LAD-86).
  The POSTs need the server's own Origin (`Guard.changes`), answer 503 under another
  schema, 404 for an unknown session and 400 with the core's reason for what it refuses
  (a stopped session, an agent that is not running, a question not open). They return
  `{result}`; the UI shows a message only when the feed brings it.
- **UI**: Activity is the chat: the messages from and to the human (their text as Message
  text in Look of the feed says, Markdown with any HTML left out), "not delivered" on a
  failed one, "<agent> replied only in its terminal" on a `missing` one, each open question
  as a line and each closed one as a card in its agent's row; under the feed the waiting
  card, then the composer. Its look is Look of the feed, below.

**Look of the feed** (decided with the human 2026-10-07, task feature/chat-look, mockup
`/Users/kao/Projects/lado/.lado/mockups/chat-look/index.html`, variant B "feed"):

- **A row** (`FeedRow.tsx`, the one place that draws who wrote an entry, in the chat and on
  Needs you): a 32 px avatar column, then the head and the content, the chat's whole width
  (at most 860 px). The head: the name (Inter 600; the human's is "You"), a muted part,
  the time on the right (24 hours, a `<time>`). The muted part: "→ <to>" for the human's
  messages and the agents' messages to each other, also "· answer to #N" (a link to
  `#message-N`) for an answer to a question not in the window; nothing for an agent's message to the human (a message
  keeps no run). No frame on a message; a row's ground is `--raised` on hover;
  the human's rows lie on `--action-ground`, the whole width, not moved to the right. The
  row's kind (agent, human, gate) is its own prop, so an agent named `gate` is an agent.
  The cards in rows (a closed question's, a waiting agent's on Needs you) have no head of
  their own.
- **Groups**: an entry continues the group above it (no head, no letter; its time in the
  avatar column, seen on hover and focus, always in a column of 520 px or less) when the
  row above is a message or question of the same sender to the same recipient, less than
  5 minutes before it; a day divider, a run's events, a gate, an open question's line or a
  late reply's line between ends a group. The human's reply to a question in the window is no row (Answer in the
  question card, below), so it ends no group; a reply to a question not in the window
  stands alone, never continuing a group nor continued: an answer's head says which
  question it answers, a dismissal is a line. One pure function, `feedRows` in `Chat.tsx`,
  makes the rows: also a **day divider** (a line with the day's name, `dayName`) between
  entries of different local days, and a run's events in groups (Flow events). "Start of
  session …" stays on top.
- **Message text** (decided with the human 2026-10-07, task feature/chat-message-text,
  mockups `/Users/kao/Projects/lado/.lado/mockups/chat-message-text/index.html`, right
  column, and `fonts.html`, column B): each message shows its text once, as in Slack;
  drawn in `MessageText` (`Chat.tsx`) by who wrote it, never by changing the core's
  summary and body.
  - The **human's message** (not a reply to a question): one text, the body when there is
    one (the core's body is the whole text, its summary the first line:
    `runtime._human_text`), else the summary; no heading, nothing folded. Markdown with
    the human's single line breaks kept as breaks (`Body` with `breaks`, a small remark
    plugin of `ChatText.tsx`).
  - **Markdown** (task feature/markdown-render, 2026-10-08): every Markdown text of the UI
    (messages, gate and run notes, answers, an artifact in the viewer) is one `Body`
    (`ChatText.tsx`): react-markdown with `remark-gfm`, GitHub-flavoured Markdown (tables,
    task lists with disabled checkboxes, strikethrough only with `~~`, so `5~10 min` stays
    text, autolinks, footnotes), any raw HTML left out (`skipHtml`), links through
    react-markdown's default URL transform. Each `Body` has its own footnote ids
    (`clobberPrefix` from `useId`), so a footnote link never jumps to another message's.
    Its typography is one set of rules on `.chat-body`, in `em` so a card's 14 px and the
    viewer's 15 px step alike: headings h1–h4 in steps, h1 with a rule under it; lists
    indented, task items without bullets; inline `code` on `--raised` in `--mono`; quotes
    muted with a `--line` bar; `del` muted; links `--action`. A table sits in a
    `.md-table` frame (`--line`, radius 6) and fills its width (task fix/md-tables-wrap,
    2026-10-10: a short table spans the frame too, so its border and the frame's meet):
    its cells, the head row too, wrap by words, and a token with no place to break (a
    path, a URL, a hash) breaks anywhere (`overflow-wrap: anywhere`), so a table of a
    few columns of prose fits the column. Each column keeps a minimum, 7em with its
    padding but at most a third of the frame (`min(7em, 33cqi)`, the frame a size
    container), so three columns fit also in a phone's chat; a table whose columns cannot
    fit at that minimum scrolls sideways in its frame, so neither the chat nor the panel
    ever does. The head row on `--raised` in 600, cells 6×10 px, each column aligned as
    its `:---:` says.
  - An **agent's message to the human**: the summary in Inter 600, the whole body under
    it (Markdown: agents wrap lines by width, so no `breaks`). The summary is not drawn
    when it only repeats the body (`repeatsSummary`, only for agents' messages): the
    body's first line that is not blank, trimmed, is the summary, or the summary ends in
    "…" and that line starts with the rest of it.
  - **Long text** (`Preview`, `clamp`): a line that is not blank counts for 200
    characters (`CHARS_PER_LINE`). A message's text shows whole up to 30 such lines and
    6000 characters; a longer one shows its first 12 (at most 2400 characters), then
    **Show more** / **Show less** (`aria-expanded`), which opens it in place. Every
    `Preview` says Show more: a closed gate's note cuts at 6 lines, an agent's task in
    Agents at 3, each at its own number of lines; an open gate's note is whole, its report
    scrolling (LAD-266).
  - The **agents' messages to each other**: one muted line of the summary (14 px, cut with
    an ellipsis), a chevron before it when there is a body, which opens under it on a click
    or the keyboard (a native `<details>`) with a muted rule on its left.
  - Size: a message's summary and text are 15/22 px and at most 720 px wide, only in the
    chat's messages (`.chat-message`); the shared `.chat-body` of a gate's card, Flows and
    an agent's task keeps its size; code 13 px mono.
- **A question**: open, a quiet line where it was asked, "<agent> asked: <summary> ↓"
  (a mini avatar, the text cut at the line's end, the arrow beside it, the time; it ends a
  group), answered in the waiting card (LAD-28; before, an orange card in its row);
  closed, a neutral card "Question #N",
  its choices faded, the chosen one marked "✓" in `--done` (the only place the choice
  shows), the supervisor's recommendation's quiet line, if one was given (The
  supervisor's recommendation, below), and the human's reply in the card (Answer in the
  question card); "Closed: the agent left" when its agent ended or was finished in a
  running session (`closed`), "Closed: the session stopped" when a stop closed it
  (`stopped`; its `answered_by` is LADO's message to the supervisor, no reply). The reply's text comes from the answer's fields, never from parsing the
  core's line (`replyOf`): the `choice` with the body under it as a comment; else a body
  that is not empty (the whole text, `runtime._human_text`); else the summary without
  `Answer to #N: ` (as `runtime.answer_question` writes it). A dismissal is told by its
  question (`dismissed` and `answered_by` this message; with no question in the window, by
  the summary `Dismissed #N` of `runtime.dismiss_question` and no `choice`), its body is
  its comment.
- **The waiting card** (decided 2026-10-13, LAD-28, mockup
  `task/lad-28/mockup-question-card-final.html`; it replaces the open question's card of
  feature/question-answer, whose field beside the composer's read as a second place to
  write, and the hint over the composer). Its buttons wait for the connection and an answer
  without a reply shows under them (A lost connection, below). `WaitingCard.tsx`, between the feed and the
  composer while anything waits in the session, and nowhere else in the chat does the human
  answer it. Its open questions come from what waits for the human (the list `waiting`,
  `state.waiting_items`, Needs you's), its gates from the session's gates (also in a
  stopped session); no second list. **Tabs**: one per agent with open questions (all of
  them, by id) and one per open gate, in the order their first item was asked (then by its
  id); a tab shows the agent's avatar letter in its colour (`avatar`), or a gate's the
  Flows icon in its run's colour (`runColours`, grey until the runs load), the name (the
  run's for a gate) and the number of its items in a badge of `--count-ink` on `--raised`; its
  3 px top in that colour, dashed for a gate. A gate's tab is at most 220 px wide (170 px at
  600 px or less), its run's name cut with "…"; its tooltip, on a hover and on the focus (a
  button's: none on a tap), says "step <state>" and, when the gate keeps a note, "report by
  <agent>" (`GateInfo.note_by`, the note's author; LAD-266). Many tabs stay on one line, as the terminals' (Terminals,
  Tabs): a name is cut with an ellipsis down to about 72 px (a shorter one whole), then the
  row scrolls sideways (the wheel too), with no bar, which would lie between the shown tab
  and the panel; the shown tab scrolls into view, and the expand button at the right never
  moves (review of LAD-28, F2). The shown tab is the human's: it stays while items come or go
  on other tabs, and when it empties the first one shows. **A tab's parts** (decided
  2026-11-05, LAD-194, audit LAD-189 F14, F18, F19, frames g3-*; before, a list that scrolled
  and a Send row, so the comment and the recommendation lay under a scroll with no sign of
  them; LAD-266, 0.44's look with the mockup `ui-design/gate-card-lean-3`: before, a title of
  two lines with mono meta beside it and "↓ more"): `waitingParts.tsx` (`CardBody`), shared by
  an agent's tab, a gate's and a gate on its run's page. A **head**: the question on a band of
  `--human-head` the panel's width, no line under it, 15 px 600 on one line cut with "…";
  never scrolling; cut, its whole text is in the UI's tooltip (a hover, the keyboard's focus,
  a tap: the head is then a stop of the Tab key) and nowhere else; nothing beside it; it
  names the panel. A **report**, the one part that scrolls, a region "Context of the card"
  the keyboard reaches: a gate's note and its documents, a question's details and chips; cut,
  it fades at its lower edge, a mask over 22 px (`has-more`, `useMore.ts`), gone at its end;
  no "↓ more" or "more". The **recommendation's splitter** (below, Height) or, with none, a
  line of `--human` at 35 % parts it from the **footer**, always whole: the recommendation
  (below), a gate's comment or a question's choices and field, the buttons. Nothing for the
  report (a gate with no note), no report. **An agent's tab**: one question has its text as
  the head, its details in the report, and in the footer its choices as pills (32 px, radius
  16; one picked, `--action` on `--action-ground`, ✓ on the recommended choice while it stays
  picked; a second click unpicks), **Other…** (a question with choices and a free answer: a
  field "Your own answer"), then **Skip**, a pill in their style (a field "Why you skip it
  (optional)"; a second click takes it back; it goes with Send, as any answer), then Send. The
  three exclude each other, and a pick is kept per question across tab switches. A question
  with no choices and a free answer shows its field at once, "Your answer" (named "Your answer
  to: <question>"), with no Other…; Skip turns it into a skip's comment and back, the words
  kept; it counts as answered with words or files. The choices' area is as high as its content
  up to 4 rows (`--waiting-choices-max`, 160 px; a phone 148 px), then scrolls inside with a
  fade, a focusable group "Choices" (F43); Skip scrolls with them. Several questions have no
  head: numbered in the report on the card's ground, no block of their own, each after the
  first under the footer's line, the panel's width; each with its details, its recommendation
  whole, its choices with Skip and its field; the footer holds Send and the count (the human's
  decision of 2026-11-05: no pager). **The composer's fold** (LAD-194; on a phone only since
  LAD-266): on a phone, while a field of the shown tab of the chat's card has the focus and
  the card is neither minimized nor expanded, the composer gives way to a line of 40 px in a
  dashed `--line` frame, "Answering question #<id> above · Write to supervisor instead" (the
  first question with an open field) or "Commenting on gate #<id> above", so only one field
  talks to the agent. The card reports it (`onFold`), the chat shows `ComposerFold`, and the
  composer stays mounted and hidden, its text, files and quotes kept; it takes no files
  meanwhile, and a file dropped on the chat goes nowhere. The link closes the tab's fields and
  gives the composer the focus; a quote does the same; the fields' words stay as drafts for
  the next Other… or Skip, their files per question. On a computer an open field leaves the
  composer as it is. In a stopped session no field folds the composer: the bar stands in its
  place (Composer, below). **Fields** (LAD-70, mockup `task/lad-70/mockup-answer-field.html`;
  LAD-194; LAD-266): those two and a gate's comment for the next step ("Comment for the next
  step (optional)", its placeholder "Comment (optional)" at 600 px or less), as wide as their
  question, open on 1 line (40 px, a phone 44 px), grow with their text, not by the focus
  (frame g3-390-kbd), to 8 lines (`CARD_FIELD_LINES`, the composer's rule, `fieldHeight.ts`),
  then scroll inside, with no resize handle; a gate's comment on the Flows tab's card opens 3
  lines high and grows to 8, as it did. A field in the footer grows in place; one in the report
  of several questions brings its lower edge into view (`scrollIntoView({block: "nearest"})`). A ring
  around an item of the card shows whole (LAD-78, mockup `task/lad-78/mockup-focus-ring.html`;
  LAD-194): the boxes that scroll (the report, the choices' area) keep room for a ring as
  padding, pulled back where the items must stand at the footer's edge, the footer's padding
  holds a field's 3 px ring, and a field scrolled into view keeps that room (`scroll-margin`;
  also the Flows tab's gate card). An item marked from the feed (a single item's head, a
  question of several) has its ring inside it (`inset`): the panel cuts what is outside.
  **Files in the fields** (decided 2026-10-18, LAD-86, mockup
  `task/lad-86/mockup-answer-files.html`, option A): Other…'s field, Skip's and a gate's
  comment take files as the composer does (Files in the composer, below; one module,
  `attachFiles.tsx`, `AnswerBox`): the composer's frame, the paperclip at its left, the
  chips above the text, a paste of a file or of a text longer than a message, and a drop
  on the field, whose frame is its own drop zone. The frame draws the field's focus ring
  (3 px, `.composer-box:focus-within`) and is what comes into view as the field grows. A
  picked choice has no field and takes no files. The card keeps the files per question
  (Other… and Skip share them, so a switch keeps them) and per gate, as it keeps the
  comments, and drops those of an item closed elsewhere, revoking their thumbnails; the
  server's limits (`GET /api/limits`) load with the card. A file dropped on the card but
  not on a field goes nowhere (the browser does not open it); the composer leaves the card
  to its fields, and takes what is dropped anywhere else in the chat. The
  Send row, the footer's last: **Send answer to <agent>** / **Send <n> answers to <agent>**, on
  once each question has a choice, own words that are not blank or files, or a skip, with
  "<k> of <n> answered" beside it until then; off for want of an answer it has the tooltip
  "Choose an answer first" (F45: on a `span` around it, a hint, as a button that is off takes no
  pointer or focus, so a tap shows it too); in a stopped session it says "The session is
  stopped: resume it to answer." beside it, as a gate does. It uploads the files of the tab's fields not
  uploaded yet, then posts the tab in one request (`POST …/answers`, each reply with its
  files' names), and the agent gets the replies in one hand-over. A failed upload stops it,
  its chip red with the reason. A refusal shows in the Send row with the
  core's reason and the picks stay (as a gate's comment does: the card keeps the picks and
  the comments across its tabs and its expanded view); the tab goes only when `waiting` brings its questions
  closed. Each question shows the supervisor's recommendation (below) over its choices,
  and its recommended choice is picked ahead (decided 2026-10-13, LAD-28, mockup
  `task/lad-28/mockup-recommendation-in-tab.html`, option B): the counter counts it and Send
  sends it as any pick; the human's own pick, also an unpick, wins, and a recommendation
  given later picks its choice then only in a question the human has not touched. A comment with a choice is not offered (the API keeps `text` with `choice`).
  **A gate's tab**: the gate's panel (Flow gates, above), its question the head, its note (no
  band at its left; its summary and headings 14 px 600) and its documents the report, its
  recommendation, comment and buttons the footer; they answer at once. Its documents are one
  row of chips (LAD-266): the note's attachments, then what the gate reads but the note does
  not carry, each once, by the artifact's title, else its short name, with no size, no
  tooltip and no "It reads" (`AttachmentChips`'s `titled`); a chip opens the artifact panel
  as in the chat, on Needs you too, and keeps the name "Open artifact <full name>"; one the
  gate reads is shown as of its latest record. **Look**: the panel on `--human-ground` in a 1 px `--human` frame,
  radius `0 10px 10px 10px`; the shown tab lies on it, tinted with 10 % of its colour, its
  text `--ink` 600; the others `--raised` and `--muted`. **Height** (LAD-194; LAD-266): as high
  as its content and at most half the chat, measured (`useHeight` on `.chat`, `--waiting-max`;
  `50dvh` until it is measured). The limit is the report's to keep: it is at most half the
  chat less the tabs, the head and the footer (`--waiting-rest`, measured) and at least 56 px,
  so a card whose rest alone takes more than half is taller, its report at its least; the
  head, the recommendation's splitter and the footer never give way to the limit. Short of
  room the feed goes first (no least height while a card shows), then the report down to 56
  px, then the choices' area to one row, the recommendation's text to one line, then the
  field stops at its height and scrolls inside; the buttons stay. The order is a ratio of
  `flex-shrink` weights (styles.css); on a phone a field in the footer takes the report, the
  splitter and the choices out at once, and the head gives way before the recommendation
  (Phone layout); on any touch screen with a field of the footer in focus (its keyboard
  open), the report may go past its least, then the head. **The recommendation's splitter**
  (LAD-266): in a session's chat, while the shown tab of one item has a given recommendation,
  the UI's `Splitter` with its grip ("Resize the recommendation", `edge="top"`, no tooltip)
  stands between the report and the footer, 8 px over their border with a line of `--human`
  at 35 %, 2 px `--action` on a hover, the focus or a drag; a phone holds it by a band of 24
  px. Dragged, or ↑ / ↓ by 40 px, it sets the height of the recommendation's text from one
  line (20 px) to the lesser of its whole text and the room the report gives down to 56 px
  and the feed down to its 160 px (once the report is at its least the card grows into the
  feed); a double click gives back 4 lines (82 px; a phone 2, 42 px). The height is one value
  in the browser for every card (`lado.recommendationHeight`). No splitter on Needs you, on a
  run's page, without a given recommendation, in a tab of several questions, or when it has
  nothing to drag (a text of a line; the footer has its line then; the room does not count, as
  it changes when the splitter comes and goes). Its grip lies
  over its line. At 601 to 900 px, where a session's page stands still (LAD-193), the
  card stands above the composer as in a wide window, so its footer and the composer are in
  sight at once. In a session's chat on a window wider than 900 px, the edge above the card is a splitter (decided
  2026-10-14, LAD-54, mockup `task/lad-54/mockup-gate-card.html`, screen D; before, the
  card could not be made smaller, and the human talking a gate over with the supervisor
  read the replies in the other half): dragged, or ↑ / ↓ on it by 40 px, it gives the
  card a height from its least one (`WAITING_MIN`, 166 px) to the room it shares with the
  feed less the feed's 160 px (`FEED_MIN`); a double click forgets it, back to the content's
  height. The height is the whole card's but goes to the report, less the tabs, the head and
  the footer (`--waiting-rest`), so they never give way to it: lower than they are, they show
  whole with the report at its least, 56 px. Neither splitter has a tooltip, only its name
  (`Splitter`'s `hint={false}`; LAD-266). It is one value for every session, as the columns' widths are (`lado.waitingHeight`); a chat too
  short for it shows the card lower and keeps the chosen height. Dragged down past the
  least height, the card stays at it and minimizes (below) when the edge is let go, while
  the edge still holds the pointer, so the release lands on no line or tab of the
  minimized card (`Splitter`'s `onEnd`); ↓ past it minimizes at once. The card keeps its
  height for the restore. No edge
  while the card is minimized or expanded, on Needs you, or on a narrow window, where the card
  stays as the human knew it (LAD-193). **Minimize** (LAD-54, screens 2 and 2a: the pair of icons): in a session's chat
  only, an icon button left of the expand one, in its style, "Minimize the card" (a line,
  `MinimizeIcon`). Minimized, the card is its tabs, none shown, and one button-line on the
  "waits for you" ground with the shown tab's first item's question (a gate's question, an
  agent's first question), muted, cut with an ellipsis: no answer buttons, choices or
  fields; the icon is "Restore the card" (a window, `RestoreIcon`; `aria-expanded`). That
  icon or the line restores it, the focus then on Minimize; a tab restores it and shows
  itself. The browser keeps, per session, the keys of the tabs the card had when it was
  minimized (`lado.waitingMinimized.<session>`): it stays minimized, also across a reload,
  while each tab it shows is one of them, so a new tab (a new gate, an agent with no tab
  asking) restores it with no event to watch and the shown tab the human's, and a question
  added to a tab that is there leaves it minimized (the tab's count says so). A restore
  forgets the keys. Once the chat has both its open questions and its gates loaded, the
  keys narrow to the tabs there are and go with the last one (never earlier: the gates may
  load after the questions), so an agent whose tab went away has a new tab when it asks
  again (review of LAD-54, F1). Expanding a minimized card shows it whole, and folding it brings it
  back minimized. Minimizing changes nothing of what waits: Needs you's count and the
  notifications are as before, and Needs you shows the card whole, with neither control.
  An icon button
  at the right of the tabs (`ExpandIcon`, no text; "Expand the card", the UI's Tooltip;
  `aria-expanded`) shows it in its place over its page's area, never over the whole
  window, nothing dimmed, no modal (decided 2026-10-13, LAD-48, mockup
  `task/lad-48/mockup-expanded-card.html`, option A; before, a dialog over the window and
  a scrim, under which an artifact panel opened from it stayed hidden): in the chat over
  the chat's whole area, the feed and the composer hidden, the session's head, tabs and
  team row seen and usable (but on a phone, which hides the tabs and the team row too:
  Phone layout, The chat); Needs you has no Expand (Needs you, above).
  Its host hides the rest by CSS (`:has(.waiting-card.expanded)`), so the artifact panel
  and its scrim, fixed over the page, are over the card too. At 601 to 900 px it is the
  window's height under the top bar: the session strip and the tabs go with the
  feed and the composer, the terminals' strip stays beside it (LAD-193). Its other icon ("Collapse the card") or Esc brings it back, the focus
  returning to the expand button, and it comes back by itself when nothing waits. While
  an artifact panel is open (`?view=`), Esc closes the panel only; the next Esc folds the
  card. **Lines lead to tabs**: an open question's or gate's line in the feed
  has an arrow ("Answer question #N", "Answer gate #N") that shows its tab and marks the
  item for 1.5 s; a link to an open item (`#message-<id>`, `#gate-<id>`: Needs you's
  targets, a notification) does the same once what waits is loaded, and scrolls the feed
  nowhere.
- **The supervisor's recommendation** (decided 2026-10-12, LAD-27, mockup
  `task/lad-27/mockup-recommendation.html` v3; `Recommendation.tsx`): LADO asks the
  supervisor for its view on each gate and each other agent's question (docs/design/agents.md), and it is part of that card, never an entry of its own: `recommendation`
  of `GateInfo` and of a question's `MessageInfo` (`RecommendationInfo`: state, text,
  choice, disagrees, by, at; none when never asked), brought by the feed with the item.
  One block in every place the card stands (LAD-266; before, one line over the answer in the
  card, `RecommendationBar` of LAD-194, and a block with a band on a run's page), first in the
  footer: `--panel` in a 1 px `--line` frame, radius 6; its head the supervisor's avatar of 20
  px, "supervisor recommends **<option>**" (the option as the card's button names it; without
  one of the card's options, "supervisor"), the time on the right, 13 px `--muted`; then its
  text as Markdown in a box of `--adv`, 4 lines (82 px; a phone 2, 42 px) or what the splitter
  set (The waiting card, Height), that scrolls on its own (`overscroll-behavior: contain`), a
  stop of the Tab key, and fades at its lower edge over 26 px while more is below; no "more" or
  "less". A wheel anywhere over the block scrolls its text, as a box of a line is hard to hit
  (the human's decision of 2026-11-10); at the text's end the wheel goes on to what is around
  it. On Needs you, on a run's page and in a tab of several questions it is whole, a phone's
  too. When
  the supervisor disagrees with the agent whose report led to the gate or who asks, the block
  has a `--warn` frame and an `AlertIcon` of 16 px in `--warn` before the avatar; the words are
  only in the block's name, "Supervisor's recommendation, disagrees with the step's report" (a
  gate) or "…, disagrees with <agent>" (a question), and in the sign's tooltip; none when the
  supervisor wrote the gate's report itself. On a gate the recommended option's button is the panel's only
  primary one, the others quiet, with no other label, whether the supervisor agrees or not;
  the option is not named in the block's head (the blue button says it). Without a
  recommended option the first button stays primary. On a question, whose choices in its
  tab are picks and whose primary button is Send, the recommended choice is picked ahead
  (The waiting card, above). While it is asked, one muted
  italic line "Supervisor is preparing a recommendation…" and no block; when the supervisor's
  turn ended without it, or never asked, nothing (`lado answer` still says "The supervisor
  gave no recommendation"). The
  human answers in every state; a recommendation given later replaces the line and moves
  the primary button (or picks its choice). Closed (a gate opened by a click, a closed question under its
  choices), one quiet line with the small avatar, "Supervisor recommended: <option>" (the
  button's label) or "Supervisor's recommendation" without one, " · disagreed with
  <agent>" in orange, the text on a click (`details`); the human's choice stays marked only
  in the list.
- **Answer in the question card** (decided 2026-10-07, feature/chat-message-text, mockup
  `question-answer.html`): with its question in the window, the reply is drawn in the
  question's card under the choices, on the human's ground: a small "Y", "You ·
  answered" (or "You · skipped", quieter: the UI's word for a dismissal since LAD-28), its time, and the comment that came with a
  choice (else the own words; a dismissal's comment) as Markdown with `breaks`. The choice
  itself is not repeated there: it is marked "✓" only in the list above (decided
  2026-10-12, LAD-25, mockup `mockup-closed-question.html`, option A; before, the block
  repeated it in bold "✓", which read as if the human had typed it). Without
  the reply in the window, the block says only "You · answered" or "You · skipped".
  When the reply is the row right under its question, it is no row; when other rows came
  between, one quiet line stands where it was given (it ends a group): "Y", "You answered
  question #N ↑" (a link up to the card, `#message-N`) and the answer's start on one line
  cut with an ellipsis, or "You skipped question #N ↑" (with ` · ` and its comment's
  start, cut the same way, when it has one). A reply whose question is not in
  the window (pages not loaded) is the human's row "answer to #N" as before, a dismissal
  the line "You skipped question #N", its comment under it. The reply's anchor `#message-<id>` is its late
  line when there is one, else its block in the card. The reply's files (LAD-86, mockup
  `task/lad-86/mockup-feed-files.html`) show as the human's own message shows them: in the
  card's block and in the row "answer to #N", the images previewed (at most 240 × 180),
  then every file a chip; under a skip's line, the chips; an own answer of files only shows
  the files alone, not the core's summary that names them (`replyOf`: a summary
  `Answer to #N: <n> file(s): …` with as many attachments). The late line ends
  "· <n> file(s)".
- **Flow events** (decided 2026-10-07, feature/chat-message-text, mockup
  `flow-events-a.html`): a run's events in a row, with no other row between (whatever the
  time), are one group (`<ol aria-label="Flow run <run>">`): the flow icon and the run's
  name once on top, a link to its page in Flows; no link in the lines. A line (Inter
  13 px, at the text's column): a small avatar of the actor (an agent's colour, "Y" for
  `human`, a grey "L" for `lado`), its name muted ("You" for the human), then by kind: a
  `flow` move as chips, the state it left (mono, muted) → the state it entered (mono) and
  the outcome, green (`--done`) forward and orange (`--human`) with a return icon back
  (below); `flow_start` "started", `flow_end` "ended" (green), `flow_cancel` "cancelled",
  `flow_set` "set by you", each with the core's `detail` as it is, cut by CSS on one line (the UI parses no detail); a
  `flow` event whose detail is no move shows its detail. The time on the right, always
  seen. `gate_answer` is no line: the human's answer is their move. `gate_open` is no line
  either (LAD-135): the gate's own row, open or folded, shows it, right under the run's
  group that ends with the move that led to it. A **move's direction**
  (LAD-62, 2026-10-14, mockup `mockup-outcome-colour.html`) is one rule for the chat and
  Flows (`flowSteps.direction`), by the run's flow alone (`RunInfo.states`, of the
  session's runs the chat watches), never by which other events are loaded: a move goes
  back when it leads to a state the flow declares no later than the state it left (a stay
  in its state too), else forward. A step back's outcome has a return icon before its
  word; a screen reader hears `<outcome>, a step back` / `a step forward`, from hidden
  text (`.visually-hidden`) right after the chip, as the icon is decorative and the chips
  are no tab stops (an `aria-label` on a plain span is not allowed, and Chromium drops
  it); the chip's own text stays its outcome. Hovering a forward or back
  outcome shows the UI's tooltip (`Tooltip.tsx`; `OutcomeChip` and its text are shared
  with Flows): `Forward in the flow, to <to>`, or `Back: the work returns to <to>` and,
  muted in the mono face, `Runs again: <to> › … › <from>`, the shortest way through the
  flow's outcomes from the state returned to to the state left (`flowSteps.runsAgain`,
  breadth-first, ties by the declared order; no way, no line). Never the whole flow: a
  branched flow does not fit one line. Without the flow (the runs not loaded, the run's
  `problem`, a state not in it) the outcome is neutral: the `--raised` ground, no icon, no
  tooltip. Kit authors: declare a flow's states in the order its work goes, branches
  before the state they join, as the UI reads that order as forward. Its outcome is
  always written. The **human's answer to a gate** is one line: their
  `flow` move (only the human's answers write a `flow` event as `human`; `lado flow-set`
  writes `flow_set`), with the answer's comment under it (Markdown with `breaks`) and its
  files after it, previews and chips (`answer_attachments`, LAD-86), from the
  `GateInfo` whose `closed_by_event` is the move's id (`gateOf`; the closed gate's card
  finds its move the same way, `moveOf`; before LAD-85 a guess by run, state and time).
  Without that gate loaded, the move alone. The closed gate's card stays where it opened.
  The human's own lines of a group (an answer's move with its comment, a `flow_set`)
  stand on the human's ground (`.run-event.mine`, `--action-ground`, 8 px past the line on
  both sides, so the time stays on the feed's edge, LAD-136), as their messages do; the
  agents' lines have none (LAD-85).
- **Quiet lines** (run events, an open question or gate, a closed gate, a late reply, a
  dismissal) start at the text's column.
- **One edge for the times** (LAD-136): every time on the right of a chat row (a head's,
  a run line's, a closed gate's, a quiet line's) ends on the right edge of the text
  column; no button or chevron stands after it, and showing Copy message moves none. A
  continued row's time (in the avatar's column) and the times inside a card (a question's
  reply block, an opened gate's answer) are not on that edge.
- **The composer** (shared with an agent's page in Agents): one frame, the field without a
  resize handle growing with its text from 1 to 8 lines (by its `scrollHeight`), then
  scrolling; Send inside at the bottom right (`--raised` / `--muted` while off); on focus
  an `--action` frame and an `--action-ground` ring. The line under it lies in the page's
  bottom padding, out of the flow, so nothing moves when it fills (LAD-197; on an agent's page,
  which scrolls, and on a phone it stays in the flow): "to <agent>" only for an agent other
  than the supervisor, whom the placeholder names; the files' count and size; and, only while
  the field is empty and has the focus (`textarea:focus:placeholder-shown`, no state), "Enter
  to send · Shift+Enter for a new line" (with no files, "· paste or drop files"), cut with "…",
  gone in a column under 560 px. On a phone an empty line takes no height. Enter sends, Shift+Enter is a new line; a refusal shows at the field and the text stays.
- **A stopped session's bar** (`StoppedBar` in `SessionControl.tsx`; LAD-196, LAD-189 spec §5,
  frame g5-1440): on Activity it stands in the composer's place, as wide as its frame, at least
  52 px high, on `--panel` with a `--line` frame and a radius of 8: "This session is stopped"
  (14 px, 600), "Its branches, runs and history are kept" (13 px, `--muted`), both
  `role="status"`, and the primary button **Resume session**, out of the live region. It repeats
  no stop time, which the head has. The button is the head's Resume (`useResume`): it opens the
  Resume window, whose request and check of the outcome are the window's, and waits while the
  connection is lost. The composer stays mounted behind it, hidden (`folded`), so a draft, its
  files and a quote show after Resume; a quote gives no sign until then. A message the stop
  refused during its delivery shows so too: its text and files stay, and the refusal stands
  under them after Resume, until Send. A file dropped on the chat goes nowhere. An open gate's
  card stands above the bar with its buttons off, as ever.
- **A stopped session's empty feed** (LAD-196): centred in `--muted`, it says what it shows:
  "Nothing was said in this session." under All, "No messages with you. Messages between
  agents are hidden." under Yours (ui-review, F1: under Yours the agents may have talked). A
  running session's stays "No messages yet. Write to the supervisor below."
- **Files in the composer** (`Composer.tsx`; run feature/chat-attachments, mockup
  `mockup-composer.html` of the run): the human attaches files to a message to any agent.
  Send waits for the connection (A lost connection, below); a file not uploaded for lack of
  it reads `<file> was not uploaded: no connection.`, and nothing was sent.
  The handling below is one module (`attachFiles.tsx`, LAD-86) that the waiting card's
  fields share (The waiting card, Files in the fields); the composer's drop leaves the
  waiting card to them.
  - Three ways in: the paperclip left of the field (the file picker, several files);
    paste while the focus is in the composer (files in the clipboard; an image the browser
    names `image.png` becomes `screenshot-<HHMMSS>.png`; a text longer than `MAX_MESSAGE`
    becomes a chip `pasted-<HHMMSS>.txt` instead of text, a shorter one stays text); drop:
    files dragged over the chat column or an agent's page make the composer's frame the
    drop zone ("Drop to attach · up to <n> files, <size> each", dashed `--action`), and a
    drop there lands in that composer.
  - Chips above the field, 44 px: an image's thumbnail (the object URL made for every file
    when it is attached and shown for an image; revoked when the chip is removed, after
    Send and when the composer unmounts), else the type's icon;
    the name and size; × removes it (a button, reachable by keyboard). A file an agent
    cannot read (by the server's types; an image over `IMAGE_LIMIT` too) has a small
    crossed-out eye on its tile, a button whose hint (the UI's Tooltip: the light card,
    `--panel` with a `--line` frame and a soft shadow) shows on hover and on keyboard
    focus: "The agent sees only this file's name and size. Agents read text and PNG, JPEG,
    GIF and WebP images." No orange: orange is only what waits for the human.
  - Under the composer "to <agent> · <n> files, <size>" while there are files.
  - Limits from the server (`GET /api/limits`, read when the composer mounts; `web/src`
    keeps no copy of the extension table, the readable types or the limits): more than
    `max_files` files or one over `max_size` is refused at the field before any upload,
    naming each file refused; the rest stay. A media type is the server's, by the
    extension, never the browser's, and a chip takes it each time it shows, never at
    attach: a file attached before the limits load shows the generic file icon and no eye
    until they load, then its thumbnail or icon and eye by the server's table (LAD-102).
  - Send (on with text or files) locks the field and the chips, uploads each file not
    uploaded yet (`POST …/artifacts?file_name=`, the bytes as the body; a moving bar on its
    chip, as fetch tells no progress), then sends the message with the uploaded full names
    (`POST …/messages {to, text, artifacts}`). A file that fails stays as a red chip
    (`--danger`) with its reason, the text stays and nothing is sent: Send again uploads
    only what was not uploaded, also after the recipient changed (the files are the
    session's, not the recipient's). A file dropped while Send is under way is not part of
    that message: it stays as a chip for the next one (only the files sent go).
- **The human's images in the chat**: under the human's own message, each image it carries
  shows as a preview (at most 240 × 180 px, `ImagePreviews` in `Attachments.tsx`) that
  opens the panel as its chip does; its chips follow as on any message. An agent's
  message shows chips only.
- **Narrow** (a column of 520 px or less): 24 px avatars, the continued rows' times shown,
  no sideways scroll.

Built in the layout task (2026-10-03, schema 14):

- **Run events in the journal**: the flow runs' events reach the UI through the `events`
  triggers (The change feed above); `GET /api/sessions/{name}/events` lists them
  (`RunEventInfo {id, run, kind, actor, detail, transition, created_at}`, oldest first);
  the server does not parse `detail`, but for a move: `transition {from_state, outcome,
  to_state}` of a `flow` event, read by `state.transition` next to its one writer
  `state.flow_detail` (since feature/chat-message-text), else null.
- **API**: `GET …/messages` without `with` gives all the session's messages (`with=human`
  stays; pages since feature/chat-paging: The change feed, Message windows); `SessionInfo.waiting {gates, questions, agents}` counts what waits for the human
  (open gates, open questions, agents in `waiting`), computed in `models.session_info` from
  the tables: the one definition of "needs you" for the session list now and the rail's
  count later; `SessionInfo.busy` says whether something moves in it
  (`state.working_agents`; 0 unless its status is `running`, since a dead
  session's agents may keep their last statuses; feature/session-activity); `AgentInfo`
  has `run` and `task` (the first line of its task).
- **Activity**: the team above the feed, a chip per agent, the supervisor first: a status
  dot that differs in colour and shape (busy a full `--done` circle; background, its turn
  ended while work it started still runs, a `--done` circle filled on its left half with a
  1.5 px `--done` border; both pulse as a working session's dot, by its one keyframes rule
  `activity-pulse`, none under `prefers-reduced-motion: reduce`; idle a `--muted` ring;
  waiting an orange diamond, starting a dashed ring, stopped a grey square; decided
  2026-10-09 in feature/background-status, mockup artifact
  `feature/background-status/mockup-dot.html`, version 3; no count of background tasks
  anywhere), its name, a tooltip; every chip alike and compact (24 px high, a pill), with
  no role on any: the role is in the tooltip and the accessible name (decided 2026-10-10,
  fix/team-chip, mockup `fix/team-chip/mockup-team-chip.html`, variant B; its classes
  are the team's own, `team-chip`, as each component's chips have theirs);
  the chip of the terminal the panel shows is marked. The agents are grouped (decided
  2026-10-07, feature/activity-team), from `AgentInfo.run` only: the supervisor and its
  own workers (no run) come first, as the server lists them; then each run that has an
  agent, in the order its first agent is listed, as a dashed frame (`role="group"`,
  `run <name>`) with its agents' chips, all in the team's one wrapping row. The frame
  shows no name and no state of the run (Flows and Agents show the state; decided
  2026-10-11, feature/team-run-frames, mockup `feature/team-run-frames/mockup-team.html`,
  version 4, variant C): its dashes (1.5 px, no fill) are in the run's colour, and before
  the chips a small Flows icon (the Flows tab's own) in that colour is the link to the
  run's page in Flows (`run <name> in Flows`; the UI's tooltip `flow <name>` on hover and
  on the keyboard's focus). The colour is `--run-1` … `--run-4` by the run's place among
  all the session's runs, ended ones too, as the server lists them (by start), counted
  oldest first, mod 4 (`runColours` in Team.tsx, no sort of its own): a run keeps its
  colour while others start and end, and four runs started one after another never share
  one. Until the runs are loaded the dashes are `--line`. The tooltip (the UI polish, the
  human's decision, 2026-10-03) is the UI's own (`Tooltip.tsx`, one component for the
  chips and the terminal tabs), not the browser's `title`: compact, from `AgentInfo`
  only: `name · role · provider · model` (the role left out when it is the name, the
  model while its CLI has named none), and
  `flow <run>` on a second line when the agent works for a run; no task, no status (the
  status is in the accessible name). It shows 300 ms after the pointer enters, at once on
  the keyboard's focus (not a click's), goes when the pointer leaves, the focus goes or on
  Esc; `role="tooltip"`, the trigger's `aria-describedby` while it shows, no pointer
  events, kept inside the window; under its trigger, or over it when it does not fit below
  and there is more room over it (a session strip icon's: beside it, above), with an arrow on the edge facing the trigger that points at the trigger's centre
  (Look: Tooltips). A chip opens the agent's terminal in the panel, or selects its tab. The feed
  holds, in time order: the messages with the human and the questions; the flow runs'
  gates as cards or lines (Flow gates above); their events as quiet lines grouped by run
  (Flow events in Look of the feed), the kinds shown as lines named in one list in the UI
  (`Chat.tsx`, `RUN_EVENT_LINES`; `gate_answer` is not in it, the human's move stands for
  it, nor `gate_open`, the gate's row stands for it); and behind the choice **Messages
  between agents** (`Yours` by default, remembered in the browser) the agents' messages to
  each other. Above a phone it is `Yours | All`, a `role="radiogroup"` of that name at the tab
  bar's end on Activity, 26 px, after the word `Messages`, which goes before the tabs give up
  anything (so it depends on the bar's content too: LAD-197, critique F10); Tab reaches the
  chosen one and the arrows choose; the tooltips say "Only your conversation with the agents"
  and "Also what agents write to each other". When the tabs without counts do not fit beside
  it, the phone's icon stands in its place (the tabs' level 3, Look, Tabs; LAD-218): both forms
  are in the page and CSS shows one, and the focus passes from one to the other with no
  tooltip. The state lives in `useAgentMessages`, as the bar
  and the feed both read it and an agent's page writes it. On a phone the toggle is an icon
  button at the end of the team's row, held sideways of the tab row, as there is no team's row
  there (LAD-224; two speech bubbles, `BetweenIcon`; 36 px, quiet and
  muted unpressed, the pressed team chip's border with the icon in the action colour when
  `aria-pressed`), its name the same in both states (a stopped session has no team there, and
  the toggle shows the words Messages between agents, 44 px high, pressed on `--action-ground`:
  LAD-196); the UI's tooltip says the state and
  what a click does: "Messages between agents: hidden" / "Click to also show what agents
  write to each other.", pressed "Messages between agents: shown" / "Click to show only
  your conversation with the agents." (decided 2026-10-15, LAD-77: the checkbox "Show
  agent messages" did not say what it adds and its label made the chips wrap in a narrow
  column; mockups `task/lad-77/mockup-placement.html` variant Б and
  `task/lad-77/mockup-agent-messages.html` for the texts). The chat shows a window of
  messages (Message windows above): the latest 50 with the human, with the toggle pressed
  the latest 50 of all; the toggle changes the window.
  A message's text shows as Message text in Look of the feed says. The feed takes the
  page's height and scrolls by itself, the composer under it.
- **Pages of the chat** (feature/chat-paging, the human's choice 2026-10-04: loaded by
  themselves on scroll, not with a button): gates and run events come whole, but while
  earlier messages are not loaded only those from the window's `from` on show. An unseen
  marker at the top of the feed (an `IntersectionObserver`, 200 px ahead) loads the page
  before when it comes into view, observed again after each load so a page that does not
  fill the feed loads the next; meanwhile "Loading earlier messages…" (`role=status`); a
  load that failed says why with **Retry** (`role=alert`); with nothing earlier, "Start of
  session <name> · <day>". The scroll rule: to the bottom when the chat opens or changes
  its window, and when an entry comes at the bottom while the human is there (within
  40 px); entries put in front keep what the human sees in place (the height added is
  added to the scroll; the feed has `overflow-anchor: none`). While the feed is hidden (an
  expanded waiting card), the rule waits and applies when it shows again (a
  `ResizeObserver`), so what came meanwhile is at the bottom for a human who was there,
  and one reading above stays there (LAD-48). A link to an open question or
  gate shows its tab of the waiting card (The waiting card); a link to another card
  (`#message-<id>`, `#gate-<id>`: a notification, a late reply's line) scrolls to it; a card before the window is loaded up to in one request (a
  message by its id, a gate by its time), then scrolled to; one that is still not there
  (a message the chat does not show) scrolls nowhere.

### A lost connection (decided 2026-11-06, LAD-195, mockup `mockup-connection.html`)

One question gets a straight answer: did my decision go through? No strip and no green state
(the human dropped both from LAD-189's spec §4, F44 with them): the head is on every page, so
the mark does the job, and Live coming back with the buttons awake says the rest.

- **A request with no answer** is its own kind, `Unreached` (`api.ts`): an `ApiError` of status
  0 with the text `No connection`, wherever the UI prints a reason. The exception goes to the
  browser's console only (the server's error journal is out of reach at that moment). A request
  the UI aborted stays silent, and a refusal shows the server's words as ever.
- **The mark**: 2 s after the feed goes, `reconnecting…` on `--warn-ground` with the no-network
  icon; on a phone the icon alone, the word hidden for the ear. A reason the server answered (a
  503) stands in its tooltip; a server out of reach has none. Live is back the moment the feed
  opens.
- **For the ear**: one `role="status"` region (`LinkState`, Shell.tsx), hidden, stands in the
  top bar from the first paint, with the mark's word; empty while the stream is refused, when
  there is no mark and the page's alert says why. A region that comes with its text is read out unreliably, so the mark has no status role.
- **What waits**: while lost, a gate's buttons wherever it shows (the chat, Needs you, its
  run's page), Send answer, Send (Enter too), Stop, Stop and forget and Resume are disabled.
  `Waiting for connection` stands beside a gate's buttons; the others say it in a tooltip, on
  a span around the button (`Waits`, waitingParts.tsx), as React sends a disabled button no
  mouse events. Fields stay active and keep what is in them. Forget, Rename and New session's
  Start are not locked; a failure of theirs reads `No connection`.
- **An action without an answer** (`attempts.ts`): one store for the tab, held by the live
  store, so its error survives a change of page and shows the same wherever the item shows.
  `ActionProblem` under the buttons says `<What> not confirmed` with Retry off until LADO has
  read the outcome, then `<What> not delivered` with Retry on; nothing else stands beside the
  two words, and there is no "Checking…". `<What>`: Approval, Rejection, Answer (a gate's other
  buttons, Send answer), Message, Stop (Stop and forget too), Resume. Until the outcome is
  known the item's buttons stay off, also with the feed back; a stopped session's Retry
  follows its buttons.
- **The look**: at once, on each open of the feed, and every 3 s while the feed is open and the
  outcome unknown; by the API, as a resumed stream has no end of its replay. The connection
  coming back alone never clears an error.

  | Action | Read | Reached when |
  |---|---|---|
  | A gate's button | the session's gates | it has an answer or is gone |
  | Send answer | what waits | none of the questions sent is there |
  | Send | the messages after the last one known at the click | one from the human to that agent, with the same text and files |
  | Stop | the sessions | stopped or gone |
  | Resume | the sessions | running or `loop_down` (gone: the attempt is dropped) |

  Send compares ids, not times: a phone's clock is not the server's. A window with no message
  says nothing of the history, so the composer then asks the server for the latest id; with no
  id to be had, no message counts and Retry is the human's. Found, the error goes, the
  files sent leave, and the field is cleared only if its text did not change. Reached, Stop's
  popover closes; Resume's window closes on the session's page.
- **Retry** repeats what was pressed, whatever the fields say now. A refusal that says the item
  is closed counts as reached: `gate #N is closed already`, `question #N is` answered,
  dismissed, closed, stopped or gone, `is stopped already`, `is already running`;
  `closedRefusals.cases.json` pins those words on both sides, for vitest and pytest. Another
  refusal shows as any refusal. Another decision on the item takes the error's place. Stop and
  forget settles and repeats its stop alone, so it never forgets by itself.

### Launch and session control (decided 2026-10-04, task feature/launch)

The human starts, stops, resumes and forgets sessions from the browser. The server calls
the same core functions as the CLI (`runtime.start_session`, `stop_session`,
`forget_session`), so the decisions and their texts are the core's; the UI shows them.
Stop and Resume wait for the connection, and their errors show under their buttons (A lost
connection, above).

- **New session window** (decided 2026-11-08, LAD-239, openspec change `new-session-window`;
  mockup `task/lad-239/mockup-new-session.html`, variant A; it replaces the switch of four
  sources of LAD-5, LAD-6, LAD-98 and LAD-137). `Launch.tsx`, a modal `<dialog>` opened by the
  rail's **New session** and the list's "+", holds the dialog, the requests and the footer;
  `LaunchWhere.tsx` the place, `LaunchTeam.tsx` the team, `LaunchSetup.tsx` a plain folder's
  set-up, `InfoTip.tsx` the info buttons, `sessionName.ts` the session's name. Top to bottom:
  **Where**, **Task** with **Name** on its label row, **Team**, then a footer that never
  scrolls (change `session-name-from-task`, LAD-265: Name out of Team, Where on one line,
  Kits). The frame stands 40 px from the top and grows down
  (`max-height: calc(100dvh - 64px)`, width `min(640px, 100vw - 32px)`), only its body
  scrolls; at 760 px or less it is a full-screen sheet (a 56 px head, the footer above
  `env(safe-area-inset-bottom)`, targets of 44 px: every field 44 px high but Name, 30 px on
  Task's label row; a note's buttons and Switch off's offers at least 44 px (not a link within
  a note's sentence, such as `Make one in Projects`); a kit chip 32 px,
  its × 32 px with a 44 × 44 px hit area by `::after`, as an info button's; `+ Add kit` 44 px;
  LAD-209). The window decides nothing the core decides: every check and text comes from the
  server.
- **Where** is one combobox (an input `role="combobox"` with a listbox `Places`). Closed, it
  shows on one line the place's icon, name (a folder's last segment, a project repository's
  name) and a muted secondary (`.place-sub`): a folder's path, a project repository's `in
  project <title>`, New empty folder's target or the workspace, none for Clone from URL. The
  secondary is cut first, down to `min(12ch, 45%)`, then the name; a pair that fits is never
  cut; the box's tooltip is `<name> — <secondary>`, and Where's info button holds a folder's
  whole path (a project repository's sentence, below). ↓, Alt+↓, a click or a typed letter open
  it; the arrows and Enter pick; the first Esc closes only the list (it is taken, so the window
  stays); Tab or a blur closes it. Its groups: **Recent**, the places of the latest started
  sessions (`GET /api/folders/recent`, at most 10, latest first; `RecentFolder.project` set
  for a repository of the session's project, which shows with `in project <title>`, each row
  on one line as the box; a folder gone is
  left out, and inside LADO's `projects/` everything else is), each with the time of its last
  start or stop; then **Somewhere else**: **Other folder…**, **Clone from URL…**, **New empty
  folder…** and **Project…**. A typed letter filters Recent by name; a typed path (`/` or
  `~`) lists `Use folder <path>` and its parent's subfolders (`GET /api/folders`). The list
  is fixed under the field above 760 px, so the body's scroll does not cut it, and in the flow
  below. The window **opens on the last place**, the first recent one, with the focus in
  Task; with none on New empty folder, the focus in Folder name, with no message above Where.
  The focus moves there when the recent places come, and only from where the window put it at
  opening (or the page's body): a focus the human moved meanwhile (Tab, a click) stays; the
  project's page's New session… and a repository's Start session open it on that project
  (`useLaunch()({kind: "new", project, repo})`), Resume's Start a new session instead on the
  session's folder (`{kind: "new", path}`). A place picked or typed by the human is kept.
  Under Where stand the way's own fields and the place's notes, which are its input's
  `aria-describedby`.
- **A folder** (picked from Recent, typed, or by Other folder…, whose **Folder** path field is
  today's: the workspace's placeholder `<workspace>/…`, its subfolders on focus once it is
  `made`, never LADO's `projects/`; the workspace itself is not checked) is checked by `GET
  /api/folders`: one line `✓ Ready · branch X`, then ` · Session <name> stopped here <when>`
  for a stopped session of the default name; where nobody signs a new session's commits
  (`FolderInfo.commit_author` none) the line starts `Branch X` instead, with the note of a
  missing author (below) under it and `set the commit author` in the footer, as the core
  refuses that start (`runtime.NoAuthor`); the container's warning (`⚠ Outside the
  workspace…`, `FolderInfo.warning`); or the core's refusal with its hint and Copy (`runtime.
  check_repo`; LAD-5's command field), a folder inside a project with **Start in the project
  <title>** (turns Where to that repository) or **Open the project <title>** above the hint.
  A new or empty folder (`FolderInfo.scratch`) shows a neutral offer, `There is no such folder
  — LADO will create it.` or `The folder is empty: LADO can start it from scratch.`, and
  **Start from scratch here**, which turns Where to New empty folder with that folder as its
  target and its last segment in Folder name. A folder of files outside git
  (`FolderInfo.setup`) shows the set-up panel (below). The workspace (`projects.workspace`,
  `GET /api/repos-folder`) is Other folder's placeholder and the list of its empty field.
- **A plain folder of files** (capability `folder-setup`; `lado.setup`): a neutral panel
  `Not yet set up for LADO. Starting saves <n> files (<size>) as the starting point.` with an
  info button, `<k> left out · Review` and `Do it yourself`, one open at a time. Review lists
  the left-out paths, `Tick to include:` (a whole row is a label; `Include <path>`, its
  reason `looks like a secret`, `<size>, larger than 50 MB`, `a separate git repository`,
  that one off; a ticked secret's row reads `Will be saved in the history.`), and the count
  follows the ticks. Do it yourself shows `Run in this folder, then choose it again:` and the
  command, put together from the ticks with the core's line of each path left out
  (`LeftOutInfo.line`) and its rest (`SetupInfo.make`): the window quotes nothing itself
  (`setupCommand`), with Copy. Refusals: `Choose a smaller folder: this is your home
  folder.`, `… this one holds over 20,000 files.` or `… over 2 GB.` (the limit is
  `SetupInfo.max_files`), `Choose another folder: git cannot read all of it (<git's line>).`,
  `Choose another folder, or rename <name>: LADO cannot leave out a name with a line break or
  bytes that are no text.` (`odd_name`); nobody to sign its commit: the note of a missing
  author (below) in the panel's place, `To start: set the commit author`. The window cannot
  know a folder is plain before its check answers (`checking…`, `wait for the check`); checked
  again (a refused set-up), the last answer stays in place with `Counting files…`, and a
  failed ask shows its error. The
  button **Set up and start in <folder>** sends `where: {kind: "setup", path, include}`;
  the server sets the folder up (`setup.make`: one commit, the left-out paths not ticked
  appended to `.gitignore`, rolled back on a failure) and starts as for a folder.
- **Clone from URL…** shows **Repository URL** (`lado.clone.is_url`; `✓ Found` once listed),
  **Branch** and **Clone into** (`✓ New folder`, `✓ Empty folder`, the core's text, its
  warning); what is kept from LAD-6 (mockup `task/lad-6/mockup-clone.html`): the branches by
  themselves from `POST /api/remote-branches` half a second after the URL stops changing, each
  URL once, `fetching branches…` meanwhile, the default branch chosen and marked
  `(default)`, above 30 a field that filters; a listing failure under the URL with its hint
  and Copy, or, for an access failure a git server can fix (the answer's `git_server`), its
  **git server note** (`GitServerNote`, the same at a failed clone's end and in a project's Add
  repository): the core's sentence (`Check this git server; if its token expired or was
  revoked, replace it there.` / `Add <host> as a git server with a token: LADO and its agents
  then sign in to it.`, in LADO's container for an ssh failure of a `git@` address `Add <host>
  as a git server with a token: its git@ addresses then go over https too.`) and a link
  that looks as a quiet button, `Check <host> ↗` or `Add git server ↗` (named `… (opens a
  new tab)`, 44 px high on a phone), opening
  `/settings/git-servers?check=<host>` or `?add=<address>` in a new tab, so the window keeps its
  fields; no command to copy there; **Use this clone** for a clone of the same repository there ("LADO will use it as
  it is: no clone, no pull, no branch switch"), which turns Where to that folder; the clone a
  job of the server (`server/clones.py`, `cloneJob.ts`), polled every 500 ms with a progress
  block, **Cancel clone**, a beacon on `pagehide`, the window not closable meanwhile; a start
  refused after the clone turns Where to the cloned folder with the refusal. Nobody to sign
  the clone's commits (`CloneTarget.commit_author` none, the URL counted as its remote, so
  its saved git server's author counts before the clone): the note of a missing author under
  Clone into, before any clone, and `set the commit author` in the footer. Its button:
  **Clone and start in <folder>**.
- **New empty folder…** shows **Folder name** (placeholder `Coffee shop site`, info `LADO
  creates it in <folder>.`), a quiet `folder <slug>` when the slug differs from the words
  (`lado.scratch.names`), the name's or the folder's refusal (`GET /api/scratch-target`) and
  the note of a missing author (below), and always the note `Also the session’s name.`:
  the window has no Name field for it. **Create and start** sends `where: {kind: "scratch", path}` with the name and the title. The server checks
  the new session whole before it makes the folder, so a refusal (a kit's too, with Team
  open) keeps Where on New empty folder with the name as typed; a start refused after the
  repository was made turns Where to it when the repository stays (the server removes it
  while unused).
- **The note of a missing author** (`AuthorMissing.tsx`; New empty folder, a plain folder's
  set-up, and a project's Add repository → From scratch, when nobody signs the first commit:
  `ScratchInfo.author`/`SetupInfo.author` set, a project's `commit_author` none; and a place
  that is there, a repository's folder, a project's repository and Clone from URL, when
  nobody signs a new session's commits: its `commit_author` none): `Agents need
  a name and email to sign their commits, and none is set yet.`, a link that looks as a quiet
  button **Set it in Settings ↗** (`/settings/git-servers?author`, a new tab, named `Set the
  commit author in Settings (opens a new tab)`), **Check again** (`Checking…`, off with the
  focus kept, while it asks; still nobody: `Checked again: still nobody. Save the name and email
  in Settings first.`) and `Then come back: this window checks again by itself.`; no author
  fields. While it shows, the window asks again (`GET /api/git-servers`: LADO's author, else
  git's own; a project's page for its repository; for a place that is there its own check,
  `GET /api/folders`, `/api/project-launch` or `/api/clone-target`, as its repository's git
  config or git server may sign) each time the window gets the focus back or
  the tab becomes visible, never on a timer. Found: `✓ Agents commit as <name> <<email>>.` in its
  place (a place that is there: `✓ Ready · branch X` back on its line too), the start button
  on, and the focus, when it was in the note, on Task (Create in Add repository). An author
  found for a place that is there counts for that place alone: another place picked asks
  anew. The footer's `set the commit author` focuses the link. The Resume window shows it too
  (below), as a resume by hand is refused where nobody signs.
- **Project…** shows `LaunchProject.tsx`: **Project** (by title, one whose folder is not
  found off, its line of repositories, sessions running and folder) and **Repository** (a
  `radiogroup`, `✓ Ready · branch X`), from `GET /api/project-launch?project=&repo=` (the last
  answer kept while a new choice is asked; `gone` said over the server's choice; `No
  repositories yet` with **Open <title>**, `No projects yet` with **Make one in Projects**).
  A project repository picked from Recent shows no such fields, only `in project <title>` on
  Where's line, its line and
  an info button `<repo> is a repository of the project <title>: the team works with
  <title>'s keys and settings.` Nobody to sign in the chosen repository (`ProjectLaunch.
  commit_author` none; the project's author counts first): its line reads `Branch X` and the
  note of a missing author stands under the repository, the start off with `set the commit
  author` in the footer. The button names the project, **Start in <title>** (a quick
  click in another project would give the session another client's keys); it sends `where:
  {kind: "project", project, repo}`.
- **Task**: a visible field of three lines, `What should the team do?`, Enter a new line,
  with the info `The team gets this as its first message and answers in the chat. You can
  leave it empty.` Its trimmed text goes as `prompt` of the start (after a clone or a set-up
  too) or the resume; white space sends none. Over `Limits.max_message` it reads `<n>
  characters, the limit is <limit>` (`aria-describedby`, `aria-invalid`) and the start is off.
- **Name**, on the right of Task's label row (`.task-head`: `Task ⓘ`, then `.name-inline`
  with `Name ⓘ` and a 30 px field, up to 300 px; at 760 px or less the field is at most 140 px,
  so the row's free room falls between `Task ⓘ` and `Name ⓘ`; below ~300 px it wraps under
  Task's label), for a folder, a project's repository and a clone; New empty folder and the
  Resume window have none. Its info: `How you find this session in the list. LADO takes it
  from a tracker key in the task (LAD-263), else from the place; type your own, or clear the
  field to get LADO’s back.` Until the human types in it, it holds LADO's name
  (`sessionName.ts`, a pure module): the first tracker key anywhere in the task, two or more
  capital Latin letters, `-` and digits as a word of its own (`LAD-263: …`, `Fix LAD-263 …` →
  `lad-263`; `xLAD-263`, `LAD-263a`, `lad-263` are none; `HTTP-2` counts, the human changes
  it), else the place's `default_name` (none while the place is asked); the task's other words
  make no name;
  numbered by `freeName` (`-2`, `-3`, … as `runtime.free_name`) against the names of the live
  store's sessions (`useLive().sessions`, not numbered while that list is not loaded; the
  409 still guards). It follows the task 300 ms after the last keystroke (at once when Task
  loses the focus, and at the start), the place and the sessions. A typed name is kept: the
  task and the place no longer change it, the sessions only mark it taken; its plain form
  (`slug`, the core's `runtime.slug`, checked against one table, `sessionSlug.cases.json`, by
  vitest and pytest) is the name sent, the typed text the `title` when it differs; a text
  with no plain form of 2 characters (`Вход`) is the title of LADO's name. An emptied field
  shows LADO's name as its placeholder and holds it again once the focus leaves; the draft
  keeps only a typed name. One note under Task (the field's `aria-describedby`): the core's
  409 text after the press, or `Name: a session named <id> exists (<stopped|running>, in
  <folder>).` for a typed name taken (`role="alert"`, `aria-invalid`, **Use <next free>**, no
  Resume); `Name: at most <Limits.max_title> characters.`; `Name shown as “<title>” · in links
  and branches: <id>`; `Name: <base> exists already, so this one is <id>.` for LADO's name
  numbered.
- **Team** is one line, `Kits <kits> · Agent <CLI title> · Permissions <mode's summary>`
  and, off the CLI's default model or with a warning, `Model <name> on <server>` with `⚠ <few
  words>` or `! <few words>` (`LaunchModel.tsx`'s peek, never cut: the name and the server
  give way; at 760 px or less the line wraps under Team's head), with **Change**, which opens
  (and reads **Hide**; one CSS chevron, down while folded): **Agent** (each CLI by its title
  and version; `<title> · not installed`, `<title> · not logged in` off; `<name> · unknown`
  for a resumed session's CLI the list lacks), **Kits** (the kit chips, `+ Add kit`, an info
  button `Kits add roles, skills and ways of working to the team. Install more on the Kits
  page.` then the chosen kits' descriptions; while the kit list of a new place is asked, the
  chips and `+ Add kit` keep the last list's versions and validity, so a chip's × does not
  move; a failed ask shows its error at once and drops the last list),
  **Permissions** (radio rows titled by the provider's words, `ProviderInfo.mode_words`, the
  description under the chosen one and always under a risky one; a mode without words by its
  value; a provider's other name of a mode, `permission_mode_aliases`, never a row, as Claude
  Code's `manual`; `No permission modes.` for a CLI without), **Model** (the one picker of LAD-207, its
  notes and refusals as before; the picked name whole, the server's mark giving way first, down
  to its icon, and carrying the refusal's round `!`, not `⚠`, when its server does not answer;
  LAD-209) and **Switch off** (the `--without` text field, its format
  under its info button; a refusal's `Switch off <name> of <kit>` buttons stand under it).
  Team's info says where its values come from: `As in the last session in this folder.`, else
  `Agent as in your last session; kits and permissions are LADO's defaults.` (the
  suggestion `last_any`), else `Kits and permissions are LADO's defaults.` Kits and mode come from the
  place's last session (the folder's, a project repository's in the project), else LADO's
  defaults; the agent from the server's suggestion (`FolderInfo.provider`, the core's
  `suggested_provider`: the folder's last session's, else the latest session's anywhere,
  else the only one installed); a suggestion without its login is not taken: Agent stays at
  `choose…` with the red note `<CLI> is not logged in: its agents cannot start.` and **Log in
  first**, which closes the window and opens that CLI's row on Settings → Agent CLIs
  (`/settings/agent-clis#<cli>`, its login button focused). A CLI without its login that can
  still start on a saved model of a server (`ProviderInfo.starts_on_server`: Claude Code and
  Codex, which take the server's whole process; LAD-255) is offered as `<title> <version> ·
  not logged in: your server's models only` and taken when suggested, with the plain note
  `<CLI> is not logged in: its agents run on your server's models only.` and a **Log in** link
  ` for its own models.`; its Model list marks `<CLI>'s settings` and the built-in models
  `needs login`, and the field refuses them as the start would (`SessionModelCheck.login`:
  `<CLI> is not logged in, so it cannot run <model>: pick a model of your server, or log in
  first.`, the CLI's settings `… so it runs on your server's models only: pick one.`) with
  **Use `<server model>`** (its default on a server, else its first saved model) and **Log in
  first** instead of **Use `<CLI>`'s settings**, and `needs login` in Team's summary. A new
  session whose field would open on such a value takes the CLI's one saved model by itself,
  once, with `For this session only: <CLI> is not logged in, so it runs on your server's
  model.`; with several it takes none, and a move of the field by the human is never undone.
  After a change of Agent that dropped a pick, that one note reads `<name> belongs to <CLI>.
  For this session only: …` in place of `… so the model is back to <CLI>'s default.`: the
  note is made at render from the dropped pick and its CLI, so it follows what the field holds
  (LAD-259).
  The Model list's foot reads `The default comes from Settings → Agent CLIs.` (LAD-238). A
  refusal of one of these fields opens Team and puts the focus there; an agent that cannot
  run opens it too.
- **The name beside a stopped session**: every place's check gives `default_name` (a
  project's repository's: `runtime.project_session_name`, the project and repository joined
  without a repeat, `lado`/`lado` → `lado`), `free_name` (`runtime.free_name`: `<name>-2`,
  `-3`, … none has) and `name_state`. Without a task Name numbers the place's name as the
  free name does. With a stopped session of the default name here (`stopped_here`; in a
  project only one of this project) the line under Where reads `Session <name> stopped here
  <when>`, to say why, and the footer's one button reads **Start new session <name>**, the
  session's name as Name holds it (a task's name too; in a project **Start new session in
  <title>**), the primary. The window offers no Resume of that session (LAD-261:
  its Team is filled for the new session, from the place's last session and the
  suggestion, not from the stopped one); the human resumes it from its page or the session
  list, in the Resume window, on its own team. A name a running session or one of another
  folder has gives the free name and no line. A 409 `Taken` after the press (a
  race) shows the core's text under Task (`aria-invalid` on Name, the focus there) and offers
  **Use <next>**; Team stays as it is.
- **The footer**: while the main button is off, `To start: ` and what is missing as links
  that focus their field, opening Team when needed (choose a place, wait for the check, name
  the folder, name the session (no name yet: a clone before its URL), choose another name,
  shorten the name, wait for the agent CLIs, choose an agent (also when their list failed),
  choose a kit, choose a smaller folder, choose another folder, tell git who you are, wait
  for the count, fix the model, shorten the task, log in to `<CLI>`); Enter in a field does
  what the blue button does (beside a stopped session too, a new session); **Cancel** a
  text button (Cancel clone while a clone runs); the start button naming the place: **Start
  in <folder>**, **Start in <title>**, **Clone and start in <folder>**, **Create and start**,
  **Set up and start in <folder>**. While it works the button keeps the focus (`aria-disabled`,
  not `disabled`) and reads `Starting…`, `Setting up…`, `Resuming…` or `Cloning…`. A refusal
  puts the focus on the field to fix, else on the refusal (`role="alert"`), never on the
  page's body. A start refused for its model is said once: the refusal under Model and `To
  start: fix the model`, no second notice above the buttons (LAD-209). On a phone two actions are a column, Resume on top, and × closes. The window
  does not show who will lead the session. On success the window closes and the
  session's Activity opens; the `Started` answer's `problems` (open runs that cannot go on), its
  `warnings` (what `lado start` prints on stderr: kit supervisors not used, what the
  supervisor's CLI asks the human before its first hook, such as Claude Code's "trust this
  folder?") and a resume's `changes` show above the session's tabs until closed
  (`.started-notice`: 12 px under the top bar, 10 px above the tabs, which move down while it
  is open; LAD-42, 2026-10-14). No tmux attach.
- **The draft**: Esc, ×, Cancel keep Where's choice, Task, a typed Name and Team's fields in
  `LaunchProvider`'s state for the next opening (the Model field's choice too, for the agent
  CLI it was made for); a start
  clears them, a reload of the page loses them. A Where nobody set before the close (closed
  before the recent places came) is not kept as a choice (`Draft.placeChosen` false): the next
  opening sets the last place once they come, Task and Team as the draft kept them (LAD-287).
- **Info buttons** (`InfoTip.tsx`): a 16 px (i) in a 24 px target (44 px on a phone) beside a
  label, `About <field>`, `aria-expanded`; a press, Enter or Space opens and closes it, its
  text put in a `role="status"` region placed under it (`Menu.tsx`'s `useBelow`), or above it
  with `place="above"` (`placeAbove`) where what is under the button must stay visible (below
  all the same when there is no room above it); placed again on a resize and when the page
  switches between the phone's and the wide layout (`<html data-phone>`), so an open tip
  stays by its button when a phone is turned; Esc closes
  it alone, a press outside, another (i) or Tab away closes it; hover opens nothing.
- **The window's notes in three levels** (decided 2026-10-21, LAD-120, mockup
  `task/lad-120/mockup-launch-notes.html` variant A): each note under a field is one of
  three by its class. A hint (`field-note`) and a success (`field-note ok`) are quiet 12 px
  text, muted or in the action's blue, without a ground. A warning (`field-note warn`) is
  an amber panel on `--warn-ground`, no stripe (LAD-198), text 13 px in
  `--ink`, its icon the `⚠` its text starts with. A refusal (`field-note bad`) is the same
  panel on `--danger-ground` with a round `!` drawn by CSS before
  its first line (not part of its text); its hint, command and Copy stay inside it. A
  folder inside LADO's `projects/` is such a refusal (LAD-125), before git is asked: the
  core's text naming the project, `Start a session in the project:` and `lado start
  --project <id> --repo <name>` with Copy; above the hint, Folder's box has a button from
  `FolderInfo.project` (`ProjectPlace{id, title, repo}`, the core's `projects.place`):
  **Start in the project <title>** for a folder in a project's repository, which turns
  Where to that project and repository, else **Open the project <title>**, which closes the
  window and opens the project's page (LAD-137). A clone's target (Clone into) and a fresh
  start's folder there show the same box with the same hint and **Open the project
  <title>** (`CloneTarget.project`, `ScratchTarget.project`; LAD-138): the window adds no
  repository to a project, the project's page does. Recent places leave out folders inside
  `projects/` but a repository of the session's project, listed as the project's item. The
  start button (Clone and start, Create and start, Set up and start, and Resume `<name>`:
  LAD-122, 2026-10-21) is off while a refusal shows, and a note that does not keep the
  session from starting is not a refusal: the kits list that does not load (`/api/kits`
  failed) is a warning in Team, and the set-up panel and a fresh start's offer are neutral
  panels. Notes outside this window (`.field-problem`, the start's own `.problem`) are other
  classes.
- **Resume** is the same window in its Resume mode, titled `Resume session`: a line `<name> ·
  stopped <when>` with the info `The team continues where it stopped: its chat, tasks and work
  stay.` and **Start a new session instead** (it turns the window to New session on the same
  place, with the free name); Where fixed, the folder's name then its whole path as text that
  wraps, whole at any width (LAD-226); **Message** (`What should the team do next?`) sent as
  `prompt`; Team's summary without Name, its fields filled from the session (`SessionInfo`
  carries its settings, its model too) and changeable, its info `As when it stopped. A change
  takes effect from now on.`; the button **Resume <name>**. It sends only what changed (`POST
  /api/sessions/{name}/resume`; the CLI's settings send `model: ""`). Another agent CLI takes
  Model to that CLI's default, and back to the session's model with its CLI. The kept model is
  checked as `lado start <session>` checks it: a refusal adds `The session ran on it before.
  Pick another model, or resume on <CLI>'s settings.` and **Use `<CLI>`'s settings**; a saved
  model since removed (`SessionInfo.model_missing`) reads `The session ran on the model <name>,
  which is no longer in Settings → Model servers. Pick a model or use <CLI>'s settings.`, with
  `not in Settings` in the field; Team opens to show it, and Resume is off until then. A
  provider that cannot run (not installed, unknown, without its login: its option "`<title>` ·
  not logged in" disabled, the red note with **Log in first**, LAD-163) opens Team with its
  refusal under Agent, and Resume is off until another is chosen; LADO's own resume (the
  container's start, `lado update`) still waits for the login. A CLI without its login that
  starts on a saved model of a server (LAD-255) stays chosen with the plain note, as in New
  session: a session that ran on a server's model resumes on it, and a built-in model is
  refused in the field. Who signs at the session's place is asked when the window opens (a
  project's session: `GET /api/project-launch` of its project and repository; another:
  `GET /api/folders` of its folder; LAD-333): nobody (`commit_author` none) puts the note of a
  missing author under the fixed Where, its Check again and the window's return asking that
  check again, Resume off and `To start: set the commit author.`; once found, `✓ Agents commit
  as <name> <<email>>.` and Resume on. A check that fails shows no note, and the core's 400
  is the window's refusal. LADO's own resume goes on where nobody signs and tells the
  supervisor instead.
- **Actions by status** (`SessionControl.tsx`; task feature/session-controls, 2026-10-05:
  a Stop in the list row was too easy to hit), only in the session's head, as icons with a
  tooltip and the same accessible name (Stop a square filled with the text's colour, dark
  in the light theme and light in the dark one; decided 2026-10-07,
  feature/activity-team): running and `loop_down`: Stop session…; stopped: Forget… (in the
  colour of a dangerous action) on Activity, where the bar has Resume, and on every other tab
  Resume… before it (LAD-196); `tmux_gone`: Resume… and Stop
  session… (which marks it stopped). Stop has its word too above 900 px, a stopped session's
  Resume at any width (Session head, below). The head has no ⋯. In the session's details **Copy link** (a link icon) copies the
  session page's address as the list row's Copy link does, and **Copy path** its folder;
  both say what was copied
  ("Link copied", "Path copied") under the button for 2 s, or show the text selected when
  the copy fails. Copying is one module, `Copy.tsx`, for the details, the row's menu (and a kit
  card's), and the artifact panel's Copy link, in one order: the Clipboard API; without it (the page not on
  localhost or https, e.g. `--host` over http) or when it refuses, the legacy copy (a
  hidden read-only field selected, `document.execCommand("copy")`, removed, the focus back
  where it was); only when both fail the text shown selected.
- **The list row's menu** (`SessionRowMenu.tsx`, a caller of `RowMenu.tsx`, the ⋯ that the
  Kits page's cards use too; on the shared `Menu.tsx`; decided 2026-10-09,
  feature/kits-cards): ⋯ shows on its row's hover and focus, while open or while its note
  shows, and always on a device without hover (`@media (hover: none)`), one CSS rule for
  every `RowMenu`. It holds
  actions on the entry only, and only ones that work now; no placeholders for features
  that do not exist (no Pin or colour until they do). **Rename…** comes first: it edits
  the session's title in the row (Session title, below). **Copy link** copies the
  session page's address (`location.origin` + its path), says "Link copied" in the row
  (`role="status"`, outside the menu, which closes; the focus goes back to ⋯) and goes
  after 2 s; only when neither the Clipboard API nor the legacy copy works (above) a
  popover shows the address selected with "Press ⌘C / Ctrl+C to copy".
  **Open in new tab** is a link to the same page (`target="_blank"`, `rel="noopener"`).
  The address has no token: the login is the browser's cookie, so another browser gets
  401 and the Shell's message to open the login link. In a future desktop app (ROADMAP.md) a
  webview may open a new tab in the system browser, without the cookie; the Desktop stage
  decides.
- **Stop** asks in a popover by its button: `Stop session "<name>"?`, what it does from
  `stop-preview` (its agents are closed, the messages they did not get are dropped, the
  open questions to the human are closed, each of these two only when there are any,
  branches, worktrees, open runs and the history stay, it can be resumed) and the buttons
  `Stop and forget` and `Stop <name>`; the name is in the request's address. The page
  stays on the session. **Stop and forget** (decided 2026-10-18, LAD-92; mockup
  `task/lad-92/mockup-bulk-forget.html`), in the colour of a dangerous action with the
  tooltip "Stops it, then deletes its history for good", stops the session, then forgets
  it without force (`Stopping…`, then `Forgetting…`), then goes to `/sessions`. It shows
  only once `stop-preview` is read and names no open run (LAD-198): a dangerous button that
  appears beats one that shows and goes, and a red button that is off reads like one that
  works. With open runs the popover says under its buttons, 13 px `--muted`, "It has open
  runs, so it can be forgotten only from the Stopped list after stopping."; a refused
  forget leaves the session stopped and the popover shows the core's reason.
- **A menu or popover below its button** (the row's menu, the selected text of a copy that
  failed, Stop's popover; `useBelow` in `Menu.tsx`) is fixed 6px under the button, so a
  scrolling box around it does not cut it: from the button's left edge, Stop's from its
  right edge, and moved along, measured with its own width, so it stays 8px inside both of
  the window's edges (a Copy link near the window's right edge, e.g. an artifact's panel).
  It is placed again when the window is resized, so it moves with its button (an info
  button's tip too).
- **Forget** asks in a modal window: the history is deleted for good, the worktrees and
  branches left on disk (`forget-preview`), and with open runs a box to tick
  ("Also forget its N open runs (…)") before `Forget <name>` can be pressed. After it,
  `/sessions`.
- **Forget stopped sessions** (`ForgetMany.tsx`; decided 2026-10-18, LAD-92; mockup
  `task/lad-92/mockup-bulk-forget.html`, variant 1; ticks in the list itself were turned
  down): a bin at the right end of the session list's Stopped band (`GroupHead`'s
  `action`), in the colour of a dangerous action, named and tipped "Forget stopped
  sessions…", whenever the band is drawn, folded or open; pressing it never folds the
  group. It opens a modal window "Forget stopped sessions?" with the stopped sessions the
  list shows at that moment (with text in the search, the matching ones), fixed while it
  is open: each with a tick, all ticked, its title or name and when it stopped; "All N"
  ticks or clears them all. The window loads each one's `forget-preview` (in parallel): a
  session with open runs says "N open run(s)", one whose preview is refused shows the
  core's reason and cannot be ticked. The worktrees the ticked sessions leave on disk are
  under a folded "Left on disk: N worktrees of M sessions (…)". With open runs among the
  ticked, the switch "Also forget their N open runs (…)", off; while off those sessions
  stay ("While this is off, … stay.") and are not counted. `Forget N sessions` (off while
  the previews load or at 0) forgets the counted ones one at a time, in the list's order,
  with the single Forget's `DELETE` (force only for those with runs, switch on): the rest
  of the window is off, Esc does nothing, `Forgetting K of N…`, and each row ends as
  "forgotten" or with the core's reason, a refusal never stopping the others. All
  forgotten: the window closes; any refused: it stays with the reasons and Close. When the
  open session is among the forgotten, the page goes to `/sessions`. No API of its own:
  the core decides each session.

### Projects (decided 2026-10-23, LAD-134)

The Projects section (`Projects.tsx`, `ProjectRepos.tsx`, `ProjectVariables.tsx`;
[projects.md](projects.md); the mockups `task/lad-134/mockup-projects.html` and
`task/lad-138/mockup-project-page.html` v2, the human's answers #1151, #1153, #1158, #1347,
#1350 and #1352) lists the projects and shows one with its repositories, its sessions, its
variables and secrets, and deletes it (`ProjectDelete.tsx`, LAD-139, the mockup
`task/lad-139/mockup-project-delete.html` and the human's answer #1375); the Project way of
New session (LAD-137) is in Launch and session control.

- **Layout**, as Sessions: the list at the left (260 px), the project at the right at
  `/projects/<id>`; on a phone the list fills the screen and a project opens in its place
  with `← All projects` above it; the list and the project each scroll by themselves
  under the top bar, the window still (LAD-159). Not cards. A desktop window of at most 900 px stacks
  the list over the project and shows no `Select a project` pane
  (`NoProject`, LAD-138, M1).
- **The list** (`GET /api/projects`): a row is the title (the id without one), the mark
  `folder not found` when its folder is missing, then `<id> · <N> repositories · <N>
  running` (`no sessions running` when none runs). A search by title and id, and a `+`
  labelled `New project`. With no project the section is the empty state `No projects
  yet`, a sentence on what a project is, and `New project…`. An unknown id shows `No
  project <id>`.
- **No feed**: projects are not journaled and secrets are files, so the list and the page
  are read anew (`GET /api/projects`, `GET /api/projects/{id}`) when they open, after a
  change (the change's answer carries the project), when a session of the feed appears,
  starts, stops or goes, and when the window gets the focus. A change in another browser
  shows on the next of these.
- **The page**, top to bottom: the head, the title (the id without one) with **Rename** (a
  pencil), the id, and **New session…**, which opens the New session window in Project with
  this project; `<N> repositories · <N> sessions running · folder <folder>` (`folder not
  found` after it); the line of its commit author (below); the blocks Repositories and
  Sessions; always the warning `⚠ Projects of
  one LADO are not isolated from each other: …`; the line on who gets a change: `New values
  reach the agents started after a change; running agents keep the environment they
  started with. Running now: <sessions> — restart a session to give it the change.`, each
  session by its title as a link (with none: `… No session of this project is running.`);
  Variables and Secrets; and last the block **Delete project**: `Deletes its folder with
  every repository in it, its sessions, variables and secrets. Refused while a session of
  the project runs.` and the button **Delete project…** (red text) in its head.
- **Commit author** (`ProjectAuthor.tsx`, LAD-312, design flow `ui-design/lad-312-ui`): one
  line under the facts, not a section: `Commit author` ⓘ `About the project's commit author`
  (agents of this project sign their commits with this author in every repository of the
  project, over LADO's author and a git server's; most projects need none), then without an
  author of the project's the author a new repository of it commits as
  (`ProjectInfo.commit_author`) with its source `(LADO's)` or `(from git on this computer)`,
  then `; in <repo>: <author> (its git server's)` for each repository whose
  `ProjectRepo.commit_author` differs, in the order of the list, and `· Set one for this project` (a
  link-button, `Set a commit author for <title>`, pressed while its form is open); with nobody
  anywhere `⚠ Nobody to commit as: agents cannot commit.`, a link `Set LADO's author in
  Settings ↗` (`/settings/git-servers?author`, a new tab) and the same link-button; with one,
  `<author> (this project's, in every repository)` and `Edit`, `Remove` under it (named with
  the title), Remove with Undo. The form, its refusals and the lines are Settings' (`AuthorForm`),
  through `PUT`/`DELETE /api/projects/{id}/author`, which answer the project. With
  `ProjectInfo.author_variables`, Settings' warning of the variables shows under the line.
- **Rename**: the pencil or a click on the title puts the session title's field
  (`TitleEdit`, one component for both) in the title's place, `Project title`: Enter or
  leaving it saves through `PATCH /api/projects/{id}` (`projects.rename`, the CLI's), Esc
  cancels, empty clears the title (the id shows), the same text sends nothing; the id is
  the suggestion as a session's name is (grey after a start of it, Tab or → take it, the
  hint `Tab takes the id · Enter to save · Esc to cancel`, else `Enter to save · Esc to
  cancel`). A refusal shows under the field, the text kept. A save shows the answer and
  reads the list anew; the id and the folder never change.
- **Repositories** (`ProjectRepos.tsx`), as the server reads them from the disk: each its
  name, `branch <branch>` (`detached HEAD` without one) and its remote (`no remote`), with
  **Start session** (New session in Project with the project and this repository) and
  **Delete**; `+ Add repository` in the block's head. An empty project says `No
  repositories yet. A session works in one of the project's repositories: clone one or
  start one from scratch.` with a primary `+ Add repository`. In a window of at most
  760 px a row's buttons go under its name. Links in the project's folder are not listed.
- **Add a repository to <title>**, a dialog with **Clone from URL | From scratch**. A clone:
  Git URL (its branches asked by `POST /api/remote-branches` with `{url, project}`, in the
  project's variables and secrets, once the typing stops, the
  listing's failure under it with its hint), Name (the URL's repository name,
  `RemoteInfo.repo_name`, until edited; `Its folder: <folder>/<name>` under it, not
  checked while typing) and Branch; **Clone** sends `POST /api/clones` with `{url,
  project, name, branch}` and runs as New session's clone does (`useCloneJob`: the
  progress block, the fields off, Esc and Cancel do nothing, **Cancel clone** → `the clone
  was cancelled`, the beacon of a page that goes away, and a cancel at once when the
  dialog goes away inside the app, by Back or another section, as the New session
  window's does; a job the server forgot ends as done when the project lists the name). From scratch: Name and **Create**, `POST
  /api/projects/{id}/repos` (one empty commit); with nobody to sign it (`ProjectInfo.
  commit_author` none) the note of a missing author between the name's note and the buttons,
  Create off (Launch and session control). A refusal shows the core's text under
  Name (with its hint), the fields kept. On success the dialog closes and the page is read
  anew; no session starts (#1282).
- **Delete repository <name>?**, a dialog from `GET …/repos/{name}/removal`: `Its folder
  <folder> is deleted with everything in it. This cannot be undone.`, then `Work that is
  not on the remote` (each unpushed line: uncommitted changes, branches not pushed,
  commits on a detached HEAD, stashes, its workers' worktrees) and `Sessions that are
  forgotten` (`(<n> open runs)`; one without a project `— no project, started in this
  folder before projects`), or `All its work is on the remote.` / `No session is
  forgotten.`. With unpushed lines **Delete repository** is on only once `Type <name> to
  delete it` holds the name exactly (#1352); else at once. It sends `DELETE
  …/repos/{name}`, closes and shows the answered project. A refusal of the preview or of
  the delete (a session started meanwhile) replaces the body with the core's text and only
  **Close**.
- **Delete project <title>?**, a dialog from `GET /api/projects/{id}/deletion` (the core's
  `projects.deletion`, what `lado project delete` prints): by the folder's kind `Its folder
  <folder> is deleted with everything in it, and so are its sessions, variables and
  secrets. This cannot be undone.`, `Its folder <folder> is a link to <target>: only the
  link is deleted, <target> and everything in it stay. Its sessions, variables and secrets
  are deleted. This cannot be undone.` or `Its folder <folder> is not found. Its sessions,
  variables and secrets are deleted. This cannot be undone.`; then `Work that is not on the
  remote` (the unpushed lines of every repository, `the project's folder: could not check:
  <reason>` for a folder it cannot read; `All its work is on the remote.`; nothing for a
  link or a missing folder), `Sessions that are forgotten` (as Delete repository's; `No
  session is forgotten.`) and `Variables and secrets that are deleted` (each name, a secret
  `— secret`, never a value; `No variables or secrets.`). **Delete project** is on only once
  `Type <id> to delete it` holds the id exactly, always: a project's variables and secrets
  are on no remote (#1375, the concept). It sends `DELETE /api/projects/{id}` (204), reads
  the list anew and opens `/projects`. A refusal of the preview or of the delete (a session
  that runs or started meanwhile) replaces the body with the core's text and only
  **Close**; Esc and Cancel do nothing while the delete is on its way.
- **Sessions**: the change feed's sessions of the project (`SessionInfo.project`), running
  ones first (the latest started first), then the stopped (the latest stopped first): each
  its status mark, its title (its name without one) as a link, its name beside a title, its
  repository (its folder's last part), and `running <time>` or `stopped <time> ago`; it
  follows the feed without a read. With none: `No sessions in this project yet.`
- **Variables** and **Secrets**, two blocks of rows. A variable: its name and value,
  **Edit** in place (Save, Cancel), **Remove**, and `+ Add variable`. A secret: its name
  and `set · hidden`, **Replace** (an empty field, `New value (the old one is not shown)`),
  **Remove**, and `+ Add secret`. Remove turns the row into `Remove <NAME>? Remove ·
  Cancel`; only the second Remove sends the `DELETE`. The core's refusal shows verbatim
  under the row or the form (`field-note bad`), the fields kept; the variable's `… looks
  like a secret …` offers `Add <NAME> as a secret instead`, which moves the name, never the
  value, to the secret's form. A name in `overrides` carries the mark `overrides outside
  value`, its tooltip naming `LADO_ENV_DIR`; an outside value is never shown. A secret in
  `unused` shows `⚠ Agents do not get it: <reason>` in place of `set · hidden`, Replace
  (which writes the file 600) and Remove kept; an `unused` entry that is no secret's row
  shows under the block (`⚠ <name>: agents do not get it: …`, `⚠ The secrets folder is not
  used: …`).
- **A secret's value** is typed into an uncontrolled `<input type="text"
  autocomplete="off">` drawn as dots by the font `LadoSecretDots` (the class
  `project-in-secret`; `web/src/secret-dots.woff2`, made by `scripts/secret_dots_font.py`,
  every character one dot of one width, the placeholder in the UI's font), with
  autocorrect, autocapitalize and spellcheck off and copy and cut refused, outside any
  `<form>` (form history follows a submission). It is no `type="password"`: Chrome and
  Safari offer to save a password field's value whatever its autocomplete, and a name field
  beside it reads to them as a sign-in (LAD-149). Nor is it masked by
  `-webkit-text-security`: Safari's password manager takes a field with that style for a
  password field and offers to save it too (LAD-155). The value
  is read from the field when the human sends it, and sent as `{value}` in the body of
  one `PUT /api/projects/{id}/secrets/{name}`; the field is emptied after a save, on
  Cancel and when it goes. After a refusal it stays in the open field so the name can be
  fixed. It is never put in React's state, an address, the browser's storage, the console
  or an error the page keeps; the server logs no request (`access_log=False`).
- **New project**, a dialog: Title (optional), Id, the short warning, Cancel and **Create
  project**. Until the human types in Id, Id follows the title (`GET
  /api/project-id?title=`, one request per pause in typing, the fresh start's names:
  Cyrillic transliterated, `_` made `-`); a typed Id is checked by `?id=`. Under Id: `Its
  folder: <folder>. The id never changes.`, or the core's refusal, which disables Create;
  a title that gives no id says `The title gives no id: type one.` (LAD-138, E2).
  Create sends `POST /api/projects`; a refusal shows under Id, success opens the project.

### Session head (decided 2026-10-07, feature/session-head)

On a phone the head is one line and its facts are in a sheet its title opens (Phone
layout, below).

- The head is the top bar's one line of `--head-h` (48 px), which never wraps, at any width
  above 600 px, and the session's facts are in the popover **Details** its title opens
  (decided with the human 2026-11-05, LAD-192, LAD-189 spec §1, frames g1-*). This reverses
  the record of 2026-10-08 (run feature/session-head-topbar), which kept the facts in the
  line and turned down the facts behind an ⓘ: that line wrapped to 66-98 px once LAD-125's
  fact `project` joined it, and every new fact would do the same. The Shell knows nothing of
  sessions: `SessionHead` draws itself into the top bar's slot (`useTopBar`); while the
  sessions load or a session is not found nothing claims the bar and it keeps the title
  "Sessions".
- While the connection is lost the line's Stop or Resume waits, and the change feed's mark at
  its end warns (A lost connection, above).
- The line, left to right: the status dot (the session list's mark, its words in its
  tooltip; LAD-108; no Tab stop on a computer), the project and `/`, the title with a
  chevron, a broken session's status in words (`tmux session is gone`), the run time, on a
  window of 1600 px or more the branch (at most 24ch; the remote and the path in its
  tooltip; no Tab stop), then at the right end the team (below), the actions, a line and the
  link. Stop is 32
  px high, with its word above 900 px, only its icon at 900 px and less; a stopped session's
  Resume keeps its word at 14 px at any width, on a phone too, where the title gives way
  (`.session-resume-word`; LAD-196), and a stopped session has no team (a stop deletes its
  agents); the link has its
  word above 1100 px, only its dot and the tooltip `live · LADO server` at 1100 px and less
  (on every page: `LiveButton` does not know the page, so a narrow window's tooltip has no
  server address; the system panel has it). Forget, and Resume of a session whose tmux session
  is gone, stay icons.
- What lacks room is cut with "…" by `flex-shrink`, largest first: the title down to 8ch of
  its text, the project (at most 16ch), the run time, the team's box, by its levels, then the
  words; the actions and the link never.
- **The team** (`HeadTeam`, decided with the human 2026-11-06, LAD-197; it replaces LAD-189
  spec §6 and the team's row above a phone) stands in the head on every tab, 16 px before Stop:
  the head's width depends on the window alone, never on the terminals, and the feed gets the
  row's height. With no agents, or before they load, the head is as without it; a team that
  fails to load shows `team not loaded`, the cause in its tooltip.
  - It gives way in four levels, one for all agents, so no row mixes names and avatars: 0 the
    word `Team` and whole names; 1 names cut to one length, from the longest stem down to 4
    (`fitLabel`: `deve…-2`, `fron…-lead`, `anal…·2`), no word, branch or run time, and a chevron
    `All N agents`; 2 avatars and the chevron; 3 the first avatars that fit and `+M`, or with
    none the Agents icon and the number. The level is chosen by trial before the paint
    (`teamFit.ts`, `useTeamFit`), again when the top bar's width, the agents, what else stands
    in the line (the title, the project and the branch, which come late, the link's mark) or
    the fonts change, and with the run time at level 0, where it shows; a trial keeps the
    keyboard's focus (an item gone behind the button leaves it on the button) and an open list;
    an agent's status never changes it, as level 3 counts the button with its diamond.
  - A level with names stands only while the title shows its first 24 characters, or all of a
    shorter one (the human's rule: a wide window must not leave less of the title than a
    narrow one). They are measured by a `Range` over the text, as `24ch` is the digit's width,
    about 31 letters. Avatars take no limit: agents behind `+N` cost more than a few letters.
    Opening the title's field runs no trial, and with it open the limit does not count.
  - An avatar is the terminals' strip's button, 24×24, its mark (`agentMarks`, one per team:
    `S`, `D2`, `042`, `FL`, `AB2`; letters and digits carry the difference, not colour) at
    10.5 px, its status on a ring of 1.5 px in `--panel`. The terminal shown has a ring of 3 px
    in `--action`; the focus ring stands clear of it, 5 px off, and may cross a neighbour's
    edge, never its status. Marks in the head and the list do not pulse on any tab; the
    session's dot does.
  - The list (`TeamList`) opens from the button: a non-modal `role="dialog"` named `Team`, 320
    px, under the button at its right edge, `Team · N agents`, every agent by its whole name
    with its status in words, each run under a dashed line with a link to its page. It closes
    as Details does (Esc and a second click back on the button, a press away or the focus going
    past it leave the focus there). Left open as the team reaches level 0, it keeps its button
    until it closes, then the focus goes to the team's first item. On a touch screen, with no tooltips, it is the way to whole names.
  - An agent's popup, here and on the terminals' strip (`AgentPopup`; LAD-254, 2026-11-09,
    mockup-agent-popup.html option A), in three parts: the whole name after its status dot,
    under it the status in words and how long, in `--human` when it waits; under a line,
    labelled facts `Role` (left out when it is the name), `CLI`, `Model` and `Flow` (when it
    works for a run); under a second line, smaller, `Click to open the terminal`. `Model` is a
    configured model's saved name, else the name its CLI reported, in mono, else `CLI default`
    in muted ink (`modelName`, shared with `AgentTip`); neither the effort nor a source, which
    the agent's page shows. A terminal's tab and a phone's chip keep `AgentTip`.
  - The keyboard: a `role="toolbar"` named `Team`, one Tab stop, the arrows, Home and End move
    among agents, run links and the button. An agent is named `<name>, <role>, <status>` by the
    popup's words; the button `All N agents`, `<M> more agents`, or with no avatar `<M> agents`,
    with `, 1 waits for you` or `, <K> wait for you`. The UI's tooltip of the button says that
    name, on the pointer and the keyboard's focus, but not while its list is open (a `null` tip
    keeps `Tooltip` silent; LAD-218).
- The title is a button in the page's `h1` (`aria-haspopup="dialog"`, `aria-expanded`), on a
  `--raised` ground on hover and while Details is open. No double click: one click opens
  Details and a second would only close it.
- **Details** is a non-modal `role="dialog"` named `Session details` (`DetailsPopover`),
  under the title, 470 px wide and at most the window less 32 px, scrolling inside in a low
  window, with no focus trap: a focus that goes past it and the title closes it and stays
  where it went (over the page it would hide the focus). A click, Enter or Space opens it with the focus on Copy path. Esc and a second click close
  it with the focus on the title, and Esc goes to it first: an expanded card or expanded
  terminals under it stay (`escapeIsTaken`, as under Stop's popover or System with the focus
  in them, and the title's field). A press outside closes it too: on a field, a button, a link or what else takes the
  focus by a press (the terminal's input, a summary) the focus stays there, on an empty
  place, the feed too, it goes to the title (the human's answer #3389). It holds the whole title and `SessionFacts`, the content the phone's sheet shares
  (Phone layout, below): the mark's words without `running`, the run time (a stopped session
  says `stopped` once, in its time), `id <name>`, in a project
  `project <link>`; Folder, whole and wrapped anywhere, with Copy path; Git with Copy URL;
  Kits; CLI; then Rename, Copy link and All sessions. It lies in the top bar's stacking
  context, so over the terminals.
- **Skip to chat** is the first stop of a session's page, hidden until it has the focus: the
  page draws it into the Shell's second slot (`useSkipSlot`). It puts the focus on the
  Activity feed, by way of the address's state from another tab (`FOCUS_CHAT`), or on the
  selected tab of an expanded card, which hides the feed; expanded terminals, which lie over
  the chat, go back to their place. The terminals' selected tab scrolls
  into view when it changes, not as the page opens: Chromium's Tab would start from it, past
  this link. The head has five stops: project, title, the team, Stop, link.
- A session in a project (LAD-125, LAD-192) has the project as a breadcrumb before the
  title: its title (its id without one) in `--muted` at 14 px, at most 16ch, then a `/` in
  `--line` hidden from assistive technology; `--ink` and underlined on hover and focus. It
  is a link to the project's page `/projects/<id>` (LAD-134), its tooltip the whole title
  and `Project <id>`. The title comes with `SessionAbout.project`, read when the head opens
  and again when the feed's `SessionInfo.project_title` changes, so a rename shows at once.
  A session without a project has neither, nor has a phone.
- Git in Details: the origin remote short, `github.com/ladohq/lado`, without scheme, user
  and `.git`, and `· <branch>`, its tooltip the whole URL, the branch and the path. Copy URL
  copies the whole remote ("URL copied"). Without a remote only the branch shows, without
  either no Git row.
- Versions stand after each kit's and the CLI's name, and the tooltips stay (the UI's
  `Tooltip`, never a `title`), on each kit's name: `<name> v<version>`, where it is
  (`Kit.source`, as `lado kits` says it), "installed now: the next agent starts with it"; a
  kit not found or not loading shows why. On the provider's name: `<title> <version>`, with
  an untested version also `tested with <tested>` and an orange `!` after the version
  (`var(--human)`, named "untested version"), as `lado doctor` warns; a CLI not installed
  says so; then, when the session has one, `mode <permission mode>`. Under the CLI stands
  `permissions: <mode>`, from the session's settings. The versions are the ones installed
  now, which the next agent starts with; a version per agent is not kept.
- They come from `GET /api/sessions/{name}/about` (`SessionAbout`), not from
  `SessionInfo`: git, `<cli> --version` and loading kits are too dear for the change feed,
  and no table of lado.db holds them. It is asked when the head opens, when the feed
  changes the session's `repo`, `kits` or `provider` (a resume), on any change of kind
  `kits` (an install, update or remove) and after a gap in the feed. No event says the
  CLI's version changed: it is read again only when the head opens. Until the about comes,
  or when it fails, Details has the session's settings alone and the line no project or
  branch, with no error.
- The remote reaches the API only through `runtime.public_remote`: no userinfo for a URL
  scheme but ssh (a token alone too), a password dropped from `ssh://`, the scp form and a
  local path as they are.
- `repos` is a list of one item: the session's repository. The project a session is in is
  not one of them: it comes as `SessionAbout.project` (above). More than one item comes
  only with sessions over several repositories, which the projects model leaves for later
  ([projects.md](projects.md), Not now).
- Known limit: the server finds the CLI on its own PATH (`shutil.which`), as
  `/api/providers` and the folder check do; agents get their login shell's PATH, so the
  version shown may differ from theirs.

### Session title (decided 2026-10-15, LAD-66)

A session's name is its identifier (the address, the CLI, its tmux session, its branches
and worktrees), so "renaming" a session gives it a **title**, a label over the name
(mockup `task/lad-66/mockup-rename.html`, variant A, both entry points; renaming the
identifier itself was turned down for its cost). The title is `SessionInfo.title`, set by
`PUT /api/sessions/{name}/title` or `lado title`, through the core's one rule
(`runtime.set_title`: one line of visible text, `lado.text`, at most `Limits.max_title`,
80, characters after the trim; empty or equal to the name is no title; a bad one is
refused, never cut). It comes through the change feed, so a title set anywhere shows
without a reload. The UI names a session through one function (`sessionLabel.ts`: the
title, else the name).

Where it shows:

| Place | With a title | Without |
|---|---|---|
| list row | the title in bold; the grey line starts with the name, `lado-2 · ran 1 h 12 min` (every kind of grey line) | as before |
| collapsed list's icon | its letters from the title, its accessible name the title | as before |
| row's and icon's card | first line `<b>title</b> lado-2`, the name in `--muted` | as before |
| session head | `<h1>` the title; the name in Details, `id <name>` | `<h1>` the name; Details too says `id <name>` |
| browser tab | `<title> · LADO` (`(n)` before it when something waits) | the name |
| Needs you | the session's line: the title, then the name in grey | the name |
| notification | `LADO · <title>` | `LADO · <name>` |

The list's search keeps a session whose title or name holds the text (case ignored). The
session region's accessible name (`Session <name>`), the address and Copy link keep the
name.

Where it is set (`TitleEdit.tsx`, one field for both):

- **Head**: **Rename** in Details (Session head, above) closes it and turns the title into
  a field in the line (font 18 px), holding the title (empty without one, the name as
  placeholder), selected; under the line, so it stays 48 px high,
  `Enter to save · Esc to cancel · empty shows the name`.
- **List**: **Rename…**, first in the row's ⋯, turns the row into the same field (no link
  while it edits), with `lado-2 · Enter to save · Esc to cancel` under it.
- Enter or leaving the field saves, Esc cancels and sends nothing (nor does the blur after
  it); the same text as stored sends nothing. While it saves the field is read-only. Over
  the limit (counted in characters, as the server does): `<n> characters, the limit is 80`
  under the field, nothing sent. A refusal: the server's text under the field
  (`role="alert"`), the field kept open with the text. The answer, the session as stored,
  is shown at once, before the feed's item. After it closes the focus goes to the head's
  title or back to the ⋯.
- **Tab takes the name** (decided 2026-10-16, LAD-84; mockup
  `task/lad-84/mockup-title-tab.html`, variant A): the name is the field's one suggestion
  while its text is a proper start of the name (case and all, the empty text included),
  the caret at the end with nothing selected, nothing saving and no input method
  composing. Empty, it is the placeholder; a start typed (`la` of `lad-84`) shows the
  rest of the name grey after it (`.title-edit-rest`, a layer over the input in
  `--muted`, hidden while the input is scrolled). Tab or → without modifiers then make the
  name the text, the caret at its end, the focus in the field, nothing sent; the human
  types on and saves with Enter. The hint meanwhile reads `Tab takes the name · Enter to
  save · Esc to cancel` in the head, `lado-2 · Tab takes the name · Enter to save · Esc to
  cancel` in a row. With other text, the name whole or a title opened selected, Tab,
  Shift+Tab and → do what they do in any field (Tab leaves it, which saves it).

### System panel (decided 2026-10-09, feature/system-panel)

What LADO, the server and the machine are, and updating LADO without a terminal
(`SystemPanel.tsx`; the mockup `feature/system-panel/mockup-panel.html`, approved variants
M2, P1–P3 of round 3, F3 and U1–U3).

- **The panel** (P1), a popover under `live`: the header `LADO X.Y.Z` with three icons:
  the QR code (Open on another device, below), the clipboard (copies `SystemInfo.report`
  and one line the page adds, its browser and OS from the user agent; "System info
  copied") and the GitHub mark (`LADO on GitHub`, the repository in a new tab; it replaced
  the text link `GitHub ↗` in LAD-94). Then Server (the page's origin), Running
  (how long only; the start in its tooltip, F3), Home (shortened with `~`; the folder icon
  on its left copies the full path, the session head's `CopyButton`), tmux (version ·
  socket), git (`SystemInfo.git`: its version, `not installed` or `does not run`, by the
  folder check's own `runtime.git_version`; never its path), on a Mac Graphical session (`process remote · server gui`, or `no tmux
  server`: `SystemInfo.gui_session`, where the server's process and LADO's tmux server run,
  lado.gui_session), Agent CLIs (a dot: ok, an untested version, not installed; the version, and
  the tested one when it differs), and last the update check: `Up to date · checked 09:12`,
  `checked yesterday`, `Checking…`, `Check failed · 09:12` with the reason in its tooltip,
  each with ↻ (`POST /api/update/check`). Esc or a press outside closes it. It ends 8 px
  above the window's bottom and scrolls what does not fit (the window does not scroll).
- **A newer LADO** (P2): an Update block on top, `0.33.0 is out · 12 Oct`, What's new (the
  GitHub release of its tag) and **Update…**. Without an installer (P3) the block says
  why (`why_not`) and shows the commands by hand with Copy, and no button; with
  `can_update` false for another reason (an update runs) it says that reason. In a
  container (LAD-59, mockup `task/lad-59/mockup-container.html`, option A) it says why
  (a new image updates LADO) and shows no command and no button (LAD-73, mockup
  `task/lad-73/mockup-container-update.html`, option 1): how to update a container is the
  documentation's.
- **In a container** (`UpdateInfo.container`, `LADO_CONTAINER`): a grey `container` pill
  beside `LADO X.Y.Z` in the header, its tooltip saying a new image updates it; from
  `UpdateInfo`, which the header has first, not the slower `/api/system`.
- **A pre-release** (LAD-31, mockup `task/lad-31/mockup-prerelease.html`): a LADO on a
  release candidate has a grey `pre-release` pill beside `LADO X.Y.ZrcN` in the header
  (`UpdateInfo.prerelease`; its tooltip says that newer release candidates and the release
  are offered), and the Update block a pill after the date when the offered version is a
  release candidate too (`available_prerelease`). A final release is never offered one, so
  it shows no pill anywhere; the top bar's `↑ X` mark is the same for both.
- **Update…** (U1) opens a modal with the plan from `GET /api/update/plan`, the same data
  `lado update` prints: from → to, each session to restart with its agents' statuses and
  open runs, this UI server, "Busy agents lose their current turn…", on a Mac outside the
  graphical session the core's line on where the agents resume (`UpdatePlan.agents_note`,
  as `lado update` prints it), Cancel and **Restart
  and update**, which asks `/api/health` for the server's `started_at`, then `POST
  /api/update`.
- **The wait** (U2), under the top bar: "Updating to X · The server is restarting · m:ss".
  The page polls `/api/health` and `/api/update` every 2 s and ends on both: a server whose
  `started_at` is newer than the one before, and `UpdateInfo.last` with the id the 202
  answered and an outcome other than `running`, and in either case `running` false: the
  result is written while the update still holds its lock, and the `UpdateInfo` that ends
  the wait is the one the System panel keeps (LAD-57: before, it could say an update runs,
  without Update…). So it ends after a rollback too, where the version is the same; when
  the version changed, the version banner offers the reload. An update that ended before
  it started (a failed result of that id with no log) ends the wait on the same server. After 5 minutes it says "The server did not come back. See <update.log>; start it with
  `lado ui`" and goes on polling. The page cannot learn the steps while the server is gone.
- **The result** (U3), under the top bar, from `UpdateInfo.last`, also after a reload:
  ok; partial with the sessions that did not resume and their `lado start`; failed, rolled
  back or rollback failed with the reason, the database line and the log's tail. Each
  result shows until dismissed (the browser keeps its id, `localStorage`), and none older
  than a day.
- **Statistics**, a row after git: `sending · last today 09:12` (`yesterday 09:12`, `12
  Oct`, `not sent yet`), `off`, `not chosen`, `off: DO_NOT_TRACK=1`, `off: no endpoint`
  (`SystemInfo.telemetry`, `statisticsLine`); it links to Settings → Statistics
  (`/settings/statistics`) and closes the panel.
  The copied report has `- Statistics: on|off|not chosen|off by <VAR>`.

### Open on another device (decided 2026-10-18, LAD-94)

A link and its QR code that open LADO on a phone or another computer (`Share.tsx`, its QR
code `QrCode.tsx`, which the login window's sign-in code shares; the mockup `task/lad-94/mockup-share-access.html`, section 1 option И3 and sections 2a–2d).

- **The icon**: the QR code, first of the system panel's header icons (tooltip and label
  `Open on another device`). It opens the dialog `Open LADO on another device` (a
  `question-dialog`); the panel stays behind it, and the dialog stays while the page's
  feed reconnects after a new link (its state is `LinkState`'s, in `Shell.tsx`, which
  outlives `live`).
- **With a link** (`GET /api/access`, read at each opening): the warning (`.share-warning`:
  the link gives **full access** and travels unencrypted, for a trusted network only); the
  QR code of the full link, drawn in the page (`qrcode-generator`, error correction M; 180
  px, black on white with a 4-module quiet zone in both themes, `role="img"`); `Scan it with
  the phone's camera, or send the link.`; the link with its token cut to its first and last
  four characters (`cutToken`); **Copy link** (the full link; `Link copied`; when the
  browser cannot copy, the link in a field to copy by hand); `Anyone who opened LADO with
  this link stays in until you make a new one.`
- **Without one**: `loopback` outside a container, the command `lado ui --host 0.0.0.0`
  (**Copy command**), which restarts the running server there; `loopback` in a container, the `.env` lines
  `LADO_LISTEN=0.0.0.0` and `LADO_PUBLIC_HOST=<this computer's name>` (**Copy lines**);
  `no-address`, `LADO_PUBLIC_HOST` in `.env` or one address in `LADO_LISTEN`; `unknown`,
  the container's note as the server prints it. No field to type an address: the address
  is the environment's.
- **New link…** in every state asks first (`Make a new link?`: everyone who opened LADO with
  the current link is logged out at once, this browser stays in; the same as `lado server
  --new-token`, without a restart; **Cancel**, **Make a new link** in `danger`), then
  `POST /api/access/new-token` and shows the new link; a refusal shows the API's message.

### Settings (decided 2026-11-08, LAD-238, rounds 3-5 of the settings redesign)

A page per section beside a list of their names (`Settings.tsx`, `SettingsPage.tsx`; openspec
capability settings-pages). The sections are one list, `settingsSections.ts`
(`SETTINGS_SECTIONS`: slug, name, icon), which the list, the routes, the pages' headings and the
redirects read; a section's page is `Settings.tsx`'s `PAGES` by its slug.

- **The pages**, in this order: General `/settings/general` (`SettingsIcon`, the cogwheel),
  Agent CLIs `/settings/agent-clis` (`AgentCliIcon`), Model servers `/settings/model-servers`
  (`ServerIcon`), Git servers `/settings/git-servers` (`GitIcon`) and Statistics
  `/settings/statistics` (`ShieldIcon`). On a phone the top bar
  names the section of a page (`Statistics`), on a computer and at the list `Settings`.
- **The list** (`nav.snav`, "Settings sections"): an icon and a name per section and nothing
  else, no state line, mark or count; the current one `aria-current="page"` with the rail's
  look (`--raised`, the 3 px `--action` stripe). 232 px beside the page (at most 680 px),
  sticky; 196 px at 601-900 px. A section's state lives on its page, in the row it is about;
  links that bring the human to fix something land on that row.
- **A phone** (`usePhone`): `/settings` is the list alone, a panel of rows at least 52 px high
  with a chevron; a section is its page alone, under `‹ Settings` (back to the list). Above
  600 px `/settings` opens General. A window resized across keeps the page and its state.
- **Focus**: moving to another section (the list, or the phone's list) puts the focus on the
  page's h2 (`tabIndex=-1`); a first load focuses nothing, and an arrival at a row's anchor
  (`#<cli>`, `#notifications`) places it on that row.
- **Old addresses** go to their pages in place of their history entry (`<Navigate replace>`,
  `settingsRedirect`): `#providers-and-environment` and `/settings/agent-clis-and-environment`
  to Agent CLIs; `#models` and `/settings/models` to Model servers; `#statistics` and
  `/settings/usage-statistics` to Statistics; `#notifications` to
  `/settings/general#notifications`; `#appearance` to General; any other
  `/settings/<unknown>` to `/settings`.
- **A setting is a row** (`.srows`, `.srow`): its name and at most one short grey line on the
  left, its control on the right, a thin `--line` between rows, no card; the name labels the
  control, the line describes it; a refusal, one line, under the row.
- **One rule for on and off** (LAD-243): a setting that applies at once and is on or off is a
  switch (`.sw`, a checkbox `role="switch"` drawn with tokens; 44 × 26 px in a 52 × 44 target
  on a phone), a choice not made yet shown as off with its line; two or three exclusive values
  are segments (Theme).
- **One rule for removing** (LAD-243): what can be brought back goes at once, with Undo where
  the human acted (a model, by × or by its tick, an agent CLI's default too); only what cannot
  (a server and its key, a CLI's login) asks first.
- **General**: two rows, Theme (System, Light, Dark) and Browser notifications (`When
  something waits for you and this tab is hidden.`, the switch; Notifications below).
- **Not built yet**: groups of sections (from six sections) and Find a setting (from eight),
  round 5's frame 16; with five sections neither would show.

### Help (decided 2026-11-08, LAD-238)

One rail item, above Settings, in place of the rail item Report a bug (`Shell.tsx`,
`HelpButton`; the mockup `task/lad-238/mockup-help.html`). **Help** (a question mark in a
circle, `HelpIcon`; folded, its icon with `Help` as its tooltip and name) is a button
(`aria-haspopup="menu"`) that opens the UI's own menu (`Menu.tsx`): **Documentation ↗**
(LADO's README, `DOCS_URL`) and **GitHub ↗** (the repository, `GITHUB`), each in a new tab with
its icon, then under a line **Getting started** (a compass, `CompassIcon`: the first-run guide
again, below) and **Report a bug** (`/report`). The menu opens beside the rail, its
bottom on Help's, kept 8 px inside the window (`useBeside`, `placeBeside`), in the page's body
as the sticky rail is a layer under the page; the first item focused, ↑ ↓ move, Esc closes and
gives the focus back to Help, a press outside closes it. On `/report` Help wears the rail's
current look by a class (`is-current`): it is no link. On a phone the drawer's Help opens the
same menu over itself, as wide as the drawer, its items 44 px high; choosing an item closes the
menu and the drawer, Esc only the menu. The system panel keeps its GitHub icon.

### First-run guide (decided 2026-11-25, LAD-311)

A guide drawn over the unchanged screens leads a person on a fresh LADO to connect a model,
set the commit author and open New session, and explains a few things the first time they
show (openspec `first-run-guide`; behaviour, texts and look in
`docs/superpowers/specs/2026-11-25-first-run-guide-design.md`; mockups
`ui-design/lad-311-guide/mockup.html` and the run's `mockup-guide-stage1.html`). Every hint
is data in **`web/src/guide/hints.ts`**, the one list; this document does not repeat it.

- **Two kinds.** A *guiding step* dims the page, cuts its target out of the dim (presses there
  reach the page, presses on the dim do nothing), rings it and stands its card beside it; it
  moves on only when what it waits for happens. The two centred cards (the welcome, "Don't
  have any of these yet?") point at nothing and have buttons. A *tip* is a small card with an
  arrow, no dim, takes no focus and blocks nothing: Got it, or Don't show tips like this.
- **When.** The main guide runs while it is not completed, after the statistics question is
  answered; Not now / Esc completes it for good, in every browser, and the welcome and every
  step (a phone: the welcome) say that Help → Getting started starts it again. Its welcome shows only while no model
  is connected (a LADO set up before it gets a completed record), or after Getting started,
  saying what is left of the path. A model is connected
  when an agent CLI has one to work on: the CLI logged in, or a model of a saved model server
  ticked for it (a server saved alone is none, so the guide goes on to its models and ticks).
  A page load whose `GET` finds a model and an author in effect completes the record: the
  guide starts by itself only while one of them is missing. Parts done in the system are
  skipped (connect a model, sign your work, start working), each step counted by its part's
  place on the whole path ("Step 2 of 3" on every page load); opening New session completes
  it. A model saved is not claimed to work: LADO checks no key it saves for an agent CLI, so
  the done line says the agents check it when they start. Tips show once each, in every
  browser, never over a guiding step, one at a time; a tip stays until Got it, the last one
  left too. Help → Getting started turns tips back on and starts the guide at its welcome.
- **Aimed at markers.** Targets are `data-guide="<name>"` attributes on existing elements; a
  form's or window's state is read from them (`data-guide-cli`, `-choice`, `-picked`,
  `-refusal` on the login sheet and Model servers' refusal). The Settings pages publish what
  they loaded to `guide/facts.ts`, so the guide makes no request of its own there. A marker
  not on screen for 2 s skips its hint for the page load and goes to LADO's error journal;
  `guide/hints.test.ts` fails when a marker of the file is gone from the code. A change that
  moves or removes a marked element, or adds a feature, checks the guide's file (the review
  trap in `.lado/sdlc.md`).
- **The layer.** Placement is one pure function (`guide/place.ts`): beside the target (a
  phone: below, then above), never over it nor over the text its hint keeps in sight
  (`keep`: a login window's choices, the session's task, the author just saved, the Add server
  a step names); a card at the
  window's edge over a tall form scrolls the form's end clear of it. The ring is solid, 8 px
  off its target with a 12 px corner, told from the focus ring (2 px off, the control's
  corner) by both; it and the hole are cut 2 px inside the screen. The ring and the cards are
  the guide's own violet (`--guide-ring`, `--guide-fill`, `--guide-edge`, `--guide-raised`),
  never the action's blue nor orange: violet points, blue is what you can do. The ring is 3:1
  against the page and the dim; the card stands 3:1 out of the dim (light: its fill; dark:
  its edge), and its edge 3:1 against the page where nothing is dimmed. A step inside a window draws no dim of its own, nor one whose advice
  leads elsewhere on the page (`dim: false`: a server no installed CLI can use); another window
  over a step hides the guide. The dimmed page is `inert`; a guiding card is a dialog that
  takes the focus, reads out the highlighted element's short name (a marked row or form has
  one of its own), and on Not now gives the focus back where it was, else to the target,
  else to the page's heading, the first that takes it; Esc is Not now (a tip: Got it).
- **Cost.** One `GET /api/guide` per page load (its record and, while not completed, the
  facts: a model connected, an author in effect), `POST /api/guide` per mark; the engine
  (`guide/Guide.tsx`) is a lazy chunk loaded only when something is left to show, and kept
  for the page load.
- **`LADO_GUIDE=0`** in the server's environment: nothing starts by itself (videos of a live
  LADO; every test but `tests/ui/test_first_run_guide.py`); Getting started still works.

### Statistics (decided 2026-10-13, LAD-32; a page of Settings since LAD-238)

Whether LADO sends anonymous usage statistics and its errors to its maintainers
(`Telemetry.tsx`; the mockup `task/lad-32/mockup-consent.html`, screens 1A, 2, 3 and 4
approved, 1B rejected; what is sent: docs/telemetry.md). The choice is the server's
(`LADO_HOME`), the same as `lado telemetry on|off`: `GET /api/telemetry` (`TelemetryInfo`),
`POST /api/telemetry {choice}` (under `Guard.changes`; 409 while the server's environment
switches it off), `GET /api/telemetry/preview` (`TelemetryPreview`, what `lado telemetry
show` prints). It is read once per page and after the page's own choice, never from the
change feed: a choice made in the CLI shows after a reload.

- **The banner** (1A), under the top bar on every page, after the update's, once the event
  stream is open, while `ask` (not chosen, also a yes to an older list of fields, whose new
  ones it names; nothing switches it off; an endpoint): "Help improve LADO?", what is sent
  and never sent, "Nothing is sent until you choose…", **What is sent** (a disclosure that
  loads the preview once), **Send statistics**, **Don't send** and What LADO collects ↗.
  A choice hides it.
- **Settings → Statistics** (`/settings/statistics`, LAD-238; a switch since LAD-243): one
  setting row, its name "Send anonymous statistics and errors to LADO's maintainers"
  labelling a switch beside it at every width, on only while the choice is on, and one grey
  line for the state: not chosen, "Nothing is sent until you choose. What LADO collects ↗"
  (the switch off; the banner still asks); on, "Last sent today at 09:12. What LADO collects
  ↗" (or "Not sent yet."), then under the row `Last try failed: <reason>` when the last try
  failed and What the next report sends; off, "Nothing is sent. What LADO collects ↗"; off
  by the environment, "Off: `DO_NOT_TRACK=1` is set in the server's environment." with the
  switch off and disabled; no endpoint, off and disabled, "No statistics endpoint: nothing
  is sent." Turning it on chooses `on`, off `off`; a refusal shows under the row and the
  switch keeps the state as read.
  What is anonymous and the variables that switch it off are in docs/telemetry.md, behind the
  link.

### Report a bug (decided 2026-10-14, LAD-33)

A bug report the human sends as a new GitHub issue (`ReportBug.tsx`; the mockup
`task/lad-33/mockup-bug-report.html`, variant A approved, B and C and the first version, a
button in the system panel, rejected: it must always be in sight). **Report a bug** is the
last item of the rail's Help menu (Help, below; a rail item of its own until LAD-238) and
opens the page `/report` (title "Report a bug"), on which Help is marked as the rail's
current item. The page loads `GET /api/bug-report?browser=<browserLine>` on each visit (never
from the change feed; the server checks the line's shape, 422 else) and shows: the warning
(a public issue on github.com/ladohq/lado, nothing is sent until the human submits it
there, where they can edit it, no paths, session or repository names nor message texts,
and **private reporting** ↗ for a vulnerability), the whole report in `pre.log` (the same
as `lado bug-report` prints, with the page's `- Browser:` line), **Open a new issue on
GitHub ↗** (the report's link to GitHub's new issue form, in a new tab; the oldest kinds of
errors may be left out of it, counted in its last line, never on the page) and **Copy
text** ("Report copied"). Loading shows "Loading…", a failed load its reason. Nothing goes
to GitHub before the human's click. The system panel keeps its own copy button.

### Selected text and copy buttons (decided 2026-10-15, LAD-67)

What the human can do with text they read (the mockup `task/lad-67/mockup-selection.html`,
the quote icon of variant 1; openspec change `selection-actions`).

- **Readable areas.** A component that renders text to read marks its root as an area
  (`quoteArea` in `quote.ts`: `data-quote` `text`, `markdown` or `code`, the session, and
  for an artifact its full name and whether the record is older than the latest; a text
  artifact's rows carry `data-line`): each message of the chat (`.feed-main`), its run
  events, closed gates and skipped questions; the waiting card's questions and a gate's
  question, note and recommendation; the agent page's task and messages; an open note of
  the Flows tab; the cards of Needs you; a Markdown artifact's body and a text artifact's
  table, in the panel and in the Artifacts tab. Not areas: inputs, the composer, terminals,
  HTML artifacts (their frame), images, and the UI's chrome (rail, tabs, heads, buttons).
- **The selection bar** (`SelectionBar.tsx`, mounted once in the shell): when a selection
  that is not blank lies in one area (none that takes text of two, nor in a field, an
  editable element or a terminal; one that ends at the next block's start without taking
  its text, as a triple click on an area's last line does, is still that area's), a small
  bar of two icon buttons, their names in the
  UI's tooltips: **Copy** (two sheets) and **Quote in reply** (a speech bubble with quote
  marks). It stands over the selection's middle, 8 px above it; below it on a touch screen
  (`(hover: none)`, where the system's own menu stands above) or with no room above; never
  past the window's edge. Esc, a press outside it, a scroll or an empty selection hide it;
  a resize places it again. Its buttons never take the selection away.
- **Copy** copies the live selection as Ctrl+C does (`execCommand("copy")`), else the
  selection's text by the Clipboard API, and says "Copied" in the bar's place for 2 s; the
  selection stays. When both fail, it says "Press ⌘C / Ctrl+C to copy".
- **Quote in reply** builds a Markdown quote (`quote.ts`): each line `> `, an empty one
  `>`; from a Markdown artifact under `In <full name>:`; from a text artifact its selected
  lines, cut at the selection's ends and without their numbers, as a fenced block (a fence
  longer than any backticks in them) under `In <full name> (lines a–b):` or `(line a)`; a
  record older than the latest says `, an earlier record`. The quote goes to the page's
  composer (the chat's, to the supervisor, or an agent page's, to that agent; also under
  an artifact panel), after one blank line when it holds text, then a new line with the
  cursor, focused; the recipient never changes. On a page with no composer (Artifacts,
  Flows, Needs you) the session's chat opens with the quote in its composer
  (`quotes.ts`). An expanded waiting card of the session folds.
- **Copy code and Copy message.** Each fenced code block of Markdown the UI renders has an
  icon button **Copy code** at its top right (its code exactly); each message of the chat
  has **Copy message** right before its head's time (6 px from its icon to the digits, its
  24 px hit area kept, the two wrapping to the next line together; LAD-136), or at a continued row's top right, and so has each
  message on an agent's page: the human's text, an agent's summary (unless its body's
  first line says it) and body after a blank line, by the chat's own rule. A closed
  question and the human's answer have none: a question is short and never folded, an
  answer is the human's own text. Copy message is there because the selection copies the
  rendered text without its Markdown and cannot reach the part of a long message folded
  under Show more. Both say "Copied" for 2 s, and fall back to the text to copy by hand as
  Copy link does. With a pointer that can hover they show only over their block or
  message, or with the focus. On a touch screen (`hover: none`) Copy code always shows and
  Copy message never does: the selection copies there, and the head's time takes its
  place on the edge.

### Notifications (decided 2026-10-03, task Needs you and notifications)

So the human can work from the browser without watching tmux. The tmux popup stays as it
is; there is no sound and no notification outside the browser.

- **Off by default.** Turned on by **Enable notifications** on Needs you or the switch
  **Browser notifications** in Settings → General (`/settings/general#notifications`, which
  Needs you's line "Browser notifications are on. Settings" links to; `lado.notifications`
  in the browser), each of
  which asks the browser's permission (`Notification.requestPermission()`) and turns them
  on only when it is granted. Turned on but no longer allowed, a browser that blocks them,
  one that has no notifications and a page that is not a secure context are each said in
  one line, the same on Needs you and in Settings: `Blocked by the browser: allow them in
  the site settings (icon left of the address), then switch on again.`, `Not allowed: switch
  on again and allow them.`, `The browser asks again: switch on and allow them.`, `Not
  supported by this browser.`, `Needs a secure page: open LADO at 127.0.0.1 or localhost.`
  In Settings → General a browser with no notifications (Safari on an iPhone) leaves nothing
  to fix: its line is grey under the row's description, the switch off, no red notice.
- **The notifier** lives in the shell, so it works on every page. While notifications are
  on it watches the live store's `waiting` and keeps, for the tab's life, the keys it has
  seen (across the feed's resets): the items of its first list are only remembered; each
  later new key, also one in place of another at the same count and one that came during a
  gap in the feed, gives one notification, only while the tab is not on the screen
  (`document.visibilityState`). An item seen while the tab was shown is not notified later.
- **A notification**: `silent`, `tag` = the item's key (several LADO tabs show one), title
  `LADO · <session>`, body the gate's question, the agent's question, `<agent> waits:
  <reason>` or `<agent> waits for you in its terminal`. A click focuses the tab, goes to the
  item (its card in the chat, or the agent's terminal) and closes it. An item that leaves
  the list (answered anywhere) closes the notification this tab made for it. A notification
  the browser refuses to show is said on Needs you and in Settings → General.

### Phone layout (decided 2026-10-18, LAD-95)

From a phone's browser the human follows a session and answers it: the feed and the runs,
gates and questions, a message to the supervisor, artifacts, Stop. The computer's design
does not change (the human's condition). Mockup: run artifact `task/lad-95/mockup-phone.html`
(navigation A, the menu; B, a bottom bar, was turned down: 56 px of height always, 15% of a
phone held sideways). Change: `openspec/changes/phone-layout/`.

| Screen | Pointer | Layout |
|---|---|---|
| ≤ 600 px wide | any | phone, `data-phone="tall"` (`short` when also ≤ 500 px high) |
| ≤ 500 px high | coarse | phone, `data-phone="short"` |
| wider than 600 px | fine (a mouse, a trackpad) | as before, however low |
| a tablet (820×1180, 1180×820), a touch laptop (1440×900) | coarse | as before |

- **One query**, in `web/src/phone.ts` (`PHONE_QUERY`, `SHORT_QUERY`, `usePhone()`), which
  follows the screen as it turns or resizes. The Shell mirrors it to `<html data-phone>`;
  every phone rule of `styles.css` is in its last section, "Phone layout", under
  `:root[data-phone]`. A window of 600 px or less is a phone with a mouse too (the human's
  decision of 2026-11-05, LAD-193: the computer's layout had no room there); a wider window
  with a mouse never is. Components branch on `usePhone()` only where the structure changes.
  No setting or switch.
- **The app's window**: as a wide window's, the window does not scroll and each page's
  content does. The app is as high as the part of the window the human sees (LAD-109,
  `openspec/changes/phone-visible-height/`): fixed in place, at `window.visualViewport`'s
  height and its offset from the page's top, which `phone.ts`'s `usePhoneViewport()` puts
  on `<html>` as `--phone-height` and `--phone-top` (not `100dvh`, which on iOS 26 Safari
  is taller than the visible part, so Safari's bottom bar cut the composer off). Without a
  visual viewport (an old browser; no phone browser of today) the app is the viewport's
  height, and `body` does not clip it, the app being fixed. With the on-screen keyboard open the app shrinks to
  the part above it, the top bar kept at the screen's top: Safari ignores the viewport's
  `interactive-widget=resizes-content` (Android follows it) and pans the page instead.
  None of it on a computer: no variable, the app in the page's flow. Wider than 900 px the
  rail is as high as the app, so on a tablet held sideways Report a bug and Settings end with
  the visible part (LAD-226); a computer's rail stays as high as the window.
- **Menu**: the rail is hidden; Menu (☰, "Menu" or "Menu, N waiting", the Needs you count
  as a badge) starts the top bar and opens the rail from the left as a drawer, 260 px,
  with its names, over a dimmed page. An item, the dimmed page or Esc closes it, the focus
  back on Menu. The computer's collapsed rail (`lado.rail`) is neither read nor written.
- **Top bar**: one line, 52 px upright, 44 px sideways. On a session's page: Menu, the
  status dot, the title (or name) with a chevron as a button cut with "…", the change feed's
  mark (a dot that opens the system panel while live, the no-network icon named
  "reconnecting…" while lost), Stop. Menu
  and the session's actions are 44 by 44 px (LAD-192). No breadcrumb or branch.
- **The session's details**: the title opens a sheet over the page's bottom
  (`SessionDetails`, a modal `<dialog>` named by the session) around the content of Details
  on a computer (`SessionFacts`, Session head, above; LAD-192), so the two never say
  different things: the words of the status dot's mark (`needs you · 1 question`; LAD-108),
  the run time, the id and the project; the whole folder with Copy path, git with Copy URL,
  the kits and the CLI with their versions and the permission mode; Rename, Copy link, All
  sessions. Its Rename edits the title in the sheet, the focus going back to Rename. Close,
  Esc or a tap beside it closes it.
- **Sessions**: no strip; `/sessions` is the list across the screen, a session's page the
  session alone. `lado.sessionsList` is neither read nor written.
- **Tabs**: a session's four tabs without their icons fit 360 px; the Kits page's three too.
- **The chat**: the feed scrolls by itself, the waiting card (at most half the chat, as on a
  computer; no edge, no height of its own) and the composer stay at the bottom; the composer's text is
  16 px (Safari zooms into a smaller field) and its keys hint is not shown; so is the text
  of the card's fields that take files (an own answer, a skip's or a gate's comment; LAD-86). A
  stopped session's bar has its button under the text at full width, 44 px high, held upright,
  and stays one row held sideways (`data-phone="short"`), the button 44 px high too. A flow event's
  line starts at the feed's left edge, its actor, chips and time on the first line, its
  text wrapped under them, whole. The card's tabs, Minimize and Expand (44×44), fields, chips,
  pills (Skip too) and buttons are 44 px high, and the answer's buttons share the footer's
  width, "<k> of <n> answered" on a line of its own. The recommendation's text opens on 2 lines,
  and its splitter is held by a band of 24 px that scrolls nothing (LAD-266). Its tabs draw in
  (a name down to 48 px, less padding), so a gate's and a question's stand whole. A field of the card
  in focus does not expand it (LAD-194, the human's decision of 2026-11-05; since LAD-126 it
  did, as the field lay in a list with no room above the keyboard): the footer is always whole,
  so the session's tabs, the Team row, the report, the recommendation's splitter and a
  question's choices (Skip among them) step aside (`typing`)
  and the composer folds, a gate's comment into "Commenting on gate #<id> above", until the focus
  leaves. The session's tabs go too, unlike frame g3-390-kbd: the human's decision of 2026-11-05,
  as the buttons were cut under about 375 px. So do the choices, whole and at once, ahead of the
  recommendation and against spec §3's order: the human's decision of 2026-11-05 (F16), as Send
  was cut under about 378 px under a recommendation of two lines; the field closed, they are
  back. A field in the report of several questions keeps the report it stands
  in, and comes back into its view when the keyboard opens; an expanded card keeps its report,
  which then gives way first, past its least. A button pressed keeps the focus in the field, so
  nothing moves under the finger before its click. Below 440 px of app (imitated down to 340
  px; a real keyboard is the human's to check) the head goes first, before the recommendation,
  whose text then gives way down to its head line (LAD-266). An expanded card, by its button or sideways, hides the
  session's tabs and the Team row: it fills the page under the top bar, until its fold button,
  Esc, or nothing waits. Needs you, which scrolls as a page, changes nothing on a field's focus.
- **Sideways** (`short`): the chat's card is minimized by the layout (its tabs and one
  line), not by the human: `lado.waitingMinimized.<session>` is not written. A tab or the
  line shows it expanded over the chat; Esc or its fold button minimizes it again; turned
  upright, it shows whole. The Team row and the composer's "to" line are not shown; on Activity
  the icon toggle Messages between agents ends the tab row, 36 px, a stopped session's too,
  without its words, and an expanded card hides it with the tabs.
- **Terminals**: no panel or strip. A team chip or Open terminal shows the terminal over
  the whole screen, its tabs and bar as when expanded, with **Close terminal** in place of
  Restore terminal; Close terminal or Esc (but in a terminal the human controls) puts it
  away and ends control, as a folded panel does. `lado.terminals` is neither read nor
  written. Typing into a terminal from a phone is a task of its own.
- **Tooltips on a tap** (any touch screen, `Tooltip.tsx`): a tap on a hint (a trigger that
  is no button or link: a kit, the CLI, git, the status dot) shows its tooltip at once, and
  the next touch elsewhere hides it. A button's or link's tooltip only names it: a tap
  never shows it, nor does the mouse the browser emulates for the tap.
- **Unchanged on a phone**: Needs you, Flows, Agents, Artifacts (the artifact panel over
  the whole screen below 464 px, as before), New session, Settings, Projects, Home, Report
  a bug: they fit and only lose the rail.

## Lessons from another orchestrator's UI

Taken: one event stream with replay; localhost by default; sessions that need the human
first; answer cards by gate kind; a web terminal through a tmux session per viewer (here
not a grouped one: its viewer could reach every agent's window and `lado stop` would leave
the windows alive; Terminal above); the server serves the bundle.

Avoided: two dozen polling timers and id-only events followed by full refetches; writes
that bypass the event bus; no token and a terminal WebSocket open to any local page; two
transports with different topics; several competing ways to message an agent; a one-slot
side panel; no entry point for what waits for the human; feature flags and wireframes in
production code; end-to-end tests with a mocked network; a terminal without reconnect or
backpressure; and in its chat: a reply that only a prompt makes the agent send, answers that
can be lost after delivery fails, a dismissed question the agent never hears about, a
"steer" box that pastes raw text into a working agent, and the human's messages signed as
an unknown sender.

## Tasks

From simple to complex (decided with the human 2026-10-03): build the plumbing first and see
it work, then agree on the main screen's structure, then design and build one section at a
time. Each task is one `feature` run, useful on its own.

1. **Skeleton**: plumbing only, no screen design. `lado ui` (localhost, token), FastAPI app
   under `/api`, the React bundle built in CI and shipped in the wheel, one plain page that
   lists the sessions read only (proof that database → API → UI works), an end-to-end test
   harness (browser against a real `lado ui` with the fake agent) that saves a screenshot of
   each screen it checks to a folder outside the worktree or git-ignored, so the reviewer can
   look at them and the tree stays clean.
2. **Main screen structure**: with the human, which sections and items the main screen has
   and how one moves between them; layout and navigation only, sections empty. Done:
   Structure above.
3. **Sections, one at a time**, each designed with the human and then built. Goal
   (decided with the human 2026-10-03): develop LADO from the UI instead of the terminal.
   The plan, in order (the placeholders link to the items below):
   1. Live updates, the change feed (D3). Done: The change feed above.
   2. The agent terminal in the browser. Done: Terminal above.
   3. **Chat** (D7; decided with the human 2026-10-03 to bring the UI with the core, no
      interim CLI command): `human` as a participant of messages, `ask_human`, the
      forgotten-reply check, the composer and a plain chat in Activity (messages with the
      human, question cards with their answer), LADO's own instructions to the supervisor.
      After it, work moves to the chat (with the release that ships it). Done: The human
      in the session above.
   4. **Layout**: the team chips above the chat, the selected agent's terminal on the right
      instead of the bottom panel (the chat then takes the page's height: now its feed is
      sized to leave room for the panel under it), flow transitions and agent-to-agent
      messages (behind a switch) in the feed (`GET …/messages` without `with`), the session
      list's "+" and its stopped sessions folded. Done: Structure and The human in the
      session above.
   5. **Gates**, in two parts:
      1. **Gates in the chat**: gate cards in the chat, answered from the browser; the popup
         and `lado answer` notice an answer given elsewhere. Done: Flow gates in The human
         in the session above.
      2. **Needs you and notifications**: the Needs you page with its count in the rail,
         browser notifications. Then a release (0.12.0 shipped the chat): the human can
         work from the browser, tmux stays the fallback. Done: Needs you in Structure and
         Notifications above.
   6. **Launch and session control** (decided with the human 2026-10-03, after Needs you):
      start a session from the UI (Launch, the session list's "+": repo, kit, provider,
      permission mode), stop, resume and forget one; guarded like the composer (token and
      Origin). Done: Launch and session control above (a typed path checked by the
      server, with subfolders and recent folders).
   7. **Flows** (decided with the human 2026-10-04, task feature/flows-tab). Done: Flows
      below. Then **Agents** (decided with the human 2026-10-04, task feature/agents-tab).
      Done: Agents below. Then the agent CLIs' logins; a pass over the look with a designer role,
      with it the rework of the rail (later, with the look pass: names under the
      icons when collapsed; Launch moved onto it with Launch and session control); then the
      rest; later the desktop app.

### Agent CLIs

Settings → Agent CLIs (`/settings/agent-clis`): the agent CLIs LADO can run, their versions,
logins and default models, and of what `lado doctor` checks only what the user can fix
(LAD-157, LAD-160, LAD-163 and LAD-238, openspec changes provider-logins,
provider-login-layers, providers-section-and-start-screens and settings-pages; built in
`web/src/Providers.tsx`, `web/src/CliDefault.tsx`, `web/src/LoginSheet.tsx` and
`web/src/LoginWindow.tsx`). Under the heading: "Changes apply to agents started afterwards."

- **↻** by the heading ("Check the CLIs again"): it turns while the server checks the CLIs
  (titled "Checking the CLIs…"; still under reduced motion), and a press while it turns
  does nothing. The rows are the server's last check (lado.server.provider_check), shown at
  once; the page asks for a fresh check when it opens, on ↻ and when a sheet closes, and
  the server after a save, a logout or a login window's end; while one runs the page
  reads the rows every second and they change in place. LADO's server not answering: its
  line, then "Not checked yet. Press ↻ to try again." A row not read yet (the server's
  first check) shows its name and "checking…" until its CLI answers.
- **What the user can fix**, and nothing else of `lado doctor` (no level, no other line):
  a CLI not installed (its name greyed, "not installed" and its install hint, no state or
  button); none installed (one line over the list: "No agent CLI installed. Install one to
  start a session."); a version other than the tested one ("LADO tested <version>", small,
  in `--warn`, by the version); a sign-in that cannot be checked ("Couldn't check the
  sign-in" with why under it); the agents' environment when the login shell could not be
  read (a last row: "Couldn't read your login shell: <why>. Details: `lado doctor`"). The
  rest stays in `lado doctor` and the System panel.
- **A row per CLI** (`li#<provider name>`, a setting row: its text on the left, its button on
  the right, under them its default model; on a phone the button under the text): its name
  and version (or how to install it); a dot and one state line (the dot on its first line when
  it wraps)
  as the CLI's own status command says it, read by the server in the environment the agents
  of that CLI in a session without a project get, its login taken whole from one layer
  (lado.logins): "Logged in · <how> · <where from>", "Not logged in" (bold, orange, for a
  CLI whose agents need a login there: Claude Code; Codex with OpenAI's model, its
  default), "No login" (the others), or "Couldn't check the sign-in", never shown as not
  logged in. How is the provider's words (Claude Code: "Subscription (Max)", "Subscription
  (token)", "Pay per use (API key)", "Pay per use (Console)"; Codex: "ChatGPT plan",
  "ChatGPT access token", "Pay per use (API key)"); where from is the layer that gives the
  login ("LADO's secret", "outside folder", "login shell", "the process that starts LADO")
  or the CLI's own login file in the provider's words ("Claude Code's login file"; "the
  login keychain" on a Mac; "Codex's login file", which every Codex agent shares), left out
  when neither says (OpenCode, Kilo). Then, while it has no login, the agents that wait for
  it as links to their terminals, "<agent> of <session> waits; it starts once you log in."
  ("… wait; they start once you log in." for more; a logged-in row names none: such an agent
  starts within its window's next look), "Projects with their own login: <ids>" (their sessions use it),
  the provider's note (Codex's login kept only in the system keyring: "Your Codex keeps its
  login in the system keyring, which Codex agents cannot read. Log in here: …"), and one
  button: "Log in…" without a login (primary when its agents need one), "Change login…"
  with one; none for a CLI with no way to log in from the page. No field, path or second
  button.
- **Default model** (`CliDefault.tsx`), under the login of each installed CLI, whatever its
  login: the label (104 px beside the picker, up to 360 px; over it, the picker the row's
  width, in a row narrower than 543 px: a phone, a tablet, a window up to about 915 px) and
  the CLI's picker (Model servers below: the picker, what is read when, a default in
  trouble), its notes under it. Each save of the row that succeeds (a row of the list, the
  value it holds again too, `<CLI>'s settings`, `Other name…` → Use, `Use <CLI>'s settings`
  under a warning) says `✓ Saved` in green right of the field (in a narrow row at the right
  of the label's line), in a slot the row always has (a `role="status"` region, the ✓ hidden
  from screen readers, its room kept so nothing moves or narrows); one for the page
  (`Providers.tsx` keeps which row), it goes with the next save in any row, a refusal, a
  login sheet opened, ↻ or leaving the page, never on a timer. A CLI not installed has no
  picker; with a default its row says `Default model: <name> — cannot run: not installed`
  with `Use <CLI>'s settings`, which clears it and puts the focus on the row's name (its line
  going is the answer: no `✓ Saved`). With no model server saved a line under the
  rows: "Models of your own come from a model server: Model servers" (a link). The page reads
  the model settings when it opens and after its own changes (`useModelSettings`), never
  Model servers' state. A CLI LADO does not know has no row: its models are in Your models.
- **Arrival at a row**: `/settings/agent-clis#<provider name>` (Needs you's "Log in…", New
  session's "Log in first") scrolls that row to the middle once it is read (smoothly unless
  the human asks for less motion) and focuses its login button, else its name; once per
  hash, so a later read of the rows never takes the focus the human moved. An unknown name,
  or a hash that is no name (a broken %-code), leaves the page at its top.
- **The login sheet** (the button): a sheet over the page, the whole screen on a phone,
  with Close. For a CLI whose provider names choices (Claude Code, Codex), its question
  ("How do you pay for Claude?", "How do you pay for Codex?") and a box per choice with a
  radio (Claude: "Subscription — Claude Pro or Max": a token from `claude setup-token` on
  any computer with Claude Code; "Pay per use — API billing": an API key. Codex: "ChatGPT
  plan — Plus, Pro, Business or Enterprise": a one-time sign-in code; "ChatGPT Business or
  Enterprise — access token": a token from ChatGPT's admin console, kept as
  `CODEX_ACCESS_TOKEN`; "Pay per use — OpenAI API key", kept as `OPENAI_API_KEY`), its
  detail, and the current one marked "current". The chosen one has the project page's
  secret field (dots, never shown or returned) and Save, which keeps the value as LADO's
  secret in place of the CLI's other login variable there and closes the sheet; a choice
  that runs one of the CLI's login actions has the action's label as a primary button
  instead ("Get a sign-in code"), which opens the login window in the sheet. "Log out…"
  asks first, naming the CLI's running agents: while the login comes from LADO's secrets
  ("Remove this login from LADO's secrets?") they keep it until they start again, and it is
  removed; while it is the CLI's own file and the CLI has a logout action (Codex: "Log out
  of Codex CLI? … share this login and stop working until you log in again. Your own Codex
  CLI in a terminal is logged out too.") Yes runs the logout in the login window. None for
  a login of another layer. LADO runs no login command of Claude Code: the human brings a
  ready token or key; `claude auth logout` in a terminal removes the login of Claude Code's
  own file. For a CLI that logs in by its own command only (OpenCode, Kilo) the sheet is its
  login window at once, with "Log out of one…" in its head while logged in. Save drops the
  spaces and line breaks around a pasted value. A value the agents could not get (a NUL,
  over 64 KiB) is refused, and so is one the provider says cannot be its login
  (`Provider.login_value_problem`; Claude Code: a subscription token starts with
  `sk-ant-oat01-` and an API key with `sk-ant-api03-`, any version digits, then letters,
  digits, `-` and `_` only; a value of the other kind names the other choice); the
  refusal shows under the choices, quotes no part of the value, and the sheet stays open. LADO's secrets go to
  `<LADO_HOME>/secrets/`, a layer of every agent between the outside folder and a project's.
- **The login window**: "Log in: <CLI>" and Close (which ends the command), the terminal of
  the CLI's command (a tmux session of its own, `lado-login-<provider>`, labelled; one per
  CLI: "Log out of one…" ends the login command and runs the logout one in its place),
  always in control. A link in it, also one wrapped over lines, opens in a new tab (xterm's
  web links addon); under it the action's help line (by default "Open the link, sign in,
  then send what it gives you (a code) from here."), "Text to send" with "Send ⏎" (its
  text and Enter as one input) and the keys ↑ ↓ Enter Esc. When the command ends, the
  sheet closes and the section asks for a check. The windows end with `lado stop --all`
  and the server's start and stop.
- **A login window that shows a code** (an action with `shows_code`: Codex's "Get a
  sign-in code"; openspec change codex-login-code): no terminal, no field and no keys.
  First "Asking <CLI> for a sign-in code…"; once the socket's `prompt` frame comes (the
  link and the code the provider read from the command's output, an https link only),
  step 1 "Open the sign-in page and sign in to ChatGPT" with "Open sign-in page" (a link
  in a new tab) and the address, step 2 "Enter this one-time code there (expires in …)"
  with the code large and "Copy code" (the Clipboard API, else the legacy copy, as over
  http on a phone in the LAN; when both fail the code shows selected with "Press ⌘C /
  Ctrl+C to copy"), the CLI's own lines under them (Codex's warning about codes from
  others), on a computer a QR code of the link ("Or scan it with your phone"; none at a
  phone's width, where the window fills the screen), and the help line ("This window
  closes by itself once you are signed in."). When the command ends with 0 the sheet
  closes as for any window; with another status (the `ended` frame), before the code too,
  the window stays with "<CLI> did not sign you in" (an error notice), "What <CLI> said:" and
  its last line as it wrote it (a quote, no stripe), "Get a new code" (the action again) and
  "Back" (the sheet's choices).
  Without a prompt within 10 s the window shows the CLI's terminal after all, under "LADO
  could not find the link and the code in <CLI>'s output; here is <CLI>'s own window.",
  with the field and the keys.
- **Needs you**: an agent that waits for its CLI's login (`AgentInfo.login_wait`, the
  provider's name) has "Log in…" first, which leads to that CLI's row here; Open terminal
  stays beside it.
- **API**: `GET /api/providers/logins` (`ProvidersPage`: a `ProviderLogins` per provider,
  with the System panel's `ProviderInfo` as `cli`, its `needs_login` (asked in the agents'
  environment), `question`, `choices` (each a `variable` or an `action`), `actions` (each
  with its `help` and `shows_code`), `from_lado`, `logout_file` and `ready` (false: not read yet), `checking` while a check runs, and `environment`, why
  the agents' environment could not be read, "" when it could), answered at once from the
  server's last check and starting none; `POST /api/providers/check` starts a check unless
  one runs (then one more runs once after it) and answers the same; `POST
  /api/providers/{name}/login {action}` and `DELETE …/login` (the window), `WS
  …/login/terminal` (the agents' terminal protocol, control only, with two more frames
  from the server: `{type: "prompt", link, code, expires, lines}` once for an action that
  `shows_code`, again on a reconnect, and `{type: "ended", status, said}` before it closes
  because the command ended); `PUT
  …/variables/{variable}` (keeps it, removes the provider's other login variables from
  LADO's secrets; 400 for a name the provider does not name as its login; a 422 there
  repeats none of its input) and `DELETE …/login-secrets` (Log out). Each action answers
  the provider's row read now, kept for the page (a check's older read does not replace
  it), and all but opening a window start a check. No answer holds a value. `GET /api/providers` stays the System panel's and New session's list; it
  runs the status command of the CLIs whose agents need a login (`login_missing`, whatever
  the CLI's default model; `starts_on_server` when such a CLI still starts on a saved model
  of a server, LAD-255), in the environment the agents of that CLI in `?project=` (404 for an
  unknown one) or in none get.

### Model servers

Settings → Model servers (`/settings/model-servers`): the human's model servers and configured
models, set once under names; each agent CLI's default model is picked in its row on Agent
CLIs, with the same picker (openspec capabilities model-settings-page and settings-pages;
built in `web/src/ModelSettings.tsx`, `web/src/ModelSources.tsx`, `web/src/CliDefault.tsx`,
`web/src/ModelPicker.tsx` and `web/src/useModelSettings.ts` over `lado.server.model_entries`;
until LAD-238 one section Models of the one Settings page, with a card per agent CLI). Both
pages read the entries when they open and after each change of their own; no state outlives a
page. It does what `lado
model-server` and `lado model` do, with their rules: every refusal is the command's, in the
page's words (`Refused.page`, `ProbeError.page`: no command to run, but what to do here,
e.g. `asks for a key (401): enter it in Key`, `The name is taken by the model "<name>"`; the
commands print their lines as before). It says "agent CLI", or "CLI" where room is short.
Using it changes nothing of how sessions start, and it says nothing of sessions using a
default: none does yet.

What answered a server's check (`Found`) names under its Agent CLIs each CLI that has the server's
API and cannot use its type (`ProbeInfo.cli_notes`), as a `field-note warn` with why: Codex CLI on
LM Studio. Under a model of the server's list that CLI's tick is disabled with the
core's why (`ProbeInfo.cannot`); the CLIs a tick can save a model of are `ProbeInfo.clis`.

- **Two blocks**, no tabs, no intro, no frames: **Servers `<n>`** (its count once a server is
  saved; the lead `Any OpenAI-compatible server: LM Studio, Ollama, vLLM, LiteLLM.`), then
  **Your models `<n>`** (the lead `Pick one as a default in Agent CLIs.`, its last words a
  link), shown once a server or a model is saved; with servers and no model `None yet: open a
  server and tick the agent CLIs that run a model.`
- **Nothing moves under the pointer** (`web/src/useScrollAnchor.ts`): when the human acts
  in the section, what they act on keeps its place on the screen whatever grows or shrinks
  above it in the section. The anchor is the focused element in the section, else the one
  last pressed there until a press elsewhere; with neither, nothing is held and the page is
  never scrolled. Its place is its distance from the section's top, so what moves the whole
  section (a section above growing, the human's scroll) is left as it is; after each render
  of the section and each change of its size the scrolling container (`.content` above 900
  px, the window at or under it) goes to the exact place that makes up for what that
  distance gained (the page rounds to whole pixels; the next change starts from the exact
  place, so half pixels do not add up, unless the page stopped at its top or bottom). An
  anchor out of the container's view before a change is not held through it, so what the
  human sees stays: its distance is noted anew. When the anchor leaves the page (× turned into Undo,
  a name's field into the name, a server into its line) the nearest `[data-anchor]` that held
  it (a source's row, or the list of servers for the add form) keeps its place instead; a
  scroll inside the section (a list's own) notes it anew. The browser's own scroll anchoring
  is off in the section and the ones after it (`overflow-anchor: none`), else it would move
  the page a second time; Safari has none. No row leaves the section on a timer. At the very
  end of the page the browser stops the scroll earlier by itself when the page gets shorter:
  what went above the anchor is made up for by that, and the hook scrolls only what is left.
  What went below it (a form closing there) moved the whole section down: the hook scrolls
  that back too, and where the place it needs lies past the page's end it leaves blank room
  under the section (its inline bottom padding) as tall as is missing. Each scroll of the
  container shrinks that room to the part of it in view, so nothing that shows moves;
  scrolled up past it, the page ends at its last block again. Settings → Git servers uses the
  same hook and behaves the same.
- **A CLI's default** (Agent CLIs' rows, `CliDefault.tsx`): the picker's notes stand under it,
  tied to the field by `aria-describedby`: a refusal as an alert, a warning from a background
  read as a status.
- **What is read when**: opening Model servers asks no model server and reads no list; it asks
  LADO's server for a check of the CLIs, as Agent CLIs does (a server just started has read
  none, and a server's model names only the CLIs found installed), and reads their rows while
  it runs; opening Agent
  CLIs reads, in the background, only the lists of CLIs whose default is built-in (a list
  that lost it shows in the row); opening
  a picker reads its CLI's list `fresh` and probes each server of that CLI's models once. So a
  silent server shows only from the picker's opening on, until the page closes or Check again
  finds it well. An older read's late answer changes nothing.
- **The picker** (`ModelPicker.tsx`, the one component any place that picks a model uses): a
  combobox `Default model of <CLI>`, its value `<CLI>'s settings`, a built-in id, or a name,
  id and server's mark; a model whose id is its name ignoring case shows no id, in the field
  (`mp-id`) or its row (`mp-sub`), the field's title and the row's label keeping it. Its list
  lies over the page, `position: fixed` by the field's box and the visual viewport, opening
  upward with fewer than 240 px below and more above, at most 420 px high (60% of the window
  under 600 px); a press outside or a scroll the human starts
  outside the list closes it. Rows in one order, an empty group not shown: `<CLI>'s settings`,
  YOUR MODELS, BUILT-IN (`BUILT-IN · aliases` for aliases only), `Other name…` kept at the
  bottom, only with no full list. Above ten models a search by name, id and server. The footer
  counts, with ↻ unless reading again cannot help (`ModelChoices.read_again`); a list that could
  not be read says why above the rows and has a row `Read again` after the CLI's settings, as a
  read that failed has no foot to reach. A press inside the
  list takes no focus. The active row (the highlight, what Enter picks) is a row, not a place:
  rows that come or go without a new list (`Read again` after a failed request, gone while it
  reads) leave it on its row; while its row is gone it stands on the selected one and comes back
  with the row; a list read anew puts it on the selected row, a search on its first row. A pick
  saves at once, by reference (`PUT /api/model-defaults/{cli}`), the focus back on the field;
  a refusal shows under it and the value stays; a request that never reached LADO
  says so in its own words and blames no model server. YOUR MODELS are the core's once the list
  is read, the page's entries until then. `Other name…` opens a form under the picker with Use
  (Enter too) and Cancel; a typed name is read as `lado model default` reads it, not as a row:
  its check once the typing settles (`POST /api/model-defaults/{cli}/check`) and Use
  (`typed`) both go through `model_settings.check_default`, so another CLI's model is refused
  and the CLI's own saved model becomes a reference. While open the form takes the place of
  the saved name's warning; a row picked closes it. The keyboard: Enter, Space and the arrows open it on
  the selected row, ↑ ↓ Home End move, Enter picks (Space too with no search), Esc closes
  without a pick, first clearing a search. Tab goes on into the foot's link and ↻, and past the last
  closes the list without a pick; Shift+Tab goes back. The search stands from the opening while the
  list's length is not known, so what is typed at once stays; a short list hands the focus back
  to the field. A value the list cannot hold (a model no longer saved, `fieldMark`) has a row of
  its own above the groups.
- **A default in trouble** stays: nothing but the human changes it. A built-in one the list
  lost shows `⚠ no longer listed` with `Use <CLI>'s settings`; one the list cannot check shows
  the core's warning, with `Check again` when reading may help; an external one on a silent
  server or gone from it shows why with `Check again` and `Use <CLI>'s settings` (`⚠ <server>
  does not answer (<why>). Start it or pick another model.`). A CLI not installed has no
  picker (Agent CLIs above). A chip that goes hands the focus to the field. On a CLI whose
  provider says a server's model takes the whole process, the picker and the row say so.
- **Your models**, one table (`role="table"`) of every configured model, by agent CLI in
  LADO's order (a CLI LADO does not know last, under its saved name), then by name ignoring
  case: Name (wrapped, never cut), Model, From (its server, the address and name in the
  title; `⚠ <server>` in `--warn` once its read here found it not answering, the why in the
  title), Agent CLI (`<CLI> · default` for a CLI's default, so × is seen to clear it) and
  **×**. It does not fold. At 900 px and narrower no head row: the name and ×, then
  `<model> · <server> · <CLI>` wrapped whole, the model left out when it is the name ignoring
  case (`mx-model-named`: the line then starts at the server); × 32 px, 44 on a phone. A model's
  mark under its name:
  `⚠ not in list` (its title: `<server> no longer lists <model>: agents on it stop at their
  first turn.`) once its server's list was read here and lacks it.
- **Rename** on the name itself: a button with a frame on hover, titled `Click to rename`;
  a click or Enter turns it into a field of its cell, the name selected; Enter or leaving
  the field renames (`PATCH`), Esc restores and gives the focus back to the name; no Save
  or Cancel. A refusal (a name taken ignoring case, no name), on Enter or on leaving, keeps
  the field with the refusal under it (`aria-invalid`); leaving it then restores the name.
  The model takes its sorted place in the table, the focus on its name after Enter.
- **A request LADO's server did not answer** says `LADO's server does not answer: your request may or may not have reached it.`
  wherever either page shows a refusal (`refusalOf`), and no model server is blamed for it.
- **× and Undo**: × leaves in its row `Removed <name>. Undo`, of the row's height, the
  focus on Undo; Undo (off by `aria-disabled` while it runs, so a refusal leaves the focus on
  it; when it runs out with the focus on it, the focus goes to the table; the page's renders
  meanwhile do not start its time over) saves the model again with its name, CLI, model
  and server (`POST /api/models`, the checks of `lado model add`), the focus then on its
  name, a refusal in the row; the row goes once the reload brought the model back. × on a
  CLI's default asks nothing either (LAD-243): the answer of `DELETE /api/models/{name}` names
  the defaults it cleared (`cleared`, also one another window set), its row then adds `<CLI>
  is back on its settings.` and Undo sets the default again by the id the model got back
  (`PUT /api/model-defaults/{cli}`), a refusal of that second call in the model's row.
  Unticking a model, a default too, removes it at once and leaves under that CLI's tick in the
  open list (`.mx-sub-undo`) the same line, `Removed <name>.` with `<CLI> is back on its
  settings.` for a default, and Undo, the focus staying on the tick (Undo is the next Tab
  stop); Your models shows no Undo for it, as Undo shows only where the human acted. That Undo
  saves the model again under its name, sets the default again, and gives the focus back to
  the tick; a refused default shows in the line. A tick again takes the line away and sets no
  default; closing the list drops it. A model its server no longer lists keeps its row while
  that line shows, its tick then off by `aria-disabled` only (the focus stays; Undo is the
  way back). One state, one line and one `UNDO_MS` serve both places
  (`removedModels.tsx`: `useRemovedModels`, `UndoLine`). After `UNDO_MS` (10 s) only Undo
  goes: `Removed <name>.` stays until the human's next change in the section (a tick, ×, Undo,
  a rename, a model id added, a server added, changed or removed) or the page's next opening.
  A server removed has no Undo and asks first: its key goes with it and LADO keeps no copy.
- **The sources**: Servers lists every saved server, by name at the first showing
  and one added here at the end, where the form was, then **+ Add server**. Each is a row
  between thin lines, without a frame: a chevron in a framed 28 px box that turns when open, its name, whole and wrapped,
  never cut by its badges (its type and `key` when it has one, after the name or on the next
  line), and a second line: `<n> model(s) added` or `no models added`, then its address, cut
  with `…` (the address, not the count) and whole in a tooltip on hover and on keyboard focus
  of the row. The whole row opens a source (Enter and Space too); a server's **✎** (Change) and
  **🗑** (Remove) are icons at its right, its name in their labels, titled `Change` and
  `Remove`. Opening the page reads no source and asks no server; all start closed.
- **A source opened** reads its models now, `reading the models…` meanwhile, by a probe with
  its kept key; **↻** (`Read the models again`) at the right above the list reads
  again. The latest read wins; a source closed meanwhile takes no late answer; no list is
  kept once the source closes. The list's order is set at its read: the models of the
  source's configured models it no longer lists, then those it lists, then the rest; no
  tick changes it (a model configured since by Model id comes last). The list shows at most
  `--list-rows` (9) rows of `--row` (36 px) and scrolls within itself; under it `<n> models`;
  above more than ten a search, `Search <n> models`, and then `<shown> of <n> models`.
- **The ticks**: a server's model is a row that opens, on a click or Enter, under it `Agent CLIs
  that run <model>:` and every agent CLI the probe names, in LADO's order (that of Agent
  CLIs), one under the other whatever their number. One that cannot run it here has its tick
  disabled (on only when a model of it is saved, with `as <name>`: Your models removes it),
  its title muted, and under it why: `cannot use this server: <why>`, the
  core's (`ProbeInfo.cannot`: its provider refuses the server's type, the server has no API of
  the CLI, or that API did not answer in time), or `not installed` for one the server suits
  that is not installed here. Each other one, installed and among `ProbeInfo.clis`, has its
  tick and under its title `as
  <name>` when on, `would be <name>` when off: the name a tick would save, which the core
  gives (`POST /api/models/check` without a name answers `ModelCheck.name`, one request per
  CLI when the model opens; the answers of a list closed meanwhile are dropped, and a line
  stays while the core is asked again). Esc closes it. The row says `in <CLI>, …` in green
  and ends in a framed chevron; a server no installed CLI can use says `No installed CLI
  can use this server.`, and its models still open to the list, none tickable, each saying
  why. A tick is on exactly when a configured
  model has that CLI, model and server; ticking saves one, unticking removes it with its line
  and Undo under the tick (× and Undo above), and a refusal shows in the tick's row. While the page
  stays open it remembers the name of each model it unticked: its row says `would be
  <name>`, and a tick again saves the model under that name, or under its default when the
  name was taken meanwhile; a ticked model is titled `Unticking removes <name>.`. Several
  models of one tick: on and disabled, titled `<names>: remove them in Your models`.
  Default names (the core's `model_settings.default_name`): the model as the server gives it,
  whole (`qwen/qwen3-coder`), as its server and CLI show beside it everywhere; a name taken
  ignoring case gets ` · <CLI>` when another CLI's model holds it, ` · <server>` when the same
  CLI's does, then ` · <server> · <CLI>`, then ` (2)`, ` (3)`, each cut to 64 characters before
  its suffix. No saved model is renamed.
- **Embeddings and gone models**: a model the server types as embeddings is not listed;
  `<n> embeddings model(s) hidden: agents cannot run on it (them).` under the list. A
  configured model whose model the read list lacks shows first, ticked, `no longer listed`,
  and stays saved; unticking it removes it from the list too; its other ticks are off (the
  add would be refused). A server with no list says `⚠ no list of models: <why>`, one whose
  APIs cannot be told `⚠ APIs: cannot be told: <why>`, here and in the forms Add server and
  Change; an API that did not answer in time is such a why, and a probe with one is not kept, so
  the next check asks the server. A server that does not answer, asks
  for its key or refuses it shows the probe's line as a warning with its hint under it (the
  container's `host.docker.internal` one included), without the address the row shows
  (`⚠ Does not answer (connection refused)`), then `Its models stay saved; agents on them stop
  at their first turn until it answers.` (`Its model stays saved; agents on it …` for one).
- **Model id** ends an open server only when it gives no list, with an **Agent CLI** choice,
  a `.field` select of the launch window's look. The check `lado model add`
  would make shows under it once the typing settles (`MODEL_DEBOUNCE`); Add saves the model
  with its default name, off while refused.
- **+ Add server** opens, in its place at the end of Servers, a form: Name (focused),
  Address and Key (`optional`, or `required by this server` once the check says it asks for
  one; the project page's dots field, drawn in its font of dots (`LadoSecretDots`, as New
  key), never a password field; under it `Only LADO reads it; never shown again.`). Once the typing settles (`MODEL_DEBOUNCE`) it
  checks without a key (`POST /api/model-servers/check`): a name refused or taken under
  Name, else `free`; under Address `checking <address> …`, then the probe's refusal, or,
  for a server that asks for a key, that line as a warning, and `same address as model
  server "<name>"` for each saved server there; a server that answered shows a panel under
  Address (green, `--done`): `✓ <type> answers at <address>` (the address that answered,
  `ProbeInfo.address`), `Models <n>` with the hidden embeddings' line, `Agent CLIs
  <titles>` (in LADO's order of the agent CLIs, as everywhere on the page and in `lado
  model-server`). The plain-http warning shows under Key while a key is typed for an address it
  would cross unencrypted. An older check's answer is dropped. A key goes only with **Check
  key** (shown while the server asks for a key and one is typed; its refusal under Key, its
  panel under Address; the key stays in its field for Add) or **Add server**, which is on
  only for a free name and a server that answered, or asks for a key with one typed; it
  probes and saves as `lado model-server add` does (`checking the server…` meanwhile, each
  request no longer than the command's). The buttons: Check key, Add server, Cancel. The
  new server takes the form's place, open, the focus on its row, with `✓ Saved model server
  "<name>".`, its warnings and same-address notes, and `Open a model to tick the agent CLIs
  that run it.` above its list; these lines go with the human's next change on the page
  (as a model's `Removed <name>.` line does) or once another server is added, changed or
  removed. Add's refusal shows under the field it names (one of no field under the buttons)
  until that field is edited; the form keeps all but the key.
- **A server's panels**, one at a time: its list, **Change** or **Remove**; opening one
  closes the others. Change, under the row: Address, filled, and New key, empty (`empty
  keeps the key`); once the address or a key is typed, the form's check with `replace`
  (the server's own name not taken, no same-address note of itself, the kept key sent
  while New key is empty, as Save sends it) says under Address
  `✓ <type> answers · <n> models` or its refusal, and under New key the plain-http warning
  of a typed or kept key; `Its <n> models keep their names and move with it.` when it has
  models; Save (and Enter in New key) is off while the check runs or the address does not
  answer, and its refusal (any but one of the key, which shows under New key) takes the
  check line's place under Address until the address changes, Save staying on unless the
  refusal is the address's; Save
  replaces the server as `lado model-server add <name> <address> [--key]
  --replace` does, then its list opens with the save's probe; a failed probe changes
  nothing. Remove asks under the row (`role=alertdialog`, the focus on Cancel): `Remove
  <name>?`, or `Remove <name> and its <n> models: <names>?`, then `Its key is deleted too.`
  only when it has a key, then `This cannot be undone.`, with **Remove server**, or
  **Remove server and <n> models**; only that removes them, as `lado model-server remove
  <name> --with-models`, and only the models it named: when the server has others by then
  (the CLI added one), nothing is removed, the refusal shows and it asks again with the
  entries read anew. The row then says `Removed <name> and its <n> models.` in its place.
- **The key** lives only in its field: emptied once Add server or Save is done or refused
  for anything but the key, on Cancel and when the form closes; Check key leaves it there,
  and a refusal of the key too, under it, with Add server or Save off until the key is
  edited or erased; never in the page's state, an address or the browser's storage.
- **Looks**: the fields and notes are the launch window's (an ok note in `--action`); green
  (`--done`) only for the found panel, `Saved model server …`, a server model's `in
  <CLI>, …` and a default's `✓ Saved` on Agent CLIs. No colour of its own.
- **Narrower than 600 px**: the forms' fields one under the other; a model's row in two
  lines (its name, then model, from and CLI, each whole and wrapped) with × at the right, no
  head row; a question's buttons, Add server and a model's name 44 px high; on Agent CLIs
  `Default model` over its field, the field without the id; a source's model the whole width, its marks (`no longer listed`, `in
  <CLI>`, `as`/`would be`) on lines of their own under it; a
  source's icons at the right of its name's line and a server's address wrapped
  whole (no tooltip); ✎, 🗑, ↻, × and Undo at least 44 by 44 px and a list's row 44 px; a
  server's list of up to 20 models not bounded (no scroll within a scroll on touch); the
  CLIs under a server's model without indent. No page scrolls sideways. At every width a
  picked model's name stays whole: its id gives way first, then the server's mark down to its
  icon (the value's parts are the field's flex items, shrinking by weight; `default` does not
  shrink); only a name longer than the whole field is cut, whole in its title.
- **API** (`lado.server.model_entries` over `lado.model_settings`, under the token, no
  change-feed event): `GET /api/model-settings` (`ModelSettings`: the models, the saved
  servers and the `defaults`, asking none; no `lado.db` made), `GET
  /api/providers/{name}/model-choices?model=&fresh=` (`ModelChoices`: what the CLI can run, and
  the check of a built-in `model`; no `lado.db` made), `PUT /api/model-defaults/{cli}`
  (`ModelDefaultSet {external, builtin, typed}`, exactly one → `ModelDefaultSaved {settings,
  check}`), `POST /api/model-defaults/{cli}/check` (`{name}` → `ModelCheck`, saving nothing),
  `DELETE /api/model-defaults/{cli}` (→ `ModelSettings`), `POST /api/model-servers` (`ModelServerAdd
  {name, address, key, replace}` → `ModelServerAdded {server, probe, notes, warnings}`),
  `POST /api/model-servers/check` (`ModelServerCheck {name, address, key, key_typed,
  replace}` → `ServerCheck {probe, refusals, warnings, notes}`: the form's check, saving
  nothing, the address probed as the command probes it, with `key` only after Check key;
  with `replace` the name must be a saved server's, whose kept key is sent when no key is
  typed (`key_typed` false), never in the answer; no `lado.db` made), `POST
  /api/model-servers/{name}/probe` (`ProbeInfo {kind, address, models, models_why,
  embeddings, apis_why, clis}`, probed now with the kept key), `DELETE
  /api/model-servers/{name}?with_models=&confirmed=` (→ `ModelSettings`; refused unless the
  server's models are the confirmed ones), `POST /api/models/check` (`ModelAdd {name, cli,
  model, server}` → `ModelCheck {kind, text, field, name}`, a refusal of kind refused with
  its `field`; `name` the name a save would take, the given one or the default, empty for a
  refusal; a server's probe kept a minute for this check only), `POST /api/models` (→
  `ModelAdded`; `name` null for the default name), `PATCH /api/models/{name}` (`{name}`)
  and `DELETE /api/models/{name}` (→ `ModelRemoved`: the settings and `cleared`, the CLIs whose
  default went). A name in a path is encoded whole (a
  `/` in it included). A refusal is a 400 whose `detail` is `EntryRefused {message, hint,
  field, warnings}`, its field set by the core where it refuses. The key enters only in the
  body of `POST /api/model-servers` and `POST /api/model-servers/check` (routes of
  `SECRET_ROUTE`: a 422 there repeats none of its input) and is in no answer, log, journal
  or file but its own.

### Git servers (decided 2026-11-17, LAD-293, mockups `ui-design/lad-292-v2` and `mockup-check-cases.html`)

Settings → Git servers (`/settings/git-servers`, `GitServers.tsx`; openspec capability
git-servers-page): the human's GitLab, github.com and GitHub Enterprise servers, as `lado
git-server` keeps them (docs/cli.md), on Model servers' rows, with no colour of its own.
github.com is a row like any other (LAD-299, mockup `mockup-github-server.html`), sorted with
the others, with any server's panel; the page shows nothing of its own for it: no "not signed
in", no line about the GitHub login outside LADO (`lado doctor` says it; LAD-340: LADO never
takes that login over). Without an entry it is not listed; `+ Add server` adds it,
the check without the token asking `https://api.github.com/user` (`GitHub answers.`, Token's
link `https://github.com/settings/tokens` with the scope repo). On screen only values,
states, one-line results and actions; every why and what happens later stands behind an
info button (`InfoTip`, `TIPS` in `GitServers.tsx`), never the only way to act. A tip stands
beside its heading or label, not in it (`div.mx-h` holds the `h3` and its tip; a field's
`div.field-head` its label and tip, so a press on the tip never focuses the field), is named
`About <what it explains>`, and on a phone `.field-head` is 44 px high so the tip's hit area
ends above the field. Token's tip opens above its button (`place="above"`), so the token page
link under the field stays visible and pressable.

- **Commit author** (LAD-312, design flow `ui-design/lad-312-ui`), the page's first block,
  above Servers: `Commit author` with its tip (agents sign each commit, a saved step of their
  work, with a name and an email; LADO's author signs in every project, unless the project or
  the repository's git server has its own; a change reaches agents started after it) and one
  row, **LADO's author**: `<name> <<email>>` with `Edit` and `Remove` (`Edit|Remove LADO's
  author`) when set; else git's own author outside any repository with `· from git on this
  computer` and a quiet `Set author` (`Set LADO's author`); else `⚠ Nobody: agents cannot
  commit` with `Set author` as the page's main button. The form, its refusals and the lines are
  a server's author's (below), through `PUT`/`DELETE /api/git-author`; `Remove` falls back at
  once to the author in effect, with Undo (`Undo the removal of LADO's author`). When the
  agents' environment holds any of `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`,
  `GIT_COMMITTER_EMAIL` (`author_variables`, names only), a warning stays under the row: `⚠ The
  agents' environment sets <A and B>: these sign their commits instead of any author here.` ⓘ
  `About the environment variables`. `?author` opens its form once the list is read, Name
  focused, and is dropped from the address bar; saved from there, the line reads `✓ Author
  saved. Go back to the New session tab: it checks again by itself.`
- **The list**: `Servers <n>` with its tip (your GitLab, gitlab.com, GitHub or GitHub
  Enterprise: agents clone and push there, and run gh, with the token; running agents get a
  change after they restart), then a row per server by host, as `lado git-server
  list` lists them, or `No git servers yet.` (`mx-empty`); opening the page asks no server and
  makes no `lado.db`. Then `+ Add server`. A row's head is one button named by the address that
  opens and closes its panel: the address whole (wrapped, never cut), its kind as a `badge`,
  `plain http` (`badge-warn`) for an http address; while closed (described by them) its second
  line, the first of `✕ check failed: <reason>` (`bad`, a failed Check of this visit: token
  refused, a scope missing, certificate not trusted, certificate changed, certificate not for
  this host, certificate expired, redirect, another kind, neither GitHub nor GitLab), `⚠ check:
  no answer`, `⚠ token missing`, `⚠ certificate expired` (its saved certificate), `⚠ not
  checked` (`warn`), `signed in as <login>`, and `commits as <name> <<email>>` when an author
  is set. An open row hides those
  lines (`.mx-open .mx-l2`): its panel says the same just below.
- **The panel** (`gx-body`, rows text | buttons, a panel narrower than 460 px puts a row's
  buttons under its text): Sign-in (tip; `Signed in as <login>`, `⚠ Not checked` or `⚠ Token
  missing`; `Check` and `Replace token`, or `Replace token` alone as the main button when the
  token file is missing), Commit author (tip; `<name> <<email>>` with `Edit` and `Remove`; a
  server without one shows a minor line instead, no buttons column: `Commit author: <the author
  in effect there> (LADO's)` or `(from git on this computer)`, or `none yet`, then `·` and the
  link-button **Set one for this server** (`Set a commit author for <address>`, pressed while
  its form is open) and its tip: commits to repositories on this server can be signed by
  another author than LADO's, e.g. your work account; most people need none), Certificate only when one is trusted (tip: the
  authority you trusted for this server, trusted for it only; `<name> · valid until <date>` or
  `⚠ <name> · expired on <date>`, with `Remove <the certificate of <address>>`), and at its foot
  `Remove server`. One `Replace token`
  per panel: a line about a refused or short token (a check's, a save's warning) has no button
  of its own and makes Sign-in's `Replace token` the main one while it shows. Each button's
  accessible name carries the address (`Check <address>`, `Replace the token of <address>`,
  `Set|Edit|Remove the commit author of <address>`, `Remove <address>`); a form-opener whose form
  is open is pressed (`aria-pressed`). One form at a time on the page.
- **Check** asks `POST /api/git-servers/{host}/check`, the button off and `Checking…` under
  Sign-in meanwhile, then one line there (`gx-result`, `role=status` when it works, `alert`
  otherwise), the server's sentence with its way out at its end: `Works: signed in as <login>,
  may clone and push.` (`Works: <Kind>, signed in as <login>.` for one saved without a check,
  whose row then shows the login; `…; the token's rights are not checked.`; a GitLab token that
  works for git without `api` ends its `Works:` line with `; glab cannot open merge requests: the
  token lacks api.`), `<Kind> refused the
  token: it expired or was revoked.`, `The token lacks <scopes>.` ⓘ `About the missing scope`
  (both with Sign-in's `Replace token` as the main button), `⚠ No answer in 5 seconds.` (`⚠ No answer: <why>.`) ⓘ `About
  no answer` [Check again], the trust question (below), `The server's certificate is not
  issued for <host>: trusting it would not help. Ask the server's administrator.`, `… names its
  host only in the old Common Name field, which LADO refuses: ask the server's administrator to
  reissue it.`, `… expired on <date>: ask the server's administrator to renew it.` (no button),
  `It redirects to <target>: add that address instead.`, `It answers as <Kind>,
  not <saved Kind>: remove it and add it again.`, `It answers as neither GitHub nor GitLab.`.
  A `Works:` line has no `✓` (`gx-result ok works`): it says so in words; the other ok lines of
  the page keep theirs. The focus stays on Check. Nothing of a check is kept but a passing
  check's login.
- **Trust this server?** (LAD-301, mockup `mockup-certificate.html`): a check whose server's
  certificate is not trusted shows under Sign-in the trust card (`TrustCard`, `gx-trust`,
  `role=alert`, on `warn` ground) instead of a line: `⚠ The server's certificate is not
  trusted.` ⓘ `About the certificate` (signed by an authority LADO's computer does not know,
  often the company's own; trusted, it is trusted for this server only, nothing else on the
  computer changes), then `Signed by <subject> · <issuer>` (`Certificate <host> · signed by
  itself` for the server's own, `… · signed by <issuer>` when the server sends its own
  certificate alone, both with the renewal line), `Valid <from> to <until>`, `SHA-256 <fingerprint>` (mono,
  wrapped by character), a line (`Trust it only if you expected this authority. In a company
  network your IT department can confirm the fingerprint.`; for the server's own certificate
  that LADO asks again when it is renewed; for an intermediate that the server sends no root),
  and `Trust this server` (main) and `Don't trust`. Trust sends the offered PEM to `PUT
  …/certificate`, which saves it and checks again: `Certificate trusted. <the check's line>`,
  the Certificate row shown, the focus on Check. Don't trust saves and remembers nothing: `Not
  trusted: LADO and agents cannot clone or push here over https.` [Check again], the focus on
  Check again, the closed row `✕ check failed: certificate not trusted`; the next check asks
  again. A saved certificate that no longer fits asks louder (`gx-trust changed`: danger ground,
  2 px border): `⚠ The server's certificate has changed since you trusted it.` ⓘ, `Before
  <name> · <first 8 bytes of its fingerprint>…`, `Now <subject> · <issuer>`, `Valid`, `SHA-256`,
  bold `If your IT department did not announce a new certificate, do not trust it:` `someone may
  be between LADO and the server.`, `Trust the new certificate` (`.danger`) and `Keep the old
  one`, which changes nothing (`The saved certificate does not fit the server: LADO and agents
  cannot clone or push here over https.` [Check again]). There is no file upload: a file from
  IT goes in by `lado git-server certificate`.
- **Certificate** row: `Remove` removes it at once (`DELETE …/certificate`): `✓ Certificate
  removed.` [Undo], the value `None` while that line shows, the focus on Undo; Undo sends the
  removed PEM back through `PUT …/certificate` (an expired one too) and says `✓ Certificate
  saved.`, the focus on Remove. Both are off while their request runs. A removal that found no
  certificate (gone by the command meanwhile) has no Undo.
- **Replace token** opens a form under Sign-in (`gx-form`): New token (the secret field,
  focused), `Make one on its token page with the <scopes>.`, `Save token` (`Checking the
  token…`) and Cancel; Esc cancels, the focus back on Replace token. It posts the saved address
  and the token to `POST /api/git-servers`. Done: `✓ Token replaced: signed in as <login>.`
  (`…; glab cannot open merge requests: the token lacks api.` when the answer's `tool_cannot`
  says so),
  plus `⚠ Before, it was <old>.` ⓘ `About the other user` when the login changed, or `⚠ The token
  lacks <scopes>: agents can clone but not push.` for a token without a right (Sign-in's Replace
  token the main button); the focus on Replace token. A refused token: `<Kind> refused this token: copy it whole or make
  a new one.` under the field, the token kept, Save off until it is edited. A server that does
  not answer: `⚠ No answer in 5 seconds: save it without a check, as <Kind>.` and `Save without a
  check`, which saves it under the saved kind (`✓ Saved without a check as <Kind>.`, the row
  then `⚠ not checked`).
- **Commit author**: `Set one for this server` or `Edit` opens a form under its row
  (`AuthorForm`, shared with LADO's author and a project's): Name (`autocomplete=name`) and
  Email (`type=email`, `autocomplete=email`) (the saved author, else empty; Name focused),
  `Save author` and Cancel; Esc cancels. A refusal under its field sets it `aria-invalid`,
  describes it and takes the focus, the values kept. It sets the
  author as `lado git-server author` does; a refusal shows under Name or Email (one of no field
  under the buttons). Done: `✓ Author saved.`, the focus on Edit. `Remove` clears it at once:
  `✓ Author removed.` [Undo], the focus on Undo; Undo sets the same name and email again
  through `PUT …/author` and says `✓ Author saved.`, the focus on Edit. `Remove` and `Undo` are
  off while their request runs, and so are `Edit` and `Set author`; Undo's line stays
  meanwhile.
- **Remove server** asks in the panel's foot (`mx-confirm`, `role=alertdialog`, the focus on
  Cancel, Esc cancels): `Remove <address>?` / `Its token, commit author and certificate go too.
  This cannot be undone.`, `Remove server` and Cancel. Done: `Removed <address>.` in the row's place (with
  the removal's warning under it when a folder stayed), the focus on `+ Add server`.
- **Add server** opens a form under the list: Address ⓘ (empty with the placeholder
  `github.com or gitlab.example.com`, whichever servers are saved; the address of a failure's
  way out when opened by `Add git server ↗`; focused), Kind ⓘ only when needed, Token ⓘ (the
  secret field). Once the typing settles (`MODEL_DEBOUNCE`) the form asks `POST
  /api/git-servers/check` (`Checking…`): the server is asked with no token, and under Address
  come the refusals of the address (github.com on another port or under a path, a host held
  by another server, a redirect; git older than 2.31 under the buttons),
  `⚠ Plain http://: the token travels unencrypted.` ⓘ, `<Kind> answers.` (a hint only: it
  chooses Token's link `Make one on its token page with the <scopes>.`), or `Already saved.`
  [Replace its token] with Add off; Replace its token closes the form and opens that server's
  Replace token, the focus in New token. A server that does not answer, or answers as neither
  kind or both, shows `⚠ No answer in 5 seconds. Choose its kind to save it without a check.`
  and the kind as segments, none chosen; the button is then `Add without a check`, off until one
  is chosen. A certificate not trusted shows the trust card under Address, Add off meanwhile:
  Trust keeps its PEM in the form and checks the address again trusting it alone (`<Kind>
  answers.` and `Certificate: <name> · valid until <date>, trusted for this server.`, the focus
  in Token), and Add saves it with the server; Don't trust shows `⚠ Not trusted, so LADO cannot
  ask the server. Choose its kind to save it without a check.` and the kind. Editing the address
  drops either. Add sends `{address, token, kind, certificate}` (`Checking the token…`); a server that answered
  the address check and not Add (`choose_kind` in the refusal) shows `⚠ It stopped answering
  when you pressed Add.` [Try again] and the kind, the token kept. A refusal shows under its
  field in the page's words (`<Kind> refused this token: copy it whole or make a new one.` under
  Token, kept, Add off until edited); the token is emptied when Add is done or refused for
  another field, on Cancel and when the form closes. Done: the form closes, the new row stands
  open where it was, the focus on its head, its panel starting with `✓ Saved: <Kind>, signed in
  as <login>.` (`…; glab cannot open merge requests: the token lacks api.` when the answer's
  `tool_cannot` says so; `✓ Saved without a check as <Kind>.`; `⚠ The token lacks <scopes>: agents can
  clone but not push.` for a token without a right, Sign-in's Replace token the main button).
  Cancel or Esc gives the focus back to `+ Add server`.
- **Opened from a clone's note**: `?check=<host>` opens that saved server's panel and checks it
  as Check does; `?add=<address>` opens Add with that address, checked as typed, the focus in
  Token; `?author` (the note of a missing author) opens LADO's author form. Read once the list is read, then dropped from the address bar (`replace`), so a reload
  does neither again; a host no server is saved for opens nothing.
- **One result at a time**: the page shows at most one result line (a save, a check, a
  removal, an author line with Undo), kept as page state with its server and place; any next
  action removes it, opening or closing a row does not (Cancel and Esc count). Each action has a
  number: an answer that comes after a later action (a check, a save, a removal) keeps the list
  true and closes its own form when that form is still open, touching no result line, other
  form or focus. Each server shows its own `Checking…`, its
  Check off while its check runs. A check of a server removed elsewhere (404) leaves its line
  in the row's place. Nothing under the pointer moves (`useScrollAnchor`).
- **API** (`lado.server.git_entries` over `lado.git_servers`, under the token, no change-feed
  event): `GET /api/git-servers` (`GitServers {servers: GitServerInfo {address, host, kind,
  kind_title, login, has_token, author_name, author_email, certificate: {name, not_after,
  expired} | null}, kinds: GitKindInfo {name, title, token_path, scopes}, author, git_author:
  AuthorInfo {name, email} | null, author_variables}`, asking none; no `lado.db` made),
  `PUT /api/git-author` (`{name, email}`) and `DELETE /api/git-author`, both → `GitAuthorDone
  {author, git_author, line}` (LADO's author; not under `/api/git-servers/`, whose removal's
  `{host:path}` would take it), `POST /api/git-servers/check` (`{address, certificate?}` → `GitServerCheck
  {address, hint, token_page, scopes, choose_kind, unchecked, saved, refusals, warnings,
  certificate_offer, certificate_before}`, saving nothing, sending no token), `POST
  /api/git-servers` (`GitServerAdd {address, token, kind, certificate?}` → `GitServerAdded
  {server, line, replaced, warnings, warning, missing_scopes}`: `warning` the page's line for a
  token without a right), `POST /api/git-servers/{host}/check` (→ `GitServerChecked {outcome,
  kind, login, missing_scopes, rights_checked, was_checked, message, hint, server,
  certificate_offer, certificate_before}`: `message` the page's line, `hint` its tip, `server`
  as saved after it, the offer a `CertificateOffer {subject, issuer, valid_from, valid_until,
  sha256, own, intermediate, leaf, pem}`; a 404 for no such server, a 422 for a missing token file),
  `PUT /api/git-servers/{host}/certificate` (`{pem}`, checked as a certificate file but an
  expired one taken, as Undo puts back what Remove took → the check's `GitServerChecked`)
  and `DELETE /api/git-servers/{host}/certificate` (→ `GitServerCertificateRemoved {server,
  pem}`, the PEM for Undo, null when there was none),
  `PUT /api/git-servers/{host}/author` (`GitServerAuthor {name, email}`) and `DELETE
  /api/git-servers/{host}/author`, both → `GitServerAuthorDone {server, line}`, and `DELETE
  /api/git-servers/{host}` (→ `GitServerRemoved`, the servers left and `warning` when a folder
  stayed). A refusal is a 400 whose `detail` is a `GitEntryRefused` (an `EntryRefused` with
  `choose_kind`). The token enters only in the body of `POST /api/git-servers` (a route of
  `SECRET_ROUTE`) and is in no answer, log, journal or file but its own; a check reads the
  token file.

### Activity

A session's tab: the chat with the human (The human in the session, above), flow
transitions as they happen, agent-to-agent messages behind the choice Messages between
agents; on a phone the team as chips (above it, in the head: Session head);
the selected agent's terminal on the right. Built (Layout task); the notes of each step
are in Flows. Above a phone no gap and no row stand between the tabs and the feed: at 1440×900
it starts at y = 88 and is 742 px high, whatever the agents, the runs and the terminals
(LAD-197; the targets 90 and 744 of LAD-189 are replaced).

### Agents

A session's tab: its agents and what each does (decided with the human 2026-10-04, task
feature/agents-tab; built in `web/src/Agents.tsx`). The human sees each agent and acts on
it here instead of `lado ls`, `list_agents` and `lado finish`.

- **API**: `AgentInfo` (REST and the feed) carries `branch` and `worktree` (a worker's;
  none for the supervisor), `spawned_at` (its latest `spawned` event) and `since` (when it
  got its status: `state.agent_times`, the same rule, `STATUS_EVENTS`, as `lado ls`).
  `GET …/agents/{agent}/details` (`AgentDetails`): the whole task and `work`, where its
  work stands in git now (`runtime.work_state`: branch, base, ahead, behind, uncommitted
  paths, last commit), or `work_problem` when git cannot tell; both none for an agent
  without a branch (the supervisor). Not in the feed: git is asked on each request.
  `GET …/agents/{agent}/finish-preview` (`runtime.finish_preview`: whether the
  worktree goes, why the finish is refused, the work) and `POST …/agents/{agent}/finish
  {discard}` (`runtime.finish_worker`, under `Guard.changes`; a refusal is 400 with the
  core's reason). Finish and the UI's dialog go by the same preview: the UI has no rules
  of its own about runs. The Finish acts for the session in both modes
  (`runtime.acting_for_session`): its git runs on the session's agents' environment,
  resolved from its record (a login shell, up to 10 s), and its window closes on the
  session's tmux socket; a session started by an earlier LADO is refused with "restart it:
  lado stop <name>, then lado start", and so is a finish while another finish of the same
  worker runs (the supervisor's, or `lado finish`): "finish_worker of <worker> is still
  running; check list_agents". The preview and the details stay on the server's own
  environment.
- **The list** (left): the supervisor first, then the live agents by spawn; a
  row: status dot, name, `status · since` by the popup's words (`STATUS_WORDS`, also on its
  page, in the update's list of what to restart and in the accessible names of a terminal's
  tab and a phone's chip; LAD-218), and the run with its state, or the first line
  of the task; an agent in `waiting` is orange with the first line of why, an agent in
  `stopped` whose process ended by itself shows the first line of why it stopped
  (`AgentInfo.status_reason`, `runtime.status_reason`: its `ended` event). Only live
  agents: what an ended worker did is in Flows (step notes and who reported them),
  Activity (messages filtered by agent) and `lado log`. The tab is **Agents · N**, N the
  live agents. A List and page (Structure): the search finds an agent by name, role, task
  and run. On a narrow page
  the facts' names stand above their values and Write takes the page's width.
- **An agent's page**: the head (name; `role · provider · model`, the model's name or
  `CLI default model` while its CLI has named none; status and for how long, as
  `waits for you · 6 min · spawned 16:02`, when it was spawned, for which run and step with the visit, from the run in the store), Open
  terminal, **Write to <agent>** (the Activity composer with `to` fixed; the supervisor
  gets a one-line copy from LADO of what the human writes to another agent, docs/design/agents.md) and **Finish…** (not for the supervisor); why it waits, or why it
  stopped ("Stopped: <reason>", its way out is Finish…); **Model** and **Effort** first
  among the facts (LAD-169, option A of its mockup): the name in code type, then, muted,
  ` · ` and where it came from in the API's words (`AgentInfo.model`/`effort`, `ModelInfo.words`
  from `state.source_words`: `CLI default`, `your Codex config, profile work`), or only
  the muted words while there is no name; a configured model's Model reads `<name> · <model> ·
  server <server>, <address> · <words>`, without `<model> · ` when it is the name ignoring
  case; the feed updates them when the CLI names its model (docs/design/agents.md); Branch,
  Work (asked when the page opens, when the agent leaves busy, to any status, the moment a
  turn's commits exist, and with Refresh; no comparison with `idle` alone, which would miss
  `background`, `web/src/status.test.ts`; feature/background-status; "as of"
  its time; no polling), Worktree, Task (first lines, Show more); its latest 10 messages
  from and to it, only in its lifetime (a name is used again: one request,
  `agent=<name>&since=<spawned_at>&limit=10`; the server and the feed's rule filter, the
  page does not), and
  **All in Activity**, which chooses `All` in Messages between agents.
- **Finish…** asks in a dialog with what the preview says: the branch and worktree go,
  or, for a worker of a run that keeps its worktree, only its window closes. A refusal
  shows its reason and **Discard work…**, which asks again with what is lost (commits not
  in the base, uncommitted files) and a red **Discard and finish**.
- An agent that is not live: "Agent <name> not found".
- `/sessions/<name>/agents` opens the supervisor in a wide column, the list in a narrow
  one. A stopped session has no agents (`lado stop` forgets them): its tab says "Session
  stopped: no agents" and nothing else.
- In Flows, who acts in a run's head and who reported a step link to the agent's page
  while the agent lives.
- Not in it (later): spawning a worker from the UI, changing an agent's model or mode,
  polling git.

### Flows

A session's tab: its flow runs, their state, who acts and the notes of each step (decided
with the human 2026-10-04, task feature/flows-tab; built in `web/src/Flows.tsx`). The human
follows a run and answers its gate here instead of `lado ls`, `lado log` and `flow_status`.

- **A step is a note.** Each transition (`flow_advance`, a gate's answer, `lado
  flow-set`) writes exactly one note in its own transaction (`state.update_run`); from
  schema 15 the note also keeps who reported it (`actor`), the `outcome` and the state it
  leads to (`target`): the record of the step, one source of truth, to which artifacts
  can later be attached. A flow-set has no outcome (actor `human`); a loop limit's answer
  is an `override` with the outcome `continue`. When a loop limit kept the run out of
  `target`, the run waits before it at a loop gate, and the next note is that gate's
  answer. Notes from before schema 15 have these fields empty and show their state and
  summary only. A run's start, end and cancel are its events (`flow_start`, `flow_end`,
  `flow_cancel`), shown with their `detail` as the core wrote it.
- **API**: `GET /api/sessions/{name}/runs` (`RunInfo`, newest first: state, status,
  reason, `acting` from `runs.acting`, visits, the open gate's id, worktree, branch,
  language, `since` and, for a closed run, `ended_at`, both its latest event, and `states`,
  the flow's states in the order of the run's snapshot, `FlowStateInfo`) and
  `GET /api/sessions/{name}/notes` (`NoteInfo`, every note of the session, oldest first,
  with run, kind, actor, outcome, target). The feed's `runs` and `notes` changes carry
  these items. Who acts in an open run depends on the session's agents, and the agent
  that was a run's worker may be deleted already: so any change of a session's agents
  also updates every open run of it (`feed.ALSO`).
- **The redesign** (decided with the human 2026-10-05, task feature/flows-tab-redesign;
  mockup https://claude.ai/artifact/5G2wDV6kx6uyWNZTbyHo4S, version 2, variant "Feed"):
  all runs always seen in two groups, and a run's page that shows first where the run is
  and what it waits for, its history behind one line per event.
- **The overview** (decided with the human 2026-10-07, task feature/flows-list-states;
  mockup `.lado/mockups/flows-list-states/overview.html`): the human sees where each
  active run stands without opening it. A flow's states do not fit a 240–300 px list, so
  the tab is no List and page any more: `/sessions/<name>/flows` shows the overview across
  the whole column at any width, never redirected to a run, in a region that scrolls by
  itself (the window does not). Two groups, each folded and opened by its heading
  (`GroupHead` with `fold`), remembered in the browser (`lado.flowsGroups`, `{ active,
  history }`, each `open` or `folded`; `prefs.storedGroups`, the one rule of every list's
  groups: a value not one of the two is the default), Active open and History folded by
  default:
  - **Active** (green, `done`, as the session list's Running), the runs that wait for the
    human first, then the active ones ("No active runs" when there is none), each a card,
    a link to its page: the name (mono), "Waits for you" only when it waits (the card
    orange), on the right flow · kit · `started <time>`; the first line of its task
    (LAD-198: 13 px `--muted`, on an orange card too, LAD-224; cut with "…", none when
    blank; when the card hides part of the task, a cut line or later lines, hovering it or
    the keyboard's focus shows the task in a tooltip with its line breaks, at most 12 lines
    and 600 characters, then "…" and "The rest is on the run's page"; measured then, as it
    depends on the card's width); the line of what goes on now
    (state · `→ <who acts>` or `gate #N` or its reason · how long); then its flow's states,
    the run head's chips (the same component, `States`), or "Flow cannot be read: …" for a
    run with a `problem`.
  - **History** (neutral), ended and cancelled runs by when they ended, the latest first,
    under their day, the first 10 and then Show N more ("No ended runs yet"): a compact
    row, the name, the task's first line and tooltip as on a card, its status and time; no
    states.
  A session with no run, while the search is empty, shows in their place "No flow runs yet"
  and a line from the session's about (`SessionKitInfo.flows`, read once; `flowsLine`):
  "Runs appear when the supervisor starts a flow of the session's kits: sdlc: task, epic;
  builder: kit.", naming each kit with flows; "This session's kits have no flows, so no
  runs will appear here." only when every kit loads and none has one; otherwise, or until
  the kits are read, the first sentence without its list.
  The tab is **Flows · N**, N the open runs (none: Flows).
- **The search** of the overview is in the session's tab bar, not above the list: a
  magnifier at its right end, shown when the tab has an entry in `FINDS` (Sessions.tsx;
  now only Flows, `Find a run`) and the address names no item. A click or `/` (the UI's
  first global key; not while typing in an input, a textarea, a select or an editable
  element, xterm's own textarea too) opens a field there; Esc clears and closes it, left
  empty it closes, with text it stays open. The search is the address's `?find=`: the field
  writes it in place (replaced, so typing adds no step to the browser's history), keeps the
  other parameters and drops it when empty; a click on a run is a usual step, so Back
  comes back to the overview with the same search. It finds a run by name, task, flow and
  state in both groups; while it has text both groups show open, every match, their
  headings off, what is remembered unchanged; a group with no match says "No match", and
  with none anywhere `No run matches “…”`. The open field never makes the bar scroll: it
  lies over the bar at the same right end (`.tab-find.open`, on the band's ground, the
  band's line left uncovered), beside the tabs in a wide bar and over the last ones in a
  narrow one, shrinking to the bar's width; closed, only the magnifier takes room. One
  search for every tab later takes the same place and parameter (BACKLOG.md).
- **A run's page** (`/sessions/<name>/flows/<run>`), keyed by the run, replaces the
  overview at any width, under the link back `‹ All runs (N open, M ended)`, which comes
  back with the overview's last search (the tab keeps it, and its scroll, while the run's
  page is shown; a reload of the run's page forgets it). The page stays a size container
  (`@container`).
  - **The head**: the name (mono) and a pill of its status (Active blue, Waits for you
    orange, Ended green, Cancelled grey); flow · kit, started, branch; the task's first
    line cut to one line with **more** for the whole text; then every state of the flow
    as a chip in the order the flow declares them: its name (◇ at a gate), its visits
    (`2/3` with `max_visits`, else `×2`), in its title who acts ("you" at a gate), then
    `reads <names>` and `writes <names>` of its `reads` and `produces`; the
    current state blue, orange while the run waits for the human, entered ones solid, the
    others dashed. No ways back. A run whose flow cannot be read (its `problem`) shows
    "Flow cannot be read: <problem>" there instead, its lines kept (`.problem` is
    `pre-wrap`, so is the gate card's problem).
  - **Now**, a card: an active run `Now · <how long>`, who acts as the core says it (the
    UI does not parse it; a link to the agent while it lives) · state · `visit 2 of 3`; a
    waiting run at a gate, the gate's whole card (`GateCard`, LAD-266; before, a compact
    form under "Gate #n · run · state"): the waiting card's panel without tabs, its head
    `Waits for you · <how long>` (12 px 600 caps, `--muted`) over the question, the note and
    its documents' chips, the recommendation, the comment (3 lines) and the buttons, nothing
    scrolling inside and no splitter, answered in place through `answerGate` (disabled while
    the session is stopped); a waiting run without a gate, orange, `Waits for you · <how
    long>` and the run's `reason`; an ended or cancelled run `Ended ·
    <time>` (green) or `Cancelled · <time>`, the end's or cancel's `detail` and how long
    the run took (`created_at` to `ended_at`). The chat's gate card is unchanged.
  - **History · N events**: one feed, the newest first by default; the switch "Newest
    first ↓ / Oldest first ↑" is remembered in the browser (`lado.flowsOrder`); "Open all
    / Close all". The order is the run's start, its steps by time, its end (by kind, then
    time), turned by the switch. A step's line: time, a dot (green; orange for a way back,
    a step whose `target` the flow declares no later than its state, or the human's
    answer; none is a way back without the flow), who (a link while it lives; the human
    is "you"), `<from> [outcome] → <to>` (a way back's outcome orange with the return
    icon, and the outcome's tooltip and the direction read out, by the chat's one rule: Flow
    events in Look of the feed), "flow-set" or
    "loop limit" for an override, and the summary on one line. It opens to what its line
    lacks (LAD-198): "Step took <time>", the time since the run's previous event, 13 px
    `--muted`, no frame, and in a frame the note's whole body as Markdown, as in the chat
    ("No comment." for the human's answer without one; no frame without either). A note
    from before schema 15 has its state and summary only. The start
    ("started the run", with its detail), the end ("ended the run") and a cancel
    ("cancelled by <actor>") are one line with a blue dot, never opened; the end's or
    cancel's detail is in Now only. What is open lives in the page and starts afresh with
    another run: at first the latest note with a body; a note with a body that the feed
    brings later opens too. All of it follows the feed: an answer anywhere moves the page
    on without a reload.
- `/sessions/<name>/flows` without a run, in a wide column, opens the first run that waits
  for the human, else the first active one, else the latest to end (the address
  replaced); in a narrow one it is the list. With no runs both groups say they are empty
  and the page is empty. An unknown run says "Run <name> not found" and the address
  stays.
- Not in it (later tasks): cancel and flow-set from the UI (they stay in the CLI),
  starting a flow from the UI, editing flows.

### Gates

Gates as cards in the session's chat (built: Flow gates in The human in the session), Needs
you (what waits in all sessions, with a count in the rail and the tab's title) and browser
notifications (built: Needs you in Structure, and Notifications). The popup still opens only
on the clients of the session's own tmux session, never on a browser's viewer; a human who
works only in the browser learns of a gate from Needs you, its count and a notification.

### Artifacts

A session's tab: the documents the agents write (ROADMAP.md). The contract
the UI part is built against: [artifacts.md](artifacts.md).

Decided with the human 2026-10-07 (run feature/artifacts-ui; mockups
`.lado/mockups/artifacts-ui/`: `tab-b.html` the tab, `viewer-types.html` the viewer,
`chips.html` in its mode "panel over the chat"):

- **The tab** (`ArtifactsTable.tsx`): a table or a list over the whole column, newest first by
  the latest record (`live.ts`, `LISTS.artifacts`, kept by the feed's `artifacts` items: a
  new record moves its artifact to the top). Columns: the name (the full name, its run part
  muted, the title under it, the type's icon before it), the media type, the size, the
  author, how long ago it was updated and the latest record's summary. Above it: a search
  (name, title, summary, author), the scope (All scopes, Session, each run that has
  artifacts) and the type (All types, Documents, Code and text, Images, HTML, Other: one
  per `artifacts.kindOf`). Filters work on the loaded list; a session without artifacts
  says "No artifacts yet" and "Agents save plans, reviews, images and mockups here
  (write_artifact).", a filter that keeps none "No match".
  The tab measures itself (decided 2026-11-06, LAD-198, mockup artifact
  `task/lad-198/mockup-session-tweaks.html`): below 720 px (the terminals open, a phone) it
  is a list, not the table, a first paint before the measure too. A row is 48 px: the type's
  tile, then "name · title" (the name mono 13 600), then "type in a word · author · time ·
  size" in 12 px `--muted`, each cut with "…"; the word is `artifacts.KINDS`' (Document, Code
  or text, Image, HTML, File). The row's link stretches over it, and its tooltip is the latest
  summary (none without one; on a phone the panel says it).
  From 100 artifacts of the session (`GROUPS_FROM`, counted before any filter) both go in
  groups by scope while the filter is All scopes: `GroupHead`'s band, "Session" or the run's
  exact name in mono, with the rows shown (and "artifacts" for a screen reader). On entering
  the tab or reloading, Session stands first (LAD-224), then open runs, then ended runs, the runs
  of each part freshest first; while the tab is open the groups keep their places, a new record
  goes in its group and a new group, Session's too, to the end of its part. A row's
  name goes without its run, as with one scope picked. In the flat list of all scopes a long run
  part is cut at its start, at about a third of the row, so the name stays. Session's and
  open runs' groups start open, ended runs' folded, and
  until the runs are read nothing is folded. A scope takes this default once, on entering the
  tab or when its group first appears: a run that ends folds nothing under the human, and a
  group with the focus does not fold. The human's fold is kept per session and scope
  (`prefs.ts`, `lado.artifactGroups`). While the search has text each group with a match
  shows open and does not fold. In the table a group is a `tbody` under a `th` of six
  columns.
  A plain click on a row, or Enter on its name's link, opens its latest record in
  the panel over the list (The panel, below), which keeps its filters, search and scroll;
  closing it brings the focus back to the row's link. The link's address is the
  artifact's page, so Cmd/Ctrl-click or the middle button opens the page in a new tab.
  The tab is **Artifacts · N**, N the session's artifacts of all scopes (that live list;
  none: Artifacts); the session's view watches the list for it.
- **The page**: `/sessions/<name>/artifacts/<id>` (`paths.artifactPath`), "← Artifacts"
  above the viewer; it shows the latest record, or with `?record=<id>` the record an
  attachment keeps (for links: Copy link, a deep link, the row's link in a new tab, the
  panel's "Open in Artifacts tab"); its Open latest shows the latest record in the panel
  over it. An unknown id says "No artifact <id> in this session".
- **The viewer** (`ArtifactView.tsx`, one component for the page and the panel): its head
  is the type's icon and the full name, its actions (`ArtifactActions`: in the name line on
  the artifact's page, in the panel's top bar in the panel, The panel below), Download (the
  content with `?download=1`), Copy link (the page's address, with `?record=` when it is not the latest), Open in new tab
  (`target="_blank"`, `rel="noopener noreferrer"`) for every kind but other: for Markdown,
  text and an image the artifact's tab of the record shown (`paths.viewPath`, below), never
  the latest, so the link never changes; for HTML the content address, under the server's
  sandbox; for other none, as Download does what a tab would; the title, but for a Markdown
  record whose first non-blank line is an H1 that says it (`artifacts.sameHeading`, without
  regard to case; LAD-198: the viewer reads the text once, shows no title until then, and
  the title when the read fails); the author, how
  long ago, a pill "step <state>" or "session", the media type and size; the record's summary.
  The body by `artifacts.kindOf`: Markdown (GFM: tables, task lists, strikethrough
  with `~~`, autolinks, footnotes; no raw HTML) as the chat's `Body` (Markdown in Look of
  the feed); text and code in a table with line numbers and Wrap lines (no syntax
  highlighting); an image fitted to the column, a click shows it at its own
  size until Esc or a click; HTML in `<iframe sandbox="allow-scripts">`, never
  `allow-same-origin`, under a bar "Runs sandboxed: its scripts work, it cannot reach
  LADO"; anything else as its facts (media type, size, SHA-256) and Download. Text is read
  through `response.body.getReader()` up to 1 MB, then the read is cancelled and the page
  says "Shown: the first 1.0 MB of …" with a Download. Content the store lost (the
  server's 500) is a red block that says so and points to `lado doctor`; another failure
  is its message. A record that is not the artifact's latest by content says
  "<full name> changed since this record: <its summary>" with Open latest, in
  `--action-ground`. The body is `ArtifactBody`, the one renderer of the viewer and of the
  artifact's tab.
- **The artifact's tab** (`ArtifactTab.tsx`; decided with the human 2026-10-10, run
  feature/artifact-new-tab, mockup artifact `feature/artifact-new-tab/mockup-artifact-tab.html`):
  `/view/<session>/<record>`, a bare page outside the Shell (Structure) that shows only the
  record's body by `ArtifactBody`: no rail, top bar, name line, author, summary or
  buttons. It reads `GET …/records/{record}` once (a record never changes: no feed, no
  polling), says "Loading…" meanwhile, and its `document.title` is the artifact's full
  name. A refusal (an unknown record's 404, a 401, any other) shows the server's message
  in `<p class="problem" role="alert">`; it registers no `onDenied`, the Shell stays the one
  listener for a 401. Markdown in a reading column (at most 760 px, centred, padding
  32 px 24 px, 16 px at a phone's width); text and code with their line numbers and Wrap
  lines over the tab's width; an image centred and fitted to the tab, never upscaled, a
  click shows it at full size; HTML: the page goes on with `location.replace` to the
  content address, under the server's sandbox headers, with no frame inside a frame (the
  viewer links HTML there directly: only an address typed by hand comes this way); other:
  its facts and Download. The page is a region that scrolls itself, the window's height (a
  wide window never scrolls, as the Shell's), so a long record scrolls to its end and the
  text's code bar stays at its top. Its theme is the UI's (`main.tsx` applies the stored one first),
  on the UI's ground and ink. Its login is the browser's cookie, as for the session row's
  Open in new tab; the Desktop stage decides for both (Session list, the row's menu).
- **Chips** (`Attachments.tsx`): on a message (also one without a body: its summary and
  its chips), an agent's question, a gate card's note and a note in a run's history.
  A chip is the type's icon, the name and the size; in the chat the full name with its run
  part muted, on a gate and in a run's notes the short name (they are that run's). Its
  name for the ear: "Open artifact <full name>". It opens the record that was attached.
  When the artifact changed since (`artifacts.changed`, the one comparison: the
  attachment's hash against the artifact's latest in the session's list), "changed since ·
  open latest" is joined to it; while that list is not loaded the chip says nothing
  (`unknown`), never "unchanged". The Activity tab (chat and gates), Flows and the panel
  watch the session's artifacts for it, so a new record changes a chip without a reload.
- **The panel** (`ArtifactPanel.tsx`): a chip or a row of the tab opens the viewer on the right over the page
  (`?view=<record>`, `paths.VIEW_PARAM`, on any of the session's tabs; on Needs you over
  Needs you, with its session, `?view=<record>&session=<name>`, `paths.VIEW_SESSION_PARAM`,
  LAD-48; elsewhere over the session's Activity tab), over a scrim; its close takes both
  parameters out; the page stays where it was. Esc, × or a
  click on the scrim closes it and the focus goes back to the chip (a row's link); Back
  closes it too (the view is a step of the history). Its top bar holds every button in one
  row, never wrapped (decided 2026-10-13, LAD-43, mockup artifact
  `task/lad-43/mockup-panel-buttons.html`, option 1): on the left "Open in Artifacts tab"
  (the Artifacts tab's icon; the artifact's page with that record; "Full page", to the same
  address, when the panel lies over that tab, LAD-198, with the tooltip "Open as a page in this
  tab", as Expand's says "Widen the panel") and the viewer's
  actions, Open in new tab, Download and Copy link; on the right Expand and ×; the
  viewer's name line under it holds no button. A panel narrower than 560 px (its width, or
  the window's when it takes the whole screen) shows the actions as 28 px icon buttons, the
  label as their name and the UI's tooltip; wider, as icon and label with no tooltip (Copy
  link is an icon button either way). On a phone (`usePhone`, LAD-198) the bar is Download,
  Copy link, "⋯" (More actions) and ×, with no Expand: "⋯" opens `Menu.tsx`'s menu with Open
  in new tab (not for other) and the link to the page; Esc closes the menu alone, the focus
  back on "⋯". While the record loads or fails, the bar holds Expand
  and × only. Open latest in it shows the latest record in the same
  panel. Its width is the human's (decided 2026-10-11, feature/artifact-panel-width,
  mockup artifact `feature/artifact-panel-width/mockup-panel.html`, version 4): its left
  edge is the shared `Splitter` (drag, ←/→, a double-click for 620 px; a drag captures the
  pointer, so it goes on over an HTML artifact's frame), with a grip in its middle (a
  10×34 px pill with three dots, `--action` on hover, focus and drag; it takes no pointer
  events), from 400 px to the room, the window's width less 64 px (a strip of the page stays
  on the left, and a click there closes the panel), 620 px at first. Expand, before ×,
  fills the room and becomes Restore width, back to the width chosen before; a drag or a
  key while expanded ends expanded. Unlike the expanded terminal, Esc closes the panel, so
  Expand's title has no "(Esc)". The width and expanded are remembered per browser under
  `lado.artifactPanel`, one value for every session; when the window narrows the panel
  narrows with it and gets its width back when it widens. A window with less room than
  400 px (under 464 px wide, a phone) shows it on the whole screen, with no edge, grip or
  Expand; the page's other splitters hide at ≤ 900 px, this edge does not.
- **A gate's note** (`GateCard.tsx`): its chips under the note before the gate, then the
  artifacts the gate reads; an artifact the note carries is left out of those
  (`runs.gate_reads`), so each shows once.
- Not in it: syntax highlighting, a record's history and a diff, uploads in this tab (the
  human attaches files in the composer: Files in the composer), deleting an artifact,
  server-side filters and pages.

### Home

Later: an overview of all sessions, what runs, what is stuck and what waits for the human.

### Kits

Decided with the human (task feature/kits-page, 2026-10-05, mockups v3, layout C1): one
page for what `lado kits` and `lado marketplaces` do, instead of a Kits and a Marketplace
page (LADO has one source of kits, git).

- **Layout**: above, the time of the last check, **Check for updates** and **Add kit…**.
  Under them the tabs **Installed | Available | Updates** (in the address, `/kits/<tab>`;
  their look: Look, Tabs),
  a search by name and description and the source chips (All, each marketplace, git,
  folder, built-in; remembered in the browser, `lado.kitsSource`), which filter every tab;
  then the kits as a grid of cards (Card, below). The **Marketplaces** block is on the
  right on every tab, under the grid on a page narrower than 900 px.
- **Installed**: the kits of lado.db's `kits` table, then the built-in ones (read only,
  no buttons, no ⋯). A card: the name, its tag or version, `→ vX` and ↑ after a check found vX, the
  description, its source (the marketplace it was added from, `<name> (removed)` when that
  one is gone, counted by the UI from the two lists; git; folder; built-in), its roles,
  skills and flows, its address or folder in the name's title, the core's problem when it
  does not load; in ⋯ Update… (a kit from git) and Remove….
- **Available**: each kit the enabled marketplaces list that is not installed, from their
  clones (no network): `marketplace.yaml` for the names and addresses, `index.json` for
  the rest (docs/marketplaces.md, index.json: version 1), only the name and address without an entry
  ("No description in the index"); + by the version and Install… in ⋯.
  An installed kit is in Installed and a new version of it in Updates, never here: the
  list and the tab's count are one set, the offers whose `installed` (the server's) is
  false, before the search and the source chips. When every listed kit is installed, the
  tab says "All kits of your marketplaces are installed", how many kits each marketplace
  lists, and links to Installed. A fresh LADO_HOME says no marketplace is fetched yet, with
  a button to update each; nothing is cloned by itself. (Decided with the human, task
  feature/kits-page-polish, 2026-10-05.)
- **Card** (decided with the human 2026-10-09, task feature/kits-cards, in place of the
  list of rows of feature/kits-page: variant B of the run's `mockup-cards.html`, the update
  as U2 of `mockup-update.html`, Install as AV1 of `mockup-available.html`): every tab
  shows its kits as cards in a CSS grid, `repeat(auto-fill, minmax(min(220px, 100%),
  1fr))` with a 10 px gap, one column on a narrow page by itself; the cards of a row take
  the same height, the footer at the bottom. A card (`KitCard.tsx`, one component for
  every tab): `--panel`, a `--line` border, radius 10 px.
  - Top: the mark: the first letters of the name's first two parts (split at `-` and `_`;
    else its first two letters) in mono on `--action-ground` in `--action`, a built-in
    kit's on `--raised` in `--muted`; its colour says nothing. Right of it the name, mono,
    one line cut with "…", the whole name and the git address or folder in its title;
    under it the **version line**: the version as a tag (Available: the index's `latest`,
    none without an entry), the card's action, then the badges (`folder missing`). The
    line wraps: what does not fit goes to a next line, inside the card at its narrowest.
  - The card's action, one at most, by the version (`KitCard`'s one `action` prop draws
    both): **U2**, only when Check for updates found a newer version vX of a git kit:
    `→`, vX as a tag in `--action` on `--action-ground` and a 22 px square button ↑ in
    `--action`, named and titled `Update <name> to <vX>…`; it opens the Update window
    planned for vX (`plan-update` with that tag), not for the latest at that time. **AV1**,
    on every Available card: the same button with +, named and titled `Install <name>
    <vX>…` (`Install <name>…` without a version), which opens the Install window at the
    plan. The `vX available` badge is gone.
  - The description cut to two lines by CSS, with **more** only when it is cut (measured,
    again on a resize) and **less**, which makes that card and its row taller; the whole
    text on hover, not remembered. An offer without a description: "No description in the
    index" in muted italics. The core's problem, red-edged, under it.
  - Footer: the source as a dot with its text (the dot by its kind: official `--done`,
    another marketplace, also a removed one, `--action`, git a `--muted` dot, folder a
    `--muted` ring, built-in an empty circle) and the counts, number first ("4 roles 71
    skills 2 flows", none of a zero). The address is not on the card's face.
  - ⋯ (`RowMenu.tsx`, the session row's too: Launch and session control), `Actions for
    <name>`, in the top-right corner: a git kit Update… (Update to vX… when a check found
    vX), Remove…, Copy address; a folder kit Remove…, Copy folder; Available Install…,
    Copy address; a built-in kit has none. Copy says "Address copied" or "Folder copied"
    in the card, through `Copy.tsx` (the text shown selected when copying fails).
- **Updates**: only after Check for updates (`kits.outdated`, the network); the time of
  the check is kept in the page, not stored; no check in the background. The kits with a
  newer version, as the same cards with U2; above the grid, the kits it did not check say
  why and a moved tag is a warning.
- **Freshness**: the installed kits and the marketplaces are items of the change feed
  (`kits`, `marketplaces`, session `''`), so a change from the CLI shows without a reload;
  Available is asked again whole when either changes. Each item holds only its own row and
  files (`InstalledKitInfo`, `MarketplaceInfo`): who uses a kit is asked when it is
  removed (`GET /api/kits/{name}/remove-preview`, `runtime.kit_users`).
- **Install**: Add kit… asks what (a kit of a marketplace, with the names it lists as
  suggestions; a git address; a folder; a version and pre-releases), then shows the core's
  plan (`POST /api/kits/plan`: `kits.plan_add`, the kit cloned into the cache, nothing
  installed) in the windows' frame (below): the source and `Install <name> <tag>` in the
  head; the description, warnings, three tiles (roles, skills, flows), roles and flows by
  name, the skills behind "Show all N", the MCP servers with their commands, the address
  and commit. When the core says `needs_confirmation` (not the official marketplace, as
  the CLI asks), a warning notice about its MCP servers and **Install** only after "I checked the
  address and the MCP servers". Install sends the plan's tag and commit (a folder: its MCP
  servers); the server plans again and refuses another one with 409, and the window offers
  the plan again. An Available card's + and its Install… start at the plan. A refusal of the core
  shows its words with Back.
- **Update**: the core's plan for the latest version (Update…), the one a card's ↑ or
  Update to vX… names, or another one chosen from the repository's tags (`POST
  /api/kits/{name}/plan-update`; the list of versions is the first plan's). Decided with the human
  (feature/kits-page-polish, 2026-10-05, the "No update" window and D1):
  - Nothing to update (`current`): a short window, no contents: "<name> is up to date"
    with a check mark (or "<name> is at vX already" when a newer version exists), the
    latest version and the source, the core's warnings, "Install another version" and
    Close. This says what the core's `current_line` says. Choosing another version makes
    it the update window.
  - An update (D1): the head `Update <name> · <source>` and `vOld → vNew` (with `latest`);
    the new MCP servers by name and the core's warnings first; the tiles with `+N`/`−N`;
    roles and flows as chips, the added ones green "+ name", the dropped ones struck red;
    the added and dropped skills, all of them behind "Show all N"; the MCP servers, "new"
    only by the core's `new_mcp` (as the CLI warns), "removed" only from `before`; "Who
    gets it", the core's line; the address and commit. The footer: the version, Cancel and
    "Update to vX".
  - `PlanInfo.before` is the installed version's roles, skills (its own and its packs'),
    flows and MCP servers (`kits.Install.before`), null for an add and when that version's
    clone or one of its packs is not in the cache: a partial list would show its missing
    skills as added. Without it the window marks nothing but the new MCP servers and says
    "The installed version's files are not in the cache: changes are not shown."
- **Windows**: every window of the page has its head and its footer with the buttons in
  place and only its middle scrolling, at most the screen's height less 32 px, so a kit
  with 70 skills never pushes the buttons off the screen. Its styles are only under
  `.kits-dialog`; the other pages' `.question-dialog` stays as it is.
- **Remove**: never blocked: the window names the running sessions that use the kit
  (their new agents and runs fail to start) and the stopped ones (a resume needs it), the
  core's lines, as `lado kits remove` prints them; a kit whose folder is gone is only
  forgotten. The line about the running sessions is a warning notice: nothing has failed
  and Remove stays open, so red is left for a refusal of Remove, shown in the same window.
- **Marketplaces**: each with enabled (a checkbox), its address, when it was updated, how
  many kits it lists and its problem (not fetched, a list or `index.json` LADO cannot
  read); Update all (one that fails shows its error and the others go on,
  `marketplaces.update_each`), Remove (never the official one; the window names its
  installed kits, which stay), Add marketplace….
- **Server**: every request that changes something or goes to the network is under
  `Guard.changes` (plan, install, plan-update, update, remove, check-updates, and adding,
  enabling, removing and updating marketplaces); the lists never make lado.db nor clone.
  While a request runs, the window's buttons are disabled and Esc does not close it.

## Look

A first exploration of whole screens (2026-10-03) was not approved as a layout; only its
colours were: a light, calm ground (#F6F7F9, panels #FFFFFF, lines #E3E6EB, ink #16181D,
muted #5B6270), blue for actions and links (#1F5FD6), and orange only for what waits for the
human (#B4530F on #FDF1E6); IBM Plex Sans and IBM Plex Mono. Each section's mockups are made
and approved in its own task; this file keeps what was decided from them.

Windows (LAD-224): every modal window opens and closes through `useModal` (`modal.ts`), the one
place with `showModal` and `close` (a unit test holds that). Closed by Esc, Cancel or its close
button, a window gives the focus back to what had it at opening, while that is still in the page,
and the next Tab goes on from there. The focus given back shows no tooltip. A row's ⋯ menu closes
as its item is chosen and puts the focus on ⋯ first, so a window from an item gives it back
there (`RowMenu.tsx`); the item itself is gone by then. After an action that
removes the opener (Take control pressed, a Forget that leaves the page) nothing is restored.

Notices (decided 2026-11-06, LAD-198): an error is `--danger` text and an alert icon on
`--danger-ground`, a warning the same in `--warn` on `--warn-ground`; radius 6, padding 8 12
(4 8 in a tight row), no stripe on the left. One rule in `styles.css` (section "Notices") draws
them, the icon a CSS mask on the text's colour, so a `<p class="problem">` needs nothing more.
The session list's selected row keeps its stripe; quotes, a gate's note, the recommendation and
the waiting card's tab are not notices.

Fonts (decided with the human 2026-10-07, task feature/chat-message-text, mockups
`/Users/kao/Projects/lado/.lado/mockups/chat-message-text/fonts.html`, column B, and
`ui-font.html`, variant 1): **Inter** for the whole UI (`--sans`; `@fontsource/inter`, 400
and 600, every subset, Cyrillic too) instead of IBM Plex Sans; **IBM Plex Mono** for code
and terminals (`--mono`). Both are bundled, no font from the network; `make dist` checks
that the wheel has Inter's 400. The class `mono` is the one rule of the mono face for an id,
an address or a name typed as is (a model's id, a server's address, a project's id): it sets
the face only, each place keeps its own size.

The dark theme (task 2): ground #111317, panels #181B21, lines #2A2F38, ink #E8EAEE, muted
#9AA1AD, actions #6FA0FF (labels on them #111317), waiting for the human #F0A25A on #3A2A1C.
Both themes add a raised ground for hover and the current item (#EEF0F4 / #20242C), and
(Flows, 2026-10-05) green for work that went well, a run that ended and a step of its
history (#1E7A46 on #E7F4EC / #5CC98A on #18301F); since task feature/session-list-groups
green (`--done`) also means what works now, the session list's Running group, since
task feature/flows-list-states (2026-10-07) the Flows overview's Active group, and since
feature/session-head-topbar (2026-10-08) the dot of a session's head (since LAD-108 the
list's working dot), and the status in words of a session list's row, where
`--danger` marks a session that needs an action (tmux gone, loop down; the row since LAD-229). (Kits, 2026-10-05) A quiet ground for the action
colour, a kit's mark (#E8EFFC / #1C2840). A kit's source dot: official `--done`, another
marketplace `--action`, always beside the source's text. Every
text colour has a contrast of at least 4.5:1 on its grounds in both themes; a unit test
(`web/src/tokens.test.ts`) checks it.

**Notes of the New session window** (LAD-120, 2026-10-21): a warning's panel is amber,
`--warn` on `--warn-ground` (#8A5A00 on #FDF5DC / #E0B04A on #2F2814), apart from the orange
of what waits for the human by hue and by place; a refusal's panel is `--danger` on
`--danger-ground` (#FDECEB / #3A1D1B). The panels' text is `--ink`, a refusal's hint
`--muted`; the test checks each of them on both grounds.

**Avatars** (task feature/chat-look, 2026-10-07; Look of the feed): six colours,
`--avatar-1` … `--avatar-6` (indigo, green, violet, magenta, teal, olive; light #4F5BD5,
#1F7A5C, #8A4FC7, #B23A78, #0E7490, #6B6B1F with a white letter, dark #9AA6FF, #5CC9A0,
#C49AF0, #F08CC0, #5CC4E0, #C8C56A with a #111317 letter, `--on-avatar`), one chosen from
the agent's name by a hash, so an agent keeps its colour; none is orange or the action's
blue. The human's avatar is "Y" on `--action` (`--on-action`), a gate's a flag in
`--muted` on `--raised`. A known limit: roles with the same first letter (`developer`,
`designer`) differ only by colour, and with six colours that may be the same; the full name
stands beside it. Orange stays only for open questions and gates and the gate hint.

**Run colours** (feature/team-run-frames, 2026-10-11; Team's run frames): four colours,
`--run-1` … `--run-4`, on purpose four of the avatars' hues (`--avatar-3`, `-5`, `-4`,
`-6`: violet, teal, magenta, olive), written as their own literal pairs so the contrast
test checks them on `--panel` and `--ground`. They keep out orange and the action's blue,
as the avatars do, and leave out the avatars' green, which is close to busy. A run
coloured in the chat one day would sit next to avatars of the same hues.

**Artifacts** (feature/artifacts-ui, 2026-10-07): a type's icon is a 28 px tile (20 px on a
chip) on `--raised`, coloured by kind: Markdown `--action` on `--action-ground`, HTML
`--avatar-3`, images `--avatar-2`, text and code `--avatar-5`, anything else `--muted`. A
chip is 30 px high, a `--line` frame on `--panel`, `--action` on hover; "changed since ·
open latest" is joined to its right on `--raised` with a `--action` dot (below 600 px under
it). The panel is `--panel` with a shadow (`--shadow`) over a scrim (`--scrim`); an image
at full size over `--lightbox`; an HTML frame's ground is `--frame-ground` (white, as a
page without a background). Orange is never an artifact's.

**Files in the composer** (feature/chat-attachments, 2026-10-08): a file's chip is 44 px
high, a `--line` frame on `--panel`, a 36 px thumbnail or type tile; a failed upload's chip
has a `--danger` frame on a light `--danger` wash and its reason in `--danger`. The
crossed-out eye is a 17 px `--panel` circle with a `--line` frame on the tile's lower right
corner, the icon in `--muted`; its hint is the UI's tooltip, the light card (`--panel`,
`--line` frame, `--shadow`, its arrow at the eye; Tooltips below). The drop zone is the composer's frame dashed in `--action` on
`--action-ground`. A preview of the human's image is at most 240 × 180, a `--line` frame
on `--raised`. No orange.

**Tooltips** (fix/tooltip-arrow, the human's decision 2026-10-08): every tooltip of the
UI (`Tooltip.tsx`) is the light card, `--panel` with a `--line` frame and a soft
`--shadow`, and an arrow to its trigger: an 8 px square turned 45° in the card's fill and
frame, on the top edge under the trigger, on the bottom edge over it and on the left edge
beside it (`data-side`),
painted over the card's border so the frame runs on with no seam. It points at the
trigger's horizontal centre (`--arrow-x`), beside it at its middle (`--arrow-y`), also when
the window's edge pushes the card,
and stays 16 px from the card's ends, off its rounded corners; for a narrow trigger the
card starts left of it so the arrow still reaches its centre. The card is 11 px from its
trigger, so the arrow never touches it. A focus that comes back to its trigger with the tab
or window shows no tooltip, whatever the last input was, and one shown at the leaving goes;
Tab or the pointer shows it again (LAD-207).

**The cards' buttons** (feature/question-answer, 2026-10-10, mockup B v3; the waiting
card, LAD-28): in the form of a gate's panel (`form.answer`) and in the waiting card (its
options `.waiting-option`, radius 16, and its Send row `.waiting-send`) every button is 32 px
high, 14 px, radius 8, by one rule each (`.answer .primary, .answer .quiet`; `.waiting-send
.primary, .waiting-send .quiet`), and the fields take radius 8 with them; the global
`.primary` (32 px, radius 6) and `.quiet` (28 px, 13 px) stay as they are elsewhere. The main action is `.primary`, the others `.quiet`; a
question's options are neutral until picked, Other… and Skip in `--muted`. The waiting card has
two colours of its own (LAD-266): `--human-head`, a step deeper than `--human-ground`, the
question's head (`--ink` and `--muted` on it at least 4.5:1; never `--human`), and
`--count-ink` for a tab's count on its `--raised` badge.

**Time**: every time of day in the UI is written in 24 hours (`clock()`, `hourCycle:
"h23"`), whatever the browser's locale.

**Tabs** (decided with the human 2026-10-06, task feature/session-tabs, mockup
`.lado/mockups/session-tabs/index.html`, variant F "folder tabs"): every tab bar of the UI
has one look, the terminal column's type, from one set of rules in `styles.css` (each place
keeps its own markup: links in a `nav`, or the terminals' `tablist` with ×). `.tab-bar` is
the band that holds and scrolls the tabs: `--raised`, from edge to edge of its column (the
session's through `--main-pad`, the same variable as `.session-main`'s side padding), a 5 px
ground above the tabs. The session's band starts right under the top bar (or, in a narrow
window, right under the session list stacked over the session), level with the terminal
panel's band, and so do their selected tabs: `.session-main` has no top padding (LAD-42,
2026-10-14). Only two things stand above the band, each 12 px under the top bar and 10 px
above the tabs: the start notice (Launch and session control) and the alert of a
`?terminal=` agent not in the session (`<agent> is not in this session`). `.tab-item` is the framed tab: IBM Plex Mono 13 px, `--muted`
(`--ink` on hover), an icon (14 px) or the status dot on its left, a transparent 1 px frame
on three sides rounded 6 px at the top. The selected one, by `aria-current="page"` or
`data-active` (one selector), is `--panel` with a `--line` frame, `--ink` 600, its icon
`--action`, and a 2 px `--action` line along its top drawn by `::before`. The band's line
is an inset shadow (`inset 0 -1px 0 var(--line)`), painted under the tabs, so the selected
tab's ground covers it; no `border-bottom`, no negative margins, no band that scrolls up
and down. A count is `.tab-count` (Mono 11 px on `--panel`), its accessible name kept
(`Agents · 3`, `Installed 3`). Where: the session's sections (with their icons: Activity,
Agents, Flows, Artifacts), the terminal panel (the wrapper of each tab with its × is the
`.tab-item`; the pinned supervisor's tab is opaque and draws the line itself, its divider
a shadow) and Kits (no icons). A new tab bar takes these classes; a UI test
(`tests/ui/test_tabs.py`) compares the three places in both themes.

A session's tabs give way by `data-fit`, chosen by trial (`SessionTabs`): first a tool's word
at the bar's end goes (`data-short`), then 1 no icons, 2 no counts, 3 a tool with a short form
takes it (`Yours | All` the icon; on a bar with no short form the level changes nothing, so
Find stays), 4 they scroll behind a fade of 56 px with ‹ and ›. The tab shown and a tab reached
by the keyboard stand clear of those 56 px at each end that has more (`tabScroll`), by the
row's own scroll; a press's focus moves nothing, or the click would be lost (LAD-218). When the
tabs or the bar change width (a late font, a resize), the trial brings the tab the keyboard
reached, else the tab shown, clear again, and ‹ › follow the row's new ends (LAD-267).
