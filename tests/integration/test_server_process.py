"""The UI server as a process: one per LADO_HOME, started by `lado ui` in the background,
ended by `lado server stop`. No browser: that is tests/ui/."""

import http.client
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import fake_provider
import pytest
from agent_helpers import FORCED_END, TIMEOUT, wait_for
from test_scratch_start import idle
from test_server_launch_process import call, server  # noqa: F401 (a fixture)

from lado import runtime, state, telemetry
from lado.server import agent_socket, auth
from lado.server import run as server_run

# Its tests start, stop or restart the UI server themselves (tests/agent_api_mode.py).
pytestmark = [pytest.mark.integration, pytest.mark.own_server]


def lado_cli(*args: str, timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "lado.cli", *args],
        capture_output=True,
        text=True,
        env=os.environ,
        check=False,
        timeout=timeout,
    )


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie of a process this test started counts as ended, and so does an empty answer:
    # its parent (init) may reap the zombie between the signal and `ps`.
    found = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    stat = found.stdout.strip()
    return bool(stat) and not stat.startswith("Z")


def gone(pid: int, timeout: float = server_run.STOP_TIMEOUT) -> bool:
    deadline = time.monotonic() + timeout
    while alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


class StopAtRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


@pytest.fixture(autouse=True)
def no_server_left():
    yield
    info = server_run.running()
    if info:
        server_run.stop()
        pytest.fail(f"the test left a LADO server running: {info}")


def test_ui_starts_one_server_in_the_background_and_stop_ends_it():
    first = lado_cli("ui", "--no-open", "--port", "0")
    assert first.returncode == 0, first.stderr
    info = server_run.running()
    assert first.stdout.strip() == f"{info['url']}/?token={auth.token()}"
    log = (state.home() / "server.log").read_text()
    assert (
        f"LADO server {info['version']} at {info['url']}, "
        f"listening on 127.0.0.1:{info['port']}, pid {info['pid']}"
    ) in log
    assert "open to other machines" not in log

    again = lado_cli("ui", "--no-open")  # finds the running server, starts none
    assert again.returncode == 0, again.stderr
    assert again.stdout == first.stdout
    assert server_run.running()["pid"] == info["pid"]

    stopped = lado_cli("server", "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert f"Stopped the LADO server at {info['url']}" in stopped.stdout
    assert gone(info["pid"])
    assert not server_run.info_path().exists()
    assert "not running" in lado_cli("server", "stop").stdout


def test_stop_returns_once_the_servers_process_has_ended():
    """The server frees its lock a moment before its process ends; a stop that returned
    on the lock let `lado uninstall` go on while the old server lived."""
    for _ in range(5):
        started = lado_cli("ui", "--no-open", "--port", "0")
        assert started.returncode == 0, started.stderr
        pid = server_run.running()["pid"]
        assert server_run.stop()["pid"] == pid
        # Gone, or a zombie its new parent has not reaped yet: who reaps it, and when, is
        # not the stop's (test_a_stop_counts_a_server_its_parent_has_not_reaped_yet_as_ended).
        assert not alive(pid)


def test_a_stop_counts_a_server_its_parent_has_not_reaped_yet_as_ended():
    """Ended, its zombie waits for its parent: here one that reaps it only when told, as a
    busy init or a long-lived `lado mcp` may; a stop that waited for the reaping would wait
    for that parent."""
    parent = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import subprocess, sys; "
            "p = subprocess.Popen([sys.executable, '-m', 'lado.cli', 'server', '--port', '0'], "
            "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); "
            "print(p.pid, flush=True); sys.stdin.read(); p.wait()",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env=os.environ,
    )
    try:
        pid = int(parent.stdout.readline())
        server_run.wait_ready()
        assert server_run.stop()["pid"] == pid
        assert not alive(pid) and server_run._zombie(pid)  # ended, not reaped yet
    finally:
        parent.stdin.close()
        parent.wait(10)


