"""`lado ls`, `lado stop`, `lado attach`, `lado start` and the UI find a session on the tmux
socket it recorded at its start, from a shell or a `lado server` whose LADO_TMUX_SOCKET is
another (openspec session-stop, execution-backend), with real tmux."""

import json
import os
import subprocess
import sys
import time
import uuid

import agent_helpers
import fake_provider
import httpx
import pytest
from websockets.sync.client import ClientConnection, connect

from lado import loop, runtime, state, tmux
from lado.server import auth

pytestmark = pytest.mark.integration

SESSION = "pay"


def lado_cli(*args: str) -> subprocess.CompletedProcess:
    """The CLI with the fake providers, as `lado start` of the fake agent needs."""
    return subprocess.run(
        [sys.executable, str(fake_provider.LADO), *args],
        capture_output=True,
        text=True,
        env=os.environ,
        check=False,
        timeout=60,
    )


def alive_on(socket: str, session: str = SESSION) -> bool:
    return (
        subprocess.run(
            ["tmux", "-L", socket, "has-session", "-t", f"={session}"], capture_output=True
        ).returncode
        == 0
    )


@pytest.fixture
def elsewhere(repo, monkeypatch):
    """Session "pay" started on a tmux socket of its own; the test's shell back on its socket
    afterwards. The other socket's name."""
    shell_socket = os.environ[tmux.VARIABLE]
    other = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other)
    runtime.start_session(str(repo), SESSION, None, "fake")
    agent_helpers.wait_for(
        lambda: state.get_agent(SESSION, "supervisor").status == state.IDLE,
        "the supervisor idle",
        SESSION,
    )
    monkeypatch.setenv(tmux.VARIABLE, shell_socket)
    yield other
    subprocess.run(["tmux", "-L", other, "kill-server"], capture_output=True)


def test_ls_and_stop_all_from_another_socket_act_on_the_session_s_own(elsewhere):
    assert alive_on(elsewhere) and not alive_on(os.environ[tmux.VARIABLE])
    listed = lado_cli("ls")
    assert listed.returncode == 0, listed.stderr
    [line] = [line for line in listed.stdout.splitlines() if line.startswith(f"{SESSION} ")]
    assert f"(tmux socket {elsewhere})" in line
    assert "tmux session is gone" not in line
    stopped = lado_cli("stop", "--all")
    assert stopped.returncode == 0, stopped.stderr
    assert f'Stopped session "{SESSION}" (tmux socket {elsewhere}).' in stopped.stdout
    assert "Only sessions on tmux socket" not in stopped.stdout
    assert "recorded their tmux socket" not in stopped.stdout
    assert not alive_on(elsewhere)
    assert state.get_session(SESSION).stopped_at


def test_stop_of_one_session_from_another_socket_kills_it_on_its_own(elsewhere):
    stopped = lado_cli("stop", SESSION)
    assert stopped.returncode == 0, stopped.stderr
    assert stopped.stdout.startswith(f'Stopped session "{SESSION}" (tmux socket {elsewhere}).')
    assert not alive_on(elsewhere)


def test_attach_from_another_socket_attaches_there_and_brings_back_its_loop(elsewhere):
    """No terminal here: tmux's attach fails on that, after LADO found the session. Its
    passes, in the server, act on the session's socket: they stay, and the session stays
    running."""
    attached = lado_cli("attach", SESSION)
    assert "No running session" not in attached.stderr
    assert "not a terminal" in attached.stdout + attached.stderr
    agent_helpers.wait_for(lambda: agent_helpers.loops(SESSION), "the loop back", SESSION)
    time.sleep(4 * loop.INTERVAL)  # passes enough to find a wrong socket's session gone
    assert agent_helpers.loops(SESSION)
    assert runtime.session_status(state.get_session(SESSION)) == runtime.SessionStatus.RUNNING
    assert alive_on(elsewhere)


def test_attach_to_a_session_on_no_socket_is_refused(elsewhere):
    subprocess.run(["tmux", "-L", elsewhere, "kill-server"], capture_output=True)
    attached = lado_cli("attach", SESSION)
    assert attached.returncode == 1
    assert f'No running session "{SESSION}" (see lado ls)' in attached.stderr


def test_start_from_another_socket_over_the_running_session_is_refused(elsewhere, repo):
    started = lado_cli("start", str(repo), "--name", SESSION, "--no-attach")
    assert started.returncode == 1, started.stdout + started.stderr
    assert (
        f'session "{SESSION}" is already running (tmux socket {elsewhere}); '
        f"use `lado attach {SESSION}`"
    ) in started.stderr
    assert not state.get_session(SESSION).stopped_at
    assert alive_on(elsewhere) and not alive_on(os.environ[tmux.VARIABLE])


