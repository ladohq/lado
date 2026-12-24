"""lado.server.run: a server started in the background (`--started-by`), and a server that
ended without its own cleanup."""

import json
import os
import subprocess
import sys
import threading
import time

import pytest
from agent_helpers import OLD_MODE, OLD_MODE_VARIABLE

from lado import cli, runtime, server_start, state, telemetry
from lado.server import run as server_run


def _journal(home) -> list[dict]:
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture
def home(lado_home):
    state.home()  # made
    return lado_home


LOCK_WAIT = server_start.LOCK_WAIT  # the real one: the tests below shorten it


@pytest.fixture(autouse=True)
def short_lock_wait(monkeypatch):
    """A lock held throughout is a server's after a short wait, not after LOCK_WAIT's 2 s."""
    monkeypatch.setattr(server_start, "LOCK_WAIT", 0.05)


def _checked_for(seconds: float) -> threading.Timer:
    """The server lock held by another open file, as a check of it holds it on a loaded
    machine, and let go after `seconds`; the timer."""
    check = server_run.take_lock()
    timer = threading.Timer(seconds, check.close)
    timer.start()
    return timer


def test_a_start_s_lock_wait_outlasts_the_slowest_check():
    """2 s is forty times the slowest check measured under load (LAD-425); 10 ms between
    tries, so that a start after a check loses no time."""
    assert LOCK_WAIT == 2.0
    assert server_start.LOCK_POLL == 0.01


def test_take_lock_waits_out_a_check_that_holds_the_lock_for_a_while(home):
    timer = _checked_for(0.3)
    try:
        lock = server_run.take_lock(LOCK_WAIT)
    finally:
        timer.join()
    assert lock is not None
    lock.close()


@pytest.mark.parametrize("started_by", [None, "hook:s/w1"], ids=["by-hand", "background"])
def test_a_server_starting_during_a_check_of_its_lock_serves(home, monkeypatch, started_by):
    monkeypatch.setattr(server_start, "LOCK_WAIT", LOCK_WAIT)
    served = []
    monkeypatch.setattr(server_run, "_serve", lambda *args: served.append(args) or 0)
    timer = _checked_for(0.3)
    try:
        assert server_run.serve("127.0.0.1", 0, False, started_by=started_by) == 0
    finally:
        timer.join()
    assert served == [("127.0.0.1", 0, False, started_by)]
    assert _journal(home) == []


def test_a_background_server_that_finds_one_running_exits_quietly(home, capsys):
    log = server_run.log_path()
    log.write_text("x" * (telemetry.JOURNAL_MAX + 1))  # the running server's
    with server_run.take_lock():
        assert server_run.serve("127.0.0.1", 0, False, started_by="hook:s/w1") == 0
    assert capsys.readouterr() == ("", "")
    assert _journal(home) == []
    assert log.stat().st_size == telemetry.JOURNAL_MAX + 1  # not the loser's to bound
    assert not (home / "server.log.1").exists()


def test_a_server_by_hand_with_one_running_is_refused(home):
    with server_run.take_lock(), pytest.raises(runtime.LadoError, match="already runs"):
        server_run.serve("127.0.0.1", 0, False)
    assert _journal(home) == []


RUNNING = {"url": "http://127.0.0.1:8000", "host": "127.0.0.1", "port": 8000, "pid": 1}
STOP = "to stop it: lado server stop"
FORCED = (
    "it serves the running sessions s1, s2: to stop it anyway: lado server stop --force "
    "(their agents start it again at their next step)"
)


