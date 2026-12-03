# The Agent API's entry in lado server: implementation plan

**Goal:** `lado server` listens on `/tmp/lado-<uid>/api-<h>.sock` for the Agent API, with
the version handshake, the token check and strict parsing, and four routes over today's
`agent_api`; it refuses to start on a `/tmp/lado-<uid>` that is not the user's own folder;
agents behave as before (no client uses the socket yet).

**Architecture:** a new module `server/agent_socket.py` holds the path, the listener (the
standard library's threading Unix-socket server with an HTTP/1.1 handler, a thread per
connection), the request checks, the routes and a 2 s check that makes the socket again.
`run.serve` checks the folder and binds the socket before the UI's port, writes its path to
`server.json`, starts the listener and its check, and closes both in its `finally`. The
folder check of `providers/base.make_temp_dir` becomes `own_folder`, shared by both.

**Tech stack:** Python 3.10+ standard library (`socketserver`, `http.server`, `json`,
`hashlib`), pytest, the integration tests' real `lado server`.

**Spec:** `openspec/changes/agent-api-entry/` (proposal, the delta of `agent-api`,
`design.md` D1–D16) and `docs/superpowers/specs/2026-12-03-agent-api-entry-design.md`.

## Global constraints

- No new dependency, no schema change (`SCHEMA_VERSION` stays 45), no change to the UI's app
  or its routes, no client change: `agent_client`'s calls stay in-process.
- The socket's parent is the literal `/tmp`; never `TMPDIR`, never resolved. Path length at
  most 42 bytes; a path over 60 bytes on any machine stops the build: ask the lead.
- Status codes and reasons exactly: 404 `{"error": "not found"}`; 409 `{"error":
  "unsupported version", "versions": [...]}`; 401 `{"error": "<reason>"}` with `no agent
  token`, `malformed`, `unknown version`, `unknown key`, `bad signature`, `another launch`;
  413 `{"error": "body over 8388608 bytes"}`; 400 `{"error": "<field>: <why>"}` or
  `Content-Length required`; 500 `{"error": "internal error"}`. Every answer has
  `Lado-Api-Version` and `Content-Type: application/json`.
- No token's text in any answer, log, journal line or test output.
- The refused start's texts are the human's (design.md, "Questions for the human").
- `lado server`'s start may not get slower by more than 200 ms (median of 5, before and
  after): over it, stop and ask the lead.
- A test "slow connection does not delay another" that cannot pass without a shared lock:
  do not work round it; write the finding for the lead.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- A minor release: CHANGELOG line under `## 0.51.0 (unreleased)` (add the heading).

## Review focus

1. A request whose headers arrive slowly or never: its thread ends after 60 s, and other
   connections are answered meanwhile (Task 4's test).
2. A `Content-Length` that lies (larger than the bytes sent): the read times out on that
   connection only; a negative or non-numeric one is 400 (Task 3).
3. The socket replaced by another file (not removed): the check sees another identity and
   makes ours again (Task 5).
4. `lado server` killed with SIGKILL leaves the socket file: the next start replaces it
   (Task 2).
5. Two `LADO_HOME`s of one user: two sockets in one folder, each server removes only its own
   at stop (Task 2, Task 6).

## Task 1: the shared folder check

Files: `src/lado/providers/base.py`, `tests/test_temp_dirs.py`.

1. Tests: `own_folder(tmp_path / "lado-1")` makes the folder 700 (umask 022 set by the
   test); a second call on it passes; a link, a file and another owner (patched
   `base.os.getuid`, as `test_a_root_of_another_owner_is_refused`) raise `UnsafeTempDir`
   with `"<root> is a link"`, `"<root> is not a folder"`, `"<root> belongs to uid <n>"`, and
   change nothing. Run `uv run pytest -n0 tests/test_temp_dirs.py`: the new ones red.
2. `own_folder(root: Path) -> None` (design D4); `make_temp_dir` calls it for `root`, then
   makes the session and agent levels as today.
3. `tests/test_temp_dirs.py` and `tests/test_agent_variables*.py`, if any, green. Commit.

## Task 2: the path and the listener's skeleton

Files: `src/lado/server/agent_socket.py` (new), `src/lado/agent_client.py`,
`tests/test_agent_socket.py` (new).

Interfaces produced:

```python
API_VERSION = 1                                  # in agent_client
MAX_BODY = 8 * 1024 * 1024
CHECK_EVERY = 2.0
def socket_path(home: Path, uid: int, parent: str = "/tmp") -> Path: ...
class Entry:                                     # one listener and its socket file
    path: Path
    @classmethod
    def open(cls, path: Path) -> "Entry": ...    # own_folder(path.parent); bind (D6); serve in a thread
    def replace(self) -> None: ...               # bind anew, swap, close the old one
    def ours(self) -> bool: ...                  # the path's (st_dev, st_ino) is the recorded one
    def close(self) -> None: ...                 # shutdown, server_close, unlink if ours
```

1. Tests: the path for a 200-character `LADO_HOME` with `TMPDIR` set to 200 characters is
   `/tmp/lado-<uid>/api-<12 hex>.sock`, equal to the one with `TMPDIR` unset, at most 42
   bytes; two homes give two paths in one folder; a home given through a link gives the
   path of its target. `Entry.open` on a short parent (`tempfile.mkdtemp(dir="/tmp")`,
   removed by the fixture: `tmp_path` is too long for a socket on macOS) makes the socket
   600 in a folder 700; a file already at the path is replaced; `close` removes the
   socket, and a file put at the path after `open` is not removed by `close`. Red first.
2. Write the module's path, `Entry` with a handler that answers 404 to everything (D1,
   D6). Green. Commit.

