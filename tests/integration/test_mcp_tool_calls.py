"""The calls of LADO's simple tools as an agent's CLI makes them through its real `lado mcp`:
in `server` mode each is one request to `lado server`, which runs it, by the Agent API's
outage and restart rules (openspec agent-api); in both modes the core's refusals reach the
agent as their reasons."""

import json
import os
import queue
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import agent_helpers
import pytest
import short_deadline_mcp

from lado import agent_client, agent_env, agent_token, runtime, state, tmux
from lado.providers import base
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "calls"
SERVER_ONLY = "the server runs the calls in server mode only"
INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test", "version": "1"},
}
# What `lado mcp` must not load for a simple call in `server` mode: the MCP SDK, and LADO's
# modules that open its files.
SDK = ("mcp", "mcp_types", "pydantic", "pydantic_core", "anyio", "lado.mcp_server")
LADO_STATE = ("lado.state", "lado.runtime", "lado.tmux", "lado.artifacts")


def wait_for(check, what: str, session: str = SESSION):
    return agent_helpers.wait_for(check, what, session)


_started: list[subprocess.Popen] = []


@pytest.fixture(autouse=True)
def _no_mcp_left():
    """Each `lado mcp` a test started ends with it, passed or failed."""
    yield
    while _started:
        process = _started.pop()
        if process.poll() is None:
            process.kill()
            process.wait(10)