@pytest.mark.parametrize(
    "info, host, port, needing, said",
    [
        (
            RUNNING,
            "127.0.0.1",
            None,
            [],
            f"a LADO server already runs at http://127.0.0.1:8000; open it with lado ui; {STOP}",
        ),
        (RUNNING, "localhost", 8000, [], "; open it with lado ui; "),
        (RUNNING, "127.0.0.1", 0, [], "; open it with lado ui; "),
        (
            RUNNING,
            "0.0.0.0",
            8000,
            [],
            "; to move it to 0.0.0.0:8000 run lado ui --host 0.0.0.0 --port 8000; ",
        ),
        (
            RUNNING,
            "0.0.0.0",
            None,
            [],
            "; to move it to 0.0.0.0:8000 run lado ui --host 0.0.0.0 --port 8000; ",
        ),
        (
            RUNNING,
            "127.0.0.1",
            8001,
            [],
            "; to move it to 127.0.0.1:8001 run lado ui --host 127.0.0.1 --port 8001; ",
        ),
        (
            RUNNING,
            "127.0.0.1",
            None,
            ["s1", "s2"],
            f"a LADO server already runs at http://127.0.0.1:8000; open it with lado ui; {FORCED}",
        ),
        (None, "0.0.0.0", 8001, [], f"a LADO server already runs; {STOP}"),
        (None, "127.0.0.1", None, ["s1", "s2"], f"a LADO server already runs; {FORCED}"),
    ],
    ids=[
        "same",
        "same-by-name",
        "any-port",
        "other-host",
        "host-only",
        "other-port",
        "sessions",
        "starting",
        "starting-sessions",
    ],
)
def test_a_server_by_hand_with_one_running_says_what_works(
    home, monkeypatch, info, host, port, needing, said
):
    monkeypatch.setattr(server_run, "running", lambda: info)
    monkeypatch.setattr(server_run, "sessions_needing", lambda: needing)
    with server_run.take_lock(), pytest.raises(runtime.LadoError) as refused:
        server_run.serve(host, port, False)
    text = str(refused.value)
    assert said in text
    assert text.startswith("a LADO server already runs")
    if needing:
        assert "lado server stop;" not in text and not text.endswith("lado server stop")
    else:
        assert text.endswith(STOP)


@pytest.mark.parametrize(
    "host, said",
    [
        ("127.0.0.1", "; in a container its address is set by the container's .env; "),
        ("0.0.0.0", "; open it with lado ui; "),
    ],
)
def test_in_a_container_the_hint_moves_no_server(home, monkeypatch, host, said):
    """`lado ui` refuses another address there (cli._ui_restart): no move is offered."""
    from lado import update

    info = {**RUNNING, "host": "0.0.0.0"}  # the container's server (its image's command)
    monkeypatch.setattr(server_run, "running", lambda: info)
    monkeypatch.setattr(server_run, "sessions_needing", lambda: [])
    monkeypatch.setattr(update, "in_container", lambda: True)
    with server_run.take_lock(), pytest.raises(runtime.LadoError) as refused:
        server_run.serve(host, None, False)
    assert said in str(refused.value)
    assert "to move it" not in str(refused.value)


def test_a_background_server_s_refusal_is_journaled(home, monkeypatch):
    def refused():
        raise runtime.LadoError("cannot open the Agent API: a symbolic link")

    monkeypatch.setattr(server_run, "open_agent_api", refused)
    (home / "server-start").write_text(repr(time.time()))
    with pytest.raises(runtime.LadoError):
        server_run.serve("127.0.0.1", 0, False, started_by="hook:s/w1")
    [line] = _journal(home)
    assert line["where"] == "server:start"
    assert "LadoError" in line["type"]
    assert (home / "server-start").exists()  # its throttle holds: it never came up


def test_a_refusal_by_hand_is_not_journaled(home, monkeypatch):
    def refused():
        raise runtime.LadoError("cannot open the Agent API: a symbolic link")

    monkeypatch.setattr(server_run, "open_agent_api", refused)
    with pytest.raises(runtime.LadoError):
        server_run.serve("127.0.0.1", 0, False)
    assert _journal(home) == []


def test_the_lock_s_holder_bounds_server_log(home, monkeypatch):
    log = server_run.log_path()
    log.write_text("x" * (telemetry.JOURNAL_MAX + 1))
    monkeypatch.setattr(server_run, "open_agent_api", lambda: (_ for _ in ()).throw(OSError()))
    with pytest.raises(OSError):
        server_run.serve("127.0.0.1", 0, False, started_by="ui")
    assert (home / "server.log.1").stat().st_size == telemetry.JOURNAL_MAX + 1
    assert log.stat().st_size == 0


def test_start_background_starts_through_the_starter(home, monkeypatch):
    calls = []
    monkeypatch.setattr(server_start, "start", lambda *a, **k: calls.append((a, k)) or "started")
    assert server_run.start_background("0.0.0.0", 0) == "started"
    assert calls == [(("ui",), {"force": True, "host": "0.0.0.0", "port": 0, "folder": home})]


@pytest.mark.parametrize("label, who", [("update", "update"), ("other", "ui"), ("", "ui")])
def test_start_background_for_the_update_s_lado_ui_says_update(home, monkeypatch, label, who):
    calls = []
    monkeypatch.setattr(server_start, "start", lambda *a, **k: calls.append(a) or "started")
    monkeypatch.setenv("LADO_STARTED_BY", label)
    server_run.start_background(None, None)
    assert calls == [(who,)]


def test_started_by_is_hidden_from_the_help(capsys):
    with pytest.raises(SystemExit):
        cli.main(["server", "--help"])
    assert "started-by" not in capsys.readouterr().out


