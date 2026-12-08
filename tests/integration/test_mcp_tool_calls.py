"""The calls of LADO's simple tools as an agent's CLI makes them through its real `lado mcp`:
in `server` mode each is one request to `lado server`, which runs it, by the Agent API's
outage and restart rules (openspec agent-api); in both modes the core's refusals reach the
agent as their reasons."""

import json
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

import agent_helpers
import pytest

from lado import agent_client, agent_token, runtime, state, tmux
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

    def __init__(self, agent: str, session: str = SESSION, env=None, imports=False):
        me = state.get_agent(session, agent)
        server = base.mcp_server(me)
        command = server.command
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


def test_the_default_mode_still_answers_in_its_own_process(repo):
    _start(repo)
    w1 = _Mcp("w1", env={agent_client.MODE_VARIABLE: agent_client.INPROCESS}, imports=True)
    answer = w1.call("list_agents")
    assert [a["name"] for a in answer["result"]["structuredContent"]["result"]] == [
        "supervisor",
        "w1",
    ]
    assert "lado.mcp_server" in _modules(w1.end())
