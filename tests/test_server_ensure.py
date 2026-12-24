"""`lado start` and `lado attach` bring up the server of their LADO_HOME
(lado.server.run.ensure)."""

import os
from types import SimpleNamespace

import pytest

from lado import __version__, cli, loop, runtime, server_start, state
from lado.server import run as server_run

# The real start of the server, which the unit tests' start takes for running otherwise
# (tests/conftest.py, _server_taken_for_running).
ENSURE = server_run.ensure

INFO = {
    "url": "http://127.0.0.1:8000",
    "pid": 4242,
    "host": "127.0.0.1",
    "port": 8000,
    "version": __version__,
}
OLD = {**INFO, "pid": 4141, "version": "0.0.1"}  # a server an earlier LADO left running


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


@pytest.fixture
def restarts(monkeypatch):
    """server_run.restart recorded: the new server answers INFO."""
    calls = []

    def restart(where, who="ui"):
        calls.append((where, who))
        return INFO

    monkeypatch.setattr(server_run, "restart", restart)
    return calls


def test_start_restarts_a_server_of_another_version_on_its_address(
    repo, fake_tmux, server, restarts
):
    """An upgrade outside `lado update` leaves the earlier LADO's server running: the
    restarted session's agents must reach this LADO's (its older launch's sentence says
    `lado stop`, then `lado start`)."""
    server.info = OLD
    started = runtime.start_session(str(repo), "s", None, "claude")
    assert restarts == [(("127.0.0.1", 8000), "cli:start")]
    assert server.starter.calls == []
    assert started.server == {**INFO, "restarted_from": "0.0.1"}


def test_a_server_of_another_version_that_does_not_stop_refuses_the_start(
    repo, fake_tmux, server, monkeypatch
):
    server.info = OLD

    def restart(where, who="ui"):
        raise server_run.NotStopped("the LADO server (pid 4141) did not end in 10s")

    monkeypatch.setattr(server_run, "restart", restart)
    with pytest.raises(runtime.LadoError) as refused:
        runtime.start_session(str(repo), "s", None, "claude")
    assert str(refused.value) == (
        f"the running LADO server is version 0.0.1, this LADO is {__version__}, and stopping "
        "it failed: the LADO server (pid 4141) did not end in 10s; stop it with "
        "`lado server stop --force`, then run the command again"
    )
    assert state.get_session("s") is None


def test_lado_start_says_it_restarted_the_server(
    repo, fake_tmux, server, restarts, capsys, monkeypatch
):
    server.info = OLD
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert cli.main(["start", str(repo), "--name", "s", "--provider", "claude"]) == 0
    out = capsys.readouterr().out
    assert (
        f"lado: restarted the LADO server for the agents: 0.0.1 -> {__version__}, "
        "http://127.0.0.1:8000 (pid 4242)"
    ) in out


def test_attach_restarts_a_server_of_another_version(running_session, server, restarts, capsys):
    server.info = OLD
    server.starter.calls.clear()  # the start's
    assert cli.main(["attach", "s"]) == 0
    assert restarts == [(("127.0.0.1", 8000), "cli:attach")]
    err = capsys.readouterr().err
    assert f"lado: restarted the LADO server: 0.0.1 -> {__version__}" in err


def test_attach_says_when_a_server_of_another_version_does_not_stop(
    running_session, server, monkeypatch, capsys
):
    server.info = OLD

    def restart(where, who="ui"):
        raise server_run.NotStopped("it did not end")

    monkeypatch.setattr(server_run, "restart", restart)
    assert cli.main(["attach", "s"]) == 0  # its window still opens
    err = capsys.readouterr().err
    assert "lado: warning: the running LADO server is version 0.0.1" in err


def test_no_hook_restarts_a_server_of_another_version(server, restarts):
    """Only the human's commands restart it: an agent's hook, an earlier LADO's agent among
    them, never stops a server."""
    server.info = OLD
    loop.ensure("hook:Stop")
    assert restarts == []
    assert server.starter.calls == []


def test_a_restart_for_a_start_is_started_by_it(server, monkeypatch, lado_home):
    """server.log names who restarted it: `cli:start`, not `lado ui`'s `ui`."""
    held = []
    monkeypatch.setattr(server_run, "keep_down", lambda: (held.append(1) or open(os.devnull), OLD))
    monkeypatch.setattr(server_start, "stamp", lambda folder: None)
    assert server_run.restart(("127.0.0.1", 8000), who="cli:start") == INFO
    [(who, kwargs)] = server.starter.calls
    assert (who, kwargs["host"], kwargs["port"]) == ("cli:start", "127.0.0.1", 8000)
