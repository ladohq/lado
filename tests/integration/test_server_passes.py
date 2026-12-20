"""The passes of a session started in `server` mode run in `lado server`, a thread per
session under the session's lock (lado.server.run's keeper): no `lado loop` process of the
session, yet its unconfirmed messages are typed again and a closed window is noticed; a
`lado loop` and the server never pass one session at once; a stop waits for the server's
thread; a server killed and started again by a hook takes the passes back, typing nothing
twice, on the session's own timings."""

import os
import signal
import subprocess
import sys
import time

import agent_helpers
import pytest

from lado import agent_client, loop, runtime, server_start, state, tmux
from lado.server import run as server_run

pytestmark = [
    pytest.mark.integration,
    pytest.mark.agent_api("server", reason="the passes run in the server in `server` mode only"),
]

SESSION = "itest"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


IN_A_PROCESS = " s"  # how the start line of a `lado loop` process ends ("a pass every 2 s")


def started_lines(where: str = " in lado server") -> list[str]:
    """The session's `loop started` lines in loop.log, of the server's threads by default,
    of `lado loop` processes with IN_A_PROCESS."""
    path = state.home() / "loop.log"
    lines = path.read_text().splitlines() if path.exists() else []
    return [line for line in lines if f" {SESSION}: loop started" in line and line.endswith(where)]


def start(repo) -> None:
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    wait_for(lambda: loop.running(SESSION), "the session's passes")


def swallowed_report() -> state.Message:
    """A message typed into the supervisor's window while a dialog the human opened takes
    it: never confirmed, until it is typed again."""
    tmux.send_text(SESSION, "supervisor", "dialog")
    assert runtime.send_message(SESSION, "lado", "supervisor", "report") == "sent"
    wait_for(lambda: "swallowed" in tmux.capture(SESSION, "supervisor"), "the dialog")
    [report] = [m for m in state.list_messages(SESSION) if m.summary == "report"]
    return report


def test_a_session_has_no_lado_loop_and_the_server_passes_it(repo):
    start(repo)
    assert agent_helpers.loop_processes(SESSION) == []
    pid = server_run.running()["pid"]
    assert [line.split(f" {SESSION}: ", 1)[1] for line in started_lines()] == [
        f"loop started, pid {pid}, a pass every {loop.INTERVAL:g} s in lado server"
    ]
    # No send and no hook from here on: only the server's pass types it again.
    report = swallowed_report()
    wait_for(lambda: state.get_message(SESSION, report.id).state == state.DELIVERED, "delivery")
    assert state.get_message(SESSION, report.id).attempts == 2
    # A worker's window closed without a hook: the server's window check stops it.
    runtime.spawn_worker(SESSION, "sleep 0", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle")
    tmux.kill_window(SESSION, "w1")  # the fake agent exits with no session-end hook
    wait_for(lambda: status("w1") == state.STOPPED, "w1 stopped by the window check")
    told = f"w1 stopped ({runtime.WINDOW_GONE})"
    wait_for(
        lambda: any(m.summary.startswith(told) for m in state.list_messages(SESSION)),
        "its lead told",
    )
    assert agent_helpers.loop_processes(SESSION) == []
    runtime.stop_session(SESSION)


def lado_loop() -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "lado.cli", "loop", SESSION],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ,
    )


def test_a_lado_loop_holding_the_lock_keeps_the_session_until_it_ends(
    repo, server_down, server_again
):
    start(repo)
    server_down()  # its thread let go of the lock with it
    wait_for(lambda: not loop.running(SESSION), "the server's thread gone")
    held = lado_loop()
    try:
        wait_for(lambda: len(started_lines(IN_A_PROCESS)) == 1, "the lado loop's start")
        assert loop.running(SESSION)
        server_again()
        time.sleep(server_run.KEEP_EVERY + 4 * loop.INTERVAL)
        assert held.poll() is None and len(started_lines()) == 1  # the server's first only
    finally:
        held.terminate()
        held.wait(10)
    ended = time.monotonic()
    wait_for(lambda: len(started_lines()) == 2, "the server's thread again")
    took = time.monotonic() - ended
    print(f"\nthe server took the session {took:.2f} s after the lado loop ended")
    assert took < server_run.KEEP_EVERY + 1
    runtime.stop_session(SESSION)


