import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types

import pytest
from agent_helpers import previous_schema

from lado import loop, runtime, state, tmux


def _session(repo):
    runtime.start_session(str(repo), "s", None, provider="claude")


def _stop(session):
    """`lado stop` from inside a pass of the loop run here, which holds the loop's lock: a
    stop that waited for the loop would wait for itself."""
    runtime.stop_session(session, wait=False)


def test_the_loop_goes_on_while_the_session_runs(repo, fake_tmux):
    _session(repo)
    assert loop.why_stop("s") is None


def test_the_loop_stops_with_its_session(repo, fake_tmux):
    _session(repo)
    runtime.stop_session("s")
    assert loop.why_stop("s") == "the session is stopped"


def test_the_loop_stops_when_the_tmux_session_is_gone(repo, fake_tmux, lado_home):
    _session(repo)
    tmux.kill_session("s")
    assert loop.run("s", interval=0) == 0
    last = (lado_home / "loop.log").read_text().splitlines()[-1]
    assert last.endswith("s: loop ended: its tmux session is gone")


# The real ones, before fake_tmux replaces them: the tests of a pass's tmux calls.
REAL_HAS_SESSION, REAL_LIST_WINDOWS = tmux.has_session, tmux.list_windows


@pytest.fixture
def tmux_server(fake_tmux, monkeypatch):
    """A stand-in tmux server under tmux's own calls: the commands run (their names, in
    `calls`), and what it answers (`alive`: the session is there; `fails`: why list-windows
    fails, or None; `missing`: tmux cannot run)."""
    monkeypatch.setattr(tmux, "has_session", REAL_HAS_SESSION)
    monkeypatch.setattr(tmux, "list_windows", REAL_LIST_WINDOWS)
    server = {"calls": [], "alive": True, "fails": None, "missing": False}

    def run_once(args, input):
        server["calls"].append(args[0])
        if server["missing"]:
            raise tmux.TmuxMissing("tmux is not installed or not on PATH ()")
        if not server["alive"]:
            raise tmux.TmuxError("can't find session: s")
        if args[0] == "list-windows":
            if server["fails"]:
                raise tmux.TmuxError(server["fails"])
            return "supervisor\n"
        assert args[0] == "has-session", args
        return ""

    monkeypatch.setattr(tmux, "_run_once", run_once)
    return server


def _stop_after(passes, monkeypatch, count):
    """Stop the session (in the database only) after `count` passes, counted by the loop's
    sleeps; each pass's tmux calls go to `passes`."""

    def sleep(seconds):
        passes.append(seconds)
        if len(passes) == count:
            state.stop_session("s")

    monkeypatch.setattr(loop.time, "sleep", sleep)


def test_a_pass_makes_one_tmux_call(repo, tmux_server, monkeypatch):
    _session(repo)
    swept = []
    monkeypatch.setattr(runtime, "sweep", swept.append)
    _stop_after([], monkeypatch, 2)
    assert loop.run("s", interval=0) == 0
    assert swept == ["s", "s"]
    assert tmux_server["calls"] == ["list-windows", "list-windows"]


def test_a_gone_tmux_session_ends_the_loop_with_its_reason(
    repo, tmux_server, monkeypatch, lado_home
):
    _session(repo)
    swept = []
    monkeypatch.setattr(runtime, "sweep", swept.append)
    tmux_server["alive"] = False
    assert loop.run("s", interval=0) == 0
    assert tmux_server["calls"] == ["list-windows", "has-session"]  # asked only on failure
    assert swept == []
    log = (lado_home / "loop.log").read_text()
    assert log.splitlines()[-1].endswith("s: loop ended: its tmux session is gone")
    assert "error in a pass" not in log


def test_a_session_with_no_recorded_socket_is_never_taken_for_gone(monkeypatch):
    monkeypatch.setattr(tmux.subprocess, "run", lambda *a, **k: pytest.fail("tmux was run"))
    with tmux.using(None, "s"), pytest.raises(tmux.NoSocket, match="lado stop s"):
        loop.tmux_gone("s", tmux.TmuxError("can't find session: s"))


