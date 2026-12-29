"""The fake agent at the tests' container place (tests/container_place.py): a container of
LADO's image where neither the host's LADO_HOME nor LADO's tmux socket exists. Launched
through the seams, it reaches the test's `lado server` over TCP with its token: its hooks are
recorded, its MCP calls answered, and a message the server delivers is typed into it through
the container backend.

What the place still lacks is KNOWN_GAPS: each a test of the state wanted there, a strict
expected failure whose reason says what is missing and what ends it; one that starts to pass
fails the run, so the change that closes a gap removes its entry."""

import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path

import container_place
import fake_provider
import pytest
from agent_helpers import init_repo
from container_helpers import IMAGE, new_name

from lado import agent_client, agent_queue, git_workspace, places, providers, server_start, state
from lado.providers import base
from lado.server import auth
from lado.server import run as server_run

pytestmark = pytest.mark.container

SESSION = "box"
AGENT = "supervisor"
WAIT = 60  # seconds for what the agent in the container does
# The image's variables, none of which may reach the agent (its tmux runs under `env -i`).
IMAGE_VARIABLES = ("LADO_CONTAINER", "LADO_REPOS", "LADO_ENV_DIR", "CLAUDE_CONFIG_DIR")


@dataclass(frozen=True)
class Box:
    """The module's agent at the container place, and where things are."""

    home: Path  # the host's LADO_HOME of the test's server
    container: str
    backend: container_place.ContainerBackend
    launched: container_place.Launched
    listen: str  # the host the server's TCP listener is on
    dial: str  # the host the agent dials
    servers: list[subprocess.Popen]  # the test's server, the last one running
    tcp_file: Path


def wait_for(check, what: str, timeout: float = WAIT):
    deadline = time.monotonic() + timeout
    while not (found := check()):
        if time.monotonic() > deadline:
            # Not an AssertionError: a gap's test expects only that (KNOWN_GAPS).
            raise TimeoutError(f"not within {timeout} s: {what}")
        time.sleep(0.2)
    return found


def start_server(log: Path) -> subprocess.Popen:
    with open(log, "w") as out:
        process = subprocess.Popen(
            fake_provider.lado_command("server", "--port", "0"),
            stdout=out,
            stderr=subprocess.STDOUT,
            env=dict(os.environ),
        )
    try:
        server_run.wait_ready()
    except Exception:
        process.terminate()
        process.wait(timeout=server_run.STOP_TIMEOUT)
        raise RuntimeError(f"the test's lado server did not start:\n{log.read_text()}") from None
    return process


def stop_server(process: subprocess.Popen) -> None:
    server_run.stop()
    if process.poll() is None:
        process.terminate()
    process.wait(timeout=server_run.STOP_TIMEOUT)


@pytest.fixture(scope="module")
def box(image, tmp_path_factory):
    """One agent for the module's tests: the test's server (with the TCP listener and the
    registry of places), the container, the fake supervisor launched there. Its own
    LADO_HOME; each test takes it (`agent`)."""
    patch = pytest.MonkeyPatch()
    root = tmp_path_factory.mktemp("agent-in-container")
    name = new_name()
    servers: list[subprocess.Popen] = []
    try:
        listen, dial = container_place.agent_api_host()
        registry, tcp_file = root / "places.json", root / "agent-tcp"
        registry.write_text(json.dumps({SESSION: name}))
        patch.setenv("LADO_HOME", str(root / "lado-home"))
        patch.setenv("LADO_TMUX_SOCKET", f"lado-test-{uuid.uuid4().hex[:8]}")
        for variable in ("LADO_REPOS", "LADO_ENV_DIR"):  # the host's, never the image's
            patch.delenv(variable, raising=False)
        patch.setenv(fake_provider.PLACES, str(registry))
        patch.setenv(fake_provider.AGENT_TCP, listen)
        patch.setenv(fake_provider.AGENT_TCP_FILE, str(tcp_file))
        for fake in fake_provider.FAKES:
            patch.setitem(providers._PROVIDERS, fake.name, fake)
        patch.setattr(server_start, "command", fake_provider.server_command)
        container_place.install(registry, patch.setattr)
        container_place.make_container(name, IMAGE, os.getuid(), os.getgid())
        at = container_place.place(name)
        container_place.copy_in(name, init_repo(root / "repo"), at.repo())
        servers.append(start_server(root / "server.out"))
        port = tcp_file.read_text().rsplit(":", 1)[1]
        backend = container_place.ContainerBackend(at)
        launched = container_place.launch_fake(SESSION, AGENT, backend, f"tcp://{dial}:{port}")
        wait_for(lambda: state.get_agent(SESSION, AGENT).status == state.IDLE, "the agent idle")
        yield Box(root / "lado-home", name, backend, launched, listen, dial, servers, tcp_file)
    finally:
        for server in servers:
            stop_server(server)
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
        patch.undo()


@pytest.fixture
def agent(box, monkeypatch) -> Box:
    """The module's agent (idle after its session-start hook); this test on its LADO_HOME."""
    monkeypatch.setenv("LADO_HOME", str(box.home))
    return box


