"""The Agent API's entry in `lado server`: a Unix socket of its own beside the UI's port.

The socket is `/tmp/lado-<uid>/api-<h>.sock` (`socket_path`), one per LADO_HOME, its
parent always /tmp: never the starter's TMPDIR, never resolved, so its length is the same on
every machine. The folder `lado-<uid>` passes the check the agents' temporary folders get
(lado.providers.base.own_folder); the socket is 600 in it.

`Entry` is one listener and its socket file: the standard library's threading Unix-socket
server, a thread per connection and no lock or pool shared by connections, so one session's
slow or stuck connection never holds up another's.

The server opens the entry before the UI's port (lado.server.run.serve) and closes it at its
end.
"""

import hashlib
import http.server
import json
import os
import secrets
import socketserver
import sys
import threading
from pathlib import Path

from lado import agent_client
from lado.providers.base import UnsafeTempDir, own_folder

__all__ = ["Entry", "UnsafeTempDir", "socket_path"]

PARENT = "/tmp"


def socket_path(home: Path, uid: int, parent: str = PARENT) -> Path:
    """The Agent API's socket of the LADO_HOME `home` for the user `uid`, under `parent`
    (/tmp; another only in tests), as computed: never resolved."""
    digest = hashlib.sha256(str(Path(home).resolve()).encode()).hexdigest()[:12]
    return Path(parent) / f"lado-{uid}" / f"api-{digest}.sock"


class _Handler(http.server.BaseHTTPRequestHandler):
    """One connection of the Agent API, in a thread of its own."""

    protocol_version = "HTTP/1.1"

    def handle_one_request(self) -> None:
        try:
            self.raw_requestline = self.rfile.readline(65537)
            if len(self.raw_requestline) > 65536:
                self.send_error(414)
                return
            if not self.raw_requestline:
                self.close_connection = True
                return
            if not self.parse_request():
                return
            self._answer(404, {"error": "not found"})
            self.wfile.flush()
        except TimeoutError:
            self.close_connection = True

    def _answer(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Lado-Api-Version", str(agent_client.API_VERSION))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if status != 200:  # a body not read would be taken for the next request
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(data)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None):
        """The standard library's own refusals (a broken request line or header) as JSON."""
        self._answer(code, {"error": message or self.responses.get(code, ("error",))[0]})

    def log_message(self, format: str, *args) -> None:
        """Nothing of a request goes to server.log but errors."""


class _Listener(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


class Entry:
    """The Agent API's listener on `path` and the socket file it made there."""

    def __init__(self, path: Path):
        self.path = path
        self._listener: _Listener | None = None
        self._identity: tuple[int, int] | None = None

    @classmethod
    def open(cls, path: Path) -> "Entry":
        """Check the folder (UnsafeTempDir) and listen on `path`, replacing a socket file a
        killed server left there."""
        own_folder(path.parent)
        entry = cls(path)
        entry._listener, entry._identity = entry._bind()
        return entry

    def _bind(self) -> tuple[_Listener, tuple[int, int]]:
        """A listener on a new socket, made 600 at a temporary name and moved onto the path:
        the path is never absent or of another mode meanwhile. Serving in a thread."""
        temp = self.path.with_name(f".{self.path.stem}.{secrets.token_hex(4)}.sock")
        listener = _Listener(str(temp), _Handler)
        try:
            os.chmod(temp, 0o600)
            os.replace(temp, self.path)
            found = self.path.lstat()
        except BaseException:
            listener.server_close()
            temp.unlink(missing_ok=True)
            raise
        threading.Thread(target=listener.serve_forever, daemon=True).start()
        return listener, (found.st_dev, found.st_ino)

    def ours(self) -> bool:
        """Whether the file at the path is still the socket this entry made."""
        try:
            found = self.path.lstat()
        except OSError:
            return False
        return (found.st_dev, found.st_ino) == self._identity

    def replace(self) -> None:
        """Listen on a new socket at the path (the folder checked first), then stop the old
        listener; connections it accepted finish in their own threads."""
        own_folder(self.path.parent)
        old = self._listener
        self._listener, self._identity = self._bind()
        if old is not None:
            _stop(old)

    def close(self) -> None:
        """Stop listening and remove the socket file when it is still ours."""
        if self._listener is not None:
            _stop(self._listener)
            self._listener = None
        if self.ours():
            self.path.unlink(missing_ok=True)


def _stop(listener: _Listener) -> None:
    try:
        listener.shutdown()
        listener.server_close()
    except Exception as error:  # a listener that cannot stop still holds only its socket
        print(f"lado: stopping the Agent API's listener: {error}", file=sys.stderr, flush=True)
