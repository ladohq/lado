"""Container tests: LADO's image (docker/Dockerfile) with real Docker and no model. They drive
the `docker` CLI from the host against an image built already (`make docker`;
`LADO_TEST_IMAGE`, else lado:local) and skip when Docker does not run or the image is
missing; CI's cell (scripts/smoke_ci.py container) makes a skip red.

Each test's containers, volumes, compose projects and image tags are named with this run's
prefix (container_helpers.PREFIX) and removed after it, also when it fails or the run gets
SIGTERM or SIGHUP; the session's teardown fails when one is left. What a run killed outright
left, the next run's start removes (container_runs). A test that fails in its setup or its
call keeps each container it started (`docker logs` and LADO's logs) in real_clis.EVIDENCE,
as a failed smoke test does: a container is registered on the test before anything can
fail and removed by a finalizer, which runs after the failure's report.
"""

import json
import os
import re
import shutil
import subprocess
import time

import agent_helpers
import boundary
import container_runs
import pytest
import real_clis
from container_helpers import (
    IMAGE,
    PREFIX,
    ROOT,
    Container,
    docker,
    free_port,
    health,
    new_name,
    remove_container,
    run_container,
    seed_home,
)

from lado import state


@pytest.fixture(scope="session", autouse=True)
def image() -> str:
    """The image under test, for the whole run: the run's lock of its prefix taken before
    its first object, what dead runs left reaped, SIGTERM and SIGHUP made Ctrl-C
    (container_runs); at the end, the run fails when anything of its prefix is left, and
    keeps its lock file so the next run reaps it."""
    if shutil.which("docker") is None or docker("info", check=False).returncode != 0:
        pytest.skip("docker does not run")
    if docker("image", "inspect", IMAGE, check=False).returncode != 0:
        pytest.skip(f"no image {IMAGE}: run make docker")
    lock = container_runs.RunLock(PREFIX)
    saved = container_runs.trap_signals()
    try:
        container_runs.reap(docker, PREFIX)
        yield IMAGE
    finally:
        container_runs.restore_signals(saved)
    left = container_runs.left(docker, PREFIX)
    assert left == {}, f"left behind: {left}"
    lock.free()


def keep(item, started: Container) -> None:
    """Keep `started`'s logs when `item` fails (pytest_runtest_makereport)."""
    item.__dict__.setdefault("lado_containers", []).append(started)


@pytest.fixture
def start(request, projects_volume):
    """Start the image as one `docker run` does: `start(port, *args, home=None)`, the server
    on the host's `port` by `args`, its home volume `home` (by default one of its own, a
    name of this run's prefix for another container of the test to take); the container
    and the volume removed after the test. It takes `projects_volume` so that fixture's
    teardown, which removes the volumes a container mounts, runs after this one's."""

    def start(port: int, *args: str, home: str | None = None, command=()) -> Container:
        started = Container(new_name(), port)
        keep(request.node, started)
        request.addfinalizer(lambda: remove_container(started.name, home))
        run_container(started.name, *args, home=home, command=command)
        return started

    return start


@pytest.fixture
def projects_volume(request):
    """`projects_volume(uid, gid, mode="755")`: a named volume whose root belongs to
    `uid:gid` with `mode`, as a Linux host's workspace of that user looks in the
    container; removed after the test. Its path in a container is the test's choice."""

    def make(uid: int, gid: int, mode: str = "755") -> str:
        name = f"{new_name()}-proj"
        request.addfinalizer(lambda: docker("volume", "rm", "-f", name, check=False))
        docker(
            "run", "--rm", "-u", "0", "--entrypoint", "sh", "-v", f"{name}:/p", IMAGE,
            "-c", f"chown {uid}:{gid} /p && chmod {mode} /p",
        )  # fmt: skip
        return name

    return make


@pytest.fixture
def old_home(request, tmp_path, monkeypatch):
    """`old_home(volume=None, broken=False, running=False)`: a home volume (by default a new
    name of this run's prefix) whose lado.db has the schema before this LADO's and a
    session "old", stopped unless `running` (then as a container killed while it ran left
    it), made on the host by this checkout's own lado.state, as the image's LADO is; with
    `broken` the schema's number is set back to the step that adds gates.answer_note, with
    that column there, so the migration fails at that step (the later ones would not all
    fail: one makes a table only if it is missing). Its schema before, and the volume,
    removed after the test."""

    def make(
        volume: str | None = None, broken: bool = False, running: bool = False
    ) -> tuple[str, int]:
        volume = volume or f"{new_name()}-home"
        request.addfinalizer(lambda: docker("volume", "rm", "-f", volume, check=False))
        monkeypatch.setenv("LADO_HOME", str(tmp_path / f"host-{volume}"))
        state.add_session(state.Session("old", "/home/lado/repo", None, "claude"))
        if not running:
            state.stop_session("old")
        before = state.SCHEMA_VERSION - 1
        if broken:
            before = next(
                step
                for step, statements in state.MIGRATIONS.items()
                if statements == [state.GATES_ANSWER_NOTE]
            )
            with state.connect() as db:
                db.execute(f"PRAGMA user_version = {before}")
        else:
            agent_helpers.previous_schema()
        seed_home(volume, agent_helpers.database())
        monkeypatch.delenv("LADO_HOME")
        return volume, before

    return make


