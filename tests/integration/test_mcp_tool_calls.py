"""The calls of LADO's simple tools as an agent's CLI makes them through its real `lado mcp`:
in `server` mode each is one request to `lado server`, which runs it, by the Agent API's
outage and restart rules (openspec agent-api); in both modes the core's refusals reach the
agent as their reasons."""

import dataclasses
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
import fake_provider
import httpx
import pytest
import short_deadline_mcp

from lado import (
    agent_client,
    agent_env,
    agent_token,
    artifacts,
    runs,
    runtime,
    self_update,
    state,
    tmux,
)
from lado.providers import base
from lado.server import auth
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


def _mcp_ready_events(agent: str) -> int:
    return sum((e.agent, e.kind) == (agent, state.MCP_READY) for e in state.list_events(SESSION))


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_lado_mcp_started_while_an_update_moves_the_server_gets_its_tools(
    repo, server_down, server_again
):
    """0.51.0's update holds its lock and moves the server (`lado ui --port`): for about 2 s
    LADO keeps the server down. An agent's `lado mcp` starting then waits, gets its tools
    from the moved server and records its readiness."""
    _start(repo)
    ready = _mcp_ready_events("w1")
    server_down()
    update = self_update.take_lock()  # as the running update holds it
    assert update is not None
    try:
        moved = threading.Timer(2.0, server_again)
        moved.start()
        began = time.monotonic()
        w1 = _Mcp("w1")  # its handshake and tools/list answered
        took = time.monotonic() - began
        moved.join()
    finally:
        update.close()
    assert 1.5 < took < agent_client.MCP_RETRY_FOR
    names = [t["name"] for t in w1.ask("tools/list")["result"]["tools"]]
    assert "send_message" in names
    wait_for(lambda: _mcp_ready_events("w1") > ready, "w1's mcp_ready from the new lado mcp")
    w1.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_lado_mcp_started_during_an_update_longer_than_its_wait_ends_loudly(repo, server_down):
    """A real update keeps the server down past the front's wait: `lado mcp` ends saying
    so, as before, after trying for its budget."""
    _start(repo)
    server_down()
    update = self_update.take_lock()
    assert update is not None
    try:
        me = state.get_agent(SESSION, "w1")
        server = base.mcp_server(me)
        token = agent_token.mint(SESSION, "w1", me.instance)
        began = time.monotonic()
        done = subprocess.run(
            server.command,
            env={**os.environ, agent_token.VARIABLE: token, **server.env},
            input="",
            capture_output=True,
            text=True,
            timeout=60,
        )
        took = time.monotonic() - began
    finally:
        update.close()
    assert done.returncode != 0
    assert "lado mcp: LADO server is unreachable" in done.stderr
    assert agent_client.MCP_RETRY_FOR - 1 < took < agent_client.MCP_RETRY_FOR + 10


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
    # A busy supervisor is sent the message by the hook that makes it idle, and the call
    # touches no tmux (runtime.send_message): its turns all done first.
    for agent in ("supervisor", "w1"):
        wait_for(lambda a=agent: agent_helpers.settled(SESSION, a), f"{agent} settled")
    (tools / "tmux").unlink()
    env = {} if agent_helpers.server_mode() else {"PATH": str(tools)}
    w1 = _Mcp("w1", env=env)
    lead = state.get_agent(SESSION, "supervisor")
    assert lead.status == state.IDLE, f"the supervisor is {lead.status}, not idle"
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


@pytest.mark.agent_api("inprocess", reason="inprocess mode resolves in the agent's process")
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


def _logging(folder: Path, tool: str, log: Path, before_exec: str = "", after: str = "") -> None:
    """`tool` in `folder`: a script that logs its parent's pid, its HOME and its arguments
    (`<ppid>|<home>|<args>`), runs `before_exec`, then the real one, and with `after` runs
    that once the real one ended, then exits with its status."""
    folder.mkdir(exist_ok=True)
    script = folder / tool
    real = shlex.quote(shutil.which(tool))
    run = f'{real} "$@"; status=$?\n{after}exit $status\n' if after else f'exec {real} "$@"\n'
    script.write_text(
        f'#!/bin/sh\necho "$PPID|$HOME|$*" >> {shlex.quote(str(log))}\n{before_exec}{run}'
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
    # The finish forgets the worker, then closes its window (runtime.close_worker).
    wait_for(lambda: _windows() == ["supervisor"], "w1's window closed")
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
    try:
        b = _SessionB(tmp_path)
        baselines = b.baselines()
        a = _Mcp("supervisor")
        hold.touch()
        began = time.monotonic()
        held = a.request(
            "tools/call", {"name": "finish_worker", "arguments": {"name": "w1", "discard": True}}
        )
        wait_for(holding.exists, "A's finish held by its git hook")
        # Past A's first answer: its front polls the operation now.
        time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
        b.held_up_by_nothing(baselines)
        assert holding.exists() and time.monotonic() - began < 9  # all within A's hold
        assert "result" in a.answer(held, timeout=40)
        assert time.monotonic() - began > 9  # A's finish was held all along
        b.mcp.end()
        a.end()
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)