def test_a_failing_window_list_of_a_live_session_is_an_error_of_the_pass(
    repo, tmux_server, monkeypatch, lado_home
):
    _session(repo)
    swept = []
    monkeypatch.setattr(runtime, "sweep", swept.append)
    monkeypatch.setattr(loop, "INTERVAL", 0)  # the supervisor is no new agent: it may be found gone
    tmux_server["fails"] = "server busy"
    _stop_after([], monkeypatch, 3)
    assert loop.run("s", interval=0) == 0
    assert tmux_server["calls"] == ["list-windows", "has-session"] * 3
    assert swept == []
    log = (lado_home / "loop.log").read_text()
    assert "TmuxError: server busy" in log
    assert log.splitlines()[-1].endswith("s: loop ended: the session is stopped")
    assert {a.name for a in state.list_agents("s") if a.status == state.STOPPED} == set()
    assert not [e for e in state.list_events("s") if e.kind == "ended"]


def test_a_missing_tmux_is_an_error_of_the_pass(repo, tmux_server, monkeypatch, lado_home):
    _session(repo)
    tmux_server["missing"] = True
    _stop_after([], monkeypatch, 2)
    assert loop.run("s", interval=0) == 0
    log = (lado_home / "loop.log").read_text()
    assert tmux_server["calls"] == ["list-windows", "list-windows"]
    assert "TmuxMissing: tmux is not installed or not on PATH" in log
    assert log.splitlines()[-1].endswith("s: loop ended: the session is stopped")


def test_the_loop_stops_for_an_unknown_session(lado_home):
    state.list_sessions()  # the database exists
    assert loop.why_stop("s") == "the session is gone"


def test_the_loop_writes_nothing_into_a_deleted_home(tmp_path, monkeypatch):
    home = tmp_path / "gone"  # deleted, as `rm -rf LADO_HOME` right after `lado stop` leaves it
    monkeypatch.setenv("LADO_HOME", str(home))
    assert loop.run("s", interval=0) == 0
    assert not home.exists()


def test_the_loop_ends_without_writing_when_its_home_is_deleted_under_it(
    repo, fake_tmux, monkeypatch, lado_home
):
    _session(repo)
    passes = []

    def sweep(session):
        passes.append(session)
        shutil.rmtree(lado_home)

    monkeypatch.setattr(runtime, "sweep", sweep)
    assert loop.run("s", interval=0) == 0
    assert passes == ["s"]
    assert not lado_home.exists()


@pytest.mark.parametrize("touch", ["read", "fail"])
def test_a_pass_that_meets_its_home_deleted_makes_nothing_again(
    repo, fake_tmux, monkeypatch, lado_home, touch
):
    """The home deleted in the middle of a pass: the rest of the pass reads the database, or
    fails on what is gone; neither makes lado.db, loop.log or the journal again."""
    _session(repo)

    def sweep(session):
        shutil.rmtree(lado_home)
        if touch == "read":
            state.get_session(session)
        raise RuntimeError("the pass meets what is gone")

    monkeypatch.setattr(runtime, "sweep", sweep)
    assert loop.run("s", interval=0) == 0
    assert not lado_home.exists()
    assert state.get_session("s") is None  # the test's own connections make it as before


def test_the_loop_stops_on_another_schema_and_does_not_migrate_it(repo, fake_tmux, lado_home):
    _session(repo)
    previous_schema()
    assert loop.run("s", interval=0) == 0
    last = (lado_home / "loop.log").read_text().splitlines()[-1]
    assert f"s: loop ended: {lado_home / 'lado.db'} has schema version" in last
    assert state.pending_migration() is not None  # still the old schema


def test_a_pass_that_meets_another_schema_ends_the_loop_and_migrates_nothing(
    repo, fake_tmux, monkeypatch, lado_home
):
    """The schema changes between why_stop and the sweep: the sweep's own connection
    refuses it, and the loop ends with the reason instead of going on."""
    _session(repo)
    sweep, passes = runtime.sweep, []

    def schema_changes_first(session):
        passes.append(session)
        previous_schema()
        sweep(session)

    monkeypatch.setattr(runtime, "sweep", schema_changes_first)
    assert loop.run("s", interval=0) == 0
    assert passes == ["s"]
    last = (lado_home / "loop.log").read_text().splitlines()[-1]
    assert "s: loop ended: " in last and "LADO was upgraded under a running session" in last
    assert state.pending_migration() is not None  # still the old schema


def test_a_session_has_one_loop(lado_home):
    assert not loop.running("s")  # no lock file yet
    first = loop.take_lock("s")
    assert first is not None
    assert loop.take_lock("s") is None
    assert loop.running("s")
    first.close()  # as when its process ends
    assert not loop.running("s")


