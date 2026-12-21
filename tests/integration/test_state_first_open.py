"""A new lado.db opened by two processes at once (LAD-423): only the one that holds the
making lock switches it to WAL; another waits for that lock instead of switching it too."""

import fcntl
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

import pytest

from lado import state

pytestmark = pytest.mark.integration

OPEN = "from lado import state\nwith state.connect():\n    pass\n"


def test_a_second_process_waits_for_the_maker_of_a_new_database(tmp_path):
    home = tmp_path / "new-home"  # not the fixture's LADO_HOME, which has a lado.db
    home.mkdir(mode=0o700)
    path = home / "lado.db"
    path.touch(mode=0o600)  # as a maker leaves it before its switch
    held = os.open(home, os.O_RDONLY)  # the maker's lock (state._making)
    fcntl.flock(held, fcntl.LOCK_EX)
    child = subprocess.Popen(
        [sys.executable, "-c", OPEN],
        env={**os.environ, "LADO_HOME": str(home)},
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1)
        waited, size = child.poll() is None, path.stat().st_size
        os.close(held)
        held = None
        _, err = child.communicate(timeout=30)
    finally:
        if held is not None:
            os.close(held)
        if child.poll() is None:
            child.kill()
            child.wait()
    assert waited, err
    assert size == 0
    assert child.returncode == 0, err
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA user_version").fetchone()[0] == state.SCHEMA_VERSION