class _SessionB:
    """Session "b" in a repository of its own, on the tmux socket the test set: a call, a
    hook event and a poll of its supervisor, each timed."""

    def __init__(self, tmp_path: Path):
        runtime.start_session(str(agent_helpers.init_repo(tmp_path / "other")), "b", None, "fake")
        _lead_idle("b")
        self.mcp = _Mcp("supervisor", session="b")
        self.lead = state.get_agent("b", "supervisor")
        self.config = json.loads((base.config_dir(self.lead) / "fake.json").read_text())
        self.token = agent_token.mint("b", "supervisor", self.lead.instance)

    def call(self) -> float:
        began = time.monotonic()
        assert "result" in self.mcp.call("list_agents")
        return time.monotonic() - began

    def hook_event(self) -> float:
        began = time.monotonic()
        subprocess.run(
            self.config["hooks"][base.TURN_END],
            input=json.dumps({"prompt": "", "key": ""}),
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        return time.monotonic() - began

    def poll(self) -> float:
        """A poll of an operation of B's own (one it never started: unknown)."""
        began = time.monotonic()
        with pytest.raises(agent_client.Failed, match="404 unknown operation"):
            agent_client._request(
                "POST",
                "/mcp/operation",
                None,
                5,
                self.token,
                ("b", "supervisor", self.lead.instance),
                None,
                uuid.uuid4().hex,
            )
        return time.monotonic() - began

    def baselines(self) -> list[float]:
        """Each probe's slowest of three."""
        return [max(probe() for _ in range(3)) for probe in (self.call, self.hook_event, self.poll)]

    def held_up_by_nothing(self, baselines: list[float]) -> None:
        """Each probe now within twice its baseline (0.5 s at least) and under 1 s."""
        for probe, base_ in zip((self.call, self.hook_event, self.poll), baselines, strict=True):
            took = probe()
            assert took < max(2 * base_, 0.5) and took < 1, (probe.__name__, took, base_)


def test_the_default_mode_still_answers_in_its_own_process(repo):
    _start(repo)
    w1 = _Mcp("w1", env={agent_client.MODE_VARIABLE: agent_client.INPROCESS}, imports=True)
    answer = w1.call("list_agents")
    assert [a["name"] for a in answer["result"]["structuredContent"]["result"]] == [
        "supervisor",
        "w1",
    ]
    assert "lado.mcp_server" in _modules(w1.end())


# spawn_worker: in `server` mode the server's, the session's layers resolved from its record
# (or from the environment its front sends, as these sessions inherit their starter's), its
# git on them and its window on the session's socket, never in the supervisor's `lado mcp`.
RESTARTED_SPAWN = (
    "LADO server restarted during spawn_worker; check list_agents before calling it again"
)
# A shell line that sets `ancestors` to the pids of the shell's ancestors, its parent first
# (Linux's /proc).
ANCESTORS = (
    'ancestors=$PPID; p=$PPID; while [ "$p" -gt 1 ]; do '
    "p=$(sed -n 's/^PPid:[[:space:]]*//p' /proc/$p/status); ancestors=\"$ancestors $p\"; done\n"
)


def _supervisor(**more) -> _Mcp:
    """The supervisor's `lado mcp` as the fake agent starts it, which knows the fake CLIs
    when it makes a call in its own process."""
    return _Mcp("supervisor", command=fake_provider.lado_command("mcp"), **more)


def _tracing(folder: Path, tool: str, log: Path, before_exec: str = "") -> None:
    """`tool` in `folder`: a script that logs its ancestors' pids and its arguments
    (`<pid> <pid>...|<args>`), runs `before_exec`, then the real one."""
    folder.mkdir(exist_ok=True)
    script = folder / tool
    script.write_text(
        f'#!/bin/sh\n{ANCESTORS}echo "$ancestors|$*" >> {shlex.quote(str(log))}\n{before_exec}'
        f'exec {shlex.quote(shutil.which(tool))} "$@"\n'
    )
    script.chmod(0o755)


def _traced(log: Path) -> list[tuple[list[int], str]]:
    lines = log.read_text().splitlines() if log.exists() else []
    return [
        ([int(p) for p in pids.split()], args) for pids, args in (n.split("|", 1) for n in lines)
    ]


def _spawned(answer: dict) -> dict:
    assert "result" in answer and not answer["result"].get("isError"), answer
    return json.loads(_text(answer))


def _seen(agent: str) -> dict:
    path = agent_helpers.fake_logs(SESSION, agent) / "seen.json"
    return json.loads(path.read_text()) if path.exists() else {}


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_spawn_runs_no_login_shell_and_no_git_in_the_supervisor_s_tree(
    repo, tmp_path, monkeypatch
):
    # The session takes its agents' environment from a login shell, which logs its ancestors,
    # and has a git that logs its own first on its PATH. The shell's parent also reads LADO's
    # secrets: agent_env.layers runs the shell, then reads them, in one call of one process.
    tools, log = tmp_path / "session-bin", tmp_path / "trace.log"
    _tracing(tools, "git", log)
    secrets = state.home() / agent_env.LADO_SECRETS
    secrets.mkdir(mode=0o700)
    (secrets / "SECRET_CANARY").write_text("from-lado-secrets")
    (secrets / "SECRET_CANARY").chmod(0o600)
    exports = {
        **agent_helpers.no_maintenance_env({}),
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "LADO_TEMP_PARENT": os.environ["LADO_TEMP_PARENT"],
    }
    exported = " ".join(f"{k}={shlex.quote(v)}" for k, v in exports.items())
    shell = tmp_path / "login-shell"
    shell.write_text(
        f'#!/bin/sh\n{ANCESTORS}echo "$ancestors|login shell" >> {shlex.quote(str(log))}\n'
        f'export {exported}\nexec /bin/sh -c "$2"\n'
    )
    shell.chmod(0o755)
    monkeypatch.setenv("SHELL", str(shell))
    monkeypatch.delenv(agent_env.SOURCE_VAR)
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    log.unlink()
    lead = _supervisor()
    spawned = _spawned(lead.call("spawn_worker", task="wait", name="w1"))
    lead.end()
    assert spawned["name"] == "w1"
    wait_for(lambda: _seen("w1").get("environ"), "w1's environment")
    assert _seen("w1")["environ"]["SECRET_CANARY"] == "from-lado-secrets"
    traced = _traced(log)
    server = server_run.running()["pid"]
    assert [(p, a) for p, a in traced if lead.process.pid in p] == []
    assert [(p, a) for p, a in traced if server not in p] == []
    assert [a for _, a in traced if a == "login shell"], traced
    assert [a for _, a in traced if a.startswith(f"-C {repo} worktree add")], traced


@pytest.mark.own_server
@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_spawn_starts_the_worker_on_the_session_s_record_not_the_server_s_nor_the_front_s(
    repo, tmp_path, monkeypatch, server_on_path
):
    # The server: started from a shell with a folder, a PATH, a HOME and a variable of its own.
    server_bin, server_log = tmp_path / "server-bin", tmp_path / "server-git.log"
    _logging(server_bin, "git", server_log)
    (server_bin / "tmux").symlink_to(shutil.which("tmux"))
    server_home = tmp_path / "server-home"
    server_home.mkdir()
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, _folder(tmp_path / "server-vars", MARK="server"))
    monkeypatch.setenv("SERVER_ONLY", "1")
    server = server_on_path(str(server_bin), str(server_home))["pid"]
    # The session: its own folder, and no workspace of its own.
    monkeypatch.delenv("SERVER_ONLY")
    monkeypatch.delenv("LADO_REPOS", raising=False)
    session_vars = _folder(tmp_path / "session-vars", MARK="session")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, session_vars)
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    session_bin, session_log = tmp_path / "session-bin", tmp_path / "session-git.log"
    _logging(session_bin, "git", session_log)
    already = len(_logged(server_log))
    # The supervisor's `lado mcp` names a workspace the session never recorded.
    front = {"PATH": f"{session_bin}{os.pathsep}{os.environ['PATH']}", "LADO_REPOS": "/agent-only"}
    lead = _supervisor(env=front)
    _spawned(lead.call("spawn_worker", task="wait", name="w1"))
    lead.end()
    wait_for(lambda: _seen("w1").get("environ"), "w1's environment")
    environ = _seen("w1")["environ"]
    assert environ["MARK"] == "session"
    assert environ[agent_env.ENV_DIR_VAR] == session_vars
    assert environ[agent_client.MODE_VARIABLE] == agent_client.SERVER
    assert environ["HOME"] == os.environ["HOME"]
    assert "SERVER_ONLY" not in environ
    assert "LADO_REPOS" not in environ
    ran = _logged(session_log)
    assert [a for _, _, a in ran if a.startswith(f"-C {repo} worktree add")], ran
    assert {(p, h) for p, h, a in ran if f"-C {repo} " in a} == {(server, os.environ["HOME"])}
    assert [a for _, _, a in _logged(server_log)[already:] if f"-C {repo} " in a] == []