def test_a_server_that_died_is_journaled_once(home):
    info = {"url": "http://127.0.0.1:8000", "pid": 4242, "version": "0.50.0", "started": 1.5}
    server_run.info_path().write_text(json.dumps(info))
    assert server_run.running() is None
    [line] = _journal(home)
    assert line["where"] == "server:died"
    assert "pid 4242" in line["message"] and "0.50.0" in line["message"]
    assert not server_run.info_path().exists()
    assert server_run.running() is None
    assert len(_journal(home)) == 1


def test_no_server_file_is_no_death(home):
    assert server_run.running() is None
    assert _journal(home) == []


def test_wait_ready_waits_for_the_server_that_won(home, monkeypatch):
    """The server it started found another holding the lock and exited 0."""
    process = subprocess.Popen(["true"])
    process.wait()
    lost = server_start.Started(process.pid, 0)
    answers = iter([None, None, {"url": "http://127.0.0.1:8000", "pid": 1}])
    monkeypatch.setattr(server_run, "running", lambda: next(answers))
    monkeypatch.setattr(server_run, "_healthy", lambda url: True)
    with server_run.take_lock():  # the winner's
        assert server_run.wait_ready(lost, timeout=5)["pid"] == 1


def test_wait_ready_says_why_a_started_server_ended(home):
    server_run.log_path().write_text("before\n")
    process = subprocess.Popen(["false"])
    process.wait()
    failed = server_start.Started(process.pid, len("before\n"))
    server_run.log_path().write_text("before\nlado: no free port from 8000 to 8020\n")
    with pytest.raises(runtime.LadoError) as refused:
        server_run.wait_ready(failed, timeout=5)
    assert str(refused.value) == (
        "the LADO server ended as it started: lado: no free port from 8000 to 8020; "
        f"see {server_run.log_path()}"
    )


def test_wait_ready_watches_a_server_that_is_no_child_of_its_own(home, monkeypatch):
    """A detached server (lado.server_start) that ends as it starts is told by its pid
    alone: this process cannot wait for it."""
    server_run.log_path().write_text("")
    process = subprocess.Popen(["sleep", "30"])
    started = server_start.Started(process.pid, 0)
    seen = []
    monkeypatch.setattr(server_run, "_gone", lambda pid: seen.append(pid) or len(seen) > 2)
    try:
        with pytest.raises(runtime.LadoError, match="ended as it started; see"):
            server_run.wait_ready(started, timeout=5)
    finally:
        process.kill()
        process.wait()
    assert seen == [process.pid] * 3


def test_a_server_ended_but_not_reaped_by_its_parent_is_gone(tmp_path):
    """A server started by a long-lived process (`lado mcp`) stays a zombie until that
    process reaps it: `lado server stop`, another process, does not wait for it."""
    pid_file = tmp_path / "pid"
    code = (
        "import subprocess, sys, time; p = subprocess.Popen(['true']);"
        f" open({str(pid_file)!r}, 'w').write(str(p.pid)); time.sleep(30)"
    )
    parent = subprocess.Popen([sys.executable, "-c", code])
    try:
        deadline = time.monotonic() + 10
        while not pid_file.exists() or not pid_file.read_text():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        pid = int(pid_file.read_text())
        time.sleep(0.3)  # it has ended: a zombie of its parent
        assert server_run._gone(pid)
    finally:
        parent.kill()
        parent.wait()


def test_a_live_process_is_not_gone():
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        assert not server_run._gone(sleeper.pid)
    finally:
        sleeper.kill()
        sleeper.wait()


def test_a_server_that_starts_over_a_dead_ones_file_journals_it(home, monkeypatch):
    """Killed, its server.json left: the next server, a hook's on demand, journals the dead
    one once before it writes its own, though nobody ran `running()` in between."""
    info = {"url": "http://127.0.0.1:8000", "pid": 4242, "version": "0.50.0", "started": 1.5}
    server_run.info_path().write_text(json.dumps(info))
    monkeypatch.setattr(server_run, "open_agent_api", lambda: (_ for _ in ()).throw(OSError()))
    with pytest.raises(OSError):
        server_run.serve("127.0.0.1", 0, False, started_by="hook:s/w1")
    [line] = _journal(home)
    assert line["where"] == "server:died" and "pid 4242" in line["message"]
    assert not server_run.info_path().exists()


