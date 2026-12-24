"""The passes of a session run in `lado server`, a thread per session under the session's
lock (lado.server.run's keeper): its unconfirmed messages are typed again and a closed window
is noticed; another process that holds the session's lock and the server never pass one
session at once; a stop waits for the server's thread; a server killed and started again by
a hook takes the passes back, typing nothing twice, on the session's own timings."""

import os
import signal
import subprocess
import sys
import time

import agent_helpers
import pytest

from lado import loop, runtime, server_start, state, tmux
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def started_lines() -> list[str]:
    """The session's `loop started` lines in loop.log, of the server's threads."""
    path = state.home() / "loop.log"
    lines = path.read_text().splitlines() if path.exists() else []
    return [
        line
        for line in lines
        if f" {SESSION}: loop started" in line and line.endswith(" in lado server")
    ]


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


def test_the_server_passes_the_session(repo):
    start(repo)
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
    runtime.stop_session(SESSION)


HOLDER = "lock holder: held"


def holder() -> subprocess.Popen:
    """A process of its own that holds the session's lock until it is ended, as the session
    loop of an older LADO left running by an upgrade outside `lado update` would."""
    code = (
        "import sys, time; from lado import loop; held = loop.take_lock(sys.argv[1]); "
        f"print({HOLDER!r} if held else 'lock holder: not held', flush=True); time.sleep(600)"
    )
    return subprocess.Popen(
        [sys.executable, "-c", code, SESSION], stdout=subprocess.PIPE, text=True, env=os.environ
    )


def test_another_process_holding_the_lock_keeps_the_session_until_it_ends(
    repo, server_down, server_again
):
    start(repo)
    server_down()  # its thread let go of the lock with it
    wait_for(lambda: not loop.running(SESSION), "the server's thread gone")
    held = holder()
    try:
        assert held.stdout.readline().strip() == HOLDER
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
    print(f"\nthe server took the session {took:.2f} s after the other holder ended")
    assert took < server_run.KEEP_EVERY + 1
    runtime.stop_session(SESSION)


def test_a_stop_waits_for_the_server_s_thread(repo):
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


def test_a_start_restarts_a_server_of_another_lado_and_it_passes_the_session(repo):
    """An upgrade outside `lado update` leaves the earlier LADO's server running; the older
    launch's sentence says `lado stop`, then `lado start`, which must not leave the session
    on that server (an earlier LADO's server does not pass a session of this one)."""
    start(repo)
    runtime.stop_session(SESSION)
    old = server_run.running()
    info = server_run.info_path()
    info.write_text(
        info.read_text().replace(f'"version": "{old["version"]}"', '"version": "0.0.1"')
    )
    started = runtime.start_session(str(repo), SESSION, None, "fake")
    new = server_run.running()
    assert started.server["restarted_from"] == "0.0.1"
    assert new["pid"] != old["pid"] and new["version"] == old["version"]
    assert (new["host"], new["port"]) == (old["host"], old["port"])
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    wait_for(
        lambda: any(f"pid {new['pid']}," in line for line in started_lines()),
        "the new server's passes",
    )
    runtime.stop_session(SESSION)