def _hold_checkout(repo, folder: Path, seconds: float) -> tuple[Path, Path]:
    """The repo's git hook holds the next checkout `seconds` (a spawn's `git worktree add`):
    the file that arms it, and the mark it writes when its hold begins, holding the hook's
    ancestors' pids."""
    hold, holding = folder / "hold", folder / "holding"
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(
        f"#!/bin/sh\nif rm {hold} 2>/dev/null; then\n{ANCESTORS}"
        f'echo "$ancestors" > {holding}; sleep {seconds}; fi\n'
    )
    hook.chmod(0o755)
    return hold, holding


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_spawn_held_past_50_s_by_a_git_hook_gets_its_worker(repo, tmp_path):
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    hold, holding = _hold_checkout(repo, tmp_path, 55)
    hold.touch()
    lead = _supervisor()
    began = time.monotonic()
    spawned = _spawned(lead.call("spawn_worker", timeout=90, task="wait", name="w1"))
    assert time.monotonic() - began > 55  # held past the 50 s a call's answer waits
    lead.end()
    assert spawned["name"] == "w1"
    assert state.get_agent(SESSION, "w1") is not None
    ancestors = [int(p) for p in holding.read_text().split()]
    assert lead.process.pid not in ancestors
    assert server_run.running()["pid"] in ancestors


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_spawn_whose_server_died_during_the_poll_is_told_and_never_made_twice(
    repo, tmp_path, server_down, server_again
):
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    tools, log = tmp_path / "front-bin", tmp_path / "git.log"
    reached, go = tmp_path / "reached", tmp_path / "go"
    # Held after its worktree's add, before its row: where a crash leaves a leftover.
    hold = (
        f'case "$*" in *"worktree add"*) touch {reached};'
        f" while [ ! -e {go} ]; do sleep 0.1; done;; esac\n"
    )
    _logging(tools, "git", log, after=hold)
    lead = _supervisor(env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
    pid = server_run.running()["pid"]
    began = time.monotonic()
    id = lead.request(
        "tools/call", {"name": "spawn_worker", "arguments": {"task": "wait", "name": "w1"}}
    )
    wait_for(reached.exists, "the worktree's add done")
    assert runtime.git(str(repo), "branch", "--list", f"lado/{SESSION}/w1")
    # Past the call's first answer: the front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    go.touch()
    adds = [a for _, _, a in _logged(log) if "worktree add" in a]
    server_again()
    assert lead.answer(id)["error"]["message"] == RESTARTED_SPAWN
    assert [a for _, _, a in _logged(log) if "worktree add" in a] == adds  # run once
    assert state.get_agent(SESSION, "w1") is None  # cut before its row: list_agents tells
    # The retry with its name clears what the cut start left, which holds no work.
    spawned = _spawned(lead.call("spawn_worker", task="wait", name="w1"))
    lead.end()
    assert any(
        "removed the empty worktree and branch of an earlier start of w1" in line
        for line in spawned["warnings"]
    ), spawned
    assert [a.name for a in state.list_agents(SESSION)] == ["supervisor", "w1"]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_spawn_past_its_deadline_says_it_still_runs_and_starts_the_worker_all_the_same(
    repo, tmp_path
):
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    hold, holding = _hold_checkout(repo, tmp_path, 12)
    hold.touch()
    lead = _Mcp("supervisor", **_short_deadline(5))
    began = time.monotonic()
    answer = lead.call("spawn_worker", task="wait", name="w1")
    assert 5 - agent_client.NO_TIME <= time.monotonic() - began < 9
    assert answer["error"]["message"] == (
        "LADO server is still running spawn_worker after 5 s; check list_agents before"
        " calling it again"
    )
    assert holding.exists() and state.get_agent(SESSION, "w1") is None
    wait_for(lambda: state.get_agent(SESSION, "w1") is not None, "the worker started all the same")
    lead.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_second_spawn_of_a_name_being_started_is_refused_and_holds_up_no_call(repo, tmp_path):
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    hold, holding = _hold_checkout(repo, tmp_path, 8)
    hold.touch()
    lead = _Mcp("supervisor")
    began = time.monotonic()
    spawn = {"name": "spawn_worker", "arguments": {"task": "wait", "name": "w1"}}
    first = lead.request("tools/call", spawn)
    wait_for(holding.exists, "the first spawn held by its git hook")
    # Past the first call's first answer: its front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    second = lead.request("tools/call", spawn)
    listed = lead.request("tools/call", {"name": "list_agents", "arguments": {}})
    answers = [lead._answers.get(timeout=30) for _ in range(3)]
    lead.end()
    assert [a["id"] for a in answers][-1] == first  # the others did not wait for it
    answers = {a["id"]: a for a in answers}
    assert "result" in answers[listed]
    refused = answers[second]
    assert refused["result"]["isError"] is True, refused
    assert _text(refused).endswith("spawn_worker of w1 is still running; check list_agents")
    assert _spawned(answers[first])["name"] == "w1"
    assert [a.name for a in state.list_agents(SESSION)] == ["supervisor", "w1"]


TINY = """\
name: tiny
description: a worker does it
start: build
states:
  build: {agent: worker, do: sleep 0, outcomes: {done: end}}
  end: {end: true}
"""


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_s_worker_makes_its_gone_worktree_again_on_the_session_s_environment(repo, tmp_path):
    kit = tmp_path / "kits" / "tiny"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: tiny\nversion: 1.0.0\n")
    (kit / "flows" / "tiny.yaml").write_text(TINY)
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), SESSION, None, "fake", ["default", "tiny"])
    _lead_idle()
    run = runs.start(SESSION, "tiny", "do it")
    shutil.rmtree(run.worktree)  # by hand: git still lists it
    tools, log = tmp_path / "front-bin", tmp_path / "git.log"
    _logging(tools, "git", log)
    lead = _Mcp("supervisor", env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
    spawned = _spawned(lead.call("spawn_worker", run=run.name, name="w1"))
    lead.end()
    assert (spawned["worktree"], spawned["run"]) == (run.worktree, run.name)
    assert Path(run.worktree).is_dir()
    ran = _logged(log)
    server = server_run.running()["pid"]
    assert (
        server,
        os.environ["HOME"],
        f"-C {repo} worktree add {run.worktree} {run.branch}",
    ) in ran
    assert {p for p, _, _ in ran} == {server}


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_spawn_held_by_git_holds_up_no_call_or_hook_of_another_session(
    repo, tmp_path, monkeypatch
):
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    hold, holding = _hold_checkout(repo, tmp_path, 10)
    other_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other_socket)
    try:
        b = _SessionB(tmp_path)
        baselines = b.baselines()
        a = _Mcp("supervisor")
        hold.touch()
        began = time.monotonic()
        held = a.request(
            "tools/call", {"name": "spawn_worker", "arguments": {"task": "wait", "name": "w1"}}
        )
        wait_for(holding.exists, "A's spawn held by its git hook")
        # Past A's first answer: its front polls the operation now.
        time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
        b.held_up_by_nothing(baselines)
        assert holding.exists() and time.monotonic() - began < 9  # all within A's hold
        assert _spawned(a.answer(held, timeout=40))["name"] == "w1"
        assert time.monotonic() - began > 9  # A's spawn was held all along
        b.mcp.end()
        a.end()
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)


# flow_start and flow_cancel: in `server` mode the server's, as long operations, flow_start's
# git on the session's environment; a run's end in the server, and the UI's Finish and gate
# answer in both modes, on the session's environment too.
RUNS_KIT = {
    "tiny": TINY,
    "solo": """\
name: solo
description: the supervisor does it
start: do
states:
  do: {agent: supervisor, do: sleep 0, outcomes: {done: end}}
  end: {end: true}
""",
    "gated": """\
name: gated
description: the human says go
start: check
states:
  check: {gate: approval, ask: 'Go?', outcomes: {approved: end, rejected: end}}
  end: {end: true}
""",
}
RESTARTED_START = (
    "LADO server restarted during flow_start; check flow_status before calling it again"
)