def test_a_second_loop_exits_at_once(repo, fake_tmux, monkeypatch):
    _session(repo)
    swept = []
    monkeypatch.setattr(runtime, "sweep", swept.append)
    held = loop.take_lock("s")
    assert loop.run("s", interval=0) == 0
    assert swept == []
    held.close()


def test_the_loop_sweeps_until_its_session_stops(repo, fake_tmux, monkeypatch, lado_home):
    _session(repo)
    passes = []

    def sweep(session):
        passes.append(session)
        if len(passes) == 1:
            raise RuntimeError("database is locked")
        if len(passes) == 3:
            _stop(session)

    monkeypatch.setattr(runtime, "sweep", sweep)
    assert loop.run("s", interval=0) == 0
    assert passes == ["s"] * 3  # an error in one pass does not stop it
    log = (lado_home / "loop.log").read_text()
    assert "RuntimeError: database is locked" in log
    assert log.splitlines()[-1].endswith("s: loop ended: the session is stopped")
    assert not loop.running("s")


def test_start_starts_the_loop_once_the_tmux_session_exists(
    repo, fake_tmux, loop_starts, monkeypatch
):
    def new_session(*args, before_attempt=None):
        sessions = [c for c in fake_tmux if c[0] == "new_session"]
        assert len(loop_starts) == len(sessions)  # not started before the tmux session
        fake_tmux.append(("new_session", *args))
        return []

    monkeypatch.setattr(tmux, "new_session", new_session)
    runtime.start_session(str(repo), "s", None, provider="claude")
    assert loop_starts == ["s"]
    runtime.stop_session("s")
    runtime.start_session(str(repo), "s", None)  # resumed
    assert loop_starts == ["s", "s"]


def test_forget_removes_the_lock_file(repo, fake_tmux):
    _session(repo)
    loop.take_lock("s").close()  # a loop ran
    runtime.stop_session("s")
    runtime.forget_session("s")
    assert not loop.lock_path("s").exists()


def test_a_loop_waits_for_a_lock_held_for_a_moment(repo, fake_tmux, monkeypatch):
    _session(repo)
    passes = []

    def sweep(session):
        passes.append(session)
        _stop(session)

    monkeypatch.setattr(runtime, "sweep", sweep)
    held = loop.take_lock("s")  # as `loop.running()` from `lado ls` does
    threading.Timer(loop.LOCK_WAIT / 4, held.close).start()
    assert loop.run("s", interval=0) == 0
    assert passes == ["s"]


def test_a_repeating_error_is_logged_once(repo, fake_tmux, monkeypatch, lado_home):
    _session(repo)
    passes = []

    def sweep(session):
        passes.append(session)
        if len(passes) == 1000:
            _stop(session)
        elif len(passes) >= 600:
            raise ValueError("another error")
        elif len(passes) != 500:
            raise RuntimeError("tmux not found")

    monkeypatch.setattr(runtime, "sweep", sweep)
    assert loop.run("s", interval=0) == 0
    log = (lado_home / "loop.log").read_text()
    assert log.count("RuntimeError: tmux not found") == 2  # first, and again after pass 500
    assert log.count("ValueError: another error") == 1
    assert "Traceback" in log
    assert "the same error repeated 498 more times" in log
    assert "passes work again" in log
    assert len(log.splitlines()) < 60


def test_only_a_locked_database_is_a_lock():
    assert loop.is_locked(sqlite3.OperationalError("database is locked"))
    assert not loop.is_locked(sqlite3.OperationalError("database table is locked"))
    assert not loop.is_locked(sqlite3.OperationalError("disk I/O error"))
    assert not loop.is_locked(RuntimeError("database is locked"))


def test_a_repeating_error_gets_a_short_line_now_and_then(repo, fake_tmux, monkeypatch, lado_home):
    _session(repo)
    passes = []

    def sweep(session):
        passes.append(session)
        if len(passes) == 4:
            _stop(session)
            return
        raise RuntimeError("tmux not found")

    monkeypatch.setattr(runtime, "sweep", sweep)
    monkeypatch.setattr(loop, "REPEAT_NOTE", 0)
    assert loop.run("s", interval=0) == 0
    log = (lado_home / "loop.log").read_text()
    assert log.count("RuntimeError: tmux not found") == 1
    assert log.count("the same error again") == 2