@pytest.fixture
def container(start):
    """The image on a free port other than 8765, its server answering."""
    port = free_port()
    started = start(port, "-e", f"LADO_PORT={port}", "-p", f"127.0.0.1:{port}:{port}")
    health(port)
    return started


# A compose project's own settings for a test: no statistics, no look at PyPI.
QUIET_OVERRIDE = """services:
  lado:
    environment:
      LADO_TELEMETRY: "0"
      LADO_NO_UPDATE_CHECK: "1"
"""


class Compose:
    """A compose project of docker/compose.yaml; `run(*args)` is its `docker compose`."""

    def __init__(self, project: str, port: int, override, env: dict):
        self.project, self.port, self.env = project, port, env
        self.files = ["-f", str(ROOT / "docker" / "compose.yaml"), "-f", str(override)]

    def run(self, *args: str, check: bool = True):
        return docker(
            "compose", *self.files, "-p", self.project, *args,
            check=check, env=self.env, timeout=180,
        )  # fmt: skip


@pytest.fixture
def compose(request, tmp_path) -> Compose:
    """A compose project on a free LADO_PORT, its workspace a temporary one, with no
    LADO_SECRETS (compose's default, no secrets); taken down after the test, its
    container's logs kept when the test fails."""
    override = tmp_path / "quiet.yaml"
    override.write_text(QUIET_OVERRIDE)
    port = free_port()
    env = {
        **os.environ,
        "LADO_IMAGE": IMAGE,
        # Compose v2 (GitHub's runners) asks for LADO_VERSION also when LADO_IMAGE wins.
        "LADO_VERSION": "test",
        "LADO_PORT": str(port),
        "LADO_WORKSPACE": str(tmp_path),
    }
    env.pop("LADO_SECRETS", None)
    env.pop("LADO_PROJECTS", None)  # the name before LADO_WORKSPACE, which a shell may hold
    project = Compose(new_name(), port, override, env)
    # Compose names the service's one container <project>-lado-1.
    keep(request.node, Container(f"{project.project}-lado-1", port))

    def down():
        project.run("down", "-v", check=False)
        # A home volume a test made before `up` (old_home): compose removes only its own.
        docker("volume", "rm", "-f", f"{project.project}_home", check=False)

    request.addfinalizer(down)
    return project


# What the human's shell would not set: the folder's .env decides each of them.
FROM_ENV = (
    "COMPOSE_PROJECT_NAME",
    "COMPOSE_FILE",
    "LADO_IMAGE",
    "LADO_VERSION",
    "LADO_PORT",
    "LADO_SECRETS",
    "LADO_WORKSPACE",
    "LADO_PROJECTS",
)


class Folder:
    """A compose project as a human keeps one: a folder with compose.yaml, the tests' quiet
    settings as compose.override.yaml (compose reads it beside the file) and an .env; each
    command runs there with no -f and no -p."""

    def __init__(self, path, settings: dict):
        self.path, self.settings = path, settings
        self.project, self.port = settings["COMPOSE_PROJECT_NAME"], int(settings["LADO_PORT"])
        path.mkdir()
        shutil.copy(ROOT / "docker" / "compose.yaml", path / "compose.yaml")
        (path / "compose.override.yaml").write_text(QUIET_OVERRIDE)
        self.write_env()

    def write_env(self) -> None:
        text = "".join(f"{k}={v}\n" for k, v in self.settings.items())
        (self.path / ".env").write_text(text)

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k not in FROM_ENV}
        return docker("compose", *args, check=check, cwd=self.path, env=env, timeout=180)

    def inspect(self) -> dict:
        found = docker("inspect", f"{self.project}-lado-1").stdout
        return json.loads(found)[0]


@pytest.fixture
def folder(request, tmp_path):
    """`folder(name, **settings)`: a compose project in `tmp_path/name` on a free port, the
    image under test by a tag of this run's prefix, `settings` added to its .env; taken
    down after the test with its home volume and its tags, its container's logs kept when
    the test fails."""

    def make(name: str, **settings: str) -> Folder:
        project = new_name()
        tag = f"{project}:one"
        docker("tag", IMAGE, tag)
        projects = tmp_path / f"{name}-projects"
        projects.mkdir()
        made = Folder(
            tmp_path / name,
            {
                "COMPOSE_PROJECT_NAME": project,
                "LADO_PORT": str(free_port()),
                "LADO_IMAGE": tag,
                "LADO_VERSION": "test",  # asked for by Compose v2 also beside LADO_IMAGE
                "LADO_WORKSPACE": str(projects),
                **settings,
            },
        )
        keep(request.node, Container(f"{project}-lado-1", made.port))

        def down():
            made.run("down", "-v", check=False)
            docker("volume", "rm", "-f", f"{project}_home", check=False)
            for own in (tag, f"{project}:two"):
                docker("image", "rm", own, check=False)  # the tag only: IMAGE keeps it

        request.addfinalizer(down)
        return made

    return make