def test_the_server_loads_the_mcp_sdk_before_it_serves_the_agents(home, monkeypatch):
    """An agent's first tool list and its start hook reach a new server together: the SDK's
    load (lado.mcp_server, over a second on a cold cache) is done before the Agent API's
    entry opens, never in the path of the agents' first requests."""
    import lado

    monkeypatch.delitem(sys.modules, "lado.mcp_server", raising=False)
    monkeypatch.delattr(lado, "mcp_server", raising=False)
    loaded = []

    def entry():
        loaded.append("lado.mcp_server" in sys.modules)
        raise OSError("stop here")

    monkeypatch.setattr(server_run, "open_agent_api", entry)
    with pytest.raises(OSError):
        server_run.serve("127.0.0.1", 0, False)
    assert loaded == [True]


def test_stop_ends_when_its_server_is_gone_though_another_took_the_lock(home, monkeypatch):
    """An agent's hook started a new server the moment the old one let go of its lock:
    the stop is done with the server it stopped, and does not wait on the newcomer."""
    old = subprocess.Popen(["sleep", "30"])
    info = {"url": "http://127.0.0.1:8000", "pid": old.pid}
    monkeypatch.setattr(server_run, "running", lambda: info)
    monkeypatch.setattr(server_run, "STOP_TIMEOUT", 2.0)
    with server_run.take_lock():  # the newcomer's
        began = time.monotonic()
        assert server_run.stop() == info
    assert time.monotonic() - began < 1.5
    assert old.poll() is not None


def test_server_stop_stops_a_server_still_starting(home, capsys):
    """`lado server stop` while a server has its lock and not yet its server.json (a hook's
    start a moment ago): it waits for the file and stops that server, never says "not
    running" and leaves it behind."""
    starting = subprocess.Popen(["sleep", "30"])
    lock = server_run.take_lock()

    def comes_up():
        time.sleep(0.3)
        info = {"url": "http://127.0.0.1:8000", "pid": starting.pid}
        server_run.info_path().write_text(json.dumps(info))

    up = threading.Thread(target=comes_up)
    up.start()
    try:
        assert cli.main(["server", "stop"]) == 0
        assert starting.wait(5) is not None
    finally:
        up.join()
        lock.close()
        starting.kill()
        starting.wait()
    assert capsys.readouterr().out == "Stopped the LADO server at http://127.0.0.1:8000.\n"


def test_server_stop_says_not_running_when_a_start_gives_up(home, capsys):
    lock = server_run.take_lock()
    threading.Timer(0.3, lock.close).start()  # refused: ports busy
    assert cli.main(["server", "stop"]) == 0
    assert capsys.readouterr().out == "The LADO server is not running.\n"


def test_server_stop_names_a_lock_held_without_a_server(home, monkeypatch):
    """The lock held by `lado update` or `lado uninstall`, no server: a refusal that says
    so, within STOP_TIMEOUT."""
    monkeypatch.setattr(server_run, "STOP_TIMEOUT", 0.5)
    with server_run.take_lock(), pytest.raises(runtime.LadoError, match="keeps it down"):
        server_run.stop_starting()


# lado server stop while sessions run.


@pytest.fixture
def serving(home):
    """A running server, as `running` finds one: its lock held, its server.json written,
    its pid a process of its own. The process."""
    process = subprocess.Popen(["sleep", "30"])
    lock = server_run.take_lock()
    info = {"url": "http://127.0.0.1:8000", "pid": process.pid}
    server_run.info_path().write_text(json.dumps(info))
    yield process
    process.kill()
    process.wait()
    lock.close()


REFUSAL = (
    "lado: the LADO server serves the running sessions a, b: stop them first with lado stop "
    "--all, or stop the server anyway with lado server stop --force; their agents start it "
    "again at their next step\n"
)


def test_server_stop_refuses_while_sessions_run_whatever_they_recorded(serving, capsys):
    """One an older LADO recorded with its agents' mode is refused as any other, and no line
    names a mode."""
    _add("a", **RECORD)
    _add("b", **RECORD, **{OLD_MODE_VARIABLE: OLD_MODE})
    assert cli.main(["server", "stop"]) == 1
    out, err = capsys.readouterr()
    assert (out, err) == ("", REFUSAL)
    assert serving.poll() is None
    assert server_run.running() is not None


def test_server_stop_force_stops_and_names_who_starts_it_again(serving, capsys):
    for name in ("a", "b"):
        _add(name, **RECORD)
    assert cli.main(["server", "stop", "--force"]) == 0
    assert serving.poll() is not None
    out, err = capsys.readouterr()
    assert out == "Stopped the LADO server at http://127.0.0.1:8000.\n"
    assert err == (
        "lado: the running sessions a, b start it again at their agents' next step "
        "(stop them with lado stop --all)\n"
    )


