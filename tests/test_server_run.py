"""lado.server.run: a server started in the background (`--started-by`), and a server that
ended without its own cleanup."""

import json
import subprocess
import sys
import threading
import time

import pytest

from lado import cli, runtime, server_start, state, telemetry
from lado.server import run as server_run


def _journal(home) -> list[dict]:
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture
def home(lado_home):
    state.home()  # made
    return lado_home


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


def test_a_background_server_s_refusal_is_journaled(home, monkeypatch):
    def refused():
        raise runtime.LadoError("cannot open the Agent API: a symbolic link")

    monkeypatch.setattr(server_run, "open_agent_api", refused)
    with pytest.raises(runtime.LadoError):
        server_run.serve("127.0.0.1", 0, False, started_by="hook:s/w1")
    [line] = _journal(home)
    assert line["where"] == "server:start"
    assert "LadoError" in line["type"]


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
    lost = server_start.Started(subprocess.Popen(["true"]), 0)
    lost.process.wait()
    answers = iter([None, None, {"url": "http://127.0.0.1:8000", "pid": 1}])
    monkeypatch.setattr(server_run, "running", lambda: next(answers))
    monkeypatch.setattr(server_run, "_healthy", lambda url: True)
    with server_run.take_lock():  # the winner's
        assert server_run.wait_ready(lost, timeout=5)["pid"] == 1


def test_wait_ready_says_why_a_started_server_ended(home):
    server_run.log_path().write_text("before\n")
    failed = server_start.Started(subprocess.Popen(["false"]), len("before\n"))
    failed.process.wait()
    server_run.log_path().write_text("before\nlado: no free port from 8000 to 8020\n")
    with pytest.raises(runtime.LadoError, match="exit code 1: lado: no free port"):
        server_run.wait_ready(failed, timeout=5)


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
