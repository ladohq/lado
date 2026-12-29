"""The interface every action on an agent's process goes through (lado.execution): a
session's backend acts on the tmux socket the session recorded, in any thread; a missing
verb is loud. tmux itself is replaced by recorders; with real tmux:
tests/integration/test_session_sockets.py."""

import threading
from pathlib import Path, PurePosixPath

import pytest

from lado import errors, execution, places, state, tmux


def session(name: str, socket: str | None) -> state.Session:
    environment = {tmux.VARIABLE: socket} if socket else {}
    state.add_session(state.Session(name, "/r", None, provider="claude", environment=environment))
    return state.get_session(name)


def socket_seen(seen: list, result=None):
    """A tmux function's stand-in that notes the socket it would run on."""

    def call(*args, **kwargs):
        seen.append(tmux.socket())
        return result

    return call


VERBS = [
    ("start_host", ("pay", "supervisor", places.local("/r"), ["true"]), "new_session", []),
    ("launch", ("pay", "dev", places.local("/r"), ["true"]), "new_window", None),
    ("alive", ("pay",), "has_session", True),
    ("agents", ("pay",), "list_windows", ["supervisor"]),
    ("kill", ("pay", "dev"), "kill_window", None),
    ("kill_session", ("pay",), "kill_session", None),
    ("type_text", ("pay", "supervisor", "hi"), "send_text", None),
    ("terminal_size", ("lado-view-1",), "window_size", (80, 24)),
    ("close_terminal", ("lado-view-1",), "kill_session", None),
    ("popup", ("pay", "title", ["true"], {}), "popup", 1),
    ("attach_command", ("pay",), "attach_argv", ["tmux"]),
]


@pytest.mark.parametrize(("verb", "args", "function", "result"), VERBS)
def test_a_session_s_backend_runs_each_verb_on_the_recorded_socket(
    monkeypatch, verb, args, function, result
):
    seen: list = []
    monkeypatch.setattr(tmux, function, socket_seen(seen, result))
    session("pay", "lado-a")
    backend = execution.for_session("pay")
    assert backend.socket == "lado-a"
    assert getattr(backend, verb)(*args) == result
    assert seen == ["lado-a"]


def _recorded(calls: list):
    def call(*args, **kwargs):
        calls.append(args)
        return []

    return call


def test_a_local_handle_gives_tmux_the_same_folder_as_before(monkeypatch):
    calls: list = []
    monkeypatch.setattr(tmux, "new_session", _recorded(calls))
    monkeypatch.setattr(tmux, "new_window", _recorded(calls))
    backend = execution.local()
    folder = "/work/My Repo/.lado/worktrees/pay/dev"
    backend.start_host("pay", "supervisor", places.local("/work/My Repo"), ["true"])
    backend.launch("pay", "dev", places.local(folder), ["true"])
    assert calls == [
        ("pay", "supervisor", "/work/My Repo", ["true"]),
        ("pay", "dev", folder, ["true"]),
    ]
    assert backend.place == places.LOCAL


@pytest.mark.parametrize("verb", ["start_host", "launch"])
@pytest.mark.parametrize("folder", ["/r", Path("/r")])
def test_a_plain_path_is_refused_by_name(monkeypatch, verb, folder):
    calls: list = []
    monkeypatch.setattr(tmux, "new_session", _recorded(calls))
    monkeypatch.setattr(tmux, "new_window", _recorded(calls))
    with pytest.raises(TypeError, match=verb):
        getattr(execution.local(), verb)("pay", "dev", folder, ["true"])
    assert calls == []


@pytest.mark.parametrize("verb", ["start_host", "launch"])
def test_a_handle_of_another_place_is_refused_by_name(monkeypatch, verb):
    calls: list = []
    monkeypatch.setattr(tmux, "new_session", _recorded(calls))
    monkeypatch.setattr(tmux, "new_window", _recorded(calls))
    elsewhere = places.Handle(places.Place("test-box"), PurePosixPath("/r"))
    with pytest.raises(places.ForeignPlace, match=f"{verb}.*test-box"):
        getattr(execution.local(), verb)("pay", "dev", elsewhere, ["true"])
    assert calls == []


def test_a_backend_is_got_from_the_session_s_row_too(monkeypatch):
    seen: list = []
    monkeypatch.setattr(tmux, "send_text", socket_seen(seen))
    execution.for_session(session("pay", "lado-a")).type_text("pay", "supervisor", "hi")
    assert seen == ["lado-a"]


def test_the_terminal_and_the_viewers_run_on_the_recorded_socket(monkeypatch):
    seen: list = []
    monkeypatch.setattr(tmux, "version", lambda: (3, 4))
    monkeypatch.setattr(tmux, "new_viewer", socket_seen(seen, "@1"))
    monkeypatch.setattr(tmux, "link_viewer", socket_seen(seen))
    monkeypatch.setattr(tmux, "window_size", socket_seen(seen, (80, 24)))
    session("pay", "lado-a")
    viewer = execution.for_session("pay").open_terminal("pay", "supervisor", {}, {}, True)
    assert viewer.size == (80, 24)
    assert viewer.argv[:3] == ["tmux", "-L", "lado-a"]
    assert "ignore-size" in viewer.argv
    monkeypatch.setattr(tmux, "sessions_with", socket_seen(seen, []))
    assert execution.for_session("pay").close_viewers(("@v", "@h", "@s"), "/home", "pay") == []
    assert seen == ["lado-a"] * 4


