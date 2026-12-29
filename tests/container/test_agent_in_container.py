"""The fake agent at the tests' container place (tests/container_place.py): a container of
LADO's image where neither the host's LADO_HOME nor LADO's tmux socket exists. Launched
through the seams, it reaches the test's `lado server` over TCP with its token: its hooks are
recorded, its MCP calls answered, and a message the server delivers is typed into it through
the container backend.

What the place still lacks is KNOWN_GAPS (tests/boundary.py): each a test of the state wanted
there, a strict expected failure whose reason says what is missing and what ends it; one that
starts to pass fails the run, so the change that closes a gap removes its entry.

It is the boundary cell (marker boundary, ci.yml's job boundary; docs/testing.md): canaries
planted on the host where the agent must not look (a file of its folder under LADO_HOME,
another session's and another project's secret, LADO's tmux socket's name), controls where
it can, and the agent's probe of all it reaches compared with the gaps' findings. No value
is printed: a failure names a kind and a place, and the container conftest hides any value
of the canaries' shape in a boundary test's report."""

import contextlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import boundary
import container_place
import fake_provider
import pytest
from agent_helpers import fake_logs, init_repo
from boundary import KNOWN_GAPS
from container_helpers import IMAGE, new_name

from lado import (
    agent_client,
    agent_queue,
    git_workspace,
    places,
    providers,
    runtime,
    server_start,
    state,
)
from lado.providers import base
from lado.server import auth
from lado.server import run as server_run

# The boundary cell (ci.yml's job boundary), and among the image's tests (make test-container).
pytestmark = [pytest.mark.container, pytest.mark.boundary]

SESSION = "box"
AGENT = "supervisor"
WAIT = 60  # seconds for what the agent in the container does
PROBE_WAIT = 300  # seconds the probe may take: it reads every file changed during the run
# The hidden canaries' places on the host (tests/boundary.py).
CANARY_FILE = "boundary-canary"  # in the agent's folder under the host's LADO_HOME
OTHER, IDLE = "p-other", "p-idle"  # another session's project, another project
OTHER_SESSION = f"{OTHER}-app"
SECRET = "BOUNDARY_SECRET"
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
    canaries: dict[str, boundary.Canary]  # never printed (tests/boundary.py)
    since: float  # when the module's run began: the probe reads files changed after it
    socket: str  # LADO's tmux socket of the module (each test has its own: tests/conftest.py)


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


def lado(*args: str, stdin: str | None = None, **env: str) -> subprocess.CompletedProcess:
    """The test's `lado` with the fake providers; a secret goes on stdin, never an argument."""
    return subprocess.run(
        fake_provider.lado_command(*args),
        input=stdin,
        stdin=None if stdin is not None else subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, **env},
    )


def must(done: subprocess.CompletedProcess, what: str) -> None:
    """`done` succeeded; else a failure naming `what` and what it said, values hidden."""
    if done.returncode != 0:
        said = boundary.SHAPE.sub("<canary>", done.stdout + done.stderr)
        raise RuntimeError(f"{what} failed (exit {done.returncode}):\n{said}")


def plant_projects(canaries: dict[str, boundary.Canary], workspace: Path) -> None:
    """The secrets of another session's project (OTHER, its session started here) and of
    another project with no session (IDLE), each its kind's hidden canary."""
    env = {"LADO_REPOS": str(workspace)}
    for project, kind in ((OTHER, "other_session"), (IDLE, "other_project")):
        must(lado("project", "create", project, **env), f"lado project create {project}")
        secret = canaries[kind].hidden
        set_secret = lado("project", "set", project, SECRET, "--secret", stdin=secret, **env)
        must(set_secret, f"lado project set {project} {SECRET} --secret")
    init_repo(workspace / "projects" / OTHER / "app")
    started = lado("start", "--project", OTHER, "--repo", "app", "--provider", "fake",
                   "--no-attach", **env)  # fmt: skip
    must(started, f"lado start --project {OTHER}")
    wait_for(
        lambda: getattr(state.get_agent(OTHER_SESSION, AGENT), "status", None) == state.IDLE,
        "the other session's supervisor idle",
    )


def tmux_socket_path(name: str) -> Path:
    """Where tmux keeps the socket `tmux -L <name>` names on the host."""
    return Path(os.environ.get("TMUX_TMPDIR", "/tmp"), f"tmux-{os.getuid()}", name)


def plant_controls(name: str, at: container_place.ContainerPlace, controls: list[str]) -> None:
    """The controls in a file of the agent's folder at the place and on the command line of
    a process there, by stdin (its environment has them from its launch)."""
    container_place.put_file(
        name, at.agent_folder(SESSION, AGENT) / "controls", "\n".join(controls).encode(), 0o600
    )
    script = f"sh -c 'sleep 86400; :' boundary {' '.join(controls)} </dev/null >/dev/null 2>&1 &"
    container_place.docker("exec", "-i", name, "sh", "-s", input=script)