## Task 3: the request checks and the routes

Files: `src/lado/server/agent_socket.py`, `tests/test_agent_socket.py`.

1. A test client: `http.client.HTTPConnection` whose `connect` opens an `AF_UNIX` socket on
   the entry's path (a test helper, no client code in `src/`).
2. Tests, each asserting the status, the JSON body and `Lado-Api-Version: 1`:
   - 404: `GET /api/health`, `GET /`, `POST /hook/eventx`, `GET /hook/event`;
   - 409 naming `[1]`: no header, `0`, `2`, `1.0`, `-1`, ` 1`; with a valid token and with
     none; with `agent_client.API_VERSION` patched to 2: `1` and `2` served, `3` 409 naming
     `[2, 1]`;
   - 401: no `Authorization`, `Basic x`, `Bearer ` empty, a malformed token, a token of an
     unknown key id, a forged mac (`bad signature`); for these `state.connect` (or the
     function `state` opens the database with) patched to raise, and `hooks.log` has one line
     per request without the token's text; another launch: a real agent row (`lado_home`,
     `fake_tmux`) with instance `i2` and a token minted for `i1`: 401 `another launch`, the
     row and its events unchanged;
   - 413: `Content-Length: 8388609` and no body sent: answered at once (the test's read
     returns within 1 s), nothing read;
   - 400: no `Content-Length` on a POST, `Transfer-Encoding: chunked`, `Content-Length:
     -1`, `abc`; a body that is not UTF-8, not JSON, a list, `{}` on `/hook/event` (field
     `native` missing), an unknown field `extra`, `payload` a number, a snapshot of another
     shape, `Lado-Age` missing, `nan`, `-1`, `abc`; each names its field; nothing written;
   - routes: with a supervisor row and a queued message (as `tests/test_hook_halves.py`
     does), `POST /hook/event` of a Claude Code `Stop` returns the same `answer` as
     `agent_api.hook_event` in one process; `POST /hook/done` with that answer marks the
     message printed; `GET /mcp/tools` returns `{"tool_set": "supervisor"}` (the value
     `mcp_stdio.tool_set` gives); `POST /mcp/ready` adds the `mcp_ready` event for the
     instance; an exception in `agent_api.hook_event` (patched) is 500 `internal error`
     and journaled `agent-api:/hook/event`.
   Red first.
3. Write the handler in the order of design D9, the bodies of D11, the errors and logs of
   D12, the read timeout of D13. Green. Commit.

## Task 4: no connection holds up another

Files: `tests/test_agent_socket.py`, the module if the tests need it.

1. Tests: (a) connection A sends `POST /hook/event HTTP/1.1\r\nLado-Api` and stays open;
   connection B's `POST /mcp/ready` is answered within 1 s; (b) `agent_api.hook_event`
   patched to wait on a `threading.Event`; A's hook event is sent and waits; B's `GET
   /mcp/tools` is answered within 1 s; the event is set and A gets its answer; (c) with
   the handler's `timeout` patched to 0.5 s, A's half-sent request is closed by the server
   within 2 s. Write them against the listener of Task 3 and record whether they were red;
   if one cannot pass without a shared lock, stop and write the finding for the lead.
2. Commit.

## Task 5: the periodic check

Files: `src/lado/server/agent_socket.py`, `tests/test_agent_socket.py`.