def _runs_kit(tmp_path: Path) -> list[str]:
    """The kit "runs" with the flows tiny, solo and gated, installed: a session's kits."""
    kit = tmp_path / "kits" / "runs"
    if not kit.exists():
        (kit / "flows").mkdir(parents=True)
        (kit / "kit.yaml").write_text("name: runs\nversion: 1.0.0\n")
        for name, text in RUNS_KIT.items():
            (kit / "flows" / f"{name}.yaml").write_text(text)
        agent_helpers.install_kit(kit)
    return ["default", "runs"]


def _runs_session(repo, tmp_path: Path, session: str = SESSION) -> None:
    runtime.start_session(str(repo), session, None, "fake", _runs_kit(tmp_path))
    _lead_idle(session)


def _result(answer: dict) -> dict:
    assert "result" in answer and not answer["result"].get("isError"), answer
    return json.loads(_text(answer))


def _marking(folder: Path, tool: str, log: Path, after: str = "") -> None:
    """`tool` in `folder`: a script that logs its parent's pid, its HOME, its MARK and
    SERVER_ONLY, and its arguments (`<ppid>|<home>|<mark>|<server only>|<args>`), runs the
    real one, then with `after` that, and exits with the real one's status."""
    folder.mkdir(exist_ok=True)
    script = folder / tool
    real = shlex.quote(shutil.which(tool))
    script.write_text(
        f'#!/bin/sh\necho "$PPID|$HOME|${{MARK-}}|${{SERVER_ONLY-}}|$*" >> '
        f'{shlex.quote(str(log))}\n{real} "$@"; status=$?\n{after}exit $status\n'
    )
    script.chmod(0o755)


def _marked(log: Path) -> list[tuple[int, str, str, str, str]]:
    lines = log.read_text().splitlines() if log.exists() else []
    return [
        (int(p), home, mark, only, args)
        for p, home, mark, only, args in (n.split("|", 4) for n in lines)
    ]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_start_and_cancel_run_no_git_in_the_supervisor_s_tree_and_load_no_sdk(repo, tmp_path):
    _runs_session(repo, tmp_path)
    tools, log = tmp_path / "front-bin", tmp_path / "trace.log"
    _tracing(tools, "git", log)
    path = f"{tools}{os.pathsep}{os.environ['PATH']}"
    lead = _Mcp("supervisor", env={"PATH": path}, imports=True)
    started = _result(lead.call("flow_start", flow="tiny", task="do it"))
    run = state.get_run(SESSION, started["run"])
    assert (started["run"], started["state"]) == ("tiny/do-it", "build")
    assert any("needs a worker" in n for n in started["notices"]), started
    runs.spawn_worker(SESSION, run.name)
    wait_for(lambda: "worker" in _windows(), "the run's worker")
    cancelled = _result(lead.call("flow_cancel", run=run.name, reason="not needed"))
    held = lead.open_files()
    names = _modules(lead.end())
    assert cancelled == {
        "run": run.name,
        "finished_workers": ["worker"],
        "kept": {"worktree": run.worktree, "branch": run.branch},
    }
    assert state.get_run(SESSION, run.name).status == state.CANCELLED
    assert _windows() == ["supervisor"]
    assert _loaded(names, SDK) == set()
    assert _loaded(names, LADO_STATE) == set()
    assert not [f for f in held if f.endswith("lado.db")]
    traced = _traced(log)
    server = server_run.running()["pid"]
    assert [(p, a) for p, a in traced if lead.process.pid in p] == []
    assert [a for p, a in traced if server in p and a.startswith(f"-C {repo} worktree add")]


def _server_elsewhere(tmp_path: Path, monkeypatch, server_on_path) -> tuple[int, Path]:
    """A `lado server` started from a shell with a PATH, a HOME, an outside folder and a
    variable SERVER_ONLY of its own, its git logged (`_marking`): its pid and its log."""
    server_bin, server_log = tmp_path / "server-bin", tmp_path / "server-git.log"
    _marking(server_bin, "git", server_log)
    (server_bin / "tmux").symlink_to(shutil.which("tmux"))
    server_home = tmp_path / "server-home"
    server_home.mkdir()
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, _folder(tmp_path / "server-vars", MARK="server"))
    monkeypatch.setenv("SERVER_ONLY", "1")
    server = server_on_path(str(server_bin), str(server_home))["pid"]
    monkeypatch.delenv("SERVER_ONLY")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, _folder(tmp_path / "session-vars", MARK="session"))
    return server, server_log


def _on_the_session_s(ran, server: int, repo, what: str) -> None:
    """`what` among the git commands of `ran` in `repo`, each run by the server with the
    session's HOME and MARK and without SERVER_ONLY."""
    mine = [r for r in ran if f"-C {repo} " in r[4]]
    assert [r for r in mine if what in r[4]], ran
    assert {r[:4] for r in mine} == {(server, os.environ["HOME"], "session", "")}, mine


@pytest.mark.own_server
@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_s_start_and_end_run_their_git_on_the_session_s_environment_not_the_server_s(
    repo, tmp_path, monkeypatch, server_on_path
):
    server, server_log = _server_elsewhere(tmp_path, monkeypatch, server_on_path)
    _runs_session(repo, tmp_path)
    session_bin, session_log = tmp_path / "session-bin", tmp_path / "session-git.log"
    _marking(session_bin, "git", session_log)
    already = len(_marked(server_log))
    lead = _supervisor(env={"PATH": f"{session_bin}{os.pathsep}{os.environ['PATH']}"})
    started = _result(lead.call("flow_start", flow="solo", task="do it"))
    run = state.get_run(SESSION, started["run"])
    _on_the_session_s(_marked(session_log), server, repo, "worktree add")
    session_log.unlink()
    ended = _result(lead.call("flow_advance", run=run.name, outcome="done"))
    lead.end()
    assert ended["status"] == state.ENDED
    assert not Path(run.worktree).exists()
    assert runtime.git(str(repo), "branch", "--list", run.branch) == ""
    _on_the_session_s(_marked(session_log), server, repo, f"branch -D {run.branch}")
    assert [r for r in _marked(server_log)[already:] if f"-C {repo} " in r[4]] == []


def _session_from_a_login_shell(tmp_path: Path, monkeypatch) -> Path:
    """The session's agents' environment from a login shell (LADO_AGENT_ENV unset) that puts
    a git logged by `_marking` first on its PATH: the git's log."""
    tools, log = tmp_path / "session-bin", tmp_path / "session-git.log"
    _marking(tools, "git", log)
    exports = {
        **agent_helpers.no_maintenance_env({}),
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "LADO_TEMP_PARENT": os.environ["LADO_TEMP_PARENT"],
    }
    exported = " ".join(f"{k}={shlex.quote(v)}" for k, v in exports.items())
    shell = tmp_path / "login-shell"
    shell.write_text(f'#!/bin/sh\nexport {exported}\nexec /bin/sh -c "$2"\n')
    shell.chmod(0o755)
    monkeypatch.setenv("SHELL", str(shell))
    monkeypatch.delenv(agent_env.SOURCE_VAR)
    return log


def _ui(info: dict) -> httpx.Client:
    return httpx.Client(
        base_url=info["url"], headers={"Authorization": f"Bearer {auth.token()}"}, timeout=60
    )