def test_a_lado_loop_started_under_the_server_exits_without_a_pass(repo):
    start(repo)
    loop_cli = subprocess.run(
        [sys.executable, "-m", "lado.cli", "loop", SESSION],
        capture_output=True,
        text=True,
        env=os.environ,
        timeout=10,
    )
    assert loop_cli.returncode == 0, loop_cli.stderr
    assert started_lines(IN_A_PROCESS) == [] and len(started_lines()) == 1
    time.sleep(4 * loop.INTERVAL)
    assert loop.running(SESSION) and agent_helpers.loop_processes(SESSION) == []
    log = (state.home() / "loop.log").read_text()
    assert f"{SESSION}: loop ended" not in log
    runtime.stop_session(SESSION)


def test_a_stop_waits_for_the_server_s_thread_and_a_default_start_gets_a_lado_loop(
    repo, monkeypatch
):
    start(repo)
    pid = server_run.running()["pid"]
    stopped = subprocess.run(
        [sys.executable, "-m", "lado.cli", "stop", SESSION],
        capture_output=True,
        text=True,
        env=os.environ,
        timeout=30,
    )
    assert stopped.returncode == 0, stopped.stderr
    assert not loop.running(SESSION)
    agent_helpers.check_loop_ended_by_stop(SESSION)
    assert server_run.running()["pid"] == pid  # the server goes on
    # Started again in `inprocess` mode: its passes in a `lado loop` of its own.
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.INPROCESS)
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE)
    start(repo)
    wait_for(lambda: len(agent_helpers.loop_processes(SESSION)) == 1, "its lado loop")
    time.sleep(server_run.KEEP_EVERY + 4 * loop.INTERVAL)
    assert len(started_lines()) == 1  # no thread of the server since the stop
    runtime.stop_session(SESSION)


def test_the_passes_come_back_when_a_hook_starts_the_killed_server(repo):
    start(repo)
    runtime.spawn_worker(SESSION, "pause", name="w1")
    wait_for(lambda: agent_helpers.paused(SESSION, "w1", 1), "w1 paused in its turn")
    report = swallowed_report()
    killed = server_run.running()["pid"]
    os.kill(killed, signal.SIGKILL)
    assert agent_helpers.ended(killed)
    wait_for(lambda: not loop.running(SESSION), "the lock gone with the server")
    agent_helpers.release(SESSION, "w1", 1)  # its turn's end hook starts the server
    info = wait_for(
        lambda: (found := server_run.running()) and found["pid"] != killed and found,
        "the server a hook started",
    )
    wait_for(lambda: len(started_lines()) == 2, "the passes in the new server")
    took = time.time() - info["started"]
    print(f"\nthe passes back {took:.2f} s after the server's start")
    assert took < server_run.KEEP_EVERY + 2
    # Held after the server's start, then typed once more: never twice.
    wait_for(lambda: state.get_message(SESSION, report.id).state == state.DELIVERED, "delivery")
    time.sleep(runtime.START_HOLD + 2 * max(runtime.RETRY_DELAYS))
    assert state.get_message(SESSION, report.id).attempts == 2
    runtime.stop_session(SESSION)


def test_a_server_a_hook_starts_keeps_the_session_s_short_delays(repo):
    start(repo)
    server_run.stop()  # nothing keeps it down
    # As an agent's hook starts it: from an environment without the tests' timings.
    hook_env = {k: v for k, v in os.environ.items() if k not in runtime.TIMING_VARIABLES}
    server_start.start(f"hook:{SESSION}/supervisor", force=True, env=hook_env)
    server_run.wait_ready()
    wait_for(lambda: len(started_lines()) == 2, "the passes in the new server")
    assert started_lines()[-1].endswith(f"a pass every {loop.INTERVAL:g} s in lado server")
    report = swallowed_report()
    # The session's start hold and first retry delay (3 s and 2 s), not LADO's (60 s, 15 s).
    wait_for(
        lambda: state.get_message(SESSION, report.id).state == state.DELIVERED,
        "typed again after the session's delays",
        timeout=runtime.START_HOLD + max(runtime.RETRY_DELAYS) + 10,
    )
    runtime.stop_session(SESSION)