def test_start_on_its_own_socket_over_the_running_session_names_no_socket(
    elsewhere, repo, monkeypatch
):
    monkeypatch.setenv(tmux.VARIABLE, elsewhere)
    started = lado_cli("start", str(repo), "--name", SESSION, "--no-attach")
    assert started.returncode == 1, started.stdout + started.stderr
    assert f'session "{SESSION}" is already running; use `lado attach {SESSION}`' in (
        started.stderr
    )
    assert alive_on(elsewhere)


# The UI's routes for a session on another socket than `lado server`'s (the test's server
# runs on the test's own socket): the composer, an answer, the agent's terminal and its
# viewers (openspec execution-backend).


@pytest.fixture
def api(lado_server):
    with httpx.Client(
        base_url=lado_server["url"],
        headers={"Authorization": f"Bearer {auth.token()}"},
        timeout=10,
    ) as client:
        yield client


def inputs(agent: str = "supervisor") -> list:
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def viewers_on(socket: str) -> int:
    """This LADO_HOME's viewers on the tmux server of `socket`."""
    listed = subprocess.run(
        ["tmux", "-L", socket, "list-sessions", "-F", "#{@lado-viewer}\t#{@lado-home}"],
        capture_output=True,
        text=True,
    ).stdout
    home = str(state.home().resolve())
    return sum(line == f"1\t{home}" for line in listed.splitlines())


def terminal_of(server: dict) -> ClientConnection:
    url = server["url"].replace("http://", "ws://")
    return connect(
        f"{url}/api/sessions/{SESSION}/agents/supervisor/terminal?mode=view",
        origin=server["url"],
        additional_headers={"Cookie": f"{auth.cookie_name(server['port'])}={auth.token()}"},
        open_timeout=10,
    )


def first_frame(ws: ClientConnection) -> dict:
    while isinstance(message := ws.recv(timeout=10), bytes):
        pass
    return json.loads(message)


on_the_servers_socket = pytest.mark.xfail(strict=True, reason="the UI acts on the server's socket")


@on_the_servers_socket
def test_the_ui_composer_reaches_a_session_on_another_socket(elsewhere, api):
    sent = api.post(f"/api/sessions/{SESSION}/messages", json={"text": "hello from the ui"})
    assert sent.status_code == 200, sent.text
    agent_helpers.wait_for(
        lambda: "[from human] hello from the ui" in inputs(),
        "the message typed on the session's socket",
        SESSION,
    )


@on_the_servers_socket
def test_an_answer_reaches_a_session_on_another_socket(elsewhere, api):
    with tmux.using(elsewhere):  # the agent asks, as the human's text would make it
        tmux.send_text(SESSION, "supervisor", "askhuman Ship it? | yes, no")
    [question] = agent_helpers.wait_for(
        lambda: [m for m in state.list_messages(SESSION) if m.kind == state.QUESTION],
        "the question",
        SESSION,
    )
    agent_helpers.wait_for(
        lambda: state.get_agent(SESSION, "supervisor").status == state.IDLE, "idle", SESSION
    )
    answered = api.post(
        f"/api/sessions/{SESSION}/answers",
        json={"answers": [{"question": question.id, "choice": "yes"}]},
    )
    assert answered.status_code == 200, answered.text
    line = f"[from human] Answer to #{question.id}: yes"
    agent_helpers.wait_for(lambda: line in inputs(), "the answer", SESSION)


@on_the_servers_socket
def test_the_terminal_of_a_session_on_another_socket_opens_and_closes_there(elsewhere, lado_server):
    with terminal_of(lado_server) as ws:
        assert first_frame(ws)["type"] == "size"
        assert viewers_on(elsewhere) == 1
    agent_helpers.wait_for(lambda: viewers_on(elsewhere) == 0, "the viewer removed", SESSION)
    assert viewers_on(os.environ[tmux.VARIABLE]) == 0


@on_the_servers_socket
def test_a_stop_removes_the_viewers_on_the_session_s_socket(elsewhere, api, lado_server):
    with terminal_of(lado_server) as ws:
        assert first_frame(ws)["type"] == "size"
        stopped = api.post(f"/api/sessions/{SESSION}/stop")
        assert stopped.status_code == 200, stopped.text
        assert viewers_on(elsewhere) == 0
    assert viewers_on(os.environ[tmux.VARIABLE]) == 0
