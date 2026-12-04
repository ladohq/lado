"""lado.server_start: the one starter of `lado server` in the background."""

import fcntl
import os
import stat
import subprocess
import sys
import time

import pytest

from lado import interpreter, launch_env, server_start

REAL_COMMAND = server_start.command  # tests/conftest.py's guard replaces it in unit tests


@pytest.fixture
def popens(monkeypatch):
    """The processes the starter would start: (argv, kwargs, the log's text at the call)."""
    calls = []

    class FakePopen:
        def __init__(self, argv, **kwargs):
            calls.append((argv, kwargs))
            self.pid = 4242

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


def test_a_held_lock_starts_nothing(home, popens):
    with open(home / "server.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert server_start.start("hook:s/w1", force=True) is None
    assert popens == []
    assert not (home / "server-start").exists()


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
    assert argv == interpreter.run_module("lado.cli", "server", "--started-by", "hook:s/w1")
    assert kwargs["cwd"] == home
    assert kwargs["start_new_session"] is True
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.STDOUT
    assert kwargs["env"]["LADO_TMUX_SOCKET"] == "lado-x"
    assert kwargs["env"]["PYTHONUNBUFFERED"] == "1"
    assert started.log_from == 0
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
    script = "import os; print(os.getcwd(), os.getsid(0) == os.getpid(), flush=True)"
    monkeypatch.setattr(server_start, "command", lambda *a: [sys.executable, "-c", script])
    started = server_start.start("test")
    assert started.process.wait(timeout=10) == 0
    assert (home / "server.log").read_text() == f"{os.path.realpath(home)} True\n"


def test_lado_s_own_command_names_its_home(home, popens, monkeypatch):
    """`lado start` with LADO_HOME unset runs on ~/.lado (lado.state.home), and says so."""
    monkeypatch.delenv("LADO_HOME")
    assert server_start.start("cli:start", force=True, folder=home) is not None
    assert popens[0][1]["cwd"] == home


def test_a_named_home_that_is_gone_starts_nothing(lado_home, popens):
    assert server_start.start("cli:start", force=True, folder=lado_home) is None
    assert popens == []
