"""The backend contract (tests/backend_contract.py) on the tests' container backend: tmux and
git in a container of LADO's image (tests/container_place.py). The same cases run on the
local backend under the marker integration (tests/integration/test_backend_contract.py)."""

import os
import subprocess
from pathlib import PurePosixPath

import backend_contract
import container_place
import pytest
from agent_helpers import init_repo
from container_helpers import IMAGE, new_name

from lado import execution, git_workspace, places
from lado.errors import ExecutionError, ProgramMissing

pytestmark = pytest.mark.container


@pytest.fixture
def at(request, tmp_path) -> container_place.ContainerPlace:
    """A container of the image as the tests' place, the test's repository copied in;
    removed after the test (registered before anything can fail)."""
    name = new_name()
    request.addfinalizer(
        lambda: subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
    )
    container_place.make_container(name, IMAGE, os.getuid(), os.getgid())
    found = container_place.place(name)
    container_place.copy_in(name, init_repo(tmp_path / "repo"), found.repo())
    return found


def _read(at: container_place.ContainerPlace):
    def read(handle: places.Handle) -> str:
        done = subprocess.run(
            ["docker", "exec", at.container, "cat", str(handle.path)],
            capture_output=True,
            text=True,
            check=False,
        )
        return done.stdout if done.returncode == 0 else ""

    return read


def _write(at: container_place.ContainerPlace):
    def write(handle: places.Handle, text: str) -> None:
        container_place.put_file(at.container, handle, text.encode(), 0o644)

    return write


@pytest.fixture
def contract(at) -> backend_contract.Contract:
    return backend_contract.Contract(
        backend=container_place.ContainerBackend(at),
        workspace=container_place.ContainerGitWorkspace(at.repo()),
        folder=places.Handle(at, container_place.AGENTS),
        other=places.local("/tmp"),
        read_file=_read(at),
        write_file=_write(at),
        popup=False,
    )


@pytest.mark.parametrize("case", backend_contract.CASES, ids=backend_contract.case_id)
def test_contract(contract, case):
    case(contract)


def test_container_errors_are_neutral(at, monkeypatch):
    """A docker command that fails is an ExecutionError with docker's words, never tmux's;
    docker that cannot run at all is ProgramMissing."""
    gone = container_place.ContainerBackend(container_place.place(f"{at.container}-none"))
    with pytest.raises(ExecutionError, match="(?i)no such container") as failed:
        gone.agents("s")
    assert type(failed.value) is ExecutionError
    assert not gone.alive("s")
    with monkeypatch.context() as patch, pytest.raises(ProgramMissing, match="docker"):
        patch.setenv("PATH", "/nonexistent")
        container_place.ContainerBackend(at).agents("s")


def test_git_runs_with_the_place_environment(at, tmp_path):
    """The workspace's git at the container place runs on the place's own environment: a
    variable of the host given to the workspace never reaches it (here a config key that
    git would read from the environment, which the local workspace passes on)."""
    canary = {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "lado.canary",
        "GIT_CONFIG_VALUE_0": "from-the-host",
    }
    here = git_workspace.at(places.local(init_repo(tmp_path / "here")), {**os.environ, **canary})
    assert here.config_value("lado.canary") == "from-the-host"  # the canary works
    workspace = container_place.ContainerGitWorkspace(at.repo(), env=canary)
    assert workspace.config_value("lado.canary") is None
    assert workspace.config_value("user.name") == "LADO test"  # the repository's own config


def test_the_place_and_its_handles(at):
    assert at.repo().path == PurePosixPath("/work/repo")
    assert at.agent_folder("s", "a").path == PurePosixPath("/agent/s/a")
    assert at.worktree("s", "w").path == PurePosixPath("/work/repo/.lado/worktrees/s/w")
    assert at != places.LOCAL
    with pytest.raises(places.ForeignPlace):
        at.repo().local_path()
    backend = container_place.ContainerBackend(at)
    assert backend.socket is None and backend.place == at
    assert isinstance(backend, execution.ExecutionBackend)
