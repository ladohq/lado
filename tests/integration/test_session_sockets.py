"""`lado ls` and `lado stop` find a session on the tmux socket it recorded at its start, from a
shell whose LADO_TMUX_SOCKET is another (openspec session-stop), with real tmux."""

import os
import subprocess
import sys
import uuid

import agent_helpers
import pytest

from lado import runtime, state, tmux

pytestmark = pytest.mark.integration

SESSION = "pay"


def lado_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "lado.cli", *args],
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
