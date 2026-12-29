"""The backend contract (tests/backend_contract.py) on the local backend: tmux on the test's
own socket and git in a repository of the test. The same cases run on the tests' container
backend under the marker container (tests/container/test_container_contract.py)."""

from pathlib import Path, PurePosixPath

import backend_contract
import pytest
from agent_helpers import init_repo

from lado import execution, git_workspace, places

# No lado server: the contract needs none (the marker own_server).
pytestmark = [pytest.mark.integration, pytest.mark.own_server]


def _read(handle: places.Handle) -> str:
    path = handle.local_path()
    return path.read_text() if path.exists() else ""


def _write(handle: places.Handle, text: str) -> None:
    handle.local_path().parent.mkdir(parents=True, exist_ok=True)
    handle.local_path().write_text(text)


@pytest.fixture
def contract(tmp_path) -> backend_contract.Contract:
    repo = init_repo(tmp_path / "repo")
    folder = tmp_path / "place"
    folder.mkdir()
    return backend_contract.Contract(
        backend=execution.local(),
        workspace=git_workspace.at(places.local(repo)),
        folder=places.local(folder),
        other=places.Handle(places.Place("elsewhere"), PurePosixPath(str(Path(folder)))),
        read_file=_read,
        write_file=_write,
        popup=True,
    )


@pytest.mark.parametrize("case", backend_contract.CASES, ids=backend_contract.case_id)
def test_contract(contract, case):
    case(contract)
