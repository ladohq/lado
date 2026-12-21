"""lado.server_start: the one starter of `lado server` in the background."""

import fcntl
import os
import stat
import subprocess
import sys
import threading
import time

import pytest

from lado import interpreter, launch_env, server_start

REAL_COMMAND = server_start.command  # tests/conftest.py's guard replaces it in unit tests


@pytest.fixture
def popens(monkeypatch):
    """The launchers the starter would start: (argv, kwargs); each names the server's pid
    4242."""
    calls = []

    class FakePopen:
        returncode = 0

        def __init__(self, argv, **kwargs):
            calls.append((argv, kwargs))

        def communicate(self, timeout=None):
            return "4242\n", None

    monkeypatch.setattr(server_start.subprocess, "Popen", FakePopen)
    return calls


@pytest.fixture
def home(lado_home):
    lado_home.mkdir()
    return lado_home


def test_no_lado_home_starts_nothing(monkeypatch, popens):
    monkeypatch.delenv("LADO_HOME")
    assert server_start.start("hook:s/w1") is None
    assert popens == []


def test_a_home_that_is_gone_starts_nothing_and_is_not_made(lado_home, popens):
    assert server_start.start("hook:s/w1") is None
    assert popens == []
    assert not lado_home.exists()


def test_a_held_lock_starts_nothing(home, popens, monkeypatch):
    monkeypatch.setattr(server_start, "LOCK_WAIT", 0.05)  # a server's, not a check's
    with open(home / "server.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert server_start.start("hook:s/w1", force=True) is None
    assert popens == []
    assert not (home / "server-start").exists()


def _checked_for_a_moment(home, how):
    """The server lock held with `how` by another open file, as a check of it holds it,
    and let go after 50 ms; the timer."""
    lock = open(home / server_start.LOCK, "a")
    fcntl.flock(lock, how | fcntl.LOCK_NB)
    timer = threading.Timer(0.05, lock.close)
    timer.start()
    return timer


@pytest.mark.parametrize("how", [fcntl.LOCK_SH, fcntl.LOCK_EX], ids=["starting", "held"])
def test_a_forced_start_waits_out_a_moment_s_check_of_the_lock(home, popens, how):
    timer = _checked_for_a_moment(home, how)
    try:
        assert server_start.start("ui", force=True, host="0.0.0.0", port=0) is not None
    finally:
        timer.join()
    assert len(popens) == 1
    assert (home / "server-start").exists()


def test_a_forced_start_waits_out_a_check_that_holds_the_lock_for_a_while(home, popens):
    """As long as the server it starts would (LAD-425): server_start.LOCK_WAIT for both."""
    lock = open(home / server_start.LOCK, "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    timer = threading.Timer(0.8, lock.close)  # past the old 0.5 s
    timer.start()
    try:
        assert server_start.start("ui", force=True) is not None
    finally:
        timer.join()
    assert len(popens) == 1


def test_a_client_s_start_tries_the_lock_once(home, popens):
    with open(home / server_start.LOCK, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        began = time.monotonic()
        assert server_start.start("hook:s/w1") is None
        assert time.monotonic() - began < server_start.LOCK_WAIT / 2
    assert popens == []


def test_a_start_within_the_throttle_starts_nothing_unless_forced(home, popens):
    assert server_start.start("hook:s/w1") is not None
    assert server_start.start("hook:s/w2") is None
    assert len(popens) == 1
    assert server_start.start("cli:start", force=True) is not None
    assert len(popens) == 2


def test_an_old_stamp_lets_a_start_go(home, popens):
    (home / "server-start").write_text(repr(time.time() - server_start.THROTTLE - 1))
    assert server_start.start("hook:s/w1") is not None
    assert len(popens) == 1


def test_a_start_writes_its_stamp_and_starts_the_server_for_who(home, popens, monkeypatch):
    monkeypatch.setattr(server_start, "command", REAL_COMMAND)
    monkeypatch.setenv("LADO_TMUX_SOCKET", "lado-x")
    before = time.time()
    started = server_start.start("hook:s/w1")
    [(argv, kwargs)] = popens
    server = interpreter.run_module("lado.cli", "server", "--started-by", "hook:s/w1")
    assert argv == interpreter.run_module("lado.server_start", *server)
    assert kwargs["cwd"] == home
    assert kwargs["start_new_session"] is True
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.PIPE
    assert kwargs["env"]["LADO_TMUX_SOCKET"] == "lado-x"
    assert kwargs["env"]["PYTHONUNBUFFERED"] == "1"
    assert started == server_start.Started(4242, 0)
    stamp = home / "server-start"
    assert before <= float(stamp.read_text()) <= time.time()
    assert stat.S_IMODE(stamp.stat().st_mode) == 0o600
    assert stat.S_IMODE((home / "server.log").stat().st_mode) == 0o600


def test_a_start_with_host_and_port(home, popens, monkeypatch):
    monkeypatch.setattr(server_start, "command", REAL_COMMAND)
    started = server_start.start("ui", force=True, host="0.0.0.0", port=0)
    [(argv, _)] = popens
    assert argv[-6:] == ["--host", "0.0.0.0", "--port", "0", "--started-by", "ui"]
    assert started is not None


def test_log_from_is_the_log_s_end(home, popens):
    (home / "server.log").write_text("an earlier server\n")
    assert server_start.start("ui").log_from == len("an earlier server\n")


def test_the_server_gets_no_agent_s_launch_but_lado_s_settings(home, monkeypatch):
    env = {
        "PATH": "/bin",
        "LADO_HOME": str(home),
        "LADO_TMUX_SOCKET": "lado-s",
        "LADO_AGENT_API": "server",
        "LADO_REPOS": "/ws",
        "LADO_ENV_DIR": "/env",
        "LADO_TEST_ID": "t",
        "LADO_SESSION": "s",
        "LADO_AGENT": "w1",
        "LADO_AGENT_TOKEN": "v1.secret",
        "LADO_AGENT_API_ADDRESS": "/tmp/x.sock",
        "LADO_AGENT_API_QUEUE": "/q",
        "CLAUDE_CONFIG_DIR": "/agents/s/w1",
        "CLAUDECODE": "1",
        "TMPDIR": "/tmp/lado-1/s/w1",
        "TMUX": "/tmp/tmux,1,0",
        "TMUX_PANE": "%1",
    }
    names = [k for k in env if k not in ("PATH", "LADO_TEST_ID", "CLAUDECODE", "TMUX", "TMUX_PANE")]
    env[launch_env.LAUNCH_VARS] = ",".join(names)
    assert server_start.server_env(env) == {
        "PATH": "/bin",
        "LADO_HOME": str(home),
        "LADO_TMUX_SOCKET": "lado-s",
        "LADO_AGENT_API": "server",
        "LADO_REPOS": "/ws",
        "LADO_ENV_DIR": "/env",
        "LADO_TEST_ID": "t",
        "PYTHONUNBUFFERED": "1",
    }


def test_the_server_gets_no_label_of_the_update_s_commands(home):
    env = {"PATH": "/bin", "LADO_HOME": str(home), "LADO_STARTED_BY": "update"}
    assert server_start.server_env(env) == {
        "PATH": "/bin",
        "LADO_HOME": str(home),
        "PYTHONUNBUFFERED": "1",
    }


def test_a_terminal_s_environment_goes_as_it_is(home):
    env = {"PATH": "/bin", "LADO_HOME": str(home), "TMPDIR": "/var/t", "HOME": "/h"}
    assert server_start.server_env(env) == {**env, "PYTHONUNBUFFERED": "1"}


def test_the_module_loads_no_lado_state():
    code = "import sys, lado.server_start; print(sorted(m for m in sys.modules if 'lado' in m))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == str(
        ["lado", "lado.interpreter", "lado.launch_env", "lado.server_start"]
    )


def test_a_real_start_runs_its_command(home, monkeypatch):
    """The process runs in LADO_HOME, apart from the caller's session, its output in the log."""
    script = "import os; print(os.getcwd(), os.getsid(0) == os.getpid(), os.getpid(), flush=True)"
    monkeypatch.setattr(server_start, "command", lambda *a: [sys.executable, "-c", script])
    started = server_start.start("test")
    log = home / "server.log"
    deadline = time.monotonic() + 10
    while not log.read_text() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert log.read_text() == f"{os.path.realpath(home)} True {started.pid}\n"


def test_a_launcher_that_cannot_start_the_server_is_an_os_error(home, monkeypatch):
    """Its traceback goes to server.log, which `lado start` names."""
    monkeypatch.setattr(server_start, "command", lambda *a: [str(home / "no-such-command")])
    with pytest.raises(OSError, match=r"the server's launcher failed \(exit code 1\)"):
        server_start.start("test")
    assert "no-such-command" in (home / "server.log").read_text()


def test_a_server_that_came_up_ends_the_throttle(home, popens):
    assert server_start.start("hook:s/w1") is not None
    server_start.up(home)
    assert not (home / "server-start").exists()
    assert server_start.start("hook:s/w2") is not None
    assert len(popens) == 2
    server_start.up(home / "gone")  # no stamp, no folder: nothing to end


def _parent(pid: int) -> int:
    found = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True)
    return int(found.stdout.strip() or 0)


def _ancestors(pid: int) -> list[int]:
    found = []
    while pid > 1:
        pid = _parent(pid)
        found.append(pid)
    return found


def test_a_started_server_is_no_child_of_its_starter(home, monkeypatch):
    """Its parent is the system's, not the process that started it nor any of that one's,
    and its session and process group are its own: a CLI that ends its MCP server's process
    tree does not end the server that server started."""
    script = "import os, time; print(os.getpid(), flush=True); time.sleep(30)"
    monkeypatch.setattr(server_start, "command", lambda *a: [sys.executable, "-c", script])
    server_start.start("test")
    log = home / "server.log"
    deadline = time.monotonic() + 10
    while not log.read_text().strip() and time.monotonic() < deadline:
        time.sleep(0.05)
    pid = int(log.read_text())
    try:
        assert os.getpid() not in _ancestors(pid)
        assert os.getpgid(pid) == pid
        assert os.getsid(pid) == pid
    finally:
        os.kill(pid, 9)


def test_lado_s_own_command_names_its_home(home, popens, monkeypatch):
    """`lado start` with LADO_HOME unset runs on ~/.lado (lado.state.home), and says so."""
    monkeypatch.delenv("LADO_HOME")
    assert server_start.start("cli:start", force=True, folder=home) is not None
    assert popens[0][1]["cwd"] == home


def test_a_named_home_that_is_gone_starts_nothing(lado_home, popens):
    assert server_start.start("cli:start", force=True, folder=lado_home) is None
    assert popens == []


# Whether LADO keeps the server down: `lado update` or `lado uninstall` holds both locks.


def _held(*paths):
    """The files at `paths` locked as their holders lock them; the open files."""
    held = []
    for path in paths:
        lock = open(path, "a")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.append(lock)
    return held


def test_both_locks_held_keep_the_server_down(home):
    held = _held(home / server_start.LOCK, home / server_start.UPDATE_LOCK)
    try:
        assert server_start.kept_down(home)
    finally:
        for lock in held:
            lock.close()


def test_one_lock_alone_keeps_nothing_down(home):
    for path in (home / server_start.LOCK, home / server_start.UPDATE_LOCK):
        (home / server_start.LOCK).touch()
        (home / server_start.UPDATE_LOCK).touch()
        [lock] = _held(path)
        with lock:
            assert not server_start.kept_down(home)


def test_no_update_lock_is_nothing_kept_down_and_no_file_made(home):
    [lock] = _held(home / server_start.LOCK)
    with lock:
        assert not server_start.kept_down(home)
    assert not (home / server_start.UPDATE_LOCK).exists()


def test_a_home_that_is_gone_is_nothing_kept_down_and_not_made(lado_home):
    assert not server_start.kept_down(lado_home)
    assert not lado_home.exists()


def test_free_locks_are_still_free_after_the_look(home):
    (home / server_start.LOCK).touch()
    (home / server_start.UPDATE_LOCK).touch()
    assert not server_start.kept_down(home)
    held = _held(home / server_start.LOCK, home / server_start.UPDATE_LOCK)  # takes both
    for lock in held:
        lock.close()


# Whether a server is starting: its lock held, and LADO not keeping it down.


def test_the_server_s_lock_alone_is_a_server_starting(home):
    [lock] = _held(home / server_start.LOCK)
    with lock:
        assert server_start.starting(home)
    assert not (home / server_start.UPDATE_LOCK).exists()


def test_a_server_kept_down_is_no_server_starting(home):
    held = _held(home / server_start.LOCK, home / server_start.UPDATE_LOCK)
    try:
        assert not server_start.starting(home)
    finally:
        for lock in held:
            lock.close()


def test_a_free_lock_or_none_is_no_server_starting(home):
    assert not server_start.starting(home)
    assert not (home / server_start.LOCK).exists()
    (home / server_start.LOCK).touch()
    assert not server_start.starting(home)
