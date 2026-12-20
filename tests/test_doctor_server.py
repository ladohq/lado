"""`lado doctor`'s `LADO server` line: whether the server of LADO_HOME runs and its Agent API
answers on its socket; a failing check in `server` mode, LADO's default, while its sessions
need the server, information in `inprocess` mode."""

import os
import shutil
import socket
import tempfile
import threading
from pathlib import Path

import pytest

from lado import agent_client, doctor, server_start, state
from lado.server import agent_socket
from lado.server import run as server_run

INFO = {"url": "http://127.0.0.1:8000", "pid": 4242, "host": "127.0.0.1", "port": 8000}


@pytest.fixture
def socket_path(lado_home, monkeypatch):
    """The Agent API's socket of the test's LADO_HOME, in a short folder of /tmp."""
    folder = Path(tempfile.mkdtemp(dir="/tmp", prefix="ds-"))
    path = folder / "api.sock"
    monkeypatch.setattr(agent_socket, "socket_path", lambda home, uid: path)
    state.home()  # made
    yield path
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def answering(socket_path):
    """A socket that answers any request with a status line, as the entry's 404."""
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(socket_path))
    listener.listen(4)
    asked = []

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            with conn:
                asked.append(conn.recv(4096))
                conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")

    threading.Thread(target=serve, daemon=True).start()
    yield asked
    listener.close()


@pytest.fixture
def no_start(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("doctor started a server")

    monkeypatch.setattr(server_start, "start", refuse)


@pytest.fixture
def server_mode(monkeypatch):
    """`server` mode as LADO's default: no LADO_AGENT_API."""
    monkeypatch.delenv(agent_client.MODE_VARIABLE)


@pytest.fixture
def server_mode_session():
    """A running session started in `server` mode: its passes need the server."""
    environment = {agent_client.MODE_VARIABLE: agent_client.SERVER, "LADO_TMUX_SOCKET": "a"}
    state.add_session(state.Session("s", "/r", None, "claude", environment=environment))


@pytest.mark.usefixtures("server_mode", "no_start")
def test_server_mode_with_the_server_answering_is_ok(answering, monkeypatch):
    monkeypatch.setattr(server_run, "running", lambda: INFO)
    assert doctor.check_server() == doctor.Check(
        "LADO server",
        doctor.OK,
        "running at http://127.0.0.1:8000 (pid 4242), its Agent API answers",
    )
    [request] = answering
    assert request.startswith(b"GET / HTTP/1.1\r\n")


@pytest.mark.usefixtures("server_mode", "no_start", "socket_path", "server_mode_session")
def test_server_mode_without_a_server_fails_while_its_sessions_run_and_starts_none():
    assert doctor.check_server() == doctor.Check(
        "LADO server",
        doctor.FAIL,
        "not running; agents in server mode need it",
        "an agent's hook or lado start starts it; by hand: lado ui",
    )
    assert server_run.running() is None


@pytest.mark.usefixtures("server_mode", "no_start", "socket_path")
def test_server_mode_without_a_server_and_a_session_tells_and_starts_none():
    stopped = {agent_client.MODE_VARIABLE: agent_client.SERVER, "LADO_TMUX_SOCKET": "a"}
    state.add_session(state.Session("old", "/r", None, "claude", environment=stopped))
    state.stop_session("old")
    assert doctor.check_server() == doctor.Check(
        "LADO server", doctor.INFO, "not running (a session's start starts it)"
    )
    assert server_run.running() is None


@pytest.mark.usefixtures("server_mode", "no_start")
def test_server_mode_with_a_home_not_made_yet_tells_and_makes_none(lado_home):
    assert doctor.check_server().detail == "not running (a session's start starts it)"
    assert not lado_home.exists()


@pytest.mark.usefixtures("server_mode", "no_start")
def test_server_mode_with_a_home_without_lado_db_tells_and_makes_none(lado_home):
    lado_home.mkdir(parents=True)
    assert doctor.check_server().detail == "not running (a session's start starts it)"
    assert not (lado_home / "lado.db").exists()


@pytest.mark.usefixtures("server_mode", "no_start")
def test_server_mode_with_a_socket_that_does_not_answer_fails(socket_path, monkeypatch):
    monkeypatch.setattr(server_run, "running", lambda: INFO)
    check = doctor.check_server()
    assert (check.name, check.level) == ("LADO server", doctor.FAIL)
    assert check.detail == (
        f"running (pid 4242), but its Agent API does not answer at {socket_path}: "
        "no socket at the address"
    )


@pytest.mark.usefixtures("server_mode", "no_start")
def test_a_socket_that_never_answers_is_given_2_s(socket_path, monkeypatch):
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(socket_path))
    listener.listen(1)  # accepts into its backlog, never answers
    monkeypatch.setattr(doctor, "SERVER_TIMEOUT", 0.2)
    monkeypatch.setattr(server_run, "running", lambda: INFO)
    try:
        check = doctor.check_server()
    finally:
        listener.close()
    assert check.level == doctor.FAIL
    assert check.detail.endswith(": no answer in 0.2s")


@pytest.mark.usefixtures("no_start")
def test_inprocess_mode_tells_a_running_server(answering, monkeypatch):
    monkeypatch.setattr(server_run, "running", lambda: INFO)
    assert doctor.check_server() == doctor.Check(
        "LADO server",
        doctor.INFO,
        "running at http://127.0.0.1:8000 (pid 4242), its Agent API answers",
    )


@pytest.mark.usefixtures("no_start", "socket_path")
def test_inprocess_mode_tells_no_server():
    assert doctor.check_server() == doctor.Check(
        "LADO server", doctor.INFO, "not running (lado ui starts it)"
    )


@pytest.mark.usefixtures("no_start")
def test_a_home_not_made_yet_is_no_server_and_stays_not_made(lado_home):
    assert doctor.check_server().detail == "not running (lado ui starts it)"
    assert not lado_home.exists()


@pytest.mark.usefixtures("server_mode", "no_start", "socket_path", "server_mode_session")
def test_the_line_follows_lado_s_folder_and_fails_doctor(capsys):
    names = [c.name for c in doctor.run_checks(which=lambda c: c)]
    assert names[names.index("LADO's folder") + 1] == "LADO server"
    assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "[FAIL] LADO server: not running; agents in server mode" in out
    assert "       an agent's hook or lado start starts it; by hand: lado ui" in out


def test_a_killed_server_is_journaled_by_doctor_once(lado_home, socket_path):
    """A server.json left with the lock free: doctor's look at it is the one line."""
    import json

    server_run.info_path().write_text(json.dumps({**INFO, "version": "0.50.0"}))
    doctor.check_server()
    doctor.check_server()
    journal = (lado_home / "errors.jsonl").read_text().splitlines()
    assert [json.loads(line)["where"] for line in journal] == ["server:died"]
    assert os.environ.get(agent_client.MODE_VARIABLE) == agent_client.INPROCESS