@pytest.mark.own_server
def test_the_ui_s_finish_and_gate_answer_run_their_git_on_the_session_s_environment(
    repo, tmp_path, monkeypatch, server_on_path
):
    server, server_log = _server_elsewhere(tmp_path, monkeypatch, server_on_path)
    session_log = _session_from_a_login_shell(tmp_path, monkeypatch)
    _runs_session(repo, tmp_path)
    runtime.spawn_worker(SESSION, "wait", name="w1")
    wait_for(lambda: state.get_agent(SESSION, "w1").status == state.IDLE, "w1 idle")
    worker = state.get_agent(SESSION, "w1")
    run = runs.start(SESSION, "gated", "check it")
    [gate] = state.open_gates(SESSION)
    session_log.write_text("")
    already = len(_marked(server_log))
    with _ui(server_run.running()) as ui:
        finished = ui.post(f"/api/sessions/{SESSION}/agents/w1/finish", json={"discard": True})
        assert finished.status_code == 200, finished.text
        _w1_gone(worker, repo)
        _on_the_session_s(_marked(session_log), server, repo, f"branch -D {worker.branch}")
        session_log.write_text("")
        path = f"/api/sessions/{SESSION}/gates/{gate.id}/answer"
        answered = ui.post(path, json={"option": "approve"})
        assert answered.status_code == 200, answered.text
    assert state.get_run(SESSION, run.name).status == state.ENDED
    assert not Path(run.worktree).exists()
    _on_the_session_s(_marked(session_log), server, repo, f"branch -D {run.branch}")
    assert [r for r in _marked(server_log)[already:] if f"-C {repo} " in r[4]] == []


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_start_whose_server_died_during_the_poll_is_told_and_never_made_twice(
    repo, tmp_path, server_down, server_again
):
    _runs_session(repo, tmp_path)
    tools, log = tmp_path / "front-bin", tmp_path / "git.log"
    reached, go = tmp_path / "reached", tmp_path / "go"
    # Held after its worktree's add, before its row: where a crash leaves a leftover.
    hold = (
        f'case "$*" in *"worktree add"*) touch {reached};'
        f" while [ ! -e {go} ]; do sleep 0.1; done;; esac\n"
    )
    _logging(tools, "git", log, after=hold)
    lead = _supervisor(env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
    pid = server_run.running()["pid"]
    began = time.monotonic()
    start = {"name": "flow_start", "arguments": {"flow": "tiny", "task": "do it"}}
    id = lead.request("tools/call", start)
    wait_for(reached.exists, "the worktree's add done")
    assert runtime.git(str(repo), "branch", "--list", f"lado/{SESSION}/tiny-do-it")
    # Past the call's first answer: the front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    go.touch()
    adds = [a for _, _, a in _logged(log) if "worktree add" in a]
    server_again()
    assert lead.answer(id)["error"]["message"] == RESTARTED_START
    assert [a for _, _, a in _logged(log) if "worktree add" in a] == adds  # run once
    assert state.list_runs(SESSION) == []  # cut before its row: flow_status tells
    # The same start again clears what the cut one left, which holds no work.
    started = _result(lead.call("flow_start", flow="tiny", task="do it"))
    lead.end()
    assert started["run"] == "tiny/do-it"
    assert (
        "removed the empty worktree and branch of an earlier start of run tiny/do-it"
        in started["notices"]
    ), started
    assert [r.name for r in state.list_runs(SESSION)] == ["tiny/do-it"]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_start_held_past_50_s_by_a_git_hook_gets_its_run(repo, tmp_path):
    _runs_session(repo, tmp_path)
    hold, holding = _hold_checkout(repo, tmp_path, 55)
    hold.touch()
    lead = _supervisor()
    began = time.monotonic()
    started = _result(lead.call("flow_start", timeout=90, flow="tiny", task="do it"))
    assert time.monotonic() - began > 55  # held past the 50 s a call's answer waits
    lead.end()
    assert started["run"] == "tiny/do-it"
    ancestors = [int(p) for p in holding.read_text().split()]
    assert lead.process.pid not in ancestors
    assert server_run.running()["pid"] in ancestors


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_start_past_its_deadline_says_it_still_runs_and_starts_the_run_all_the_same(
    repo, tmp_path
):
    _runs_session(repo, tmp_path)
    hold, holding = _hold_checkout(repo, tmp_path, 12)
    hold.touch()
    lead = _Mcp("supervisor", **_short_deadline(5))
    began = time.monotonic()
    answer = lead.call("flow_start", flow="tiny", task="do it")
    assert 5 - agent_client.NO_TIME <= time.monotonic() - began < 9
    assert answer["error"]["message"] == (
        "LADO server is still running flow_start after 5 s; check flow_status before"
        " calling it again"
    )
    assert holding.exists() and state.list_runs(SESSION) == []
    wait_for(lambda: state.list_runs(SESSION), "the run started all the same")
    lead.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_second_start_of_a_run_being_started_is_refused_and_holds_up_no_call(repo, tmp_path):
    _runs_session(repo, tmp_path)
    hold, holding = _hold_checkout(repo, tmp_path, 8)
    hold.touch()
    lead = _supervisor()
    began = time.monotonic()
    start = {"name": "flow_start", "arguments": {"flow": "tiny", "task": "do it", "name": "x"}}
    first = lead.request("tools/call", start)
    wait_for(holding.exists, "the first start held by its git hook")
    # Past the first call's first answer: its front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    second = lead.request("tools/call", start)
    listed = lead.request("tools/call", {"name": "flow_status", "arguments": {}})
    answers = [lead._answers.get(timeout=30) for _ in range(3)]
    lead.end()
    assert [a["id"] for a in answers][-1] == first  # the others did not wait for it
    answers = {a["id"]: a for a in answers}
    assert "result" in answers[listed]
    refused = answers[second]
    assert refused["result"]["isError"] is True, refused
    assert _text(refused).endswith("flow_start of tiny/x is still running; check flow_status")
    assert _result(answers[first])["run"] == "tiny/x"
    assert [r.name for r in state.list_runs(SESSION)] == ["tiny/x"]


def test_a_cancel_again_closes_the_worker_a_cut_cancel_left(repo, tmp_path):
    _runs_session(repo, tmp_path)
    run = runs.start(SESSION, "tiny", "do it")
    runs.spawn_worker(SESSION, run.name)
    wait_for(lambda: "worker" in _windows(), "the run's worker")
    # What a cancel cut after its mark leaves: the run cancelled, its worker's window open.
    after = dataclasses.replace(run, status=state.CANCELLED, reason="not needed")
    assert state.update_run(run, after, [("supervisor", state.FLOW_CANCEL, "not needed")])
    lead = _supervisor()
    cancelled = _result(lead.call("flow_cancel", run=run.name, reason="again"))
    again = lead.call("flow_cancel", run=run.name, reason="once more")
    lead.end()
    assert cancelled["finished_workers"] == ["worker"]
    assert _windows() == ["supervisor"]
    assert _text(again).endswith(f'run "{run.name}" is cancelled already')
    cancels = [e for e in state.list_events(SESSION) if e.kind == state.FLOW_CANCEL]
    assert len(cancels) == 1


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_start_of_a_session_from_before_the_record_is_refused_and_its_cancel_is_not(
    repo, tmp_path
):
    _runs_session(repo, tmp_path)
    run = runs.start(SESSION, "tiny", "do it", name="kept")
    _forget_the_record(SESSION)
    lead = _supervisor()
    refused = lead.call("flow_start", flow="tiny", task="do it")
    assert refused["result"]["isError"] is True, refused
    assert _text(refused).endswith(
        f'session "{SESSION}" was started by an earlier LADO and has no recorded environment '
        f"for flow_start; restart it: lado stop {SESSION}, then lado start"
    )
    assert [r.name for r in state.list_runs(SESSION)] == [run.name]
    assert not runtime.git(str(repo), "branch", "--list", f"lado/{SESSION}/tiny-do-it")
    cancelled = _result(lead.call("flow_cancel", run=run.name, reason="not needed"))
    lead.end()
    assert cancelled["run"] == run.name
    assert state.get_run(SESSION, run.name).status == state.CANCELLED


def test_lado_finish_is_refused_while_an_agent_s_finish_of_the_worker_runs(repo, tmp_path):
    _start(repo)
    worker = state.get_agent(SESSION, "w1")
    hold, holding = _hold_once(repo, tmp_path, 8)
    hold.touch()
    lead = _supervisor()
    finish = {"name": "finish_worker", "arguments": {"name": "w1", "discard": True}}
    first = lead.request("tools/call", finish)
    wait_for(holding.exists, "the agent's finish held by its git hook")
    refused = subprocess.run(
        [sys.executable, "-m", "lado.cli", "finish", SESSION, "w1", "--discard"],
        capture_output=True,
        text=True,
        env=os.environ,
        check=False,
    )
    assert refused.returncode != 0
    assert "finish_worker of w1 is still running; check list_agents" in refused.stderr
    assert _finished(lead.answer(first, timeout=40))["finished"] == "discarded"
    lead.end()
    _w1_gone(worker, repo)


class _RunsB(_SessionB):
    """`_SessionB` with the kit "runs" and runs of its own, each a cancel to time."""

    def __init__(self, tmp_path: Path):
        repo = agent_helpers.init_repo(tmp_path / "other")
        runtime.start_session(str(repo), "b", None, "fake", _runs_kit(tmp_path))
        _lead_idle("b")
        self.mcp = _Mcp("supervisor", session="b")
        self.lead = state.get_agent("b", "supervisor")
        self.config = json.loads((base.config_dir(self.lead) / "fake.json").read_text())
        self.token = agent_token.mint("b", "supervisor", self.lead.instance)
        self.runs = [runs.start("b", "solo", f"run {n}", name=f"r{n}").name for n in range(4)]

    def cancel(self) -> float:
        began = time.monotonic()
        assert "result" in self.mcp.call("flow_cancel", run=self.runs.pop(), reason="timed")
        return time.monotonic() - began

    def probes(self):
        return (self.call, self.hook_event, self.cancel)

    def baselines(self) -> list[float]:
        """Each probe's slowest of three."""
        return [max(probe() for _ in range(3)) for probe in self.probes()]

    def held_up_by_nothing(self, baselines: list[float]) -> None:
        for probe, base_ in zip(self.probes(), baselines, strict=True):
            took = probe()
            assert took < max(2 * base_, 0.5) and took < 1, (probe.__name__, took, base_)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_run_start_held_by_git_holds_up_no_call_hook_or_cancel_of_another_session(
    repo, tmp_path, monkeypatch
):
    _runs_session(repo, tmp_path)
    hold, holding = _hold_checkout(repo, tmp_path, 10)
    other_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other_socket)
    try:
        b = _RunsB(tmp_path)
        baselines = b.baselines()
        a = _Mcp("supervisor")
        hold.touch()
        began = time.monotonic()
        held = a.request(
            "tools/call", {"name": "flow_start", "arguments": {"flow": "tiny", "task": "do it"}}
        )
        wait_for(holding.exists, "A's start held by its git hook")
        # Past A's first answer: its front polls the operation now.
        time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
        b.held_up_by_nothing(baselines)
        assert holding.exists() and time.monotonic() - began < 9  # all within A's hold
        assert _result(a.answer(held, timeout=40))["run"] == "tiny/do-it"
        assert time.monotonic() - began > 9  # A's start was held all along
        b.mcp.end()
        a.end()
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)


