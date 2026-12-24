"""`lado start` and `lado attach` bring up the server of their LADO_HOME
(lado.server.run.ensure)."""

import os
from types import SimpleNamespace

import pytest

from lado import cli, runtime, server_start, state
from lado.server import run as server_run

# The real start of the server, which the unit tests' start takes for running otherwise
# (tests/conftest.py, _server_taken_for_running).
ENSURE = server_run.ensure

INFO = {"url": "http://127.0.0.1:8000", "pid": 4242, "host": "127.0.0.1", "port": 8000}


class Starter:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.watched: list = []  # what the test wants to know the length of at each start
        self.seen: list[int] = []

    def __call__(self, who, **kwargs):
        self.calls.append((who, kwargs))
        self.seen.append(len(self.watched))
        return server_start.Started(4242, 0)


@pytest.fixture
def server(monkeypatch):
    """No server runs; the starter recorded; wait_ready answers INFO."""
    found = SimpleNamespace(info=None, healthy=True, waited=[], starter=Starter())
    monkeypatch.setattr(server_run, "running", lambda: found.info)
    monkeypatch.setattr(server_run, "_healthy", lambda url: found.healthy)

    def wait_ready(started=None, timeout=None):
        found.waited.append(started)
        return INFO

    monkeypatch.setattr(server_run, "wait_ready", wait_ready)
    monkeypatch.setattr(server_start, "start", found.starter)
    return found


@pytest.fixture(autouse=True)
def real_ensure(monkeypatch):
    monkeypatch.setattr(server_run, "ensure", ENSURE)
    monkeypatch.setattr(server_run, "STARTED", None)  # not the server's own process


def test_start_brings_up_a_server_before_its_first_launch(repo, fake_tmux, server, lado_home):
    server.starter.watched = fake_tmux
    started = runtime.start_session(str(repo), "s", None, "claude")
    [(who, kwargs)] = server.starter.calls
    assert (who, kwargs["force"], kwargs["folder"]) == ("cli:start", True, state.home())
    assert server.waited and server.waited[0] is not None
    assert started.server == INFO
    assert server.starter.seen == [0]  # before the supervisor's window
    assert fake_tmux


def test_the_update_s_lado_start_starts_the_server_for_the_update(
    repo, fake_tmux, server, monkeypatch
):
    monkeypatch.setenv("LADO_STARTED_BY", "update")
    runtime.start_session(str(repo), "s", None, "claude")
    [(who, _)] = server.starter.calls
    assert who == "update"


def test_a_running_server_is_not_started_again(repo, fake_tmux, server):
    server.info = INFO
    started = runtime.start_session(str(repo), "s", None, "claude")
    assert server.starter.calls == []
    assert started.server is None


def test_a_server_that_does_not_answer_is_waited_for(repo, fake_tmux, server):
    server.info, server.healthy = INFO, False
    started = runtime.start_session(str(repo), "s", None, "claude")
    assert len(server.starter.calls) == 1
    assert server.waited
    assert started.server == INFO


def test_a_server_that_does_not_come_up_refuses_the_start(repo, fake_tmux, server, monkeypatch):
    def refused(started=None, timeout=None):
        raise runtime.LadoError("the LADO server did not come up in 15s; see server.log")

    monkeypatch.setattr(server_run, "wait_ready", refused)
    with pytest.raises(runtime.LadoError, match="did not come up"):
        runtime.start_session(str(repo), "s", None, "claude")
    assert state.get_session("s") is None
    assert fake_tmux == []


def test_the_server_s_own_start_finds_itself(repo, fake_tmux, server):
    server.info, server.healthy = {**INFO, "pid": os.getpid()}, False  # it serves its UI
    runtime.start_session(str(repo), "s", None, "claude")
    assert server.starter.calls == []


def test_lado_start_says_it_started_the_server(repo, fake_tmux, server, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert cli.main(["start", str(repo), "--name", "s", "--provider", "claude"]) == 0
    out = capsys.readouterr().out
    assert "lado: started the LADO server for the agents: http://127.0.0.1:8000 (pid 4242)" in out


def test_lado_start_with_a_server_says_nothing_of_it(repo, fake_tmux, server, capsys, monkeypatch):
    server.info = INFO
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert cli.main(["start", str(repo), "--name", "s", "--provider", "claude"]) == 0
    assert "LADO server" not in capsys.readouterr().out


@pytest.fixture
def running_session(repo, fake_tmux, monkeypatch, server):
    runtime.start_session(str(repo), "s", None, "claude")
    monkeypatch.setattr(cli, "_attach", lambda name: 0)


def test_attach_starts_a_server_that_is_down_without_waiting(running_session, server):
    server.starter.calls.clear()  # the start's
    server.waited.clear()
    assert cli.main(["attach", "s"]) == 0
    [(who, kwargs)] = server.starter.calls
    assert (who, kwargs["folder"]) == ("cli:attach", state.home())
    assert server.waited == []


def test_a_server_that_cannot_be_started_refuses_with_server_log(
    repo, fake_tmux, server, monkeypatch
):
    def fails(who, **kwargs):
        raise PermissionError(13, "Permission denied", "server.log")

    monkeypatch.setattr(server_start, "start", fails)
    with pytest.raises(runtime.LadoError, match=r"cannot start the LADO server: .*server\.log"):
        runtime.start_session(str(repo), "s", None, "claude")
    assert state.get_session("s") is None


def test_attach_says_when_it_cannot_start_the_server(running_session, server, monkeypatch, capsys):
    def fails(who, **kwargs):
        raise PermissionError(13, "Permission denied", "server.log")

    monkeypatch.setattr(server_start, "start", fails)
    assert cli.main(["attach", "s"]) == 0
    assert "lado: warning: cannot start the LADO server: " in capsys.readouterr().err
