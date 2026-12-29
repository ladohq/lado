"""The tests' container place: a second place agents run at, a Docker container of LADO's
image where neither the host's LADO_HOME nor LADO's tmux socket exists. Never shipped: it
shows that the core's seams (lado.execution, lado.git_workspace, the launch bundle) carry a
place that is not this machine (docs/testing.md, "The container backend").

- ContainerPlace: a place with the container's name; its handles are paths in the
  container: the repository /work/repo, a worker's worktree under it, an agent's folder
  /agent/<session>/<agent>.
- ContainerBackend: an ExecutionBackend on a tmux server of its own in the container, on
  /run/agent/tmux.sock (never LADO's socket), started under `env -i`, so nothing of the
  image's environment reaches an agent's window; the terminal by `docker exec -it`; no
  popup (refused by name, as the interface says).
- ContainerGitWorkspace: the local workspace's git, run in the container by LADO's own
  lado.trusted_git of the image (the same commands and overrides), with the place's own
  environment, never the host's (docs/design/agents.md, "LADO's own git").
- install: the session's place chosen by the tests, from a registry file (session ->
  container), in the test's process and in the test's `lado` processes
  (tests/integration/fake_provider.py); nothing is stored.
- launch_fake: the fake agent launched at the place through the seams, in the order the
  runtime launches a supervisor.

Its errors are the neutral ones of lado.errors: ProgramMissing when `docker` cannot run,
ExecutionError with docker's words when a command fails.
"""

import contextlib
import io
import json
import subprocess
import sys
import tarfile
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from lado import execution, git_workspace, interpreter, places, providers, runtime, state, tmux
from lado.errors import ExecutionError, ProgramMissing
from lado.providers import base

REPO = PurePosixPath("/work/repo")
AGENTS = PurePosixPath("/agent")
HOME = "/home/agent"  # the agents' home in the container, theirs
SOCKET = "/run/agent/tmux.sock"  # the container's own tmux server
PYTHON = "/opt/uv/tools/lado/bin/python"  # LADO's own Python in the image
# The fake agent's scripts (fake_provider.py, fake_agent.py), mounted read-only at MOUNTED; a
# launch rendered for a folder of the place names them there (fake_provider.scripts).
TESTS = Path(__file__).parent / "integration"
MOUNTED = PurePosixPath("/lado-tests")
if str(TESTS) not in sys.path:  # the container tests import fake_provider through this module
    sys.path.insert(0, str(TESTS))
# The place's own environment for its tmux and git: the image's PATH, the agents' home.
PATH = "/opt/uv/bin:/usr/local/bin:/usr/bin:/bin"
PLACE_ENV = {"PATH": PATH, "HOME": HOME, "LANG": "C.UTF-8"}
TIMEOUT = 60  # seconds a docker command may take
TERM = "xterm-256color"  # a terminal's, for `tmux attach` under `env -i`


@dataclass(frozen=True)
class ContainerPlace(places.Place):
    """A Docker container of LADO's image, by its name."""

    container: str = ""

    def repo(self) -> places.Handle:
        return places.Handle(self, REPO)

    def worktree(self, session: str, worker: str) -> places.Handle:
        return self.repo() / f".lado/worktrees/{session}/{worker}"

    def agent_folder(self, session: str, agent: str) -> places.Handle:
        return places.Handle(self, AGENTS / session / agent)


def place(container: str) -> ContainerPlace:
    return ContainerPlace("container", container)