def test_a_server_whose_stop_hangs_ends_itself_and_the_stop_goes_on(monkeypatch):
    """A thread that never ends keeps the server's process from exiting after its planned
    waits: the server ends itself past its own limit, naming the hang and its threads, and
    the stop that waits for it returns instead of refusing."""
    monkeypatch.setenv(fake_provider.HANG_AT_EXIT, "1")
    info = server_run.wait_ready(server_run.start_background(None, None))
    monkeypatch.delenv(fake_provider.HANG_AT_EXIT)
    started = time.monotonic()
    assert server_run.stop()["pid"] == info["pid"]
    took = time.monotonic() - started
    assert took < server_run.SHUTDOWN_LIMIT + 2
    log = state.home() / "server.log"
    line = f"{FORCED_END} {server_run.SHUTDOWN_LIMIT:g}s; ending it now; its threads:"
    assert line in log.read_text()
    stacks = log.read_text().split(line, 1)[1]
    assert "in _shutdown" in stacks  # the main thread, waiting at the exit for the hung one
    journal = telemetry.journal_path().read_text().splitlines()
    assert [e for e in map(json.loads, journal) if e["where"] == "server:stop"]
    log.unlink()  # this test's forced end is no hang to warn of (the conftest's teardown)
    # The next start brings up a server.
    again = server_run.wait_ready(server_run.start_background(None, None))
    assert again["pid"] != info["pid"]
    assert server_run.stop()["pid"] == again["pid"]


def test_an_ordinary_stop_ends_the_server_with_0_and_no_forced_end(tmp_path):
    out = tmp_path / "server.out"
    with open(out, "w") as log:
        process = subprocess.Popen(
            fake_provider.lado_command("server", "--port", "0"),
            stdout=log,
            stderr=subprocess.STDOUT,
            env=os.environ,
        )
    try:
        server_run.wait_ready()
        started = time.monotonic()
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=server_run.STOP_TIMEOUT) == 0
        assert time.monotonic() - started < server_run.SHUTDOWN_WAITS
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert FORCED_END not in out.read_text()