def test_a_stop_during_a_repeating_error_is_no_recovery(repo, fake_tmux, monkeypatch, lado_home):
    _session(repo)
    passes = []

    def sweep(session):
        passes.append(session)
        if len(passes) == 3:
            _stop(session)
        raise RuntimeError("tmux not found")

    monkeypatch.setattr(runtime, "sweep", sweep)
    assert loop.run("s", interval=0) == 0
    log = (lado_home / "loop.log").read_text()
    assert "passes work again" not in log  # the last pass swept nothing
    assert "the same error repeated 2 more times" in log
    assert log.splitlines()[-1].endswith("s: loop ended: the session is stopped")


def test_wait_stopped_waits_for_the_loop_to_let_go_of_its_lock(lado_home):
    held = loop.take_lock("s")
    assert not loop.wait_stopped("s", timeout=0.2)
    threading.Timer(0.2, held.close).start()
    assert loop.wait_stopped("s", timeout=5)
    assert loop.wait_stopped("never-ran", timeout=0)


def test_each_pass_looks_at_the_windows_with_what_the_one_before_missed(
    repo, fake_tmux, monkeypatch
):
    _session(repo)
    looks = []

    def check_windows(session, missing):
        looks.append(set(missing))
        if len(looks) == 3:
            _stop(session)
        return {f"gone-{len(looks)}"}

    monkeypatch.setattr(runtime, "check_windows", check_windows)
    assert loop.run("s", interval=0) == 0
    assert looks == [set(), {"gone-1"}, {"gone-2"}]


def test_the_windows_are_looked_at_before_the_sweep(repo, fake_tmux, monkeypatch):
    """A message to an agent found ended is dropped and told, not typed into no window."""
    _session(repo)
    calls = []
    monkeypatch.setattr(runtime, "check_windows", lambda s, m: calls.append("check") or set())

    def sweep(session):
        calls.append("sweep")
        _stop(session)

    monkeypatch.setattr(runtime, "sweep", sweep)
    loop.run("s", interval=0)
    assert calls == ["check", "sweep"]


@pytest.mark.parametrize(("value", "seconds"), [(None, 2.0), ("0.25", 0.25), (" 3 ", 3.0)])
def test_the_loop_interval_is_lado_loop_interval_else_two_seconds(value, seconds):
    assert loop.interval_from(value) == seconds


@pytest.mark.parametrize("value", ["", "fast", "0", "-1", "nan", "inf"])
def test_a_loop_interval_that_is_no_positive_number_is_refused(value):
    with pytest.raises(ValueError, match="LADO_LOOP_INTERVAL must be a positive number"):
        loop.interval_from(value)


def _interval_in_a_process(value: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "LADO_LOOP_INTERVAL": value}
    code = "from lado import loop; print(repr(loop.INTERVAL))"
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)


def test_lado_loop_interval_replaces_the_interval_in_the_processes_started_with_it():
    assert _interval_in_a_process("0.25").stdout.strip() == "0.25"


def test_an_invalid_lado_loop_interval_stops_the_process_loudly():
    started = _interval_in_a_process("fast")
    assert started.returncode != 0
    assert "LADO_LOOP_INTERVAL must be a positive number of seconds, not 'fast'" in started.stderr


def test_wait_stopped_waits_out_a_loop_late_past_three_intervals(lado_home, monkeypatch):
    """A loop a busy machine holds back ends after three intervals, well within the ceiling."""
    monkeypatch.setattr(loop, "INTERVAL", 0.05)
    held = loop.take_lock("s")
    threading.Timer(0.5, held.close).start()
    assert loop.wait_stopped("s")


def test_wait_stopped_waits_three_intervals_and_the_database_s_lock_wait_by_default(
    lado_home, monkeypatch
):
    monkeypatch.setattr(loop, "INTERVAL", 0.05)
    monkeypatch.setattr(state, "BUSY_TIMEOUT", 0.3)
    held = loop.take_lock("s")
    begun = time.monotonic()
    assert not loop.wait_stopped("s")
    assert 0.45 <= time.monotonic() - begun < 1.5
    held.close()


def test_the_loop_sweeps_every_interval_and_logs_it(repo, fake_tmux, monkeypatch, lado_home):
    _session(repo)
    monkeypatch.setattr(loop, "INTERVAL", 0.01)
    sleeps = []
    monkeypatch.setattr(runtime, "sweep", _stop)
    monkeypatch.setattr(loop.time, "sleep", sleeps.append)
    assert loop.run("s") == 0
    assert sleeps == [0.01]
    log = (lado_home / "loop.log").read_text()
    assert f"s: loop started, pid {os.getpid()}, a pass every 0.01 s" in log


