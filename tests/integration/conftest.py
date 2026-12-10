"""Integration tests: real tmux, git, hooks and MCP servers, with a fake agent instead of an LLM.

Run them with `uv run pytest -m integration` (or `make test-integration`).
"""

import contextlib
import os
import shutil
import subprocess
import time
import uuid

import agent_api_mode
import fake_provider
import leftovers
import pytest
from agent_helpers import refuse_unless_isolated

from lado import agent_client, loop, projects, providers, runtime, server_start, state
from lado.server import agent_socket
from lado.server import run as server_run

# LADO's timers, short: the session loop's interval and the delays before an unconfirmed
# message is typed again, for every process a test starts (the loop, the agents' hooks and
# lado mcp, the CLI) and for the test's own waits, which read loop.INTERVAL and
# runtime.RETRY_DELAYS. The first retry delay must outlast the time from a paste to its
# prompt-submit hook's confirmation, else the loop types a message again that the agent
# took already, and the fake agent runs it twice: under `-n auto` that took 0.18 s at the
# median, 0.6 s at p99 and 0.7 s at most (2026-10-07, 8 workers on 4+4 cores, load up to
# 130). 2 s is about three times that most; the later delays, after a paste that no hook
# took, stay short.
LOOP_INTERVAL = "0.25"
RETRY_DELAYS = "2,0.5,0.5"
# How long, after a `lado server`'s start, a `server`-mode agent that made no request since
# is not typed into again (runtime.START_HOLD): a few of the short retry delays.
START_HOLD = "3"


@pytest.fixture(autouse=True)
def isolated(request, lado_home, monkeypatch, kill_tmux_server, tmp_path_factory):
    if shutil.which("tmux") is None:
        pytest.skip("tmux not installed")
    socket = f"lado-test-{uuid.uuid4().hex[:8]}"  # a tmux server of its own for each test
    monkeypatch.setenv("LADO_TMUX_SOCKET", socket)
    monkeypatch.setenv("LADO_LOOP_INTERVAL", LOOP_INTERVAL)
    monkeypatch.setattr(loop, "INTERVAL", loop.interval_from(LOOP_INTERVAL))
    # The test's server starts before the test's own fixtures: it gets LADO's own delays
    # from here when the test asks for them.
    production = "production_retry_delays" in request.fixturenames
    retry_delays(monkeypatch, None if production else RETRY_DELAYS)
    monkeypatch.setenv("LADO_START_HOLD", START_HOLD)
    monkeypatch.setattr(runtime, "START_HOLD", float(START_HOLD))
    refuse_unless_isolated()
    for fake in fake_provider.FAKES:
        monkeypatch.setitem(providers._PROVIDERS, fake.name, fake)
    # A server this process starts on demand (lado start's) knows them too.
    monkeypatch.setattr(server_start, "command", fake_provider.server_command)
    server = None
    if agent_api_mode.mode(request.config) == agent_client.SERVER:
        monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
        address = agent_socket.socket_path(state.home(), os.getuid())
        monkeypatch.setenv(agent_client.ADDRESS_VARIABLE, str(address))
        if request.node.get_closest_marker("own_server") is None:
            server = start_server(tmp_path_factory)
    yield
    kill_tmux_server(socket)
    # Down to the end: the dying agents' session-end hooks would start a server of the
    # test's home again in `server` mode (lado.server_start); one they started is stopped.
    with held_down():  # it stopped every server of the home: the fixture's is reaped
        if server is not None:
            if server.poll() is None:
                server.terminate()  # a home the test deleted: no server.json to stop it by
            server.wait(timeout=10)
        no_loop_left()
        leftovers.fail_if(leftovers.sweep(lado_home), "the test")


@pytest.fixture
def lado_server(tmp_path_factory):
    """The test's `lado server` (its server.json), for a test that needs one for its API in
    either mode: `isolated`'s in `server` mode; in the default mode one started as
    `isolated` starts it, stopped after the test. The test may stop it itself."""
    info = server_run.running()
    if info is not None:
        yield info
        return
    process = start_server(tmp_path_factory)
    try:
        yield server_run.running()
    finally:
        stop_server(process)


@pytest.fixture
def _held_locks():
    """The server locks `server_down` holds, released by `server_again` or after the test."""
    held: list = []
    yield held
    for lock in held:
        lock.close()


@pytest.fixture
def server_down(_held_locks):
    """Keep the test's `lado server` down: a function that stops it and holds its lock, so
    that no agent's hook or `lado mcp` starts it on demand (lado.server_start), until
    `server_again` or the test's end. A test of the start on demand stops the server with
    `server_run.stop()` and holds nothing."""
    yield lambda: _held_locks.append(take_down())