def test_server_stop_leaves_stopped_sessions_alone(serving, capsys):
    _add("stopped", **RECORD)
    state.stop_session("stopped")
    assert cli.main(["server", "stop"]) == 0
    assert serving.poll() is not None
    assert capsys.readouterr() == ("Stopped the LADO server at http://127.0.0.1:8000.\n", "")


def test_server_stop_with_no_server_says_so_whatever_sessions_are_recorded(home, capsys):
    _add("a", **RECORD)
    assert cli.main(["server", "stop"]) == 0
    assert capsys.readouterr() == ("The LADO server is not running.\n", "")


def test_server_stop_refuses_a_server_still_starting(home, capsys):
    _add("a", **RECORD)
    with server_run.take_lock():  # a hook's server, its server.json not written yet
        assert cli.main(["server", "stop"]) == 1
    assert "serves the running sessions a: " in capsys.readouterr().err


def test_force_without_stop_is_refused(home, capsys):
    assert cli.main(["server", "--force"]) == 1
    assert capsys.readouterr().err == "lado: --force goes with lado server stop\n"


def test_server_stop_goes_on_when_lado_db_cannot_be_read(serving, capsys, monkeypatch):
    """A lado.db of a newer LADO: the human's stop does not depend on it."""
    _add("a", **RECORD)

    def newer():
        raise state.SchemaError("lado.db is of a newer LADO")

    monkeypatch.setattr(state, "list_sessions", newer)
    assert cli.main(["server", "stop"]) == 0
    assert serving.poll() is not None
    assert capsys.readouterr().err == ""


# A dead server's socket.


def _socket_at_home():
    from lado.server import agent_socket

    path = agent_socket.socket_path(state.home(), os.getuid())
    path.parent.mkdir(mode=0o700, exist_ok=True)
    return path


def test_a_dead_server_s_socket_goes_when_the_lock_is_free(home):
    import socket

    path = _socket_at_home()
    left = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    left.bind(str(path))
    left.close()  # as after kill -9: the file stays
    info = {"url": "http://127.0.0.1:8000", "pid": 4242, "version": "0.50.0", "started": 1.5}
    server_run.info_path().write_text(json.dumps(info))
    try:
        assert server_run.running() is None
        assert not path.exists()
        assert [line["where"] for line in _journal(home)] == ["server:died"]
    finally:
        path.unlink(missing_ok=True)


def test_a_socket_without_a_server_json_goes_too(home):
    import socket

    path = _socket_at_home()
    left = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    left.bind(str(path))
    left.close()
    try:
        assert server_run.running() is None
        assert not path.exists()
        assert _journal(home) == []
    finally:
        path.unlink(missing_ok=True)


def test_what_is_no_socket_at_the_socket_s_path_is_left(home, capsys):
    path = _socket_at_home()
    path.write_text("mine")
    try:
        assert cli.main(["server", "stop"]) == 0
        assert capsys.readouterr().out == "The LADO server is not running.\n"
        assert path.read_text() == "mine"
        path.unlink()
        path.mkdir()
        assert server_run.running() is None
        assert path.is_dir()
    finally:
        if path.is_dir():
            path.rmdir()
        path.unlink(missing_ok=True)


def test_a_starting_server_removes_a_dead_one_s_socket(home, monkeypatch):
    import socket

    path = _socket_at_home()
    left = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    left.bind(str(path))
    left.close()
    seen = []
    monkeypatch.setattr(server_run, "_serve", lambda *args: seen.append(path.exists()) or 0)
    try:
        assert server_run.serve("127.0.0.1", 0, False) == 0
        assert seen == [False]
    finally:
        path.unlink(missing_ok=True)


# The keeper: the sessions' passes in the server.

RECORD = {"LADO_TMUX_SOCKET": "a"}


def _add(name: str, **environment) -> None:
    state.add_session(state.Session(name, "/r", None, "claude", environment=environment))


def test_the_keeper_takes_every_running_session(home, monkeypatch):
    """Whatever an older LADO recorded of its agents' mode, and one started before LADO
    recorded its tmux socket (on the server's own)."""
    _add("now", **RECORD)
    _add("old", **RECORD, **{OLD_MODE_VARIABLE: OLD_MODE})
    _add("server", **RECORD, **{OLD_MODE_VARIABLE: "server"})
    _add("socketless", **{OLD_MODE_VARIABLE: OLD_MODE})
    _add("stopped", **RECORD)
    state.stop_session("stopped")
    taken, release = [], threading.Event()
    monkeypatch.setattr(
        server_run.Keeper, "_session", lambda self, sess: taken.append(sess.name) or release.wait()
    )
    keeper = server_run.Keeper(threading.Event())
    keeper.look()
    keeper.look()  # its thread lives: no second one
    release.set()
    assert sorted(taken) == ["now", "old", "server", "socketless"]