def test_start_runs_the_loop_without_the_calling_agents_identity(monkeypatch):
    """A session the supervisor's `lado mcp` starts gets a loop of its own, not one that
    runs as that agent."""
    monkeypatch.setenv("LADO_SESSION", "a")
    monkeypatch.setenv("LADO_AGENT", "supervisor")
    monkeypatch.setenv("LADO_INSTANCE", "i1")
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: calls.append(kw))
    loop.start("b")
    env = calls[0]["env"]
    assert not {"LADO_SESSION", "LADO_AGENT", "LADO_INSTANCE"} & set(env)
    assert env["LADO_HOME"] == os.environ["LADO_HOME"]


@pytest.mark.parametrize(("every", "kicks"), [(0, 4), (3600, 1)])
def test_the_loop_kicks_the_statistics_sender_every_interval(
    repo, fake_tmux, monkeypatch, every, kicks
):
    from lado import telemetry

    _session(repo)
    passes, kicked = [], []

    def sweep(session):
        passes.append(session)
        if len(passes) == 4:
            _stop(session)

    monkeypatch.setattr(runtime, "sweep", sweep)
    monkeypatch.setattr(telemetry, "kick", lambda: kicked.append(1))
    monkeypatch.setattr(telemetry, "KICK_EVERY", every)
    assert loop.run("s", interval=0) == 0
    # Four passes swept; the fifth ends the loop and kicks no more.
    assert len(kicked) == kicks


def test_the_server_s_passes_end_before_the_next_pass_once_the_server_stops(
    repo, fake_tmux, monkeypatch, lado_home
):
    _session(repo)
    stop, passes = threading.Event(), []

    def sweep(session):
        passes.append(session)
        stop.set()

    monkeypatch.setattr(runtime, "sweep", sweep)
    with loop.take_lock("s"):
        began = time.monotonic()
        loop.passes("s", 30, stop, " in lado server")
    assert passes == ["s"] and time.monotonic() - began < 5  # no wait of the interval
    lines = (lado_home / "loop.log").read_text().splitlines()
    assert lines[0].endswith(
        f"s: loop started, pid {os.getpid()}, a pass every 30 s in lado server"
    )
    assert lines[-1].endswith("s: loop ended: the LADO server stops")


def test_a_pass_bound_to_no_socket_is_an_error_of_the_pass_not_a_gone_session(
    repo, fake_tmux, monkeypatch, lado_home
):
    _session(repo)
    stop = threading.Event()

    def windows(session, missing):
        stop.set()
        tmux.socket()  # bound to none: NoSocket

    monkeypatch.setattr(runtime, "check_windows", windows)
    monkeypatch.setattr(tmux, "has_session", lambda session: bool(tmux.socket()))  # tmux's own
    with loop.take_lock("s"), tmux.using(None, "s"):
        loop.passes("s", 30, stop)
    log = (lado_home / "loop.log").read_text()
    assert "error in a pass" in log and "lado stop s" in log
    assert "its tmux session is gone" not in log


def test_the_loop_runs_its_passes_on_the_session_s_recorded_socket(
    repo, fake_tmux, monkeypatch, lado_home
):
    """Whatever socket the process that started `lado loop` gave it (`lado attach` from
    another shell)."""
    monkeypatch.setenv("LADO_TMUX_SOCKET", "lado-a")
    _session(repo)
    monkeypatch.setenv("LADO_TMUX_SOCKET", "lado-b")
    seen = []

    def windows(session, missing):
        seen.append(tmux.socket())
        _stop(session)
        return missing

    monkeypatch.setattr(runtime, "check_windows", windows)
    assert loop.run("s", interval=0) == 0
    assert seen == ["lado-a"]


def test_a_reason_of_the_caller_ends_the_passes(repo, fake_tmux, monkeypatch, lado_home):
    _session(repo)
    swept = []
    monkeypatch.setattr(runtime, "sweep", swept.append)
    with loop.take_lock("s"):
        loop.passes("s", 0, why=lambda session: "its record changed")
    assert swept == []
    assert (
        (lado_home / "loop.log")
        .read_text()
        .splitlines()[-1]
        .endswith("s: loop ended: its record changed")
    )


def _recorded(**environment) -> None:
    with state.connect() as db:
        db.execute(
            "UPDATE sessions SET environment = ? WHERE name = 's'", (json.dumps(environment),)
        )


