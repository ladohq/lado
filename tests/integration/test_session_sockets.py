"""`lado ls`, `lado stop`, `lado attach` and `lado start` find a session on the tmux socket it
recorded at its start, from a shell whose LADO_TMUX_SOCKET is another (openspec session-stop),
with real tmux."""

import os
import subprocess
import sys
import time
import uuid

import agent_helpers
import fake_provider
import pytest

from lado import loop, runtime, state, tmux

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
    """No terminal here: tmux's attach fails on that, after LADO found the session. In the
    default mode its `lado loop`, killed first, comes back and acts on the session's socket:
    it stays, and the session stays running."""
    if not agent_helpers.server_mode():
        agent_helpers.end_loop(SESSION)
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