def test_a_session_without_a_recorded_socket_runs_on_the_server_s_own(home, monkeypatch):
    """Started by an older LADO before it recorded its tmux socket: its thread looks for it
    where `lado ls` does, on the server's own socket, and fails on nothing."""
    from lado import loop, tmux

    _add("socketless")
    monkeypatch.setenv(tmux.VARIABLE, "the-server-s-own")
    monkeypatch.setattr(loop, "home_gone", lambda: False)
    looked = []
    monkeypatch.setattr(server_run, "_tmux_there", lambda name: looked.append(tmux.socket()))
    monkeypatch.setattr(telemetry, "record", lambda *a, **k: pytest.fail(f"journaled {a}"))
    keeper = server_run.Keeper(threading.Event())
    keeper._session(state.get_session("socketless"))
    assert looked == ["the-server-s-own"]
    assert "socketless" in keeper.gone and not keeper.failed


def test_the_keeper_s_looks_keep_one_connection_to_the_database(home, monkeypatch):
    _add("s", **RECORD)
    monkeypatch.setattr(server_run.Keeper, "_session", lambda self, sess: None)
    stop, looks, opened = threading.Event(), [], []
    real_open, real_look = state._open, server_run.Keeper.look
    monkeypatch.setattr(state, "_open", lambda: opened.append(1) or real_open())

    def look(self):
        real_look(self)
        looks.append(1)
        self.wake()  # the next look at once
        if len(looks) == 5:
            stop.set()

    monkeypatch.setattr(server_run.Keeper, "look", look)
    server_run.Keeper(stop).run()
    assert len(looks) == 5
    assert len(opened) == 1


def test_the_keeper_starts_a_new_thread_for_one_that_ended(home, monkeypatch):
    _add("s", **RECORD)
    taken = []
    monkeypatch.setattr(server_run.Keeper, "_session", lambda self, sess: taken.append(sess.name))
    keeper = server_run.Keeper(threading.Event())
    keeper.look()
    keeper.threads["s"].join(5)
    keeper.look()
    keeper.threads["s"].join(5)
    assert taken == ["s", "s"]


def _passes(monkeypatch) -> list:
    """What the keeper's thread hands lado.loop.passes, with the socket and the timing bound
    then."""
    from lado import loop, tmux

    ran = []

    def passes(session, interval, stop, where, why):
        ran.append((session, interval, where, tmux.socket(), runtime.timing("RETRY_DELAYS")))

    monkeypatch.setattr(loop, "passes", passes)
    monkeypatch.setattr(server_run, "_tmux_there", lambda session: True)
    return ran


def test_a_session_s_thread_runs_on_its_recorded_socket_interval_and_timings(home, monkeypatch):
    _add("s", **RECORD, LADO_LOOP_INTERVAL="0.25", LADO_RETRY_DELAYS="1,2")
    _add("t", **RECORD)
    monkeypatch.setattr(runtime, "RETRY_DELAYS", (15.0,))
    from lado import loop

    monkeypatch.setattr(loop, "INTERVAL", 2.0)
    ran = _passes(monkeypatch)
    keeper = server_run.Keeper(threading.Event())
    keeper.look()
    for thread in keeper.threads.values():
        thread.join(5)
    assert sorted(ran) == [
        ("s", 0.25, " in lado server", "a", (1.0, 2.0)),
        ("t", 2.0, " in lado server", "a", (15.0,)),
    ]
    assert not loop.running("s")  # the lock let go


def test_a_lock_held_by_a_probe_leaves_the_session_to_the_next_look(home, monkeypatch):
    from lado import loop

    _add("s", **RECORD)
    ran = _passes(monkeypatch)
    keeper = server_run.Keeper(threading.Event())
    with loop.take_lock("s"):  # `loop.running()` of the UI's feed
        keeper.look()
        keeper.threads["s"].join(5)
    assert ran == []
    keeper.look()
    keeper.threads["s"].join(5)
    assert [r[0] for r in ran] == ["s"]


def test_a_thread_s_own_failure_is_journaled_and_the_next_look_starts_another(
    home, monkeypatch, capsys
):
    from lado import loop

    _add("s", **RECORD)
    monkeypatch.setattr(server_run, "_tmux_there", lambda session: True)

    def broken(*args, **kwargs):
        raise RuntimeError("a bug")

    monkeypatch.setattr(loop, "passes", broken)
    keeper = server_run.Keeper(threading.Event())
    for _ in range(3):  # the same failure at each look: one line, journaled once
        keeper.look()
        keeper.threads["s"].join(5)
    [line] = _journal(home)
    assert (line["where"], line["session"]) == ("server:loop", "s")
    assert capsys.readouterr().out.count("the passes of session s ended on an error") == 1
    assert not loop.running("s")
    ran = _passes(monkeypatch)
    keeper.look()
    keeper.threads["s"].join(5)
    assert [r[0] for r in ran] == ["s"]
    monkeypatch.setattr(loop, "passes", broken)  # after passes that worked: a new failure
    keeper.look()
    keeper.threads["s"].join(5)
    assert len(_journal(home)) == 2