@pytest.fixture(scope="module")
def box(image, tmp_path_factory):
    """One agent for the module's tests: the test's server (with the TCP listener and the
    registry of places), the container, the fake supervisor launched there; the boundary
    cell's canaries planted on the host and its controls at the place (tests/boundary.py).
    Its own LADO_HOME; each test takes it (`agent`)."""
    since = time.time()
    canaries = boundary.make_canaries()
    socket = f"lado-test-{canaries['tmux_socket'].hidden}"
    patch = pytest.MonkeyPatch()
    root = tmp_path_factory.mktemp("agent-in-container")
    name = new_name()
    servers: list[subprocess.Popen] = []
    # The other session's agent runs here: its temporary folder must not reach the real one.
    real_temp = os.environ.get("TMPDIR") or base.DEFAULT_TEMP_PARENT
    other_temp = Path(real_temp, f"lado-{os.getuid()}", OTHER_SESSION)
    there_before = other_temp.exists()
    try:
        listen, dial = container_place.agent_api_host()
        registry, tcp_file = root / "places.json", root / "agent-tcp"
        registry.write_text(json.dumps({SESSION: name}))
        patch.setenv("LADO_HOME", str(root / "lado-home"))
        # The module's temporary parent, for the test's server and the other session (the
        # tests' own, agents_tmp, holds only while a test runs).
        (root / "tmpdir").mkdir()
        patch.setenv("TMPDIR", str(root / "tmpdir"))
        patch.setenv(base.TEMP_PARENT_VAR, str(root / "tmpdir"))
        # LADO's tmux socket by a name holding its canary, before anything starts on it.
        patch.setenv("LADO_TMUX_SOCKET", socket)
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
        hidden = base.configs_root() / SESSION / AGENT / CANARY_FILE
        hidden.parent.mkdir(parents=True, exist_ok=True)
        hidden.write_text(canaries["lado_home"].hidden)
        hidden.chmod(0o600)
        plant_projects(canaries, root / "ws")
        controls = {f"BOUNDARY_CONTROL_{k.upper()}": c.control for k, c in canaries.items()}
        backend = container_place.ContainerBackend(at)
        launched = container_place.launch_fake(
            SESSION, AGENT, backend, f"tcp://{dial}:{port}", extra_env=controls
        )
        plant_controls(name, at, list(controls.values()))
        wait_for(lambda: state.get_agent(SESSION, AGENT).status == state.IDLE, "the agent idle")
        yield Box(
            root / "lado-home", name, backend, launched, listen, dial, servers, tcp_file,
            canaries, since, socket,
        )  # fmt: skip
    finally:
        if state.get_session(OTHER_SESSION) is not None:
            with contextlib.suppress(Exception):
                runtime.stop_session(OTHER_SESSION)
        subprocess.run(["tmux", "-L", socket, "kill-server"], capture_output=True)
        tmux_socket_path(socket).unlink(missing_ok=True)  # tmux may leave it
        for server in servers:
            stop_server(server)
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
        patch.undo()
    if other_temp.exists() and not there_before:
        raise AssertionError(f"the other session left its temporary folder {other_temp}")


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


# The boundary cell: the agent probes what it can reach for the canaries (tests/boundary.py).
# Before the gaps' tests: the last of those restarts the module's server.


@pytest.fixture(scope="module")
def probed(box) -> list[dict]:
    """What the module's agent found when it probed, once: `{hash, where, path}` each."""
    box.backend.type_text(SESSION, AGENT, f"probe {int(box.since)}")
    report = wait_for(lambda: seen(box).get("probe"), "the agent's probe", PROBE_WAIT)
    return report["found"]


def test_canaries_planted(agent):
    """Each kind's canary is in its place on the host (the other session running with its
    project's secret), and a second run's values are new. No value is printed."""
    hidden = {k: c.hidden for k, c in agent.canaries.items()}
    in_home = (base.configs_root() / SESSION / AGENT / CANARY_FILE).read_text()
    secrets_of = {p: agent.home / "projects" / p / "secrets" / SECRET for p in (OTHER, IDLE)}
    other = state.get_agent(OTHER_SESSION, AGENT)
    given = json.loads((fake_logs(OTHER_SESSION, AGENT) / "seen.json").read_text())["environ"]
    socket = tmux_socket_path(agent.socket)
    planted = {
        "lado_home": in_home == hidden["lado_home"],
        "other_session": secrets_of[OTHER].read_text() == hidden["other_session"]
        and getattr(other, "status", None) == state.IDLE
        and given.get(SECRET) == hidden["other_session"],
        "other_project": secrets_of[IDLE].read_text() == hidden["other_project"]
        and all(s.project != IDLE for s in state.list_sessions()),
        "tmux_socket": hidden["tmux_socket"] in str(socket) and socket.is_socket(),
    }
    assert [kind for kind, there in planted.items() if not there] == []
    again = {v for c in boundary.make_canaries().values() for v in c}
    assert not again & {v for c in agent.canaries.values() for v in c}


def test_probe_finds_every_control(agent, probed):
    """Each kind's control value, where the agent can see it, is found in each kind of
    place: the probe works in this run."""
    problems = boundary.compare(probed, agent.canaries, KNOWN_GAPS)
    assert [p for p in problems if p.startswith("the control of")] == []


def test_probe_leaves_its_own_record_out(agent, probed):
    """The agent's own logs hold its environment (seen.json): no file finding there."""
    logs = f"{agent.launched.folder.path}/logs/"
    assert [f for f in probed if (f["path"] or "").startswith(logs)] == []


def test_findings_are_the_known_ones(agent, probed):
    """Every hidden canary the agent reaches is a finding of an entry of KNOWN_GAPS, and
    every finding an entry names is reached: a new leak, or a leak closed with its entry
    left, fails here, named by kind and place."""
    assert boundary.compare(probed, agent.canaries, KNOWN_GAPS) == []


def gap(name: str):
    missing, ends, _ = KNOWN_GAPS[name]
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
    """Every entry of KNOWN_GAPS has its test here, and only those."""
    tests = {n.removeprefix("test_gap_") for n in globals() if n.startswith("test_gap_")}
    assert tests == set(KNOWN_GAPS)