# start_session: in `server` mode the server's, acting for the calling session: the new
# session records the caller's record (its socket, mode and the sources of its agents'
# environment), and nothing of its start runs in the supervisor's `lado mcp`.
NEW = "new"
RESTARTED_SESSION_START = (
    "LADO server restarted during start_session; check with the human whether the new "
    "session runs (lado ls) before calling it again"
)
START_REFUSAL = (
    f'session "{SESSION}" was started by an earlier LADO and has no recorded environment for '
    f"start_session; restart it: lado stop {SESSION}, then lado start"
)


@pytest.fixture
def sessions_stopped():
    """Every session the test started is stopped after it: the new ones too."""
    yield
    for sess in state.list_sessions():
        if not sess.stopped_at:
            runtime.stop_session(sess.name)


def _approved(name: str = NEW, session: str = SESSION) -> int:
    """The human's approval of session `name`, asked by `session`'s supervisor with a brief
    attached: the question's id."""
    artifacts.write(session, "supervisor", f"brief-{name}", content=f"# Brief of {name}\n")
    choice = runtime.START_CHOICE.format(name=name)
    asked = runtime.ask_human(
        session, "supervisor", f"Start {name}?", choices=[choice, "No"], attached=[f"brief-{name}"]
    )
    question = int(asked.split("#")[1].split()[0])
    runtime.answer_question(session, question, choice, None)
    return question


def _start_arguments(question: int, name: str = NEW) -> dict:
    return {"name": "start_session", "arguments": {"name": name, "question": question}}


def _login_shell(tmp_path: Path, monkeypatch, path: str, before: str = "") -> Path:
    """The session's agents' environment from a login shell (LADO_AGENT_ENV unset) that runs
    `before`, then exports `path` as PATH: the shell."""
    exports = {
        **agent_helpers.no_maintenance_env({}),
        "PATH": path,
        "LADO_TEMP_PARENT": os.environ["LADO_TEMP_PARENT"],
    }
    exported = " ".join(f"{k}={shlex.quote(v)}" for k, v in exports.items())
    shell = tmp_path / "login-shell"
    shell.write_text(f'#!/bin/sh\n{before}export {exported}\nexec /bin/sh -c "$2"\n')
    shell.chmod(0o755)
    monkeypatch.setenv("SHELL", str(shell))
    monkeypatch.delenv(agent_env.SOURCE_VAR)
    return shell


def _held_login(hold: Path, holding: Path, go: Path) -> str:
    """A login shell's first lines that hold it, once `hold` is there, until `go` is: its
    ancestors' pids written to `holding` when the hold begins."""
    return (
        f'if rm {hold} 2>/dev/null; then\n{ANCESTORS}echo "$ancestors" > {holding}\n'
        f"while [ ! -e {go} ]; do sleep 0.1; done\nfi\n"
    )