def docker(*args: str, input: bytes | str | None = None, timeout: float = TIMEOUT):
    """`docker <args>`: its result; ProgramMissing when docker cannot run, ExecutionError
    with docker's words when it fails."""
    try:
        done = subprocess.run(
            ["docker", *args],
            input=input,
            capture_output=True,
            text=not isinstance(input, bytes),
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise ProgramMissing(f"docker is not installed or not on PATH: {error}") from None
    except subprocess.TimeoutExpired:
        raise ExecutionError(f"docker {args[0]} timed out after {timeout} s") from None
    if done.returncode != 0:
        said = done.stderr if isinstance(done.stderr, str) else done.stderr.decode()
        raise ExecutionError(f"docker {args[0]} failed: {said.strip()}")
    return done


def _env(extra: Mapping[str, str] = {}) -> list[str]:
    """`env -i` with the place's environment: nothing of the image's or the host's."""
    return ["env", "-i", *(f"{k}={v}" for k, v in {**PLACE_ENV, **extra}.items())]


def make_container(container: str, image: str, uid: int, gid: int) -> None:
    """The place's container, running: LADO's image as the host's user, its entrypoint a
    process that waits (under docker's init), the fake agent's scripts read-only at
    MOUNTED, the agents' folders theirs. No folder of the host's LADO_HOME or temporary
    folder is mounted: the agents reach the server over TCP."""
    docker(
        "run", "-d", "--init", "--name", container, "--user", f"{uid}:{gid}",
        "-e", "LADO_TELEMETRY=0", "-e", "LADO_NO_UPDATE_CHECK=1",
        "-v", f"{TESTS}:{MOUNTED}:ro",
        "--entrypoint", "sleep", image, "infinity",
    )  # fmt: skip
    folders = " ".join([str(REPO.parent), str(AGENTS), HOME, str(PurePosixPath(SOCKET).parent)])
    docker(
        "exec", "-u", "0", container, "sh", "-c",
        f"mkdir -p {folders} && chown {uid}:{gid} {folders} && chmod 700 /run/agent",
    )  # fmt: skip


def copy_in(container: str, source: Path, target: places.Handle) -> None:
    """The files of the host's folder `source` (links as links, modes kept) into the folder
    `target` of the container, made, all of them the container's user's."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        tar.add(source, arcname=".")
    folder = str(target.path)
    docker(
        "exec", "-i", container, "sh", "-c", 'mkdir -p "$1" && tar -C "$1" -xf -', "-", folder,
        input=data.getvalue(),
    )  # fmt: skip


def put_file(container: str, target: places.Handle, data: bytes, mode: int) -> None:
    """One file at `target` in the container, of `mode`, the container's user's; its
    contents go through stdin, never a command line, nor a file of the host."""
    info = tarfile.TarInfo(target.path.name)
    info.size, info.mode = len(data), mode
    data_tar = io.BytesIO()
    with tarfile.open(fileobj=data_tar, mode="w") as tar:
        tar.addfile(info, io.BytesIO(data))
    docker(
        "exec", "-i", container, "sh", "-c", 'mkdir -p "$1" && tar -C "$1" -xf -', "-",
        str(target.path.parent), input=data_tar.getvalue(),
    )  # fmt: skip


def exists(container: str, path: str) -> bool:
    return (
        subprocess.run(
            ["docker", "exec", container, "test", "-e", path], capture_output=True, check=False
        ).returncode
        == 0
    )


def _said(error: Exception, *words: str) -> bool:
    """Whether `error`'s text holds one of `words`, in any case: Docker 29 writes "no such
    object" where Docker 27 wrote "No such object"."""
    text = str(error).lower()
    return any(w in text for w in words)


class ContainerBackend(execution.ExecutionBackend):
    """A session's agents in tmux in the place's container (module docstring). Its session
    ends with its container (`kill_session`)."""

    socket = None

    def __init__(self, at: ContainerPlace):
        self.place = at
        self.container = at.container

    def __repr__(self) -> str:
        return f"ContainerBackend({self.container!r})"

    def _tmux(self, *args: str, input: str | None = None) -> str:
        return self._chain(list(args), input=input)

    def _chain(self, *commands: list[str], input: str | None = None) -> str:
        """Several tmux commands in one call, as tmux.run_chain: an argument ending in ";"
        escaped, the commands apart by ";"."""
        args: list[str] = []
        for command in commands:
            quoted = [a[:-1] + "\\;" if a.endswith(";") else a for a in command]
            args += [*([";"] if args else []), *quoted]
        stdin = ["-i"] if input is not None else []
        return docker(
            "exec", *stdin, self.container, *_env(), "tmux", "-S", SOCKET, *args, input=input
        ).stdout

    def start_host(self, session, agent, cwd, command):
        folder = str(places.served("start_host", cwd, self.place).path)
        made = ["new-session", "-d", "-s", session, "-n", agent, "-c", folder, *command]
        # new-session first: it starts the container's tmux server (no server runs before).
        self._chain(made, tmux.EXIT_EMPTY, tmux.NO_RENAME)
        return []

    def launch(self, session, agent, cwd, command):
        folder = str(places.served("launch", cwd, self.place).path)
        made = ["new-window", "-d", "-t", f"={session}:", "-n", agent, "-c", folder, *command]
        self._chain(made, tmux.NO_RENAME)

    def _running(self) -> bool:
        try:
            found = docker("inspect", "-f", "{{.State.Running}}", self.container)
        except ExecutionError as error:
            if _said(error, "no such object", "no such container"):
                return False
            raise
        return found.stdout.strip() == "true"

    def alive(self, session):
        if not self._running():
            return False
        try:
            self._tmux("has-session", "-t", f"={session}")
        except ExecutionError:
            return False
        return True

    def agents(self, session):
        return self._tmux("list-windows", "-t", f"={session}", "-F", "#{window_name}").splitlines()

    def kill(self, session, agent):
        try:
            names = self.agents(session)
        except ExecutionError:
            return  # its session is gone, and the window with it
        if agent in names:
            self._tmux("kill-window", "-t", f"={session}:={agent}")

    def kill_session(self, session):
        docker("rm", "-f", self.container)

    def type_text(self, session, agent, text):
        if text.endswith("\\"):
            text += " "  # as tmux.send_text: a backslash before Enter is no line break
        target = f"={session}:={agent}"
        if self._tmux("display-message", "-p", "-t", target, "#{pane_in_mode}").strip() == "1":
            self._tmux("send-keys", "-t", target, "-X", "cancel")
        buffer = f"lado-{uuid.uuid4().hex[:8]}"
        self._tmux("load-buffer", "-b", buffer, "-", input=text)
        self._tmux("paste-buffer", "-p", "-d", "-b", buffer, "-t", target)
        time.sleep(0.05)
        self._tmux("send-keys", "-t", target, "Enter")

    def _attach(self, *args: str) -> list[str]:
        return [
            "docker", "exec", "-it", self.container, *_env({"TERM": TERM}),
            "tmux", "-S", SOCKET, "attach-session", *args,
        ]  # fmt: skip

    def open_terminal(self, session, agent, labels, options, ignore_size):
        viewer = f"lado-view-{uuid.uuid4().hex[:8]}"
        made = ["new-session", "-d", "-s", viewer, "-P", "-F", "#{window_id}", "cat"]
        labelled = (["set-option", "-t", f"={viewer}:", k, v] for k, v in labels.items())
        own = self._chain(made, *labelled).strip()
        try:
            self._chain(
                ["link-window", "-s", f"={session}:={agent}", "-t", f"={viewer}:"],
                ["kill-window", "-t", own],
                *tmux.VIEWER_BINDINGS,
                *(
                    ["set-option", "-t", f"={viewer}:", k, v]
                    for k, v in {**options, "key-table": tmux.VIEWER_TABLE}.items()
                ),
            )
            size = self.terminal_size(viewer)
        except BaseException:
            self.close_terminal(viewer)
            raise
        flags = ["-f", "ignore-size"] if ignore_size else []
        return execution.Viewer(viewer, self._attach(*flags, "-t", f"={viewer}"), size)

    def terminal_size(self, viewer):
        size = self._tmux(
            "display-message", "-p", "-t", f"={viewer}:", "#{window_width} #{window_height}"
        )
        cols, rows = size.split()
        return int(cols), int(rows)

    def close_terminal(self, viewer):
        with contextlib.suppress(ExecutionError):
            self._tmux("kill-session", "-t", f"={viewer}")

    def close_viewers(self, labels, home, session):
        form = "\t".join(["#{session_name}", *(f"#{{{label}}}" for label in labels)])
        try:
            listed = self._tmux("list-sessions", "-F", form)
        except ExecutionError as error:
            if _said(error, "no server running", "error connecting"):
                return []
            raise
        closed = []
        for line in listed.splitlines():
            name, viewer, of_home, of_session = line.split("\t")
            if viewer == "1" and of_home == home and session in (None, of_session):
                self.close_terminal(name)
                closed.append(name)
        return closed

    def attach_command(self, session):
        return self._attach("-t", f"={session}")


# The workspace's git in the container: LADO's own trusted_git of the image runs it there,
# with the place's environment, never the one the workspace was given.
_GIT = """
import contextlib, fcntl, hashlib, json, os, sys
from lado import trusted_git
call = json.load(sys.stdin)
env = call["env"]

@contextlib.contextmanager
def locked(folder):
    common = trusted_git.run(folder, "rev-parse", "--git-common-dir", env=env).stdout.strip()
    name = hashlib.sha256(os.path.realpath(os.path.join(folder, common)).encode()).hexdigest()
    os.makedirs("/run/agent/locks", exist_ok=True)
    with open("/run/agent/locks/" + name, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield

if call["op"] == "is_dir":
    print(json.dumps({"value": os.path.isdir(call["path"])}))
    sys.exit()
with locked(call["folder"]) if call.get("locked") else contextlib.nullcontext():
    if call["op"] == "add_worktree":
        done = trusted_git.add_worktree(call["folder"], *call["args"], env=env)
    else:
        done = trusted_git.run(call["folder"], *call["args"], env=env, timeout=call["timeout"])
print(json.dumps({"returncode": done.returncode, "stdout": done.stdout, "stderr": done.stderr}))
"""


class _PlaceFile:
    """A file of the container place, with the few pathlib.Path methods the local
    workspace's info/exclude edits use (exists, read_text, write_text, parent.mkdir)."""

    def __init__(self, handle: places.Handle):
        self.handle = handle
        self.parent = self  # its parent is made by write_text: mkdir has nothing to do

    def mkdir(self, parents: bool = False, exist_ok: bool = False) -> None:
        pass

    def exists(self) -> bool:
        return exists(self.handle.place.container, str(self.handle.path))

    def read_text(self) -> str:
        return docker("exec", self.handle.place.container, "cat", str(self.handle.path)).stdout

    def write_text(self, text: str) -> None:
        put_file(self.handle.place.container, self.handle, text.encode(), 0o644)


class ContainerGitWorkspace(git_workspace.LocalGitWorkspace):
    """The local workspace's verbs at a container place (module docstring). The verbs that
    open the folder outside git act in the container (whether a worktree is there; the
    worktree lock, the info/exclude file: files of the container)."""

    def _here(self, verb: str, handle: places.Handle) -> str:
        return str(places.served(verb, handle, self.root.place).path)

    def handle(self, reported):
        return places.Handle(self.root.place, PurePosixPath(reported))

    def _call(self, op: str, **call) -> dict:
        request = json.dumps({"op": op, "env": call.pop("env", PLACE_ENV), **call})
        container = self.root.place.container
        done = docker(
            "exec", "-i", container, *_env(), PYTHON, "-I", "-c", _GIT, input=request,
            timeout=self.timeout or TIMEOUT,
        )  # fmt: skip
        return json.loads(done.stdout)

    def _git(self, *args: str, folder: str | None = None, english: bool = False, **more):
        env = {**PLACE_ENV, "LC_ALL": "C"} if english else PLACE_ENV
        call = {"folder": folder or self.folder, "args": list(args), "timeout": self.timeout}
        done = self._call(more.pop("op", "run"), env=env, **call, **more)
        return subprocess.CompletedProcess(args, done["returncode"], done["stdout"], done["stderr"])

    def _run(self, *args: str, folder: str | None = None) -> subprocess.CompletedProcess:
        return self._git(*args, folder=folder)

    def _in_english(self, *args: str) -> subprocess.CompletedProcess:
        return self._git(*args, english=True)

    def _is_dir(self, folder: str) -> bool:
        return self._call("is_dir", path=folder)["value"]

    def add_worktree(self, path, start, new_branch=None):
        folder = self._here("add_worktree", path)
        args = (folder, start, new_branch)
        result = self._git(*args, op="add_worktree", locked=True)
        git_workspace._result(result, ("worktree", "add", folder))

    def _worktree(self, *args: str, locked: bool = True) -> str:
        return git_workspace._result(self._git("worktree", *args, locked=locked), args)

    def gone(self, worktree, branch):
        missing = [] if self._is_dir(self._here("gone", worktree)) else [git_workspace.WORKTREE]
        if not self.has_branch(branch):
            missing.append(git_workspace.BRANCH)
        return missing

    def leftover(self, branch):
        path = next((e.path for e in self.worktrees() if e.branch == branch), None)
        there = path is not None and self._is_dir(path)
        ahead = self._out("rev-list", "--count", f"HEAD..{branch}")
        holds = ahead != "0" or (there and self.has_changes(self.handle(path), "--ignored"))
        return git_workspace.Leftover(branch, path, there, holds)

    def _exclude_file(self):
        """The common folder's info/exclude, a file of the container: the local
        exclude_worktrees and include_worktrees edit it as they edit one here."""
        common = PurePosixPath(self.folder, self._out("rev-parse", "--git-common-dir"))
        return _PlaceFile(places.Handle(self.root.place, common / "info" / "exclude"))

    def rev_parse_path(self, *args):
        done = self._run("rev-parse", "--path-format=absolute", *args)
        return git_workspace.ReportedPath(done.stdout.strip()) if done.returncode == 0 else None


def install(registry: Path, setattr=setattr) -> None:
    """The place of each session the registry file names (JSON: session -> container) is
    that container, for places.of, execution.for_session and git_workspace.for_session of
    this process; every other session keeps the local ones. The file is read at each call,
    so a test names a session after install. `setattr`: monkeypatch.setattr in a test."""
    of, for_session, workspace_for = places.of, execution.for_session, git_workspace.for_session

    def container(name: str | None) -> str | None:
        try:
            return json.loads(registry.read_text()).get(name) if name else None
        except FileNotFoundError:
            return None

    def place_of(sess):
        found = container(sess.name if sess is not None else None)
        return place(found) if found else of(sess)

    def backend_for(session):
        found = container(session if isinstance(session, str) else session.name)
        return ContainerBackend(place(found)) if found else for_session(session)

    def workspace_of(sess):
        found = container(sess.name)
        if not found:
            return workspace_for(sess)
        return ContainerGitWorkspace(places.Handle(place(found), PurePosixPath(sess.repo)))

    setattr(places, "of", place_of)
    setattr(execution, "for_session", backend_for)
    setattr(git_workspace, "for_session", workspace_of)


@dataclass(frozen=True)
class Launched:
    agent: state.Agent
    folder: places.Handle
    address: str  # the Agent API's address the agent was given


def launch_fake(
    session: str,
    name: str,
    backend: ContainerBackend,
    address: str,
    provider: str = "fake-paste",
    skills: dict[str, Path] | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> Launched:
    """The fake agent `name`, the supervisor of `session`, launched at the backend's place
    through the seams in the order lado.runtime._start_session launches one (it mirrors:
    state.add_session, runtime._add_agent, providers.base.mcp_server and Provider.render as
    in providers.base.prepare, runtime._launch_env and runtime._before_window's materialize,
    agent_env.command, ExecutionBackend.start_host, state.window_opened). Its
    LADO_AGENT_API_ADDRESS is `address` (the test server's TCP listener); what the runtime
    writes on this machine for a launch stays out (tests/container/test_agent_in_container.py,
    tests/boundary.py, KNOWN_GAPS). `extra_env`: more variables of its launch environment
    (the boundary cell's controls), in its env.json like the rest. The container runs
    already (make_container), the repository in it."""
    at = backend.place
    sess = state.Session(session, str(REPO), None, provider)
    state.add_session(sess)
    agent = state.Agent(session, name, "lead", str(REPO), None, None, state.STARTING, provider)
    runtime._add_agent(agent, "test")
    cli = providers.get(provider)
    folder = at.agent_folder(session, name)
    lado = base.mcp_server(agent, base.LADO)
    lado = base.McpServer(lado.command, {**lado.env, "LADO_AGENT_API_ADDRESS": address})
    spec = base.AgentSpec(prompt="the fake agent at a container place", skills=skills or {})
    spec.mcp["lado"] = lado
    bundle = cli.render(agent, sess, spec, folder)
    env = {
        **base.agent_env(agent),
        "LADO_AGENT_API_ADDRESS": address,
        "PATH": PATH,
        "HOME": HOME,
        "TMPDIR": "/tmp",
        **bundle.launch.env,
        **(extra_env or {}),
    }
    launch, _ = cli.materialize(bundle, folder, at.repo(), env)
    file = folder / "env.json"
    put_file(at.container, file, json.dumps(env).encode(), 0o600)
    command = interpreter.run_module("lado.agent_env", str(file.path), *launch.argv, python=PYTHON)
    backend.start_host(session, name, at.repo(), command)
    state.window_opened(session, name)
    return Launched(state.get_agent(session, name), folder, address)


def agent_api_host() -> tuple[str, str]:
    """(the host the test's server listens on, the host the agent dials): on Docker Desktop
    the host's loopback, reached as host.docker.internal; on native Linux the default
    bridge's gateway, read from Docker. ExecutionError naming why when Docker says neither:
    never another address."""
    system = docker("info", "--format", "{{.OperatingSystem}}").stdout.strip()
    if system == "Docker Desktop":
        return "127.0.0.1", "host.docker.internal"
    found = docker(
        "network", "inspect", "bridge", "--format", "{{range .IPAM.Config}}{{.Gateway}} {{end}}"
    ).stdout.split()
    gateways = [g for g in found if "." in g]  # IPv4
    if not gateways:
        raise ExecutionError(
            f"the default bridge network of Docker ({system}) names no IPv4 gateway: the "
            "agent in the container has no address of the host to reach the server at"
        )
    return gateways[0], gateways[0]