class _Mcp:
    """An agent's `lado mcp` as its CLI starts it, its answers read in a thread of their own."""

    def __init__(self, agent: str, session: str = SESSION, env=None, imports=False, command=None):
        me = state.get_agent(session, agent)
        server = base.mcp_server(me)
        command = command or server.command
        if imports:
            command = [command[0], "-X", "importtime", *command[1:]]
        token = agent_token.mint(session, agent, me.instance)
        self.process = subprocess.Popen(
            command,
            env={**os.environ, agent_token.VARIABLE: token, **server.env, **(env or {})},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        _started.append(self.process)
        self._answers: queue.Queue = queue.Queue()
        self._last = 0
        threading.Thread(target=self._read, daemon=True).start()
        self.ask("initialize", INITIALIZE)
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert "tools" in self.ask("tools/list")["result"]

    def _read(self):
        for line in self.process.stdout:
            self._answers.put(json.loads(line))

    def send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def ask(self, method: str, params: dict | None = None, timeout: float = 70) -> dict:
        return self.answer(self.request(method, params), timeout)

    def request(self, method: str, params: dict | None = None) -> int:
        self._last += 1
        self.send({"jsonrpc": "2.0", "id": self._last, "method": method, "params": params or {}})
        return self._last

    def answer(self, id: int, timeout: float = 70) -> dict:
        message = self._answers.get(timeout=timeout)
        assert message.get("id") == id, message
        return message

    def call(self, tool: str, timeout: float = 70, **arguments) -> dict:
        return self.ask("tools/call", {"name": tool, "arguments": arguments}, timeout)

    def open_files(self) -> list[str]:
        """The files the process holds open (Linux's /proc)."""
        folder = Path(f"/proc/{self.process.pid}/fd")
        found = []
        for fd in folder.iterdir():
            try:
                found.append(os.readlink(fd))
            except OSError:
                pass
        return found

    def end(self) -> str:
        """Close its input: its stderr, once it ended by itself."""
        self.process.stdin.close()
        self.process.wait(timeout=10)
        return self.process.stderr.read()


def _modules(stderr: str) -> set[str]:
    """The modules `-X importtime` named."""
    names = set()
    for line in stderr.splitlines():
        if line.startswith("import time:") and line.count("|") == 2:
            names.add(line.rsplit("|", 1)[1].strip())
    return names


def _loaded(names: set[str], packages: tuple[str, ...]) -> set[str]:
    return {n for n in names if n in packages or n.startswith(tuple(f"{p}." for p in packages))}


def _text(answer: dict) -> str:
    return "\n".join(c.get("text", "") for c in answer["result"]["content"])


def _start(repo) -> None:
    runtime.start_session(str(repo), SESSION, None, "fake")
    runtime.spawn_worker(SESSION, "wait", name="w1")
    for agent in ("supervisor", "w1"):
        wait_for(lambda a=agent: state.get_agent(SESSION, a).status == state.IDLE, f"{agent} idle")


def _from_w1() -> list[state.Message]:
    return [
        m for m in state.list_messages(SESSION) if (m.sender, m.recipient) == ("w1", "supervisor")
    ]


def _tmux_pid(socket: str) -> int:
    said = subprocess.run(
        ["tmux", "-L", socket, "display-message", "-p", "#{pid}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(said.stdout.strip())


@pytest.fixture
def frozen_tmux():
    """A function that stops a tmux server (SIGSTOP): every command on its socket hangs
    until the test's end, or until the function it returned lets it go."""
    stopped = []

    def freeze(socket: str):
        pid = _tmux_pid(socket)
        os.kill(pid, signal.SIGSTOP)
        stopped.append(pid)
        return lambda: os.kill(pid, signal.SIGCONT)

    yield freeze
    for pid in stopped:
        try:
            os.kill(pid, signal.SIGCONT)
        except ProcessLookupError:
            pass


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_message_through_the_server_loads_no_sdk_and_opens_no_lado_db(repo):
    _start(repo)
    w1 = _Mcp("w1", imports=True)
    answer = w1.call("send_message", to="supervisor", summary="through the server")
    assert "result" in answer and not answer["result"].get("isError"), answer
    held = w1.open_files()
    err = w1.end()
    assert [m.summary for m in _from_w1()] == ["through the server"]
    names = _modules(err)
    assert _loaded(names, SDK) == set()
    assert _loaded(names, LADO_STATE) == set()
    assert not [f for f in held if f.endswith("lado.db")]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_call_during_an_outage_is_not_made_and_the_next_one_works(
    repo, server_down, server_again
):
    _start(repo)
    w1 = _Mcp("w1")
    server_down()
    began = time.monotonic()
    answer = w1.call("send_message", to="supervisor", summary="during the outage")
    assert 9 < time.monotonic() - began < 20
    assert answer["error"]["message"] == (
        "LADO server is unreachable; the call was not made; it can be repeated"
    )
    assert w1.process.poll() is None
    assert _from_w1() == []
    server_again()
    answer = w1.call("send_message", to="supervisor", summary="after it")
    assert "result" in answer and not answer["result"].get("isError"), answer
    assert [m.summary for m in _from_w1()] == ["after it"]
    w1.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_call_that_never_started_is_made_once_after_a_short_restart(
    repo, server_down, server_again
):
    _start(repo)
    w1 = _Mcp("w1")
    server_down()
    id = w1.request(
        "tools/call", {"name": "send_message", "arguments": {"to": "supervisor", "summary": "x"}}
    )
    time.sleep(4)
    server_again()
    answer = w1.answer(id)
    assert "result" in answer and not answer["result"].get("isError"), answer
    assert [m.summary for m in _from_w1()] == ["x"]
    w1.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_send_cut_by_a_crash_is_told_and_sent_once(repo, server_down, server_again, frozen_tmux):
    _start(repo)
    w1 = _Mcp("w1")
    pid = server_run.running()["pid"]
    let_go = frozen_tmux(os.environ["LADO_TMUX_SOCKET"])  # the delivery hangs after the store
    id = w1.request(
        "tools/call",
        {"name": "send_message", "arguments": {"to": "supervisor", "summary": "cut"}},
    )
    wait_for(lambda: len(_from_w1()) == 1, "the message stored")
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    let_go()
    server_again()
    answer = w1.answer(id)
    assert answer["error"]["message"] == (
        "LADO server restarted during send_message; check with the recipient whether the"
        " message arrived before calling it again"
    )
    assert [m.summary for m in _from_w1()] == ["cut"]
    w1.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_hanging_call_of_one_session_holds_up_no_call_or_hook_of_another(
    repo, tmp_path, frozen_tmux, monkeypatch
):
    _start(repo)
    other_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other_socket)
    other = agent_helpers.init_repo(tmp_path / "other")
    try:
        runtime.start_session(str(other), "b", None, "fake")
        wait_for(lambda: state.get_agent("b", "supervisor").status == state.IDLE, "idle", "b")
        b = _Mcp("supervisor", session="b")
        a = _Mcp("w1")
        frozen_tmux(_socket_of(SESSION))
        hung = a.request(
            "tools/call",
            {"name": "send_message", "arguments": {"to": "supervisor", "summary": "hangs"}},
        )
        wait_for(lambda: len(_from_w1()) == 1, "A's call under way")
        began = time.monotonic()
        answer = b.call("list_agents")
        assert time.monotonic() - began < 2, "B's call waited for A's"
        assert "result" in answer
        lead = state.get_agent("b", "supervisor")
        config = json.loads((base.config_dir(lead) / "fake.json").read_text())
        began = time.monotonic()
        subprocess.run(
            config["hooks"][base.TURN_END],
            input=json.dumps({"prompt": "", "key": ""}),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        assert time.monotonic() - began < 5, "B's hook waited for A's call"
        b.end()
        a.process.kill()
        assert hung
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)


def _socket_of(session: str) -> str:
    return state.get_session(session).environment[tmux.VARIABLE]


def test_a_message_to_a_closed_window_is_refused_with_its_reason(repo):
    _start(repo)
    tmux.run("kill-window", "-t", f"={SESSION}:supervisor")
    w1 = _Mcp("w1")
    answer = w1.call("send_message", to="supervisor", summary="anyone?")
    assert answer["result"]["isError"] is True
    # Its window checked first, or LADO already marked it stopped: the core's reason either way.
    said = _text(answer)
    assert agent_helpers.window_closed("supervisor") in said or (
        'no running agent "supervisor"' in said
    ), said
    w1.end()


def test_a_refusal_of_the_core_is_its_reason(repo):
    _start(repo)
    w1 = _Mcp("w1")
    answer = w1.call("send_message", to="nobody", summary="hello")
    assert answer["result"]["isError"] is True
    assert 'no running agent "nobody"' in _text(answer)
    answer = w1.call("flow_advance", run="no/run", outcome="ready")
    assert answer["result"]["isError"] is True
    assert "internal error" not in _text(answer).lower()
    w1.end()
    assert not (state.home() / "errors.jsonl").exists()


@pytest.mark.own_server
def test_no_tmux_is_told_as_its_reason(repo, tmp_path, request):
    # Where the call is made has git, and tmux until the session is up.
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "git").symlink_to(shutil.which("git"))
    (tools / "tmux").symlink_to(shutil.which("tmux"))
    if agent_helpers.server_mode():
        request.getfixturevalue("server_on_path")(str(tools))
    _start(repo)
    (tools / "tmux").unlink()
    env = {} if agent_helpers.server_mode() else {"PATH": str(tools)}
    w1 = _Mcp("w1", env=env)
    answer = w1.call("send_message", to="supervisor", summary="no tmux")
    assert answer["result"]["isError"] is True, answer
    assert "tmux is not installed or not on PATH" in _text(answer)
    w1.end()
    # A refusal, never journaled; the session's passes without tmux may journal their own.
    assert [w for w in _journaled() if w.startswith(("mcp:", "agent-api:"))] == []


def _journaled() -> list[str]:
    path = state.home() / "errors.jsonl"
    lines = path.read_text().splitlines() if path.exists() else []
    return [json.loads(line)["where"] for line in lines]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_file_is_read_by_the_agent_s_side_and_written_by_the_server(repo):
    _start(repo)
    worktree = Path(state.get_agent(SESSION, "w1").cwd)
    (worktree / "out").mkdir()
    (worktree / "out" / "report.md").write_text("# the report\n")
    w1 = _Mcp("w1")
    answer = w1.call("write_artifact", name="report", file="out/report.md")
    assert json.loads(_text(answer))["status"] == "created", answer
    read = w1.call("read_artifact", name="report")
    assert json.loads(_text(read))["content"] == "# the report\n"
    outside = w1.call("write_artifact", name="hosts", file="/etc/hosts")
    assert outside["result"]["isError"] is True
    assert "/etc/hosts is outside your folders" in _text(outside)
    w1.end()


# list_models: in `server` mode the server's, on the session's recorded environment and the
# one its front sends, never the server's own.
REFUSAL = (
    f'session "{SESSION}" was started by an earlier LADO and has no recorded environment for '
    f"list_models; restart it: lado stop {SESSION}, then lado start"
)


def _clis(answer: dict) -> dict[str, dict]:
    assert not answer["result"].get("isError"), answer
    return {cli["cli"]: cli for cli in json.loads(_text(answer))["clis"]}


def _lead_idle(session: str = SESSION) -> None:
    wait_for(lambda: state.get_agent(session, "supervisor").status == state.IDLE, "idle", session)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_list_models_through_the_server_loads_no_sdk_and_opens_no_lado_db(repo, monkeypatch):
    monkeypatch.setenv("FAKE_AGENT_MODELS", "fake-small,fake-large")
    _start(repo)
    lead = _Mcp("supervisor", imports=True)
    clis = _clis(lead.call("list_models"))
    assert clis["fake"]["builtin"] == ["fake-small", "fake-large"]
    held = lead.open_files()
    names = _modules(lead.end())
    assert _loaded(names, SDK) == set()
    assert _loaded(names, LADO_STATE) == set()
    assert not [f for f in held if f.endswith("lado.db")]


def _forget_the_record(session: str) -> None:
    """The session's record as a LADO before it left it: its socket and mode only."""
    kept = {
        k: v
        for k, v in state.get_session(session).environment.items()
        if k not in agent_env.RECORDED
    }
    with state.connect() as db:
        db.execute(
            "UPDATE sessions SET environment = ? WHERE name = ?", (json.dumps(kept), session)
        )


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_list_models_of_a_session_from_before_the_record_is_refused_until_its_restart(
    repo, monkeypatch
):
    monkeypatch.setenv("FAKE_AGENT_MODELS", "fake-small")
    _start(repo)
    _forget_the_record(SESSION)
    lead = _Mcp("supervisor")
    answer = lead.call("list_models")
    assert answer["result"]["isError"] is True, answer
    assert _text(answer).endswith(REFUSAL)
    lead.end()
    runtime.stop_session(SESSION)
    runtime.start_session(str(repo), SESSION, None)
    _lead_idle()
    lead = _Mcp("supervisor")
    assert _clis(lead.call("list_models"))["fake"]["builtin"] == ["fake-small"]
    lead.end()


@pytest.mark.agent_api("inprocess", reason="the default mode resolves in the agent's process")
def test_list_models_in_the_default_mode_needs_no_record(repo, monkeypatch):
    monkeypatch.setenv("FAKE_AGENT_MODELS", "fake-small")
    _start(repo)
    _forget_the_record(SESSION)
    # Through the fake agent's own `lado mcp`, which knows the fake CLIs.
    runtime.send_message(SESSION, "human", "supervisor", "listmodels")
    seen = agent_helpers.fake_logs(SESSION, "supervisor") / "seen.json"
    wait_for(lambda: seen.exists() and "models" in json.loads(seen.read_text()), "the list")
    clis = json.loads(seen.read_text())["models"]["clis"]
    assert [cli["builtin"] for cli in clis if cli["cli"] == "fake"] == [["fake-small"]]


def _folder(path: Path, **variables: str) -> str:
    path.mkdir()
    for name, value in variables.items():
        (path / name).write_text(value)
    return str(path)


@pytest.mark.own_server
@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_list_models_takes_the_session_s_folder_and_path_not_the_server_s(
    repo, tmp_path, monkeypatch, server_on_path
):
    # The server: started from a shell with a folder and a PATH of its own (git and tmux).
    server_bin = tmp_path / "server-bin"
    server_bin.mkdir()
    for tool in ("git", "tmux"):
        (server_bin / tool).symlink_to(shutil.which(tool))
    monkeypatch.setenv(
        agent_env.ENV_DIR_VAR, _folder(tmp_path / "server-vars", FAKE_AGENT_MODELS="of-server")
    )
    server_on_path(str(server_bin))
    # The session: its own folder, and a PATH with the fake-path CLI on it.
    session_bin = tmp_path / "session-bin"
    session_bin.mkdir()
    cli = session_bin / "lado-fake-path-cli"
    cli.write_text("#!/bin/sh\n")
    cli.chmod(0o755)
    monkeypatch.setenv("PATH", f"{session_bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv(
        agent_env.ENV_DIR_VAR, _folder(tmp_path / "session-vars", FAKE_AGENT_MODELS="of-session")
    )
    _start(repo)
    lead = _Mcp("supervisor")
    clis = _clis(lead.call("list_models"))
    lead.end()
    assert clis["fake"]["builtin"] == ["of-session"]
    assert "fake-path" in clis  # on the session's PATH only


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_list_held_by_a_login_shell_holds_up_no_call_or_hook_of_another_session(
    repo, tmp_path, monkeypatch
):
    # Session A takes its agents' environment from a login shell, which hangs once told to.
    hold = tmp_path / "hold"
    exports = {
        **agent_helpers.no_maintenance_env({}),
        "PATH": os.environ["PATH"],
        "LADO_TEMP_PARENT": os.environ["LADO_TEMP_PARENT"],
    }
    exported = " ".join(f"{k}={shlex.quote(v)}" for k, v in exports.items())
    shell = tmp_path / "login-shell"
    shell.write_text(
        f'#!/bin/sh\nif [ -e {hold} ]; then sleep 30; fi\nexport {exported}\nexec /bin/sh -c "$2"\n'
    )
    shell.chmod(0o755)
    with monkeypatch.context() as shell_mode:
        shell_mode.setenv("SHELL", str(shell))
        shell_mode.delenv(agent_env.SOURCE_VAR)
        runtime.start_session(str(repo), SESSION, None, "fake")
        _lead_idle()
    other_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other_socket)
    other = agent_helpers.init_repo(tmp_path / "other")
    try:
        runtime.start_session(str(other), "b", None, "fake")
        _lead_idle("b")
        b = _Mcp("supervisor", session="b")
        a = _Mcp("supervisor")
        hold.touch()
        began = time.monotonic()
        held = a.request("tools/call", {"name": "list_models", "arguments": {}})
        time.sleep(1)  # A's shell is under way
        answer = b.call("list_agents")
        assert time.monotonic() - began < 3, "B's call waited for A's list"
        assert "result" in answer
        lead = state.get_agent("b", "supervisor")
        config = json.loads((base.config_dir(lead) / "fake.json").read_text())
        began = time.monotonic()
        subprocess.run(
            config["hooks"][base.TURN_END],
            input=json.dumps({"prompt": "", "key": ""}),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        assert time.monotonic() - began < 5, "B's hook waited for A's list"
        said = a.answer(held, timeout=40)
        assert said["result"]["isError"] is True  # the shell's timeout, its reason
        assert f"did not finish in {agent_env.TIMEOUT:g} s" in _text(said)
        b.end()
        a.end()
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)