class Installed:
    """A LADO of docker/install.sh in `folder`, the script run by `run(*args)` as the
    human runs it, with a home of its own (`home`: no git identity, the workspace
    ~/workspace made there) and Docker's own config."""

    def __init__(self, folder, home):
        self.folder, self.home = folder, home
        self.output = ""

    def run(self, *args: str) -> subprocess.CompletedProcess:
        # The shell's LADO_* and COMPOSE_* stay: the script keeps them from its compose.
        env = {**os.environ, "HOME": str(self.home)}
        env["DOCKER_CONFIG"] = os.environ.get("DOCKER_CONFIG", os.path.expanduser("~/.docker"))
        return subprocess.run(
            ["sh", str(ROOT / "docker" / "install.sh"), "--yes", "--no-open", *args],
            capture_output=True, text=True, env=env, cwd=self.home,
            stdin=subprocess.DEVNULL, start_new_session=True, timeout=420,
        )  # fmt: skip

    def env(self) -> dict[str, str]:
        lines = (self.folder / ".env").read_text().splitlines()
        return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


@pytest.fixture
def installed(request, tmp_path) -> Installed:
    """A folder for install.sh named with this run's prefix, so its compose project
    (lado-<folder>) and home volume are this run's; the tests' quiet settings as
    compose.override.yaml, which compose reads beside the installer's compose.yaml. Taken
    down after the test with its home volume, its container's logs kept when it fails."""
    folder = tmp_path / f"{PREFIX}install"
    folder.mkdir()
    (folder / "compose.override.yaml").write_text(QUIET_OVERRIDE)
    home = tmp_path / "home"
    home.mkdir()
    project = f"lado-{folder.name}"
    keep(request.node, Container(f"{project}-lado-1", 0))

    def down():
        env = {k: v for k, v in os.environ.items() if k not in FROM_ENV}
        docker("compose", "down", "-v", check=False, cwd=folder, env=env, timeout=180)
        docker("volume", "rm", "-f", f"{project}_home", check=False)

    request.addfinalizer(down)
    return Installed(folder, home)


# What a failed test keeps of each container it started, besides `docker logs`.
EVIDENCE = [
    ("lado-ls.txt", "lado ls 2>&1"),
    ("lado-log.txt", "lado log smoke 2>&1"),
    ("hooks.log", "cat ~/.lado/hooks.log 2>&1"),
    ("loop.log", "cat ~/.lado/loop.log 2>&1"),
    ("server.log", "cat ~/.lado/server.log 2>&1"),
    ("endpoint.jsonl", "cat /tmp/endpoint.jsonl 2>&1"),
]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """A test's report: its evidence kept when it failed (keep_evidence); a boundary test's
    with `<canary>` for any value of the canaries' shape (hide_canaries)."""
    outcome = yield
    report = outcome.get_result()
    keep_evidence(item, report)
    if item.get_closest_marker("boundary") is not None:
        hide_canaries(report)


def hide_canaries(report: pytest.TestReport) -> None:
    """The failure (its arguments and assertions too) and the sections of `report` with
    `<canary>` for each value of the canaries' shape (tests/boundary.py): a canary stands for
    a secret, so its value reaches no log."""
    if report.longrepr is not None and boundary.SHAPE.search(str(report.longrepr)):
        report.longrepr = boundary.SHAPE.sub("<canary>", str(report.longrepr))
    report.sections = [
        (title, boundary.SHAPE.sub("<canary>", text)) for title, text in report.sections
    ]


def keep_evidence(item: pytest.Item, report: pytest.TestReport) -> None:
    """A test that failed in its setup or call: each container it started, before its
    finalizer removes it, into a folder of real_clis.EVIDENCE named in the report."""
    started = item.__dict__.get("lado_containers", [])
    if report.when == "teardown" or not report.failed or not started:
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = real_clis.EVIDENCE / f"{stamp}-{re.sub(r'[^A-Za-z0-9_.-]', '_', item.name)}"
    try:
        for one in started:
            kept = folder / one.name
            kept.mkdir(parents=True, exist_ok=True)
            (kept / "docker-logs.txt").write_text(one.logs())
            for name, script in EVIDENCE:
                done = one.sh(script, check=False)
                (kept / name).write_text(done.stdout + done.stderr)
        where = f"kept in {folder}"
    except Exception as exc:  # the test's own failure must still be reported
        where = f"could not keep it in {folder}: {exc!r}"
    report.sections.append(("LADO evidence", where))