def test_a_session_s_thread_makes_no_home_deleted_under_it_again(home, monkeypatch):
    """Deleted between the pass's look for lado.db and its next read of it: in the thread
    the read fails, and the home stays deleted; the server's other threads are not bound."""
    import shutil

    from lado import loop

    _add("s", **RECORD)
    monkeypatch.setattr(server_run, "_tmux_there", lambda session: True)
    seen = []

    def passes(session, interval, stop, where, why):
        shutil.rmtree(home)
        try:
            state.get_session(session)
        except Exception as error:
            seen.append(type(error).__name__)

    monkeypatch.setattr(loop, "passes", passes)
    keeper = server_run.Keeper(threading.Event())
    keeper.look()
    keeper.threads["s"].join(5)
    assert not home.exists() and seen == ["OperationalError"]
    assert state.home().is_dir()  # this thread, not the session's, makes it as ever


def test_a_session_whose_tmux_session_is_gone_is_left_until_it_is_started_again(home, monkeypatch):
    from lado import loop

    _add("s", **RECORD)
    ran = _passes(monkeypatch)
    looked = []
    monkeypatch.setattr(server_run, "_tmux_there", lambda session: looked.append(1) or False)
    monkeypatch.setattr(loop, "wait_for_lock", lambda s: pytest.fail("the lock taken"))
    keeper = server_run.Keeper(threading.Event())
    for _ in range(3):
        keeper.look()
        if "s" in keeper.threads:
            keeper.threads["s"].join(5)
    assert ran == [] and not (home / "loop.log").exists()
    assert len(looked) == 1  # not asked of tmux again at each look
    # Started again (a new supervisor's launch): looked at anew.
    state.add_agent(
        state.Agent("s", "supervisor", "supervisor", "/r", None, None, "idle", "claude")
    )
    keeper.look()
    keeper.threads["s"].join(5)
    assert len(looked) == 2


def test_the_thread_ends_when_the_session_is_started_again_with_another_record(home, monkeypatch):
    from lado import loop

    _add("s", **RECORD)
    reasons = []

    def passes(session, interval, stop, where, why):
        reasons.append(why(session))
        with state.connect() as db:  # started again, on another socket
            db.execute(
                "UPDATE sessions SET environment = ? WHERE name = 's'",
                (json.dumps({"LADO_TMUX_SOCKET": "b"}),),
            )
        reasons.append(why(session))
        state.stop_session("s")
        reasons.append(why(session))

    monkeypatch.setattr(loop, "passes", passes)
    monkeypatch.setattr(server_run, "_tmux_there", lambda session: True)
    keeper = server_run.Keeper(threading.Event())
    keeper.look()
    keeper.threads["s"].join(5)
    assert reasons == [
        None,
        "the session's record changed: it was started again",
        loop.STOPPED,
    ]


def test_the_keeper_looks_at_once_when_woken_and_ends_with_the_server(home, monkeypatch):
    monkeypatch.setattr(server_run, "KEEP_EVERY", 60.0)
    looks = []
    monkeypatch.setattr(server_run.Keeper, "look", lambda self: looks.append(1))
    stop = threading.Event()
    keeper = server_run.Keeper(stop)
    thread = threading.Thread(target=keeper.run)
    thread.start()
    time.sleep(0.1)
    keeper.wake()
    time.sleep(0.1)
    stop.set()
    keeper.wake()
    thread.join(5)
    assert not thread.is_alive() and len(looks) == 2


# The stop's own deadline (LAD-416).


def test_the_stop_s_limits_follow_its_waits_with_their_margins():
    """One chain: a change of a wait moves the server's limit and the stoppers' timeout."""
    from lado.server import agent_socket

    run = server_run
    assert run.SHUTDOWN_WAITS == run.SHUTDOWN_GRACE + run.KEEP_EVERY + run.KEEP_JOIN
    assert run.SHUTDOWN_LIMIT >= run.SHUTDOWN_WAITS + 3
    assert run.STOP_TIMEOUT >= run.SHUTDOWN_LIMIT + 4
    # The watcher is joined within the keeper's wait: its check under way must fit.
    assert agent_socket.CHECK_EVERY <= run.KEEP_EVERY + run.KEEP_JOIN


