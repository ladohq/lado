"""The Agent API's entry in the server (lado.server.agent_socket): its socket's path and
folder, the listener, the request checks and routes, and the check that makes the socket
again. A real listener on a socket under a short folder in /tmp: a socket's path must stay
under 104 bytes on macOS, and tmp_path is longer."""

import hashlib
import http.client
import os
import shutil
import socket
import stat
import tempfile
from pathlib import Path

import pytest

from lado import agent_client
from lado.server import agent_socket

UID = os.getuid()


def _mode(path):
    return stat.S_IMODE(path.lstat().st_mode)


@pytest.fixture
def short():
    """A short folder in /tmp standing for /tmp itself, removed after the test."""
    folder = Path(tempfile.mkdtemp(dir="/tmp", prefix="la-"))
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def path(short, lado_home):
    return agent_socket.socket_path(lado_home, UID, parent=str(short))


@pytest.fixture
def entry(path):
    opened = agent_socket.Entry.open(path)
    yield opened
    opened.close()


class Connection(http.client.HTTPConnection):
    """An HTTP connection over the entry's Unix socket (a test's client, not LADO's)."""

    def __init__(self, path, timeout=5):
        super().__init__("agent-api", timeout=timeout)
        self.socket_path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def ask(path, method, route, headers=None, body=None):
    """(status, answer's headers, JSON body) of one request on a connection of its own."""
    connection = Connection(path)
    try:
        connection.request(method, route, body=body, headers=headers or {})
        answer = connection.getresponse()
        return answer.status, answer.headers, answer.read()
    finally:
        connection.close()


# The path.


def test_the_path_depends_on_the_home_only(tmp_path, monkeypatch):
    home = tmp_path / ("h" * 200)
    home.mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / ("t" * 200)))
    long_tmpdir = agent_socket.socket_path(home, UID)
    monkeypatch.delenv("TMPDIR")
    assert agent_socket.socket_path(home, UID) == long_tmpdir
    digest = hashlib.sha256(str(home.resolve()).encode()).hexdigest()[:12]
    assert long_tmpdir == Path(f"/tmp/lado-{UID}/api-{digest}.sock")
    assert len(str(long_tmpdir).encode()) <= 42
    assert len(str(agent_socket.socket_path(home, 4294967294)).encode()) <= 42


def test_two_homes_have_two_sockets_in_one_folder(tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    first, second = agent_socket.socket_path(one, UID), agent_socket.socket_path(two, UID)
    assert first != second
    assert first.parent == second.parent == Path(f"/tmp/lado-{UID}")


def test_a_home_through_a_link_has_its_targets_socket(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "link").symlink_to(home)
    assert agent_socket.socket_path(tmp_path / "link", UID) == agent_socket.socket_path(home, UID)


# The socket file.


def test_the_socket_is_the_owners_only_in_a_folder_of_the_owners_only(entry, path):
    assert entry.path == path
    assert stat.S_ISSOCK(path.lstat().st_mode)
    assert _mode(path) == 0o600
    assert _mode(path.parent) == 0o700
    assert entry.ours()
    assert [p.name for p in path.parent.iterdir()] == [path.name]  # no temporary name left


def test_every_path_is_not_found_before_the_routes(entry, path):
    status, headers, body = ask(path, "GET", "/api/health")
    assert status == 404
    assert headers["Content-Type"] == "application/json"


def test_a_socket_left_by_a_killed_server_is_replaced(path):
    path.parent.mkdir(mode=0o700)
    left = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    left.bind(str(path))
    left.close()  # the file stays, nobody listens
    opened = agent_socket.Entry.open(path)
    try:
        assert opened.ours()
        assert ask(path, "GET", "/")[0] == 404
    finally:
        opened.close()


def test_close_removes_the_socket_and_keeps_the_folder(path):
    opened = agent_socket.Entry.open(path)
    opened.close()
    assert not path.exists()
    assert path.parent.is_dir()


def test_close_keeps_a_file_put_at_the_path_since(path):
    opened = agent_socket.Entry.open(path)
    path.unlink()
    path.write_text("someone else's")
    assert not opened.ours()
    opened.close()
    assert path.read_text() == "someone else's"


def test_a_folder_that_is_a_link_refuses_the_entry(short, path):
    (short / "elsewhere").mkdir()
    path.parent.symlink_to(short / "elsewhere")
    with pytest.raises(agent_socket.UnsafeTempDir, match=f"^{path.parent} is a link$"):
        agent_socket.Entry.open(path)
    assert list((short / "elsewhere").iterdir()) == []


def test_the_client_knows_the_protocols_version():
    assert agent_client.API_VERSION == 1