def in_container(box: Box, script: str) -> str:
    return container_place.docker("exec", box.container, "sh", "-c", script).stdout


def agent_environ(box: Box) -> dict[str, str]:
    """The environment of the fake agent's process in the container."""
    script = f"{container_place.MOUNTED}/fake_agent.py"
    text = in_container(
        box,
        "for p in /proc/[0-9]*; do "
        f'if [ "$(tr "\\0" "\\n" < $p/cmdline 2>/dev/null | sed -n 2p)" = {script} ]; '
        'then tr "\\0" "\\n" < $p/environ; exit; fi; done',
    )
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def logs(box: Box, name: str) -> str:
    path = box.launched.folder / f"logs/{name}"
    done = subprocess.run(
        ["docker", "exec", box.container, "cat", str(path.path)], capture_output=True, text=True
    )
    return done.stdout if done.returncode == 0 else ""


def seen(box: Box) -> dict:
    text = logs(box, "seen.json")
    return json.loads(text) if text else {}


def inputs(box: Box) -> list[dict]:
    return [json.loads(line) for line in logs(box, "inputs.jsonl").splitlines()]


def post(path: str, body: dict) -> dict:
    url = server_run.running()["url"]
    request = urllib.request.Request(
        url + path,
        method="POST",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {auth.token()}",
            "Origin": url,
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as answer:
        return json.loads(answer.read())


def test_hooks_recorded(agent):
    """Its session-start hook reached the server from the container: the agent is idle."""
    found = state.get_agent(SESSION, AGENT)
    assert found.status == state.IDLE
    assert found.seen_at > 0


def test_tools_answered_and_messages_delivered(agent):
    agent.backend.type_text(SESSION, AGENT, "agents")
    listed = wait_for(lambda: seen(agent).get("agents_text"), "list_agents answered")
    assert [json.loads(text)["name"] for text in listed] == [AGENT]
    agent.backend.type_text(SESSION, AGENT, "send human hello from the container")
    wait_for(
        lambda: any(
            (m.sender, m.recipient, m.summary) == (AGENT, state.HUMAN, "hello from the container")
            for m in state.list_messages(SESSION)
        ),
        "the agent's message to the human in the session",
    )
    post(f"/api/sessions/{SESSION}/messages", {"text": "the server types this"})
    wait_for(
        lambda: any("the server types this" in str(i) for i in inputs(agent)),
        "the human's message typed into the agent by the server",
    )


def test_lado_paths_absent(agent):
    """The host's LADO_HOME, any ~/.lado, LADO's tmux sockets and the Agent API's socket
    folder do not exist in the container."""
    uid = os.getuid()
    tmux_folder = f"{os.environ.get('TMUX_TMPDIR', '/tmp').rstrip('/')}/tmux-{uid}"
    for path in (str(agent.home), "/home/lado/.lado", f"{container_place.HOME}/.lado",
                 tmux_folder, f"/tmp/lado-{uid}"):  # fmt: skip
        assert not container_place.exists(agent.container, path), path
    assert in_container(agent, "ls -d /home/*/.lado 2>/dev/null || true").strip() == ""


def test_address_by_docker_host(agent):
    """The server listens on the host Docker gives (loopback on Docker Desktop, the bridge's
    gateway on Linux), never a wildcard; the agent dials it by Docker's name for the host."""
    listening = agent.tcp_file.read_text()
    assert listening.startswith(f"tcp://{agent.listen}:")
    assert agent.listen not in ("0.0.0.0", "::", "")
    address = agent_environ(agent)[agent_client.ADDRESS_VARIABLE]
    assert address == f"tcp://{agent.dial}:{listening.rsplit(':', 1)[1]}"
    if agent.dial == "host.docker.internal":
        assert agent.listen == "127.0.0.1"
    else:
        assert agent.dial == agent.listen


def _command_lines_host() -> list[str]:
    if sys.platform == "linux":
        lines = []
        for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                lines.append(cmdline.read_bytes().replace(b"\0", b" ").decode(errors="replace"))
            except OSError:
                continue
        return lines
    done = subprocess.run(["ps", "-axww", "-o", "command="], capture_output=True, text=True)
    return done.stdout.splitlines()


def test_token_off_command_lines(agent):
    """The launch's token is in the agent's environment only: on no command line of the host
    or the container. The failure names neither the token nor the line."""
    token = agent_environ(agent)["LADO_AGENT_TOKEN"]
    assert token
    in_box = in_container(agent, 'for p in /proc/[0-9]*; do tr "\\0" " " < $p/cmdline; echo; done')
    on_host = sum(token in line for line in _command_lines_host())
    in_the_box = sum(token in line for line in in_box.splitlines())
    assert (on_host, in_the_box) == (0, 0), "the agent's token is on a command line"


def test_no_image_variable_reaches_the_agent(agent):
    environ = agent_environ(agent)
    assert environ, "the fake agent's process was not found"
    assert [v for v in IMAGE_VARIABLES if v in environ] == []
    assert environ["PATH"] == container_place.PATH


# What the container place lacks: each entry (the name, what is missing, what ends it) is a
# test of the state wanted there, below.
KNOWN_GAPS = {
    "hooks_log": (
        "the agent's hooks write hooks.log under the host's LADO_HOME, which the container "
        "does not have, so a hook's log line is lost",
        "the agent's logs move to its own folder",
    ),
    "queue": (
        "the agent's hooks keep what the server did not take in a queue under the host's "
        "LADO_HOME, which the container does not have",
        "the queue moves to the agent's folder",
    ),
    "cli_folders": (
        "the CLIs' config and state folders are made under the host's LADO_HOME (the fake "
        "agent's config comes in its bundle)",
        "the CLIs' folders move to the agent's folder",
    ),
    "lado_variables": (
        "the agent's environment still holds LADO's variables of this machine "
        "(LADO_HOME, LADO_TMUX_SOCKET, LADO_ENV_DIR, LADO_REPOS)",
        "the agent's environment drops LADO's variables",
    ),
    "launch_files": (
        "the runtime writes the agent's launch files (env.json with its check of the host's "
        "PATH, the token's key record, commit authors, the GitHub and GitLab CLIs' configs, "
        "lead skills) into its folder under the host's LADO_HOME",
        "each of them moves to the agent's folder at its place",
    ),
    "temp_folder": (
        "the agent's temporary folder is made under the host's temporary folder",
        "the agent's temporary folder moves to its place",
    ),
    "skill_links": (
        "the bundle's skills are links to the host's kits' folders, which the container cannot see",
        "skills are copied, not linked, for a place that cannot see them",
    ),
    "workspace_at": (
        "git_workspace.at serves this machine only, so the runtime's git of a worker's "
        "worktree or the repository's origin, got by its handle, is refused at the place",
        "git_workspace.at gives the workspace of the handle's place",
    ),
    "server_restart": (
        "a restart of the server gives its TCP listener a new port, which the running agent "
        "does not learn",
        "the shipped backend hands the address out anew",
    ),
}


def gap(name: str):
    missing, ends = KNOWN_GAPS[name]
    return pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=f"{missing}; ends when {ends}"
    )