class _Timers:
    """threading.Timer as server_run uses it, recorded and never run."""

    def __init__(self):
        self.started: list = []

    def __call__(self, interval, function):
        timers = self

        class Timer:
            daemon = False

            def start(self):
                timers.started.append((interval, function, self.daemon))

        return Timer()


@pytest.fixture
def timers(monkeypatch):
    found = _Timers()
    monkeypatch.setattr(server_run, "_deadline", None)
    monkeypatch.setattr(server_run.threading, "Timer", found)
    return found


def test_the_deadline_is_armed_once_at_the_first_signal(timers):
    server_run.arm_deadline()
    server_run.arm_deadline()  # a second Ctrl-C or SIGTERM: the limit runs from the first
    assert timers.started == [(server_run.SHUTDOWN_LIMIT, server_run._overran, True)]


def test_a_signal_while_the_deadline_is_armed_does_not_hang(monkeypatch):
    """A second signal runs its handler inside the first one, on the main thread, e.g.
    while the timer starts: it must neither wait for the first nor leave none armed."""
    monkeypatch.setattr(server_run, "_deadline", None)
    made: list[threading.Timer] = []
    real = threading.Timer

    def timer(interval, function):
        if not made:
            made.append(real(3600, lambda: None))  # never fires within the test
            server_run.arm_deadline()  # the second signal, nested in the first
            return made[0]
        made.append(real(3600, lambda: None))
        return made[-1]

    monkeypatch.setattr(server_run.threading, "Timer", timer)
    arming = threading.Thread(target=server_run.arm_deadline, daemon=True)
    arming.start()
    arming.join(5)
    try:
        assert not arming.is_alive(), "the nested arming waited for the first"
        assert server_run._deadline is not None and server_run._deadline.is_alive()
    finally:
        for each in made:
            each.cancel()


def test_the_sigterm_handler_outside_uvicorn_arms_the_deadline(timers):
    with pytest.raises(SystemExit) as ended:
        server_run._exit(15, None)
    assert ended.value.code == 0
    assert len(timers.started) == 1


@pytest.fixture
def forced_end(home, monkeypatch, tmp_path):
    """A function that gives _overran a real file as its stderr (faulthandler writes to its
    descriptor) and records os._exit instead of ending the tests: (that file, the codes).
    Called in the test: pytest's capture sets sys.stderr again after the fixtures."""
    opened = []

    def patched():
        err = open(tmp_path / "stderr", "w+")  # noqa: SIM115 (closed below)
        opened.append(err)
        monkeypatch.setattr(server_run.sys, "stderr", err)
        codes: list = []
        monkeypatch.setattr(server_run.os, "_exit", codes.append)
        return err, codes

    yield patched
    for err in opened:
        err.close()


def test_a_stop_past_its_limit_names_its_threads_and_ends_the_process(forced_end, home):
    err, codes = forced_end()
    server_run.info_path().write_text("{}")
    server_run._overran()
    assert codes == [1]
    err.seek(0)
    said = err.read()
    limit = f"{server_run.SHUTDOWN_LIMIT:g}s"
    first = f"lado: the LADO server did not finish its stop in {limit}; ending it now"
    assert said.startswith(f"{first}; its threads:\n")
    assert "Current thread" in said and "test_server_run.py" in said  # this thread's stack
    [entry] = _journal(home)
    assert entry["where"] == "server:stop" and first in entry["message"]
    assert not server_run.info_path().exists()


def test_a_forced_end_after_an_uninstall_makes_no_lado_home(forced_end, home):
    import shutil

    _, codes = forced_end()
    shutil.rmtree(home)
    server_run._overran()
    assert codes == [1]
    assert not home.exists()


def test_a_failing_step_of_the_forced_end_still_ends_the_process(forced_end, monkeypatch):
    err, codes = forced_end()
    err.close()  # nothing can be written
    monkeypatch.setattr(server_run.state, "home_path", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        server_run._overran()
    assert codes == [1]


def test_a_server_on_this_machine_is_asked_past_the_shell_s_proxy(monkeypatch):
    """`lado start` waits for its own server by /api/health: a proxy the shell names (and
    no NO_PROXY) must not stand between LADO and a server on 127.0.0.1."""
    import http.server
    import urllib.request

    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")  # nothing listens there
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(urllib.request, "_opener", None)  # a process that starts so
    try:
        assert server_run.health(f"http://127.0.0.1:{server.server_port}") == {"ok": True}
    finally:
        server.shutdown()
        server.server_close()