def test_a_server_on_every_address_warns_and_gives_a_link_for_other_machines():
    """On macOS with its firewall on, a dialog may ask to accept incoming connections; the
    test does not need them."""
    first = lado_cli("ui", "--no-open", "--host", "0.0.0.0", "--port", "0")
    assert first.returncode == 0, first.stderr
    info = server_run.running()
    assert info["host"] == "0.0.0.0"
    assert info["url"] == f"http://127.0.0.1:{info['port']}"
    token = auth.token()
    address = server_run.network_address() or socket.gethostname()
    assert first.stdout.splitlines() == [
        f"{info['url']}/?token={token}",
        f"From another machine: http://{address}:{info['port']}/?token={token}",
    ]
    assert "open to other machines" in first.stderr
    assert "listens on 0.0.0.0" in (state.home() / "server.log").read_text()
    with urllib.request.urlopen(f"{info['url']}/api/health", timeout=10) as answer:
        assert json.load(answer)["ok"] is True

    stopped = lado_cli("server", "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert gone(info["pid"])


def test_a_server_s_start_line_comes_before_its_warnings_in_server_log():
    first = lado_cli("ui", "--no-open", "--port", "0")
    assert first.returncode == 0, first.stderr
    try:
        old = server_run.running()
        moved = lado_cli("ui", "--no-open", "--host", "0.0.0.0")
        assert moved.returncode == 0, moved.stderr
        new = server_run.running()
        assert new["host"] == "0.0.0.0" and new["pid"] != old["pid"]
    finally:
        stopped = lado_cli("server", "stop")
        assert stopped.returncode == 0, stopped.stderr
    lines = (state.home() / "server.log").read_text().splitlines()
    started = re.compile(r"\d{4}-\d\d-\d\d \S+ LADO server ")
    old_start, new_start = [i for i, line in enumerate(lines) if started.match(line)]
    [warning] = [i for i, line in enumerate(lines) if "open to other machines" in line]
    assert f"pid {old['pid']}" in lines[old_start] and f"pid {new['pid']}" in lines[new_start]
    assert old_start < new_start < warning
    # The bundle's warning too (the integration tests build no web UI), if it is missing.
    notes = [i for i, line in enumerate(lines) if line.startswith(("lado: warning", "lado: note"))]
    assert all(i > old_start for i in notes)


def test_ui_prints_the_servers_link_for_another_device_not_its_own(monkeypatch):
    """The server's environment decides the link, not that of the shell running lado ui."""
    monkeypatch.setenv("LADO_PUBLIC_HOST", "server-side.local")
    info = server_run.wait_ready(server_run.start_background("0.0.0.0", 0))
    monkeypatch.setenv("LADO_PUBLIC_HOST", "shell side")  # not a host: lado ui would warn
    shown = lado_cli("ui", "--no-open")
    assert shown.returncode == 0, shown.stderr
    token = auth.token()
    assert shown.stdout.splitlines() == [
        f"{info['url']}/?token={token}",
        f"From another machine: http://server-side.local:{info['port']}/?token={token}",
    ]
    assert "LADO_PUBLIC_HOST" not in shown.stderr  # warned at the server's start only
    lado_cli("server", "stop")


def test_a_public_host_that_is_not_a_host_is_warned_at_the_start(monkeypatch):
    monkeypatch.setenv("LADO_PUBLIC_HOST", "http://kaos.local:8765")
    first = lado_cli("ui", "--no-open", "--host", "0.0.0.0", "--port", "0")
    assert first.returncode == 0, first.stderr
    info = server_run.running()
    assert (
        "lado: warning: LADO_PUBLIC_HOST is not a host name or address: http://kaos.local:8765; "
        "the link for other devices does not use it"
    ) in (state.home() / "server.log").read_text()
    assert "From another machine: http://kaos.local" not in first.stdout
    lado_cli("server", "stop")
    assert gone(info["pid"])


def test_a_new_token_ends_an_open_event_stream_and_the_old_cookie():
    info = server_run.wait_ready(server_run.start_background(None, 0))
    old = auth.token()
    cookie = {"Cookie": f"{auth.cookie_name(info['port'])}={old}"}
    stream = urllib.request.urlopen(
        urllib.request.Request(f"{info['url']}/api/events", headers=cookie), timeout=10
    )
    ended = threading.Event()

    def read() -> None:
        while stream.readline():
            pass
        ended.set()

    threading.Thread(target=read, daemon=True).start()
    ask = urllib.request.Request(
        f"{info['url']}/api/access/new-token",
        method="POST",
        headers={**cookie, "Origin": info["url"]},
    )
    with urllib.request.urlopen(ask, timeout=10) as answer:
        said = json.load(answer)
        set_cookie = answer.headers["set-cookie"]
    new = auth.token()
    assert new != old and said["reason"] == "loopback"
    assert f"{auth.cookie_name(info['port'])}={new}" in set_cookie
    assert ended.wait(5), "the open event stream did not end"
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(
            urllib.request.Request(f"{info['url']}/api/sessions", headers=cookie), timeout=10
        )
    assert refused.value.code == 401
    stream.close()
    lado_cli("server", "stop")


def test_a_server_in_a_container_notes_the_publication_and_no_other_machines(monkeypatch):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    first = lado_cli("ui", "--no-open", "--host", "0.0.0.0", "--port", "0")
    assert first.returncode == 0, first.stderr
    info = server_run.running()
    assert first.stdout.splitlines() == [f"{info['url']}/?token={auth.token()}"]
    log = (state.home() / "server.log").read_text()
    for text in (log, first.stderr):
        assert f"listens on 0.0.0.0:{info['port']} inside it" in text
        assert "open to other machines" not in text

    stopped = lado_cli("server", "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert gone(info["pid"])


def test_ui_restarts_a_server_of_another_version_on_its_port():
    first = lado_cli("ui", "--no-open", "--port", "0")
    assert first.returncode == 0, first.stderr
    old = server_run.running()
    # As if the server were started by the LADO before an upgrade.
    server_run.info_path().write_text(json.dumps({**old, "version": "0.0.1"}))

    again = lado_cli("ui", "--no-open")
    assert again.returncode == 0, again.stderr
    new = server_run.running()
    assert f"lado: restarted the LADO server: 0.0.1 -> {new['version']}" in again.stderr
    assert gone(old["pid"])
    assert new["pid"] != old["pid"] and new["port"] == old["port"]
    assert again.stdout == first.stdout  # the same link: same port, same token
    lado_cli("server", "stop")


def test_a_second_server_refuses_and_names_the_first():
    first = subprocess.Popen(
        [sys.executable, "-m", "lado.cli", "server", "--port", "0"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ,
    )
    try:
        info = server_run.wait_ready()
        assert info["pid"] == first.pid
        second = lado_cli("server", "--port", "0")
        assert second.returncode == 1
        assert f"a LADO server already runs at {info['url']}" in second.stderr
        moved = lado_cli("server", "--host", "0.0.0.0", "--port", "0")
        assert moved.returncode == 1
        assert (
            f"; to move it to 0.0.0.0:{info['port']} run lado ui --host 0.0.0.0 "
            f"--port {info['port']}; to stop it: lado server stop\n"
        ) in moved.stderr
        assert server_run.running()["pid"] == first.pid
    finally:
        lado_cli("server", "stop")
        first.wait(timeout=server_run.STOP_TIMEOUT)
    assert first.returncode == 0  # ended by SIGTERM, cleanly


HOLD_THE_LOCK = """
import fcntl, sys, time
lock = open(sys.argv[1], "a")
fcntl.flock(lock, fcntl.LOCK_EX)
print("held", flush=True)
time.sleep(float(sys.argv[2]))
"""


def test_a_server_starting_during_a_check_of_its_lock_comes_up(tmp_path):
    """Another process holds the server's lock, as a check of it does on a loaded machine,
    just as `lado server` tries it: no server runs, so it comes up (LAD-425). Held 1.5 s
    from the server's spawn: past its imports (0.7-1 s), to meet its first try, and within
    the 2 s it waits from there."""
    checker = subprocess.Popen(
        [sys.executable, "-c", HOLD_THE_LOCK, str(server_run.lock_path()), "1.5"],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert checker.stdout.readline() == "held\n"
    out = tmp_path / "server.out"
    with open(out, "w") as log:
        process = subprocess.Popen(
            fake_provider.lado_command("server", "--port", "0"),
            stdout=log,
            stderr=subprocess.STDOUT,
            env=os.environ,
        )
    try:
        deadline = time.monotonic() + server_run.READY_TIMEOUT
        while (info := server_run.running()) is None:
            assert process.poll() is None, f"the server ended: {out.read_text()}"
            assert time.monotonic() < deadline, f"no server: {out.read_text()}"
            time.sleep(0.05)
        assert info["pid"] == process.pid
        with urllib.request.urlopen(f"{info['url']}/api/health", timeout=10) as answer:
            assert json.load(answer)["ok"] is True
    finally:
        checker.wait(timeout=10)
        checker.stdout.close()
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
            process.wait(timeout=server_run.STOP_TIMEOUT)


def test_server_log_is_the_owners_only_and_never_holds_the_token():
    link = lado_cli("ui", "--no-open", "--port", "0").stdout.strip()
    # Logs in and stops at the redirect: the page behind it needs the bundle (make web),
    # which the integration tests do not build.
    no_redirect = urllib.request.build_opener(StopAtRedirect)
    with pytest.raises(urllib.error.HTTPError) as answer:
        no_redirect.open(link, timeout=10)
    assert answer.value.code == 303
    lado_cli("server", "stop")
    log = state.home() / "server.log"
    assert auth.token() not in log.read_text()
    assert stat.S_IMODE(log.stat().st_mode) == 0o600


def test_ui_says_at_once_when_the_server_it_started_exits():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        started = time.monotonic()
        result = lado_cli("ui", "--no-open", "--port", str(port))
        took = time.monotonic() - started
    assert result.returncode == 1
    assert f"port {port} is busy" in result.stderr  # the server's own error, from its log
    assert str(state.home() / "server.log") in result.stderr
    assert took < server_run.READY_TIMEOUT / 2


# The Agent API's socket beside the UI's port.


def _agent_api_socket() -> Path:
    return agent_socket.socket_path(state.home(), os.getuid())


def _on_socket(path: Path, method: str, route: str, headers: dict, body: bytes | None = None):
    """(status, headers, JSON body) of one request on the Agent API's socket."""
    connection = UnixConnection(str(path))
    try:
        connection.request(method, route, body=body, headers=headers)
        answer = connection.getresponse()
        return answer.status, answer.headers, json.loads(answer.read())
    finally:
        connection.close()


def _quiet(found, database: Path):
    """What `found` returns once the database is there and it returns the same across a
    window longer than the keeper's look (server_run.KEEP_EVERY): the server's start written."""
    window = server_run.KEEP_EVERY + 0.5
    deadline = time.monotonic() + TIMEOUT
    seen, since = found(), time.monotonic()
    while not database.exists() or time.monotonic() - since < window:
        assert time.monotonic() < deadline, f"lado.db still changing after {TIMEOUT}s: {seen}"
        time.sleep(0.1)
        if (now := found()) != seen:
            seen, since = now, time.monotonic()
    return seen


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str):
        super().__init__("agent-api", timeout=10)
        self.socket_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def test_the_server_listens_for_agents_on_a_socket_of_its_own():
    started = lado_cli("ui", "--no-open", "--port", "0")
    assert started.returncode == 0, started.stderr
    path = _agent_api_socket()
    try:
        info = server_run.running()
        assert info["agent_api"] == str(path)
        assert stat.S_ISSOCK(path.lstat().st_mode)
        assert stat.S_IMODE(path.lstat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.lstat().st_mode) == 0o700

        # No UI route on the socket, no Agent API route on the UI's port.
        status, _, said = _on_socket(path, "GET", "/api/health", {"Lado-Api-Version": "1"})
        assert (status, said) == (404, {"error": "not found"})
        request = urllib.request.Request(
            f"{info['url']}/hook/event",
            method="POST",
            data=b"{}",
            headers={"Lado-Api-Version": "1", "Authorization": f"Bearer {auth.token()}"},
        )
        with pytest.raises(urllib.error.HTTPError) as answer:
            urllib.request.urlopen(request, timeout=10)
        assert "Lado-Api-Version" not in answer.value.headers
    finally:
        stopped = lado_cli("server", "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert not path.exists()
    assert path.parent.is_dir()


def test_a_request_without_a_token_reads_nothing():
    started = lado_cli("ui", "--no-open", "--port", "0")
    assert started.returncode == 0, started.stderr
    try:
        # The server's own threads make and write lado.db after `lado ui` returns: measured
        # once they are quiet. A write goes to the -wal first, and reaches lado.db only at a
        # checkpoint; the -shm may change on a read alone.
        files = [state.home() / name for name in ("lado.db", "lado.db-wal")]

        def found():
            return tuple(
                (file.stat().st_size, file.stat().st_mtime_ns) if file.exists() else None
                for file in files
            )

        before = _quiet(found, files[0])
        status, _, said = _on_socket(
            _agent_api_socket(), "POST", "/mcp/ready", {"Lado-Api-Version": "1"}, b"{}"
        )
        assert (status, said) == (401, {"error": "no agent token"})
        assert found() == before
    finally:
        lado_cli("server", "stop")


def test_a_removed_socket_is_made_again_while_the_ui_answers():
    started = lado_cli("ui", "--no-open", "--port", "0")
    assert started.returncode == 0, started.stderr
    try:
        url, path = server_run.running()["url"], _agent_api_socket()
        path.unlink()
        deadline = time.monotonic() + 5
        while not path.exists():
            assert server_run.health(url), "the UI stopped answering"
            assert time.monotonic() < deadline, "the socket was not made again in 5 s"
            time.sleep(0.1)
        status, _, _ = _on_socket(path, "GET", "/", {})
        assert status == 404
    finally:
        lado_cli("server", "stop")


@pytest.fixture
def umask_022():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


def test_an_agent_the_server_started_keeps_the_users_umask(
    umask_022,
    git_config,
    server,  # noqa: F811
    tmp_path,
):
    """LADO makes its own files 600 by their mode, never by a umask: tmux, the agent it
    starts and the agent's files get the user's (umask_022 before server: the server's
    process, and the tmux server it starts, take it)."""
    folder = tmp_path / "shop"
    given = {"where": {"kind": "scratch", "path": str(folder)}, "name": "shop", "provider": "fake"}
    status, started = call(server, "POST", "/api/sessions", given)
    try:
        assert status == 200, started
        wait_for(idle("shop"), "the supervisor idle", "shop")
        runtime.send_message("shop", "human", "supervisor", "sh touch made")
        made = folder / "made"
        wait_for(made.exists, "the agent's file", "shop")
        assert stat.S_IMODE(made.stat().st_mode) == 0o644
        assert stat.S_IMODE(state.home().stat().st_mode) == 0o700
    finally:
        if state.get_session("shop"):
            runtime.stop_session("shop")
