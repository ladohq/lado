"""lado.state.kept_connection: one connection for a thread's calls, with real lado.db files
and other connections beside it."""

import sqlite3
import threading
from contextlib import closing

import pytest

from lado import state


@pytest.fixture
def db(lado_home):
    state.list_sessions()  # lado.db made
    return lado_home / "lado.db"


def _add(name: str) -> None:
    state.add_session(state.Session(name, "/r", None, "claude"))


def _names() -> list[str]:
    return [s.name for s in state.list_sessions()]


def _other(db, timeout: float = 5.0) -> sqlite3.Connection:
    """Another connection to lado.db, as another process's."""
    return sqlite3.connect(db, timeout=timeout, isolation_level=None)


def _connection() -> sqlite3.Connection:
    with state.connect() as conn:
        return conn


def test_the_calls_of_the_block_share_one_connection_closed_at_its_end(db, monkeypatch):
    opened = []
    real_open = state._open
    monkeypatch.setattr(state, "_open", lambda: opened.append(1) or real_open())
    with state.kept_connection():
        first = _connection()
        for i in range(5):
            _add(f"s{i}")
            _names()
        assert _connection() is first
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        first.execute("SELECT 1")
    assert _connection() is not _connection()  # outside it, one per call as before


def test_another_connection_s_write_is_seen_by_the_next_call(db):
    with state.kept_connection():
        assert _names() == []
        with closing(_other(db)) as other:
            other.execute("INSERT INTO sessions (name, repo, provider) VALUES ('s', '/r', 'x')")
        assert _names() == ["s"]


def test_no_read_snapshot_is_left_between_calls(db):
    """A checkpoint that truncates the write-ahead log waits for every reader: a call that
    left a statement unfinished would make it busy."""
    with state.kept_connection():
        _add("a")
        _add("b")
        _names()
        state.get_session("a")
        with closing(_other(db, timeout=0.2)) as other:
            other.execute("INSERT INTO sessions (name, repo, provider) VALUES ('c', '/r', 'x')")
            assert other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
            # The check can fail: a statement left unfinished on the kept one makes it busy.
            with state.connect() as conn:
                unfinished = conn.execute("SELECT name FROM sessions")
                unfinished.fetchone()
            other.execute("INSERT INTO sessions (name, repo, provider) VALUES ('d', '/r', 'x')")
            assert other.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 1
            del unfinished


def test_a_transaction_left_open_by_a_raising_block_is_rolled_back(db):
    with state.kept_connection():
        with pytest.raises(RuntimeError), state.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO sessions (name, repo, provider) VALUES ('s', '/r', 'x')")
            raise RuntimeError("a pass fails")
        assert not _connection().in_transaction
        with closing(_other(db, timeout=0.2)) as other:  # no write lock held either
            other.execute("INSERT INTO sessions (name, repo, provider) VALUES ('t', '/r', 'x')")
        assert _names() == ["t"]


def test_a_transaction_in_the_block_commits_on_the_kept_connection(db):
    with state.kept_connection():
        kept = _connection()
        with state.transaction():
            _add("s")
            assert kept.in_transaction  # the transaction is the kept connection's
        assert not kept.in_transaction
        assert _connection() is kept
    assert _names() == ["s"]


def _delete(db) -> None:
    for suffix in ("", "-wal", "-shm"):
        db.with_name(db.name + suffix).unlink(missing_ok=True)


def test_a_lado_db_replaced_is_opened_anew_never_written_through_the_old_file(db):
    with state.kept_connection():
        _add("old")
        old = _connection()
        _delete(db)
        maker = threading.Thread(target=state.list_sessions)  # another caller makes a new one
        maker.start()
        maker.join()
        assert _names() == []
        _add("new")
        assert _connection() is not old
        with pytest.raises(sqlite3.ProgrammingError):
            old.execute("SELECT 1")
    with closing(_other(db)) as other:
        assert [r[0] for r in other.execute("SELECT name FROM sessions")] == ["new"]


def test_a_lado_db_deleted_under_home_not_made_is_an_error_and_nothing_is_made(db):
    with state.home_not_made(here=True), state.kept_connection():
        _names()
        _delete(db)
        with pytest.raises(sqlite3.OperationalError):
            _names()
    assert not db.exists()


def test_another_schema_is_a_schema_error(db):
    with state.kept_connection():
        _names()
        with closing(_other(db)) as other:
            other.execute(f"PRAGMA user_version = {state.SCHEMA_VERSION + 1}")
        with pytest.raises(state.SchemaError, match="newer LADO"):
            _names()


def test_another_thread_in_the_block_has_its_own_connections(db):
    seen = []
    with state.kept_connection():
        kept = _connection()
        other = threading.Thread(target=lambda: seen.extend([_connection(), _connection()]))
        other.start()
        other.join()
        assert _connection() is kept
    assert kept not in seen and seen[0] is not seen[1]


def test_a_nested_block_leaves_the_connection_to_the_outer_one(db):
    with state.kept_connection():
        kept = _connection()
        with state.kept_connection():
            assert _connection() is kept
        assert _connection() is kept