@gap("hooks_log")
def test_gap_hooks_log(agent):
    folder = agent_environ(agent).get("LADO_HOME")
    assert folder is None or container_place.exists(agent.container, folder)


@gap("queue")
def test_gap_queue(agent):
    queue = agent_environ(agent).get(agent_queue.VARIABLE)
    assert queue is None or container_place.exists(agent.container, queue)


@gap("cli_folders")
def test_gap_cli_folders(agent):
    folder = base.config_path(agent.launched.agent)
    assert container_place.exists(agent.container, str(folder))


@gap("lado_variables")
def test_gap_lado_variables(agent):
    names = ("LADO_HOME", "LADO_TMUX_SOCKET", "LADO_ENV_DIR", "LADO_REPOS")
    assert [n for n in names if n in agent_environ(agent)] == []


@gap("launch_files")
def test_gap_launch_files(agent):
    folder = places.agent_folder(agent.launched.agent)  # where the runtime writes them
    assert folder.path == agent.launched.folder.path


@gap("temp_folder")
def test_gap_temp_folder(agent):
    temp = base.temp_path(agent.launched.agent, {})
    assert container_place.exists(agent.container, str(temp))


@gap("skill_links")
def test_gap_skill_links(agent, tmp_path):
    """A bundle with a skill, materialized at the place beside the agent's folder (the fake
    agent stops at its start on a skill it cannot read, so the module's agent has none)."""
    skill = tmp_path / "notes"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: notes\ndescription: notes\n---\nnotes\n")
    me, sess = agent.launched.agent, state.get_session(SESSION)
    folder = agent.backend.place.agent_folder(SESSION, "skill-check")
    spec = base.AgentSpec(prompt="", skills={"notes": skill})
    spec.mcp["lado"] = base.McpServer(["true"])
    cli = providers.get(me.provider)
    cli.materialize(cli.render(me, sess, spec, folder), folder, agent.backend.place.repo(), {})
    assert container_place.exists(agent.container, str((folder / "skills/notes/SKILL.md").path))


@gap("workspace_at")
def test_gap_workspace_at(agent):
    repo = agent.backend.place.repo()
    try:
        workspace = git_workspace.at(repo)
    except places.ForeignPlace:
        raise AssertionError("git_workspace.at refused a handle of the place") from None
    assert workspace.has_commit()


@gap("server_restart")
def test_gap_server_restart(agent):
    """Last of the module: it restarts the module's server."""
    before = agent_environ(agent)[agent_client.ADDRESS_VARIABLE]
    stop_server(agent.servers[-1])
    agent.tcp_file.unlink()
    agent.servers.append(start_server(agent.home.parent / "server-again.out"))
    after = agent.tcp_file.read_text().replace(f"//{agent.listen}:", f"//{agent.dial}:")
    assert before == after


def test_every_gap_has_its_test():
    tests = {n.removeprefix("test_gap_") for n in globals() if n.startswith("test_gap_")}
    assert tests == set(KNOWN_GAPS)