@pytest.fixture
def server_again(tmp_path_factory, _held_locks):
    """Start the test's `lado server` again after the test stopped it (`server_down`, or
    `server_run.stop`): a function, each server it starts stopped after the test."""
    started = []

    def again() -> None:
        while _held_locks:
            _held_locks.pop().close()
        started.append(start_server(tmp_path_factory))

    yield again
    for process in started:
        stop_server(process)


@pytest.fixture
def server_on_path(tmp_path_factory):
    """Start the test's `lado server` with a PATH of its own, for an `own_server` test: a
    function of the PATH (and of a HOME of its own, when given), the server stopped after
    the test."""
    started = []

    def start(path: str, home: str | None = None) -> dict:
        started.append(start_server(tmp_path_factory, path, home))
        return server_run.running()

    yield start
    for process in started:
        stop_server(process)


def take_down():
    """Stop any `lado server` of the test's LADO_HOME and hold its lock (server_run.keep_down):
    the open lock file, held until it is closed."""
    try:
        return server_run.keep_down()[0]
    except runtime.LadoError as error:
        pytest.fail(f"the test's lado server did not stay down: {error}")


@contextlib.contextmanager
def held_down():
    """`take_down` for the time of the block; nothing to hold when the test deleted its
    LADO_HOME, as no server starts for a home that is gone."""
    if not state.home_path().is_dir():
        yield
        return
    lock = take_down()
    try:
        yield
    finally:
        lock.close()


def start_server(
    tmp_path_factory, path: str | None = None, home: str | None = None
) -> subprocess.Popen:
    """A `lado server` of the test's LADO_HOME, knowing the fake providers, ready; its output
    in a folder outside tmp_path (which tests list), shown when it does not come up. Its
    workspace is the test's (tests/conftest.py, _test_workspace patches only this process),
    never the user's ~/workspace. `path`: its PATH instead of the test's; `home`: its HOME."""
    out = tmp_path_factory.mktemp("lado-server") / "server.out"
    env = {**os.environ, "LADO_REPOS": os.environ.get("LADO_REPOS") or projects.DEFAULT_WORKSPACE}
    if path is not None:
        env["PATH"] = path
    if home is not None:
        env["HOME"] = home
    with open(out, "w") as log:
        process = subprocess.Popen(
            fake_provider.lado_command("server", "--port", "0"),
            stdout=log,
            stderr=subprocess.STDOUT,
            env=env,
        )
    try:
        server_run.wait_ready()
    except runtime.LadoError as error:
        stop_server(process)
        pytest.fail(f"the test's lado server did not start: {error}\n{out.read_text()}")
    return process


def stop_server(process: subprocess.Popen) -> None:
    """Stop the test's server, also one the test stopped itself, and reap its process."""
    server_run.stop()
    if process.poll() is None:
        process.terminate()
    process.wait(timeout=10)


def retry_delays(monkeypatch, value: str | None) -> None:
    """LADO_RETRY_DELAYS `value` (None: unset, LADO's own) for the processes a test starts
    and for the test."""
    if value is None:
        monkeypatch.delenv("LADO_RETRY_DELAYS", raising=False)
    else:
        monkeypatch.setenv("LADO_RETRY_DELAYS", value)
    monkeypatch.setattr(runtime, "RETRY_DELAYS", runtime.retry_delays_from(value))


@pytest.fixture
def production_retry_delays(monkeypatch):
    """LADO's own retry delays, for a test that moves time itself (agents' seen_at and
    messages' sent_at back by a delay), or whose agent's turns go on longer than a short
    delay without a hook: with short delays the session loop would type a message again
    before the test does, or while the turn still goes on."""
    retry_delays(monkeypatch, None)


@pytest.fixture
def fakes_known_to_lado(monkeypatch):
    """The processes LADO starts of its own (the session loop, the popup, the UI server)
    know the fake providers too, as the fake agent's hooks and lado mcp do: for a test
    whose session loop's sweep must ask the agent's provider ("fake-printed"). Their argv
    is then fake_provider.py's, not `lado.cli`'s."""
    monkeypatch.setattr(providers, "lado_command", fake_provider.lado_command)


def no_loop_left() -> None:
    """Session loops end by themselves once their tmux session is gone: fail a test that
    leaves one running `leftovers.WAIT` after (one pass of a loop can take seconds on a
    loaded machine)."""
    timeout = leftovers.WAIT
    deadline = time.monotonic() + timeout
    folder = state.home() / "loop"
    locks = sorted(folder.glob("*.lock")) if folder.exists() else []
    while left := [p.stem for p in locks if loop.running(p.stem)]:
        if time.monotonic() > deadline:
            pytest.fail(f"session loops still running {timeout:g}s after the test: {left}")
        time.sleep(0.02)