def test_ensure_starts_the_server_not_a_lado_loop_for_a_session_passed_there(
    repo, fake_tmux, loop_starts, monkeypatch
):
    from lado import server_start

    _session(repo)
    started = []
    monkeypatch.setattr(
        server_start.subprocess, "Popen", lambda argv, **kw: started.append(argv) or _LAUNCHER
    )
    # A server started 2 s ago and killed since: the human's `lado attach` is not throttled.
    (state.home() / server_start.STAMP).write_text(repr(time.time() - 2))
    _recorded(LADO_AGENT_API="server", LADO_TMUX_SOCKET="a")
    loop_starts.clear()
    loop.ensure("s", force=True)
    assert loop_starts == [] and len(started) == 1  # one server started
    _recorded(LADO_TMUX_SOCKET="a")  # an earlier LADO's start: its `lado loop`
    loop.ensure("s", force=True)
    assert loop_starts == ["s"] and len(started) == 1


# The server's launcher as lado.server_start sees it: it names the server's pid.
_LAUNCHER = types.SimpleNamespace(communicate=lambda timeout=None: ("4242\n", None))


def _no_server_starts(monkeypatch) -> list:
    from lado import server_start

    started = []
    # Its own subprocess: the start's other commands (git) run as they are.
    fake = types.SimpleNamespace(
        Popen=lambda argv, **kw: started.append(argv) or _LAUNCHER,
        DEVNULL=subprocess.DEVNULL,
        PIPE=subprocess.PIPE,
        TimeoutExpired=subprocess.TimeoutExpired,
    )
    monkeypatch.setattr(server_start, "subprocess", fake)
    # A server started 2 s ago and killed since: within the throttle.
    (state.home() / server_start.STAMP).write_text(repr(time.time() - 2))
    return started


def test_a_start_of_a_live_session_starts_no_server_past_the_throttle(
    repo, fake_tmux, loop_starts, monkeypatch
):
    """Only the human's `lado attach` forces the server's start; `lado start` of a session
    that runs brings its passes back within the throttle."""
    _session(repo)
    started = _no_server_starts(monkeypatch)
    _recorded(LADO_AGENT_API="server", LADO_TMUX_SOCKET="a")
    with pytest.raises(runtime.LadoError, match="already running"):
        runtime.start_session(str(repo), "s", None)
    assert started == []
    loop.ensure("s", "cli:attach", force=True)
    assert len(started) == 1


def test_ensure_starts_no_server_while_one_runs_and_waits_for_none(
    repo, fake_tmux, loop_starts, monkeypatch
):
    """A running server holds its lock for its whole life: the human's `lado attach` takes
    it as running at once, not after a forced start's wait for the lock."""
    from lado import server_start
    from lado.server import run as server_run

    _session(repo)
    started = _no_server_starts(monkeypatch)
    _recorded(LADO_AGENT_API="server", LADO_TMUX_SOCKET="a")
    loop_starts.clear()
    with server_run.take_lock():
        server_run.info_path().write_text(json.dumps({"pid": os.getpid(), "url": "http://x"}))
        began = time.monotonic()
        loop.ensure("s", "cli:attach", force=True)
        assert time.monotonic() - began < server_start.FORCED_WAIT / 2
    assert started == [] and loop_starts == []


def test_ensure_in_the_server_s_own_process_wakes_its_keeper_and_starts_no_process(
    repo, fake_tmux, loop_starts, monkeypatch
):
    from lado.server import run as server_run

    _session(repo)
    started = _no_server_starts(monkeypatch)
    woken = []
    monkeypatch.setattr(server_run, "STARTED", time.time())
    monkeypatch.setattr(server_run, "wake", lambda: woken.append(True))
    _recorded(LADO_AGENT_API="server", LADO_TMUX_SOCKET="a")
    loop_starts.clear()
    loop.ensure("s", "cli:start", force=True)
    assert (started, woken, loop_starts) == ([], [True], [])


def test_passes_without_events_keep_one_connection_to_the_database(
    repo, fake_tmux, monkeypatch, lado_home
):
    """Opening lado.db parses its whole schema: the passes keep one connection for their
    run, not about eight a pass."""
    _session(repo)
    stop, passes, opened = threading.Event(), [], []
    real_open = state._open

    def counted_open():
        opened.append(threading.get_ident())
        return real_open()

    def between():
        passes.append(1)
        if len(passes) == 20:
            stop.set()

    monkeypatch.setattr(state, "_open", counted_open)
    with loop.take_lock("s"):
        loop.passes("s", 0, stop, between=between)
    assert len(passes) == 20
    assert "error in a pass" not in (lado_home / "loop.log").read_text()
    assert len(opened) <= 1
