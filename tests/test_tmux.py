import ast
import os
import shutil
import signal
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from lado import tmux

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux not installed")


def test_clean_env_drops_claude_session_vars(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "x")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/keep")
    env = tmux.clean_env()
    assert "CLAUDECODE" not in env and "CLAUDE_CODE_SESSION_ID" not in env
    assert env["CLAUDE_CONFIG_DIR"] == "/keep"


def test_without_agent_vars_drops_the_lado_agent_identity():
    """A session started by an agent's `lado mcp` must not run as that agent."""
    env = tmux.without_agent_vars(
        {
            "LADO_SESSION": "a",
            "LADO_AGENT": "supervisor",
            "LADO_INSTANCE": "i1",
            "LADO_TMUX_SOCKET": "lado-x",
            "LADO_HOME": "/h",
        }
    )
    assert env == {"LADO_TMUX_SOCKET": "lado-x", "LADO_HOME": "/h"}


def test_the_agent_token_is_no_variable_of_the_tmux_server():
    """A session or worker the supervisor's `lado mcp` starts must not carry its token."""
    assert tmux.without_agent_vars({"LADO_AGENT_TOKEN": "v1.x"}) == {}


def test_send_text_pastes_multiline_text(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    out = tmp_path / "out.txt"
    out.touch()
    tmux.new_session(session, "main", str(tmp_path), ["sh", "-c", f"cat > {out}"])
    try:
        tmux.send_text(session, "main", "line one\nline two;")
        deadline = time.time() + 5
        while time.time() < deadline and "line two;" not in out.read_text():
            time.sleep(0.05)
        assert out.read_text().splitlines()[:2] == ["line one", "line two;"]
    finally:
        tmux.kill_session(session)
    assert not tmux.has_session(session)


@pytest.fixture
def neighbour(tmp_path):
    """A session gone from a tmux server, by its name, and a running session whose name
    starts with it, with a window of the same name that writes what it gets to `out`."""
    gone = f"test-{uuid.uuid4().hex[:6]}"
    other = f"{gone}-1"
    out = tmp_path / "out.txt"
    out.touch()
    tmux.new_session(other, "main", str(tmp_path), ["sh", "-c", f"cat > {out}"])
    yield gone, other, out
    tmux.kill_session(other)


def test_text_for_a_gone_session_never_reaches_a_session_of_a_longer_name(neighbour):
    gone, _, out = neighbour
    with pytest.raises(tmux.TmuxError, match="can't find session"):
        tmux.send_text(gone, "main", "not for you")
    time.sleep(0.2)  # what was pasted would be in the file by now
    assert out.read_text() == ""


def test_a_window_of_a_gone_session_never_opens_in_a_session_of_a_longer_name(neighbour, tmp_path):
    gone, other, _ = neighbour
    with pytest.raises(tmux.TmuxError, match="can't find session"):
        tmux.new_window(gone, "w1", str(tmp_path), ["sleep", "30"])
    assert tmux.list_windows(other) == ["main"]


def test_a_window_of_a_gone_session_never_reads_a_session_of_a_longer_name(neighbour):
    gone, _, _ = neighbour
    with pytest.raises(tmux.TmuxError, match="can't find session"):
        tmux.capture(gone, "main")


def test_a_running_session_takes_a_window_by_its_exact_name(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    tmux.new_session(session, "main", str(tmp_path), ["sleep", "30"])
    try:
        tmux.new_window(session, "w1", str(tmp_path), ["sh", "-c", "echo ready; sleep 30"])
        assert tmux.list_windows(session) == ["main", "w1"]
        deadline = time.time() + 5
        while time.time() < deadline and "ready" not in tmux.capture(session, "w1"):
            time.sleep(0.05)
        assert "ready" in tmux.capture(session, "w1")
    finally:
        tmux.kill_session(session)


def pasted(monkeypatch, text: str) -> str:
    """What send_text pastes for `text`, before it presses Enter."""
    buffers = []

    def run(*args, input=None):
        if args[0] == "load-buffer":
            buffers.append(input)
        return ""

    monkeypatch.setattr(tmux, "run", run)
    monkeypatch.setattr(tmux.time, "sleep", lambda _: None)
    tmux.send_text("s", "w", text)
    return buffers[0]


@pytest.mark.parametrize(
    "text",
    ["[from human] what now?\\", "[from human] two\\\\", "[from a] one\\\n[from b] two\\"],
)
def test_send_text_never_ends_the_paste_in_a_backslash(monkeypatch, text):
    """Claude Code reads a backslash before Enter as a line break, not a submit."""
    assert pasted(monkeypatch, text) == f"{text} "


@pytest.mark.parametrize(
    "text", ["[from human] hello", "[from human] hi (#3, 2 lines: call read_messages)"]
)
def test_send_text_pastes_other_text_as_it_is(monkeypatch, text):
    assert pasted(monkeypatch, text) == text


def _screen(session, window, text, timeout=5):
    """The window's screen once `text` shows on it."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        screen = tmux.capture(session, window)
        if text in screen:
            return screen
        time.sleep(0.05)
    raise AssertionError(f"{text!r} not on the screen:\n{screen}")


def _commands(pids, wanted, timeout=5):
    """The processes' command names once they are `wanted`. tmux forks its server for a
    pane and then executes the command: until then the pane's pid is named `tmux: server`."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        listed = subprocess.run(
            ["ps", "-o", "comm=", "-p", ",".join(map(str, pids))], capture_output=True, text=True
        )
        names = listed.stdout.split()
        if names == wanted:
            return names
        time.sleep(0.05)
    raise AssertionError(f"ps shows {names}, not {wanted}. {listed.stderr}")


@pytest.mark.parametrize(
    ("output", "version"),
    [("tmux 3.7c", (3, 7)), ("tmux 3.2a", (3, 2)), ("tmux next-3.4", (3, 4)), ("tmux", None)],
)
def test_parse_version(output, version):
    assert tmux.parse_version(output) == version


def test_a_popup_on_tmux_before_3_3_has_no_border_options(monkeypatch):
    # tmux 3.2 (Ubuntu 22.04) has display-popup, but refuses -b and -S.
    monkeypatch.setattr(tmux, "version", lambda: (3, 2))
    cmd = tmux.popup_command("/dev/ttys001", "LADO: waiting", ["lado", "answer"], {})
    assert "-b" not in cmd and "-S" not in cmd
    assert cmd[cmd.index("-T") + 1] == " LADO: waiting "
    assert cmd[-1] == "lado answer"


def test_a_popup_has_a_calm_coloured_rounded_border_and_a_title(monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", "lado-test-x")
    monkeypatch.setattr(tmux, "version", lambda: (3, 7))
    cmd = tmux.popup_command("/dev/ttys001", "LADO: waiting #1", ["lado", "answer"], {"A": "b"})
    assert cmd[:6] == ["tmux", "-L", "lado-test-x", "display-popup", "-c", "/dev/ttys001"]

    def option(flag):
        return cmd[cmd.index(flag) + 1]

    assert "-E" in cmd  # closes when the command exits
    assert option("-T") == " LADO: waiting ##1 "  # a format: "#" is doubled
    assert option("-b") == "rounded"
    assert option("-S") == "fg=colour214"  # a soft orange border
    assert "-s" not in cmd  # the terminal's own background and text colours
    assert option("-e") == "A=b"
    assert cmd[-1] == "lado answer"


def test_popup_opens_on_the_clients_attached_to_the_session(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    viewer = f"viewer-{uuid.uuid4().hex[:6]}"
    tmux.new_session(session, "main", str(tmp_path), ["sleep", "60"])
    try:
        assert tmux.popup(session, "nobody", ["true"], {}) == 0  # no client attached
        # A client: a tmux attached to the session, running in a window of its own.
        attach = ["env", "-u", "TMUX", *tmux.attach_argv(session)]
        tmux.new_session(viewer, "v", str(tmp_path), attach)
        deadline = time.time() + 5
        while time.time() < deadline and not tmux.run("list-clients", "-t", f"={session}"):
            time.sleep(0.05)
        out = tmp_path / "answer.txt"
        script = f'echo "asks $LADO_X"; read a; echo "$a" > "{out}"'
        assert tmux.popup(session, "lado #1", ["sh", "-c", script], {"LADO_X": "y"}) == 1
        screen = _screen(viewer, "v", "asks y")
        assert "lado #1" in screen
        # A second popup while one is open does not run: the open one stays.
        assert tmux.popup(session, "lado #1", ["sh", "-c", "echo other; sleep 5"], {}) == 1
        time.sleep(0.3)
        screen = tmux.capture(viewer, "v")
        assert "asks y" in screen and "other" not in screen
        tmux.run("send-keys", "-t", f"{viewer}:v", "approve", "Enter")
        deadline = time.time() + 5
        while time.time() < deadline and not (out.exists() and out.read_text()):
            time.sleep(0.05)
        assert out.read_text() == "approve\n"
        # The agent's window got nothing.
        assert "approve" not in tmux.capture(session, "main")
    finally:
        if tmux.has_session(viewer):
            tmux.kill_session(viewer)
        tmux.kill_session(session)
    assert tmux.popup(session, "gone", ["true"], {}) == 0


def test_a_command_that_meets_an_ending_server_runs_once_more(monkeypatch):
    answers = [tmux.TmuxError("server exited unexpectedly"), "ok"]
    calls = []

    def once(args, input):
        calls.append(args)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(tmux, "_run_once", once)
    monkeypatch.setattr(tmux, "SERVER_ENDED_WAIT", 0)
    assert tmux.run("new-session", "-d") == "ok"
    assert calls == [["new-session", "-d"]] * 2
    monkeypatch.setattr(
        tmux,
        "_run_once",
        lambda args, input: (_ for _ in ()).throw(tmux.TmuxError("can't find session: x")),
    )
    with pytest.raises(tmux.TmuxError, match="can't find session"):
        tmux.run("has-session")


def test_a_missing_tmux_is_a_tmux_error_that_names_the_path(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(tmux.TmuxMissing) as error:
        tmux.run("list-sessions")
    assert str(error.value) == f"tmux is not installed or not on PATH ({tmp_path})"
    assert isinstance(error.value, tmux.TmuxError)


def test_a_tmux_that_cannot_run_is_a_tmux_error_that_names_the_path(monkeypatch, tmp_path):
    (tmp_path / "tmux").write_text("not a program")  # not executable: PermissionError
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(tmux.TmuxMissing) as error:
        tmux.run("list-sessions")
    message = str(error.value)
    assert message.startswith("cannot run tmux (PATH: ")
    assert str(tmp_path) in message and "Permission denied" in message


def test_a_missing_tmux_is_not_taken_for_a_gone_session(monkeypatch, tmp_path):
    # A missing tmux says nothing about the session: it must not read as gone (a migration
    # under a running session, a session shown as gone, a ghost worker left starting).
    monkeypatch.setenv("PATH", str(tmp_path))
    for call in (
        lambda: tmux.has_session("s"),
        lambda: tmux.window_names("s"),
        lambda: tmux.kill_window("s", "w"),
        lambda: tmux.popup("s", "t", ["true"], {}),
        lambda: tmux.sessions_with("@x"),
    ):
        with pytest.raises(tmux.TmuxMissing):
            call()


def _windows(session):
    return tmux.run("list-windows", "-t", f"={session}", "-F", "#{window_name}").split()


def test_kill_window_closes_only_that_window(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    tmux.new_session(session, "w10", str(tmp_path), ["sleep", "60"])
    try:
        tmux.new_window(session, "w1", str(tmp_path), ["sleep", "60"])
        tmux.kill_window(session, "w1")
        assert _windows(session) == ["w10"]
        tmux.kill_window(session, "w1")  # already gone: fine
        tmux.kill_window(session, "w")  # no prefix match of w10
        assert _windows(session) == ["w10"]
    finally:
        tmux.kill_session(session)
    tmux.kill_window(session, "w10")  # the whole session is gone: fine


def test_list_windows_names_the_windows_and_fails_for_a_gone_session(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    tmux.new_session(session, "supervisor", str(tmp_path), ["sleep", "60"])
    try:
        tmux.new_window(session, "w1", str(tmp_path), ["sleep", "60"])
        # A window the human opened by hand, with a space: not taken for w1's.
        tmux.run("new-window", "-d", "-t", f"{session}:", "-n", "w2 notes", "sleep", "60")
        assert tmux.list_windows(session) == ["supervisor", "w1", "w2 notes"]
    finally:
        tmux.kill_session(session)
    # Unlike window_names: an empty list would read as every agent's window gone.
    with pytest.raises(tmux.TmuxError):
        tmux.list_windows(session)


def test_pane_pids_are_the_processes_of_every_window_and_none_for_a_gone_session(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    tmux.new_session(session, "supervisor", str(tmp_path), ["sleep", "60"])
    try:
        tmux.new_window(session, "w1", str(tmp_path), ["sleep", "60"])
        pids = tmux.pane_pids(session)
        assert len(pids) == 2
        _commands(pids, ["sleep", "sleep"])
    finally:
        tmux.kill_session(session)
    assert tmux.pane_pids(session) == []


def test_pane_pids_without_a_server_are_none(monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", f"lado-test-{uuid.uuid4().hex[:8]}")
    assert not tmux.server_running()
    assert tmux.pane_pids("anything") == []


def test_a_program_cannot_rename_its_window(tmp_path):
    """A window's name is its agent's: the session loop finds the agent's window by it.
    Also when the user's tmux.conf lets programs rename windows."""
    helper = f"test-{uuid.uuid4().hex[:6]}"
    tmux.new_session(helper, "main", str(tmp_path), ["sleep", "60"])
    tmux.run("set-option", "-g", "allow-rename", "on")
    session = f"test-{uuid.uuid4().hex[:6]}"
    rename = r"printf '\033kother\033\\'; sleep 60"
    try:
        tmux.new_session(session, "supervisor", str(tmp_path), ["sh", "-c", rename])
        tmux.new_window(session, "w1", str(tmp_path), ["sh", "-c", rename])
        time.sleep(0.5)
        assert tmux.list_windows(session) == ["supervisor", "w1"]
    finally:
        tmux.kill_session(session)
        tmux.kill_session(helper)


def _recorded(monkeypatch, answers):
    """tmux._run_once recorded: each call takes the next answer (an exception is raised)."""
    calls = []

    def once(args, input, sock=None):
        calls.append(("tmux", args))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(tmux, "_run_once", once)
    monkeypatch.setattr(tmux, "SERVER_ENDED_WAIT", 0)
    return calls


def test_new_session_sets_exit_empty_on_first_and_is_otherwise_as_before(monkeypatch):
    calls = _recorded(monkeypatch, [""])
    assert tmux.new_session("s", "w", "/repo", ["agent", "x;"]) == []
    assert calls == [
        (
            "tmux",
            [
                *("set-option", "-g", "exit-empty", "on", ";"),
                *("new-session", "-d", "-s", "s", "-n", "w", "-c", "/repo", "agent", "x\\;", ";"),
                *("set-option", "-g", "allow-rename", "off"),
            ],
        )
    ]


def test_the_hook_runs_before_each_attempt_also_the_one_after_an_ending_server(monkeypatch):
    calls = _recorded(monkeypatch, [tmux.TmuxError(tmux.SERVER_ENDED), ""])
    said = iter(["launchd failed", None])

    def hook():
        calls.append(("hook",))
        return next(said)

    assert tmux.new_session("s", "w", "/repo", ["agent"], before_attempt=hook) == ["launchd failed"]
    assert [c[0] for c in calls] == ["hook", "tmux", "hook", "tmux"]


def test_what_the_hook_says_twice_is_said_once(monkeypatch):
    _recorded(monkeypatch, [tmux.TmuxError(tmux.SERVER_ENDED), ""])
    assert tmux.new_session("s", "w", "/", ["a"], before_attempt=lambda: "no") == ["no"]


def test_kill_server_takes_a_server_that_is_ending_by_itself_as_gone(monkeypatch):
    """Its last window just closed (`exit-empty`): the server answers so as it exits."""
    calls = _recorded(monkeypatch, [tmux.TmuxError(tmux.SERVER_ENDED)])
    tmux.kill_server()
    assert calls == [("tmux", ["kill-server"])]  # once: the server is going


def test_kill_server_still_raises_another_error(monkeypatch):
    _recorded(monkeypatch, [tmux.TmuxError("access not allowed")])
    with pytest.raises(tmux.TmuxError, match="access not allowed"):
        tmux.kill_server()


def test_tmux_knows_nothing_of_the_graphical_session():
    """lado.runtime passes the hook in: runtime -> gui_session -> tmux, no import cycle."""
    tree = ast.parse(Path(tmux.__file__).read_text())
    imported = [
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    ]
    assert "gui_session" not in imported and "lado.gui_session" not in imported
    assert "darwin" not in Path(tmux.__file__).read_text()


def test_server_running_tells_whether_a_server_runs_and_never_starts_one(tmp_path):
    socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    try:
        assert tmux.server_running(socket) is False
        assert tmux.server_running(socket) is False  # still none
        subprocess.run(["tmux", "-L", socket, "new-session", "-d", "sleep", "60"], check=True)
        assert tmux.server_running(socket) is True
    finally:
        subprocess.run(["tmux", "-L", socket, "kill-server"], capture_output=True, check=False)


def test_a_labelled_session_kept_after_its_command_gives_its_text_and_status(tmp_path):
    session = f"test-{uuid.uuid4().hex[:6]}"
    script = "printf 'one\\n\\nlast words\\n'; read _; exit 3"
    tmux.new_labelled_session(
        session, str(tmp_path), ["sh", "-c", script], {"@x": "1", "remain-on-exit": "on"}
    )
    try:
        # Two races of tmux itself (LAD-225): output it has not read when it learns of the exit
        # is lost, so the command ends only once its text is in the pane; and it may miss the
        # exit until the next SIGCHLD, leaving the pane dead without a status.
        deadline = time.monotonic() + 10
        while "last words" not in tmux.pane_text(session) and time.monotonic() < deadline:
            time.sleep(0.05)
        tmux.run("send-keys", "-t", f"={session}:", "Enter")
        server = int(tmux.run("display-message", "-p", "#{pid}"))
        deadline = time.monotonic() + 10
        while (row := _dead(session)) != ["1", "3"] and time.monotonic() < deadline:
            if row == ["1", ""]:
                os.kill(server, signal.SIGCHLD)
            time.sleep(0.05)
        assert row == ["1", "3"]
        # Without tmux's own "Pane is dead (status 3, …)" line.
        assert tmux.pane_text(session).rstrip("\n") == "one\n\nlast words"
    finally:
        tmux.kill_session(session)


def _dead(session: str) -> list[str]:
    rows = tmux.sessions_with("pane_dead", "pane_dead_status")
    return next((r[1:] for r in rows if r[0] == session), [])


# The socket bound for the current context (tmux.using): a hook's server half in `lado
# server` types on its session's socket, whatever the server's own environment says.


def test_unbound_the_socket_is_the_environment_s(monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", "env-socket")
    assert tmux.socket() == "env-socket"


def test_bound_the_socket_is_the_session_s_in_every_command(monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", "env-socket")
    ran = []

    def run(cmd, **kwargs):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(tmux.subprocess, "run", run)
    with tmux.using("x"):
        assert tmux.socket() == "x"
        tmux.run("list-sessions")
    assert ran[0][:3] == ["tmux", "-L", "x"]
    assert tmux.socket() == "env-socket"  # after the block, the environment's again


def test_bound_to_none_the_socket_is_refused_with_the_way_out(monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", "env-socket")
    with tmux.using(None, "s1"), pytest.raises(tmux.NoSocket) as refused:
        tmux.socket()
    assert isinstance(refused.value, tmux.TmuxError)
    assert "s1" in str(refused.value)
    assert "lado stop" in str(refused.value) and "lado start" in str(refused.value)


@pytest.mark.parametrize(
    "check",
    [
        lambda: tmux.has_session("s1"),
        lambda: tmux.window_names("s1"),
        lambda: tmux.pane_pids("s1"),
        lambda: tmux.popup("s1", "title", ["true"], {}),
    ],
    ids=["has_session", "window_names", "pane_pids", "popup"],
)
def test_a_check_bound_to_no_socket_fails_and_is_never_gone(monkeypatch, check):
    monkeypatch.setattr(tmux.subprocess, "run", lambda *a, **k: pytest.fail("tmux was run"))
    with tmux.using(None, "s1"), pytest.raises(tmux.NoSocket, match="lado stop s1"):
        check()


def test_another_thread_does_not_see_the_binding(monkeypatch):
    import threading

    monkeypatch.setenv("LADO_TMUX_SOCKET", "env-socket")
    seen = []
    with tmux.using("x"):
        thread = threading.Thread(target=lambda: seen.append(tmux.socket()))
        thread.start()
        thread.join()
    assert seen == ["env-socket"]