def test_a_terminal_on_an_old_tmux_is_refused_by_name(monkeypatch):
    monkeypatch.setattr(tmux, "version", lambda: (3, 1))
    with pytest.raises(execution.Unsupported, match="tmux 3.2 or later"):
        execution.local().open_terminal("pay", "supervisor", {}, {}, False)


def test_a_viewer_that_cannot_get_the_window_is_removed(monkeypatch):
    killed = []
    monkeypatch.setattr(tmux, "version", lambda: (3, 4))
    monkeypatch.setattr(tmux, "new_viewer", lambda viewer, labels: "@1")

    def no_window(*args):
        raise tmux.TmuxError("can't find window: supervisor")

    monkeypatch.setattr(tmux, "link_viewer", no_window)
    monkeypatch.setattr(tmux, "kill_session", killed.append)
    with pytest.raises(execution.ExecutionError, match="can't find window"):
        execution.local().open_terminal("pay", "supervisor", {}, {}, False)
    assert len(killed) == 1 and killed[0].startswith("lado-view-")


def test_the_backend_keeps_its_socket_in_another_thread(monkeypatch):
    seen: list = []
    monkeypatch.setattr(tmux, "window_size", socket_seen(seen, (80, 24)))
    session("pay", "lado-a")
    backend = execution.for_session("pay")
    thread = threading.Thread(target=backend.terminal_size, args=("lado-view-1",))
    thread.start()
    thread.join()
    assert seen == ["lado-a"]


def test_a_session_with_no_recorded_socket_acts_on_the_context_s(monkeypatch):
    seen: list = []
    monkeypatch.setattr(tmux, "send_text", socket_seen(seen))
    session("old", None)
    with tmux.using(None, "old"):  # a hook's server half for a session of no record
        with pytest.raises(execution.NoSocket):
            execution.for_session("old").type_text("old", "supervisor", "hi")
    execution.for_session("old").type_text("old", "supervisor", "hi")
    execution.for_session("unknown").type_text("unknown", "supervisor", "hi")
    assert seen == [tmux.socket(), tmux.socket()]  # the process's own


def test_a_context_that_acts_for_a_session_keeps_its_socket(monkeypatch):
    seen: list = []
    monkeypatch.setattr(tmux, "send_text", socket_seen(seen))
    session("pay", "lado-a")
    with tmux.using("lado-env"):  # a hook in the agent's own process, on its environment's
        execution.for_session("pay").type_text("pay", "supervisor", "hi")
    assert seen == ["lado-env"]


def test_a_missing_tmux_is_missing_not_gone(monkeypatch):
    def missing(*args):
        raise tmux.TmuxMissing("tmux is not installed")

    monkeypatch.setattr(tmux, "has_session", missing)
    with pytest.raises(execution.Missing):
        execution.local().alive("pay")


def test_a_backend_without_a_verb_cannot_be_made():
    class Half(execution.ExecutionBackend):
        def alive(self, session):
            return True

    with pytest.raises(TypeError):
        Half()


class NoPopups(execution.ExecutionBackend):
    """Every required verb, no popup."""

    socket = None

    def start_host(self, session, agent, cwd, command):
        return []

    def launch(self, session, agent, cwd, command):
        pass

    def alive(self, session):
        return True

    def agents(self, session):
        return []

    def kill(self, session, agent):
        pass

    def kill_session(self, session):
        pass

    def type_text(self, session, agent, text):
        pass

    def open_terminal(self, session, agent, labels, options, ignore_size):
        raise execution.Unsupported("terminal", self)

    def terminal_size(self, viewer):
        return (80, 24)

    def close_terminal(self, viewer):
        pass

    def close_viewers(self, labels, home, session):
        return []

    def attach_command(self, session):
        return []


def test_a_backend_without_popup_refuses_it_by_name():
    with pytest.raises(execution.Unsupported, match="NoPopups has no popup") as refused:
        NoPopups().popup("pay", "title", ["true"], {})
    assert refused.value.verb == "popup"
    assert isinstance(refused.value, execution.ExecutionError)


def test_the_host_s_pane_pids_are_taken_on_each_session_s_socket(monkeypatch):
    seen: list = []
    monkeypatch.setattr(tmux, "pane_pids", socket_seen(seen, [7]))
    assert execution.host_pane_pids("pay", "lado-a") == [7]
    assert execution.host_pane_pids("old", None) == [7]
    assert seen == ["lado-a", tmux.socket()]


def test_tmux_errors_are_neutral_execution_errors():
    assert execution.ExecutionError is errors.ExecutionError
    assert issubclass(tmux.TmuxError, errors.ExecutionError)
    assert issubclass(execution.Unsupported, errors.ExecutionError)
    assert issubclass(errors.ExecutionError, RuntimeError)  # callers catching it unchanged
    # Not a refusal of the core (runtime.REFUSALS): a tmux failure stays a defect.
    assert not issubclass(errors.ExecutionError, errors.LadoError)


def test_a_missing_tmux_is_program_missing():
    assert execution.Missing is errors.ProgramMissing
    assert issubclass(tmux.TmuxMissing, errors.ProgramMissing)
    assert issubclass(tmux.TmuxMissing, tmux.TmuxError)
    assert issubclass(errors.ProgramMissing, errors.ExecutionError)