# finish_worker: in `server` mode the server's, its git on the session's environment (the one
# its front sends, as these sessions inherit their starter's) and its tmux on the session's
# socket, never the server's own.
FINISH_REFUSAL = (
    f'session "{SESSION}" was started by an earlier LADO and has no recorded environment for '
    f"finish_worker; restart it: lado stop {SESSION}, then lado start"
)
RESTARTED_FINISH = (
    "LADO server restarted during finish_worker; check list_agents before calling it again"
)


def _logging(folder: Path, tool: str, log: Path, before_exec: str = "") -> None:
    """`tool` in `folder`: a script that logs its parent's pid, its HOME and its arguments
    (`<ppid>|<home>|<args>`), runs `before_exec`, then the real one."""
    folder.mkdir(exist_ok=True)
    script = folder / tool
    script.write_text(
        f'#!/bin/sh\necho "$PPID|$HOME|$*" >> {shlex.quote(str(log))}\n{before_exec}'
        f'exec {shlex.quote(shutil.which(tool))} "$@"\n'
    )
    script.chmod(0o755)


def _logged(log: Path) -> list[tuple[int, str, str]]:
    lines = log.read_text().splitlines() if log.exists() else []
    return [(int(ppid), home, args) for ppid, home, args in (n.split("|", 2) for n in lines)]