def _new_seen(name: str = NEW) -> dict:
    path = agent_helpers.fake_logs(name, "supervisor") / "seen.json"
    return json.loads(path.read_text()) if path.exists() else {}


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_runs_nothing_in_the_supervisor_s_tree_and_loads_no_sdk(
    repo, tmp_path, monkeypatch, sessions_stopped
):
    # The session takes its agents' environment from a login shell, which logs its ancestors,
    # with a git that logs its own first on its PATH; the supervisor's `lado mcp` has a git
    # and a tmux that log theirs first on its own.
    tools, log = tmp_path / "session-bin", tmp_path / "trace.log"
    _tracing(tools, "git", log)
    login = f'{ANCESTORS}echo "$ancestors|login shell" >> {shlex.quote(str(log))}\n'
    _login_shell(tmp_path, monkeypatch, f"{tools}{os.pathsep}{os.environ['PATH']}", login)
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    front_tools = tmp_path / "front-bin"
    for tool in ("git", "tmux"):
        _tracing(front_tools, tool, log)
    log.unlink()
    front = {"PATH": f"{front_tools}{os.pathsep}{os.environ['PATH']}"}
    lead = _Mcp("supervisor", env=front, imports=True)
    started = _spawned(lead.call("start_session", name=NEW, question=question))
    held = lead.open_files()
    names = _modules(lead.end())
    assert started["session"] == NEW
    traced = _traced(log)
    server = server_run.running()["pid"]
    assert [(p, a) for p, a in traced if lead.process.pid in p] == []
    assert [a for p, a in traced if server in p and a == "login shell"], traced
    assert _loaded(names, SDK) == set()
    assert _loaded(names, LADO_STATE) == set()
    assert not [f for f in held if f.endswith("lado.db")]
    # The new session: its brief read by its supervisor, its passes the server's.
    wait_for(lambda: "first_read" in _new_seen(), "the new supervisor reads its brief", NEW)
    [first] = _new_seen()["first_read"]
    assert [a["name"] for a in first["artifacts"]] == [f"brief-{NEW}"]
    wait_for(lambda: agent_helpers.loops(NEW), "the new session's passes", NEW)
    assert agent_helpers.loops(NEW) == [str(server)]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_on_a_server_the_supervisor_s_lado_mcp_started_runs_nothing_in_its_tree(
    repo, tmp_path, monkeypatch, sessions_stopped
):
    tools, log = tmp_path / "session-bin", tmp_path / "trace.log"
    _tracing(tools, "git", log)
    login = f'{ANCESTORS}echo "$ancestors|login shell" >> {shlex.quote(str(log))}\n'
    _login_shell(tmp_path, monkeypatch, f"{tools}{os.pathsep}{os.environ['PATH']}", login)
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    # The answer typed to the supervisor and its turn over: no hook of its starts the server.
    wait_for(lambda: agent_helpers.settled(SESSION, "supervisor"), "the answer taken")
    server_run.stop()  # nothing keeps it down: the supervisor's `lado mcp` starts it
    log.unlink()
    lead = _supervisor()
    started = _spawned(lead.call("start_session", name=NEW, question=question))
    lead.end()
    assert started["session"] == NEW
    assert f"started by mcp:{SESSION}/supervisor" in server_run.log_path().read_text()
    traced = _traced(log)
    server = server_run.running()["pid"]
    assert [(p, a) for p, a in traced if lead.process.pid in p] == []
    assert [a for p, a in traced if server in p and a == "login shell"], traced
    wait_for(lambda: agent_helpers.loops(NEW), "the new session's passes", NEW)
    assert agent_helpers.loops(NEW) == [str(server)]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_cut_by_a_crash_is_told_and_made_once_on_the_repeat(
    repo, tmp_path, monkeypatch, sessions_stopped, server_down, server_again
):
    hold, holding, go = tmp_path / "hold", tmp_path / "holding", tmp_path / "go"
    _login_shell(tmp_path, monkeypatch, os.environ["PATH"], _held_login(hold, holding, go))
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    lead = _supervisor()
    pid = server_run.running()["pid"]
    hold.touch()
    began = time.monotonic()
    id = lead.request("tools/call", _start_arguments(question))
    wait_for(holding.exists, "the start held in the caller's login shell")
    assert pid in [int(p) for p in holding.read_text().split()]  # the call reached the server
    # Past the call's first answer: the front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    go.touch()
    server_again()
    assert lead.answer(id)["error"]["message"] == RESTARTED_SESSION_START
    assert state.get_session(NEW) is None  # nothing of it was made
    assert not tmux.has_session(NEW)
    started = _spawned(lead.call("start_session", name=NEW, question=question))
    lead.end()
    assert started["session"] == NEW
    assert [s.name for s in state.list_sessions()] == [SESSION, NEW]


@pytest.mark.own_server
@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_repeat_of_a_start_cut_after_its_window_opened_is_refused_as_exists_already(
    repo, tmp_path, server_on_path, server_down, server_again, sessions_stopped
):
    # The server's tmux holds right after it made the new session's window, until `go`.
    tools, reached, go = tmp_path / "server-bin", tmp_path / "reached", tmp_path / "go"
    tools.mkdir()
    (tools / "tmux").write_text(
        f'#!/bin/sh\n{shlex.quote(shutil.which("tmux"))} "$@"; status=$?\n'
        f'case "$*" in *"new-session -d -s {NEW} "*) touch {reached};'
        f" while [ ! -e {go} ]; do sleep 0.1; done;; esac\nexit $status\n"
    )
    (tools / "tmux").chmod(0o755)
    pid = server_on_path(f"{tools}{os.pathsep}{os.environ['PATH']}")["pid"]
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    lead = _supervisor()
    began = time.monotonic()
    id = lead.request("tools/call", _start_arguments(question))
    wait_for(reached.exists, "the new supervisor's window made")
    assert tmux.has_session(NEW)
    # Past the call's first answer: the front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    os.kill(pid, signal.SIGKILL)
    server_down()  # no server on demand meanwhile
    go.touch()
    server_again()
    assert lead.answer(id)["error"]["message"] == RESTARTED_SESSION_START
    answer = lead.call("start_session", name=NEW, question=question)
    lead.end()
    assert answer["result"]["isError"] is True, answer
    assert f'session "{NEW}" exists already' in _text(answer)
    assert [s.name for s in state.list_sessions()] == [SESSION, NEW]
    assert tmux.has_session(NEW)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_from_a_session_before_the_record_is_refused_and_makes_nothing(
    repo, sessions_stopped
):
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    _forget_the_record(SESSION)
    lead = _supervisor()
    answer = lead.call("start_session", name=NEW, question=question)
    lead.end()
    assert answer["result"]["isError"] is True, answer
    assert _text(answer).endswith(START_REFUSAL)
    assert state.get_session(NEW) is None
    assert artifacts.store().list(NEW) == []
    assert not tmux.has_session(NEW)


def _new_environ() -> dict:
    return wait_for(lambda: _new_seen().get("environ"), "the new supervisor's environment", NEW)