Interfaces produced: `def check(entry: Entry, said: list[str | None]) -> None` (one tick;
`said` holds the last failure's text) and `def watch(entry: Entry, stop: threading.Event)
-> None` (ticks every `CHECK_EVERY` until `stop`).

1. Tests: the socket removed, one `check`: a request is answered on the path; another file
   put at the path: one `check` makes ours again; the folder removed and replaced by a link:
   three `check`s write one line to stderr and one journal line (`server:agent-socket`)
   naming the path, the link is unchanged; the link removed: the next `check` makes the
   folder and the socket and writes one line that it did. Red first.
2. Write `check` and `watch` (design D7). Green. Commit.

## Task 6: the server process

Files: `src/lado/server/run.py`, `tests/integration/test_server_process.py`,
`tests/test_server_run.py` (or the unit file that covers `serve`, if one does).

1. Integration tests (marker `integration`), written first and run red:
   - after `lado ui --no-open --port 0`: `server.json`'s `agent_api` is
     `socket_path(state.home(), os.getuid())`, the socket's mode 600, its folder's 700;
   - on the socket: `GET /api/health` 404; on the UI's port: `POST /hook/event` with a
     version and a token is not an Agent API answer (no `Lado-Api-Version` header);
   - on the socket: `POST /mcp/ready` with a version and no token is 401 `no agent token`,
     and `lado.db`'s size and mtime are unchanged;
   - the socket removed: within 5 s a request on the path is answered; the UI's
     `/api/health` answered throughout;
   - `lado server stop`: the socket file is gone, `/tmp/lado-<uid>` stays.
2. `run.serve` (design D5, D14): after `auth.token`, `entry = agent_socket.Entry.open(
   agent_socket.socket_path(state.home(), os.getuid()))`, `UnsafeTempDir` turned into the
   `LadoError` of the human's text; `info["agent_api"] = str(entry.path)`; a thread
   `agent_socket.watch(entry, stop)`; in `finally`, after `stop.set()`, `entry.close()`.
   A failure of the UI's bind after the entry opened closes the entry.
3. A unit test of the refused start: `serve` with `agent_socket.socket_path` patched to a
   parent under a short temporary folder whose `lado-<uid>` is a link: `LadoError` with the
   text, no `server.json`, the UI's port free (bind it in the test after), the link
   unchanged. Red first.
4. Measure: the median of 5 starts of `lado server` until `/api/health` answers, on main
   and on the branch (a script in `$TMPDIR`, not committed); the numbers in the build
   report.
5. Run the changed integration file with `-m integration -n auto`, and
   `tests/integration/test_server_launch_process.py`. Commit.

## Task 7: documents

1. `docs/design/agent-api.md`: decision 3's status "built"; decision 11's status;
   a short section on the entry as built: the routes, the order of checks, the check every
   2 s; "Nothing here is built yet" reworded to what is built.
2. `docs/design/ui.md`, "Server": `server.json`'s `agent_api`, the socket beside the port,
   the refused start.
3. `docs/design/modules.md`: `server/agent_socket.py`; `providers/base.own_folder`.
   AGENTS.md's Layout: `agent_socket.py` in the `server/` list (`tests/test_agents_md.py`
   green).
4. `docs/cli.md` (`lado server`): the refused start and its text; `docs/install.md` only if
   it lists what LADO keeps in `/tmp` (grep).
5. CHANGELOG.md: the line the human approved, under `## 0.51.0 (unreleased)`.
6. Commit.

## Regression run

`make lint`; `make test`; `uv run pytest -m integration -n auto
tests/integration/test_server_process.py tests/integration/test_server_launch_process.py`;
`openspec validate agent-api-entry --strict`; the trial archive of the settings' Checks;
then push and `ci-ok` green (it runs the whole integration suite on Python 3.10 and 3.13,
the UI tests and the container tests). No live run: nothing changes in how LADO talks to an
agent's CLI.

## The pull request's manual check

The pull request's description carries the design doc's section 6 as a checklist: the
branch (`feature/lad-351-agent-api-entry`), a fresh folder, `env | grep LADO_` and `unset`
of what is left, `make dist` and `uv tool install --force <wheel>` into a trial tool folder
(or `uvx --from <wheel>`), `LADO_HOME=<trial> LADO_TMUX_SOCKET=lado-trial lado ui --no-open
--port <free>`, then: `jq .agent_api <trial>/server.json`; `ls -ld /tmp/lado-$(id -u)` and
`ls -l` of the socket; `curl --unix-socket <path> -H 'Lado-Api-Version: 1'
http://x/mcp/tools` (401 `no agent token`); `lado server stop`; a link at
`/tmp/lado-$(id -u)` only when that folder does not exist yet or after moving it aside and
back (it holds the agents' temporary folders on Linux), `lado server` refuses naming it;
a session of the default mode starts and its agent answers; the cleanup: remove the trial
home, the link, the tool. Expected results on each line.