def _finished(answer: dict) -> dict:
    assert "result" in answer and not answer["result"].get("isError"), answer
    return json.loads(_text(answer))


def _merged_w1(repo) -> state.Agent:
    worker = state.get_agent(SESSION, "w1")
    Path(worker.cwd, "work.txt").write_text("done\n")
    runtime.git(worker.cwd, "add", "work.txt")
    runtime.git(worker.cwd, "commit", "-q", "-m", "work")
    runtime.git(str(repo), "merge", "-q", "--ff-only", worker.branch)
    return worker


def _windows(socket: str | None = None) -> list[str]:
    listed = subprocess.run(
        ["tmux", "-L", socket or _socket_of(SESSION), "list-windows", "-t", f"={SESSION}"]
        + ["-F", "#{window_name}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return listed.stdout.split()


def _w1_gone(worker: state.Agent, repo, socket: str | None = None) -> None:
    assert state.get_agent(SESSION, "w1") is None
    assert not Path(worker.cwd).exists()
    assert runtime.git(str(repo), "branch", "--list", worker.branch) == ""
    assert _windows(socket) == ["supervisor"]


def _w1_there(worker: state.Agent, repo) -> None:
    assert state.get_agent(SESSION, "w1") is not None
    assert Path(worker.cwd).is_dir()
    assert runtime.git(str(repo), "branch", "--list", worker.branch) != ""
    assert _windows() == ["supervisor", "w1"]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_through_the_server_loads_no_sdk_and_runs_nothing_in_lado_mcp(repo, tmp_path):
    _start(repo)
    worker = _merged_w1(repo)
    tools, log = tmp_path / "front-bin", tmp_path / "tools.log"
    for tool in ("git", "tmux"):
        _logging(tools, tool, log)
    path = f"{tools}{os.pathsep}{os.environ['PATH']}"
    lead = _Mcp("supervisor", env={"PATH": path}, imports=True)
    finished = _finished(lead.call("finish_worker", name="w1"))
    held = lead.open_files()
    names = _modules(lead.end())
    assert finished == {
        "name": "w1",
        "finished": "merged",
        "removed": {"window": "w1", "worktree": worker.cwd, "branch": worker.branch},
        "dropped_messages": 0,
    }
    _w1_gone(worker, repo)
    assert _loaded(names, SDK) == set()
    assert _loaded(names, LADO_STATE) == set()
    assert not [f for f in held if f.endswith("lado.db")]
    logged = _logged(log)
    assert not [line for line in logged if line[0] == lead.process.pid]
    server = server_run.running()["pid"]
    assert [a for p, _, a in logged if p == server and a.startswith(f"-C {repo} branch -D")]


@pytest.mark.own_server
@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_runs_its_git_on_the_session_s_path_and_home_not_the_server_s(
    repo, tmp_path, server_on_path
):
    server_bin, server_log = tmp_path / "server-bin", tmp_path / "server-git.log"
    _logging(server_bin, "git", server_log)
    (server_bin / "tmux").symlink_to(shutil.which("tmux"))
    server_home = tmp_path / "server-home"
    server_home.mkdir()
    server = server_on_path(str(server_bin), str(server_home))["pid"]
    _start(repo)
    session_bin, session_log = tmp_path / "session-bin", tmp_path / "session-git.log"
    _logging(session_bin, "git", session_log)
    worker = state.get_agent(SESSION, "w1")
    already = len(_logged(server_log))
    lead = _Mcp("supervisor", env={"PATH": f"{session_bin}{os.pathsep}{os.environ['PATH']}"})
    _finished(lead.call("finish_worker", name="w1", discard=True))
    lead.end()
    _w1_gone(worker, repo)
    ran = _logged(session_log)
    args = [a for _, _, a in ran]
    assert f"-C {repo} worktree remove --force {worker.cwd}" in args
    assert f"-C {repo} branch -D {worker.branch}" in args
    assert {(p, h) for p, h, _ in ran} == {(server, os.environ["HOME"])}
    assert [a for _, _, a in _logged(server_log)[already:] if f"-C {repo} " in a] == []


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_cut_by_a_crash_is_told_and_never_made_twice(
    repo, tmp_path, server_down, server_again
):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    tools, log = tmp_path / "front-bin", tmp_path / "git.log"
    reached, go = tmp_path / "reached", tmp_path / "go"
    hold = (
        f'case "$*" in *"branch -D"*) touch {reached};'
        f" while [ ! -e {go} ]; do sleep 0.1; done;; esac\n"
    )
    _logging(tools, "git", log, hold)
    lead = _Mcp("supervisor", env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
    pid = server_run.running()["pid"]
    id = lead.request("tools/call", {"name": "finish_worker", "arguments": {"name": "w1"}})
    wait_for(reached.exists, "the branch's removal under way")
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    go.touch()
    wait_for(lambda: runtime.git(str(repo), "branch", "--list", worker.branch) == "", "-D")
    ran = len(_logged(log))
    server_again()
    assert lead.answer(id)["error"]["message"] == RESTARTED_FINISH
    assert len(_logged(log)) == ran  # no git of the repeat
    assert state.get_agent(SESSION, "w1") is not None  # list_agents tells it is not done
    finished = _finished(lead.call("finish_worker", name="w1"))
    lead.end()
    assert finished["already_gone"] == {"worktree": worker.cwd, "branch": worker.branch}
    _w1_gone(worker, repo)


def _hold_once(repo, folder: Path, seconds: float) -> tuple[Path, Path]:
    """The repo's git hook holds the next ref transaction `seconds` (a finish's `branch -D`):
    the file that arms it, and the mark it writes when its hold begins."""
    hold, holding = folder / "hold", folder / "holding"
    hook = repo / ".git" / "hooks" / "reference-transaction"
    # Once: git runs it at each stage of each ref transaction.
    hook.write_text(
        f"#!/bin/sh\nif rm {hold} 2>/dev/null; then touch {holding}; sleep {seconds}; fi\n"
    )
    hook.chmod(0o755)
    return hold, holding


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_held_past_50_s_by_a_git_hook_gets_its_result(repo, tmp_path):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    hold, holding = _hold_once(repo, tmp_path, 55)
    hold.touch()
    lead = _Mcp("supervisor")
    began = time.monotonic()
    finished = _finished(lead.call("finish_worker", timeout=90, name="w1", discard=True))
    assert time.monotonic() - began > 55  # held past the 50 s a call's answer waits
    assert holding.exists()
    lead.end()
    assert finished["finished"] == "discarded"
    _w1_gone(worker, repo)


def _short_deadline(seconds: float) -> dict:
    command = [sys.executable, str(Path(short_deadline_mcp.__file__))]
    return {"command": command, "env": {short_deadline_mcp.VARIABLE: str(seconds)}}


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same(repo, tmp_path):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    hold, holding = _hold_once(repo, tmp_path, 12)
    hold.touch()
    lead = _Mcp("supervisor", **_short_deadline(5))
    began = time.monotonic()
    answer = lead.call("finish_worker", name="w1", discard=True)
    assert 5 - agent_client.NO_TIME <= time.monotonic() - began < 9
    assert answer["error"]["message"] == (
        "LADO server is still running finish_worker after 5 s; check list_agents before"
        " calling it again"
    )
    assert state.get_agent(SESSION, "w1") is not None  # list_agents tells it still runs
    wait_for(lambda: state.get_agent(SESSION, "w1") is None, "the finish done all the same")
    lead.end()
    _w1_gone(worker, repo)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_whose_server_died_during_the_poll_is_told_and_never_made_twice(
    repo, tmp_path, server_down, server_again
):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    tools, log = tmp_path / "front-bin", tmp_path / "git.log"
    reached, go = tmp_path / "reached", tmp_path / "go"
    hold = (
        f'case "$*" in *"branch -D"*) touch {reached};'
        f" while [ ! -e {go} ]; do sleep 0.1; done;; esac\n"
    )
    _logging(tools, "git", log, hold)
    lead = _Mcp("supervisor", env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
    pid = server_run.running()["pid"]
    began = time.monotonic()
    id = lead.request("tools/call", {"name": "finish_worker", "arguments": {"name": "w1"}})
    wait_for(reached.exists, "the branch's removal under way")
    # Past the call's first answer: the front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    go.touch()
    wait_for(lambda: runtime.git(str(repo), "branch", "--list", worker.branch) == "", "-D")
    removals = [a for _, _, a in _logged(log) if "branch -D" in a]
    server_again()
    assert lead.answer(id)["error"]["message"] == RESTARTED_FINISH
    assert [a for _, _, a in _logged(log) if "branch -D" in a] == removals  # run once
    assert (
        "agent-api /mcp/operation: refused 409 restarted"
        in (Path(os.environ["LADO_HOME"]) / "hooks.log").read_text()
    )
    assert state.get_agent(SESSION, "w1") is not None  # list_agents tells it is not done
    finished = _finished(lead.call("finish_worker", name="w1"))
    lead.end()
    assert finished["already_gone"] == {"worktree": worker.cwd, "branch": worker.branch}
    _w1_gone(worker, repo)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_second_finish_while_the_first_is_polled_is_refused_and_holds_up_no_call(repo, tmp_path):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    hold, holding = _hold_once(repo, tmp_path, 8)
    hold.touch()
    lead = _Mcp("supervisor")
    began = time.monotonic()
    first = lead.request(
        "tools/call", {"name": "finish_worker", "arguments": {"name": "w1", "discard": True}}
    )
    wait_for(holding.exists, "the first finish held by its git hook")
    # Past the first call's first answer: its front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    second = lead.request(
        "tools/call", {"name": "finish_worker", "arguments": {"name": "w1", "discard": True}}
    )
    listed = lead.request("tools/call", {"name": "list_agents", "arguments": {}})
    answers = [lead._answers.get(timeout=30) for _ in range(3)]
    lead.end()
    assert [a["id"] for a in answers][-1] == first  # the others did not wait for it
    answers = {a["id"]: a for a in answers}
    assert "result" in answers[listed]
    refused = answers[second]
    assert refused["result"]["isError"] is True, refused
    assert _text(refused).endswith("finish_worker of w1 is still running; check list_agents")
    assert _finished(answers[first])["finished"] == "discarded"
    _w1_gone(worker, repo)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_closes_the_window_on_the_session_s_own_socket(repo, monkeypatch):
    servers = os.environ[tmux.VARIABLE]  # the socket the test's lado server started on
    other = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other)
    try:
        _start(repo)
        assert _socket_of(SESSION) == other
        worker = state.get_agent(SESSION, "w1")
        lead = _Mcp("supervisor")
        _finished(lead.call("finish_worker", name="w1", discard=True))
        lead.end()
        _w1_gone(worker, repo, other)
        on_servers = subprocess.run(
            ["tmux", "-L", servers, "list-sessions"], capture_output=True, text=True
        )
        assert on_servers.returncode != 0, on_servers.stdout  # no tmux server there at all
    finally:
        subprocess.run(["tmux", "-L", other, "kill-server"], capture_output=True)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_of_a_session_from_before_the_record_is_refused_and_changes_nothing(repo):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    _forget_the_record(SESSION)
    lead = _Mcp("supervisor")
    for discard in (False, True):
        answer = lead.call("finish_worker", name="w1", discard=discard)
        assert answer["result"]["isError"] is True, answer
        assert _text(answer).endswith(FINISH_REFUSAL)
    lead.end()
    _w1_there(worker, repo)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_finish_held_by_git_holds_up_no_call_or_hook_of_another_session(
    repo, tmp_path, monkeypatch
):
    _start(repo)
    hold, holding = tmp_path / "hold", tmp_path / "holding"
    hook = repo / ".git" / "hooks" / "reference-transaction"
    # Once: git runs it at each stage of each ref transaction.
    hook.write_text(f"#!/bin/sh\nif rm {hold} 2>/dev/null; then touch {holding}; sleep 10; fi\n")
    hook.chmod(0o755)
    other_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other_socket)
    other = agent_helpers.init_repo(tmp_path / "other")
    try:
        runtime.start_session(str(other), "b", None, "fake")
        _lead_idle("b")
        b = _Mcp("supervisor", session="b")
        lead = state.get_agent("b", "supervisor")
        config = json.loads((base.config_dir(lead) / "fake.json").read_text())

        def call() -> float:
            began = time.monotonic()
            assert "result" in b.call("list_agents")
            return time.monotonic() - began

        def hook_event() -> float:
            began = time.monotonic()
            subprocess.run(
                config["hooks"][base.TURN_END],
                input=json.dumps({"prompt": "", "key": ""}),
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            return time.monotonic() - began

        token = agent_token.mint("b", "supervisor", lead.instance)

        def poll() -> float:
            """A poll of an operation of B's own (one it never started: unknown)."""
            began = time.monotonic()
            with pytest.raises(agent_client.Failed, match="404 unknown operation"):
                agent_client._request(
                    "POST",
                    "/mcp/operation",
                    None,
                    5,
                    token,
                    ("b", "supervisor", lead.instance),
                    None,
                    uuid.uuid4().hex,
                )
            return time.monotonic() - began

        call_base = max(call() for _ in range(3))
        hook_base = max(hook_event() for _ in range(3))
        poll_base = max(poll() for _ in range(3))
        a = _Mcp("supervisor")
        hold.touch()
        began = time.monotonic()
        held = a.request(
            "tools/call", {"name": "finish_worker", "arguments": {"name": "w1", "discard": True}}
        )
        wait_for(holding.exists, "A's finish held by its git hook")
        # Past A's first answer: its front polls the operation now.
        time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
        took = call()
        assert took < max(2 * call_base, 0.5) and took < 1, (took, call_base)
        took = hook_event()
        assert took < max(2 * hook_base, 0.5) and took < 1, (took, hook_base)
        took = poll()
        assert took < max(2 * poll_base, 0.5) and took < 1, (took, poll_base)
        assert holding.exists() and time.monotonic() - began < 9  # all within A's hold
        assert "result" in a.answer(held, timeout=40)
        assert time.monotonic() - began > 9  # A's finish was held all along
        b.end()
        a.end()
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)


def test_the_default_mode_still_answers_in_its_own_process(repo):
    _start(repo)
    w1 = _Mcp("w1", env={agent_client.MODE_VARIABLE: agent_client.INPROCESS}, imports=True)
    answer = w1.call("list_agents")
    assert [a["name"] for a in answer["result"]["structuredContent"]["result"]] == [
        "supervisor",
        "w1",
    ]
    assert "lado.mcp_server" in _modules(w1.end())