@pytest.mark.own_server
@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_records_the_caller_s_record_not_the_server_s(
    repo, tmp_path, monkeypatch, server_on_path, sessions_stopped
):
    _server_elsewhere(tmp_path, monkeypatch, server_on_path)  # its socket: the test's
    caller_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, caller_socket)
    try:
        runtime.start_session(str(repo), SESSION, None, "fake")
        _lead_idle()
        question = _approved()
        lead = _supervisor()
        started = _spawned(lead.call("start_session", name=NEW, question=question))
        lead.end()
        assert started["session"] == NEW
        record = state.get_session(NEW).environment
        assert record[tmux.VARIABLE] == caller_socket
        assert record[agent_client.MODE_VARIABLE] == agent_client.SERVER
        caller = state.get_session(SESSION).environment
        assert record[agent_env.ENV_DIR_VAR] == caller[agent_env.ENV_DIR_VAR]
        assert {k: record.get(k) for k in agent_env.RECORDED} == {
            k: caller.get(k) for k in agent_env.RECORDED
        }
        assert tmux.has_session(NEW)  # on the caller's socket, the one this test uses now
        environ = _new_environ()
        assert environ["MARK"] == "session"
        assert (environ["PATH"], environ["HOME"]) == (os.environ["PATH"], os.environ["HOME"])
        assert "SERVER_ONLY" not in environ
    finally:
        for sess in state.list_sessions():
            if not sess.stopped_at:
                runtime.stop_session(sess.name)
        subprocess.run(["tmux", "-L", caller_socket, "kill-server"], capture_output=True)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_caller_that_inherits_gives_the_new_session_its_front_s_environment_kept_nowhere(
    repo, sessions_stopped
):
    canary = f"front-only-{uuid.uuid4().hex}"
    runtime.start_session(str(repo), SESSION, None, "fake")  # LADO_AGENT_ENV=inherit
    _lead_idle()
    question = _approved()
    lead = _supervisor(env={"FRONT_ONLY": canary})
    _spawned(lead.call("start_session", name=NEW, question=question))
    lead.end()
    assert state.get_session(NEW).environment[agent_env.SOURCE_VAR] == agent_env.INHERIT
    assert _new_environ()["FRONT_ONLY"] == canary
    assert canary.encode() not in agent_helpers.database()
    written = [p for p in state.home().rglob("*") if p.is_file() and p.suffix in (".log", ".jsonl")]
    assert not [p for p in written if canary in p.read_text(errors="replace")]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_started_from_the_ui_gives_its_socket_to_the_session_it_starts(
    repo, sessions_stopped
):
    with _ui(server_run.running()) as ui:
        where = {"kind": "folder", "path": str(repo)}
        answer = ui.post(
            "/api/sessions", json={"where": where, "name": SESSION, "provider": "fake"}
        )
    assert answer.status_code == 200, answer.text
    _lead_idle()
    caller_socket = state.get_session(SESSION).environment[tmux.VARIABLE]
    question = _approved()
    lead = _supervisor()
    _spawned(lead.call("start_session", name=NEW, question=question))
    lead.end()
    assert state.get_session(NEW).environment[tmux.VARIABLE] == caller_socket
    with tmux.using(caller_socket, NEW):
        assert tmux.has_session(NEW)


def _git_held(tmp_path: Path, monkeypatch, seconds: float) -> tuple[Path, Path]:
    """The session's agents' environment from a login shell whose PATH has first a git that
    holds its first run `seconds` once armed: the file that arms it, and the mark it writes
    when its hold begins, holding its ancestors' pids."""
    tools, hold, holding = tmp_path / "held-bin", tmp_path / "hold", tmp_path / "holding"
    tools.mkdir()
    (tools / "git").write_text(
        f"#!/bin/sh\nif rm {hold} 2>/dev/null; then\n{ANCESTORS}"
        f'echo "$ancestors" > {holding}; sleep {seconds}\nfi\n'
        f'exec {shlex.quote(shutil.which("git"))} "$@"\n'
    )
    (tools / "git").chmod(0o755)
    _login_shell(tmp_path, monkeypatch, f"{tools}{os.pathsep}{os.environ['PATH']}")
    return hold, holding


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_held_past_50_s_gets_its_result(
    repo, tmp_path, monkeypatch, sessions_stopped
):
    hold, holding = _git_held(tmp_path, monkeypatch, 55)
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    lead = _supervisor()
    hold.touch()
    began = time.monotonic()
    started = _spawned(lead.call("start_session", timeout=90, name=NEW, question=question))
    assert time.monotonic() - began > 55  # held past the 50 s a call's answer waits
    lead.end()
    assert started["session"] == NEW
    ancestors = [int(p) for p in holding.read_text().split()]
    assert lead.process.pid not in ancestors
    assert server_run.running()["pid"] in ancestors


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_past_its_deadline_says_it_still_runs_and_starts_all_the_same(
    repo, tmp_path, monkeypatch, sessions_stopped
):
    hold, holding = _git_held(tmp_path, monkeypatch, 12)
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    lead = _Mcp("supervisor", **_short_deadline(5))
    hold.touch()
    began = time.monotonic()
    answer = lead.call("start_session", name=NEW, question=question)
    assert 5 - agent_client.NO_TIME <= time.monotonic() - began < 9
    assert answer["error"]["message"] == (
        "LADO server is still running start_session after 5 s; check with the human whether"
        " the new session runs (lado ls) before calling it again"
    )
    assert holding.exists() and state.get_session(NEW) is None
    wait_for(lambda: state.get_session(NEW) is not None, "the session started all the same")
    wait_for(lambda: tmux.has_session(NEW), "its supervisor's window", NEW)
    lead.end()


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_second_start_of_a_name_being_started_is_refused_and_holds_up_no_call(
    repo, tmp_path, monkeypatch, sessions_stopped
):
    hold, holding, go = tmp_path / "hold", tmp_path / "holding", tmp_path / "go"
    _login_shell(tmp_path, monkeypatch, os.environ["PATH"], _held_login(hold, holding, go))
    runtime.start_session(str(repo), SESSION, None, "fake")
    _lead_idle()
    question = _approved()
    lead = _Mcp("supervisor")
    hold.touch()
    began = time.monotonic()
    first = lead.request("tools/call", _start_arguments(question))
    wait_for(holding.exists, "the first start held in the caller's login shell")
    # Past the first call's first answer: its front polls the operation now.
    time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
    second = lead.request("tools/call", _start_arguments(question))
    listed = lead.request("tools/call", {"name": "list_agents", "arguments": {}})
    answers = {}
    for _ in range(2):
        said = lead._answers.get(timeout=8)  # within the login shell's 10 s
        answers[said["id"]] = said
    go.touch()
    said = lead._answers.get(timeout=30)
    answers[said["id"]] = said
    lead.end()
    assert set(answers) == {first, second, listed}
    assert "result" in answers[listed]
    refused = answers[second]
    assert refused["result"]["isError"] is True, refused
    assert _text(refused).endswith(
        f"start_session of {NEW} is still running; check with the human whether the new"
        " session runs (lado ls)"
    )
    assert _spawned(answers[first])["session"] == NEW
    assert [s.name for s in state.list_sessions()] == [SESSION, NEW]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_session_start_held_by_a_login_shell_holds_up_no_call_or_hook_of_another_session(
    repo, tmp_path, monkeypatch, sessions_stopped
):
    hold, holding, go = tmp_path / "hold", tmp_path / "holding", tmp_path / "go"
    with monkeypatch.context() as shell_mode:
        _login_shell(tmp_path, shell_mode, os.environ["PATH"], _held_login(hold, holding, go))
        runtime.start_session(str(repo), SESSION, None, "fake")
        _lead_idle()
    question = _approved()
    other_socket = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other_socket)
    try:
        b = _SessionB(tmp_path)
        baselines = b.baselines()
        a = _Mcp("supervisor")
        hold.touch()
        began = time.monotonic()
        held = a.request("tools/call", _start_arguments(question))
        wait_for(holding.exists, "A's start held in its login shell")
        # Past A's first answer: its front polls the operation now.
        time.sleep(max(0.0, began + agent_client.LONG_ANSWER_WITHIN + 1 - time.monotonic()))
        b.held_up_by_nothing(baselines)
        assert not go.exists() and time.monotonic() - began < 9  # all within A's hold
        go.touch()
        assert _spawned(a.answer(held, timeout=40))["session"] == NEW
        b.mcp.end()
        a.end()
    finally:
        subprocess.run(["tmux", "-L", other_socket, "kill-server"], capture_output=True)
