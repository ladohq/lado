"""Every lock file LADO makes in LADO_HOME is 600 whatever the umask (state.open_lock)."""

import contextlib
import os
import stat

import pytest

from lado import git_servers, loop, self_update, state, telemetry
from lado.providers import claude
from lado.server import run as server_run


def _server():
    with contextlib.closing(server_run.take_lock()):
        pass


def _loop():
    with contextlib.closing(loop.take_lock("s")):
        pass


def _update():
    with contextlib.closing(self_update.take_lock()):
        pass


def _git_servers():
    with git_servers.locked():
        pass


def _claude():
    with claude._config_lock():
        pass


SITES = {
    "server.lock": _server,
    "loop/s.lock": _loop,
    "update.lock": _update,
    git_servers.LOCK: _git_servers,
    "claude-config.lock": _claude,
    "telemetry/send.lock": telemetry.send,
}


@pytest.fixture
def umask_022():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


@pytest.mark.parametrize("name", SITES)
def test_a_lock_file_is_made_600(lado_home, umask_022, name):
    SITES[name]()
    assert stat.S_IMODE((state.home() / name).stat().st_mode) == 0o600
