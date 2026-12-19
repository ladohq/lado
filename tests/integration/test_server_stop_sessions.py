"""`lado server stop` and `lado ui` on another address while sessions of the fake agent run:
the stop refuses while sessions started in `server` mode need the server (`--force` stops
it anyway, and their agents start it again), stops it as before for the default mode's;
`lado ui --host` moves the server while an agent's turns end, each processed once."""

import json
import os
import subprocess
import sys
import uuid

import agent_helpers
import fake_provider
import pytest

from lado import agent_client, agent_token, runtime, state
from lado.providers import base
from lado.server import run as server_run

# The test starts the sessions and the server itself, in either mode (lado start brings up
# the server in `server` mode).
pytestmark = [pytest.mark.integration, pytest.mark.own_server]


@pytest.fixture
def session():
    return f"sss-{uuid.uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def no_server_left():
    yield
    if server_run.lock_path().exists() and server_run.running():
        server_run.stop()


def lado(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        fake_provider.lado_command(*args),
        capture_output=True,
        text=True,
        env=os.environ,
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=120,
    )


def server_mode() -> bool:
    return os.environ.get(agent_client.MODE_VARIABLE) == agent_client.SERVER


def running(repo, session: str) -> state.Agent:
    """The session with its idle supervisor, and a server: in `server` mode the one its start
    brought up, else one `lado ui` starts."""
    runtime.start_session(str(repo), session, None, "fake")
    agent_helpers.wait_for(
        lambda: (a := state.get_agent(session, "supervisor")) and a.status == state.IDLE,
        "the supervisor idle",
        session,
    )
    if server_run.running() is None:
        started = lado("ui", "--no-open", "--port", "0")
        assert started.returncode == 0, started.stderr
    return state.get_agent(session, "supervisor")


def turn_end(agent: state.Agent) -> subprocess.CompletedProcess:
    """The agent's turn-end hook as its CLI runs it: `lado hook` in a process of its own."""
    argv = [sys.executable, str(fake_provider.LADO), "hook", base.TURN_END]
    argv += ["--session", agent.session, "--agent", agent.name, "--instance", agent.instance]
    argv += ["--class", agent_client.NEEDS_ANSWER]
    token = agent_token.mint(agent.session, agent.name, agent.instance)
    env = {**os.environ, agent_client.TOKEN_VARIABLE: token}
    return subprocess.run(argv, input=b"{}", capture_output=True, env=env, timeout=60)


def hooks_log() -> str:
    path = state.home() / "hooks.log"
    return path.read_text() if path.exists() else ""


@pytest.mark.agent_api("server", reason="only sessions started in server mode need the server")
def test_a_stop_refused_for_a_server_mode_session_then_forced(repo, session):
    sup = running(repo, session)
    before = server_run.running()
    refused = lado("server", "stop")
    assert refused.returncode == 1
    assert f"serves the running sessions {session} (started in server mode)" in refused.stderr
    assert "lado stop --all" in refused.stderr and "lado server stop --force" in refused.stderr
    assert server_run.running()["pid"] == before["pid"]
    forced = lado("server", "stop", "--force")
    assert forced.returncode == 0, forced.stderr
    assert forced.stdout == f"Stopped the LADO server at {before['url']}.\n"
    assert f"the running sessions {session} start it again" in forced.stderr
    assert server_run._gone(before["pid"])
    # The agent's next step brings a server back.
    done = turn_end(sup)
    assert done.returncode == 0, done.stderr
    assert "started lado server" in hooks_log()
    agent_helpers.wait_for(lambda: server_run.running() is not None, "a new server", session)
    assert server_run.running()["pid"] != before["pid"]
    stopped = lado("stop", "--all")
    assert stopped.returncode == 0, stopped.stderr
    again = lado("server", "stop")
    assert again.returncode == 0, again.stderr


@pytest.mark.agent_api("server", reason="only sessions started in server mode need the server")
def test_a_second_server_names_the_forced_stop_while_a_server_mode_session_runs(repo, session):
    running(repo, session)
    before = server_run.running()
    refused = lado("server", "--port", str(before["port"]))
    assert refused.returncode == 1
    assert refused.stderr == (
        f"lado: a LADO server already runs at {before['url']}; open it with lado ui; it serves "
        f"the running sessions {session}: to stop it anyway: lado server stop --force (their "
        "agents start it again at their next step)\n"
    )
    assert server_run.running()["pid"] == before["pid"]
    runtime.stop_session(session)


@pytest.mark.agent_api("inprocess", reason="the default mode's sessions need no server")
def test_a_stop_with_default_mode_sessions_stops_the_server_and_leaves_them(repo, session):
    running(repo, session)
    before = server_run.running()
    done = lado("server", "stop")
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"Stopped the LADO server at {before['url']}.\n"
    assert done.stderr == ""
    assert server_run._gone(before["pid"])
    assert state.get_session(session).stopped_at is None
    runtime.stop_session(session)


def hook(agent: state.Agent, native: str) -> subprocess.CompletedProcess:
    """The agent's hook for `native` as its CLI runs it: `lado hook` in a process of its own."""
    argv = [sys.executable, str(fake_provider.LADO), "hook", native]
    argv += ["--session", agent.session, "--agent", agent.name, "--instance", agent.instance]
    argv += ["--class", agent_client.NEEDS_ANSWER]
    token = agent_token.mint(agent.session, agent.name, agent.instance)
    env = {**os.environ, agent_client.TOKEN_VARIABLE: token}
    return subprocess.run(argv, input=b'{"prompt": "go"}', capture_output=True, env=env)


def old_server_gone(pid: int) -> bool:
    """Whether the server of `pid` has removed its server.json: read without the server's
    lock, which a moment's hold would take from the new server's start."""
    try:
        return json.loads(server_run.info_path().read_text())["pid"] != pid
    except (OSError, ValueError):
        return True


def test_ui_moves_the_server_while_an_agent_s_turn_ends(repo, session):
    """A turn's end while `lado ui --host 0.0.0.0` restarts the server hands its queue over
    once, and the server that runs afterwards listens there; no hook starts one between."""
    sup = running(repo, session)
    before = server_run.running()
    assert hook(sup, base.PROMPT_SUBMIT).returncode == 0  # busy: the message waits
    runtime.send_message(session, "human", "supervisor", "report")
    moving = subprocess.Popen(
        fake_provider.lado_command("ui", "--no-open", "--host", "0.0.0.0"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    try:
        agent_helpers.wait_for(lambda: old_server_gone(before["pid"]), "the old down", session)
        ended = hook(sup, base.TURN_END)
    finally:
        out, err = moving.communicate(timeout=60)
    assert moving.returncode == 0, err
    assert ended.returncode == 0, ended.stderr
    assert ended.stdout.decode().count("report") == 1
    assert (
        f"lado: restarted the LADO server on 0.0.0.0:{before['port']} "
        f"(it ran on 127.0.0.1:{before['port']})"
    ) in err
    after = server_run.running()
    assert (after["host"], after["port"]) == ("0.0.0.0", before["port"])
    assert after["pid"] != before["pid"]
    [report] = [m for m in state.list_messages(session) if m.summary == "report"]
    assert (report.state, report.attempts) == (state.SENT, 1)
    if server_mode():
        assert "started lado server" not in hooks_log()  # throttled: no hook's server
    runtime.stop_session(session)
