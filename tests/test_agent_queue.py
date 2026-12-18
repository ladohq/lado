"""The on-disk queue's entries (lado.agent_queue): written whole within the caps, counted when
dropped, read back strictly and in order."""

import json
import os
import stat
import time

import pytest

from lado import agent_queue

SESSION, AGENT, INSTANCE = "s", "w1", "i1"
WHO = (SESSION, AGENT, INSTANCE)
SERVED = (1,)


def entry(kind: str = agent_queue.EVENT, written: float | None = None, **more) -> dict:
    """A valid entry of `kind` for WHO."""
    written = time.time() if written is None else written
    base = {
        "format": agent_queue.FORMAT,
        "api": 1,
        "kind": kind,
        "session": SESSION,
        "agent": AGENT,
        "instance": INSTANCE,
        "token": "the-token",
        "id": os.urandom(16).hex(),
        "written": written,
        "age": 0.5,
    }
    by_kind = {
        agent_queue.EVENT: {
            "native": "Stop",
            "payload": "{}",
            "snapshot": None,
            "class": "needs_answer",
        },
        agent_queue.PRINTED: {
            "native": "Stop",
            "answer": {"provider": "claude", "where": "turn_end"},
            "failure": None,
        },
        agent_queue.ERROR: {"error": {"where": "hook:Stop"}},
    }
    return {**base, **by_kind[kind], **more}


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "agent-api-queue" / INSTANCE
    path.mkdir(parents=True, mode=0o700)
    return path


def entries(folder) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".json"))


def read(folder) -> agent_queue.Batch:
    return agent_queue.read(folder, WHO, SERVED)


# Writing.


def test_an_entry_is_written_whole_under_its_final_name_only(folder, monkeypatch):
    seen = []
    replace = os.replace

    def watched(source, target):
        seen.append(sorted(p.name for p in folder.iterdir()))
        replace(source, target)

    monkeypatch.setattr(agent_queue.os, "replace", watched)
    written = entry()
    assert agent_queue.write(str(folder), written)
    # While it is written, only a hidden temporary file is there, which a reader skips.
    [before] = seen
    assert len(before) == 1 and before[0].startswith(".") and before[0].endswith(".tmp")
    [name] = entries(folder)
    assert name.endswith(f"-{written['id']}-event.json")
    assert json.loads((folder / name).read_text()) == written
    assert stat.S_IMODE((folder / name).stat().st_mode) == 0o600


def test_entries_are_read_in_the_order_of_their_written_times(folder):
    late, early = entry(written=200.0), entry(written=100.0)
    agent_queue.write(folder, late)
    agent_queue.write(folder, early)
    batch = read(folder)
    assert [e.body["id"] for e in batch.entries] == [early["id"], late["id"]]
    assert batch.refused == []


def test_an_entry_of_200_kib_is_written_whole(folder):
    big = entry(payload="x" * 200 * 1024)
    assert agent_queue.write(folder, big)
    [read_back] = read(folder).entries
    assert read_back.body == big


def test_an_entry_over_1_mib_is_dropped_and_counted(folder):
    over = entry(payload="x" * agent_queue.ENTRY_MAX)
    assert not agent_queue.write(folder, over)
    assert entries(folder) == []
    assert agent_queue.dropped(folder) == (1, False)
    line = (folder / agent_queue.DROPPED).read_text()
    assert line.split() == [repr(over["written"]), "event", "Stop"]
    assert "the-token" not in line


def test_the_1001st_entry_is_dropped(folder):
    for n in range(agent_queue.ENTRIES_MAX):
        (folder / f"{n:019d}-{n:032x}-event.json").write_text("{}")
    assert not agent_queue.write(folder, entry())
    assert agent_queue.dropped(folder) == (1, False)
    assert len(entries(folder)) == agent_queue.ENTRIES_MAX


def test_an_entry_that_would_pass_16_mib_is_dropped(folder):
    (folder / f"{1:019d}-{1:032x}-event.json").write_bytes(b"x" * (agent_queue.QUEUE_MAX - 100))
    assert not agent_queue.write(folder, entry())
    assert agent_queue.dropped(folder) == (1, False)


def test_the_dropped_count_stops_growing_and_says_at_least(folder, monkeypatch):
    monkeypatch.setattr(agent_queue, "DROPPED_MAX", 100)
    over = entry(payload="x" * agent_queue.ENTRY_MAX)
    for _ in range(20):
        agent_queue.write(folder, over)
    size = (folder / agent_queue.DROPPED).stat().st_size
    assert size <= 100 + 80
    count, at_least = agent_queue.dropped(folder)
    assert at_least and 0 < count < 20


def test_the_dropped_count_is_cleared(folder):
    agent_queue.write(folder, entry(payload="x" * agent_queue.ENTRY_MAX))
    agent_queue.clear_dropped(folder)
    assert agent_queue.dropped(folder) == (0, False)
    agent_queue.clear_dropped(folder)  # none: nothing to do


def test_writing_into_a_missing_folder_raises(tmp_path):
    with pytest.raises(OSError):
        agent_queue.write(tmp_path / "gone", entry())


# Reading.


def test_a_temporary_file_older_than_a_minute_is_removed_and_a_younger_one_left(folder):
    old, young = folder / ".a.json.tmp", folder / ".b.json.tmp"
    old.write_text("{")
    young.write_text("{")
    an_hour_ago = time.time() - 3600
    os.utime(old, (an_hour_ago, an_hour_ago))
    batch = read(folder)
    assert batch.entries == [] and batch.refused == []
    assert not old.exists() and young.exists()


def _refused_for(folder, name: str, content) -> str:
    path = folder / name
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    batch = read(folder)
    assert batch.entries == []
    [(refused, why)] = batch.refused
    assert refused == path
    return why


@pytest.mark.parametrize(
    "content, why",
    [
        ("{not json", "not JSON"),
        ([1, 2], "not a JSON object"),
        ({k: v for k, v in entry().items() if k != "id"}, "id: missing"),
        ({**entry(), "extra": 1}, "extra: unknown field"),
        ({**entry(), "written": "now"}, "written: not a number"),
        ({**entry(), "age": True}, "age: not a number"),
        ({**entry(), "payload": 3}, "payload: not a string"),
        ({**entry(), "format": 2}, "format: 2 not served"),
        ({**entry(), "api": 9}, "api: 9 not served"),
        ({**entry(), "kind": "answer"}, "kind: unknown"),
        ({**entry(), "id": "x"}, "id: not 32 hex digits"),
        ({**entry(), "agent": "w2"}, "names another session, agent or launch"),
        ({**entry(), "instance": "i0"}, "names another session, agent or launch"),
        ({**entry(), "session": "t"}, "names another session, agent or launch"),
        (entry(agent_queue.ERROR, error="text"), "error: not an object"),
        (entry(agent_queue.PRINTED, failure=1), "failure: not a string or null"),
        (entry(cause="slow"), "cause: not late, starting or unreachable"),
        (entry(agent_queue.ERROR, cause=None), "cause: not late, starting or unreachable"),
    ],
)
def test_an_entry_the_reader_does_not_know_is_refused_with_its_reason(folder, content, why):
    assert _refused_for(folder, "1-a-event.json", content) == why


@pytest.mark.parametrize("kind", [agent_queue.EVENT, agent_queue.PRINTED, agent_queue.ERROR])
@pytest.mark.parametrize("cause", agent_queue.CAUSES)
def test_an_entry_says_why_it_waits(folder, kind, cause):
    written = entry(kind, cause=cause)
    agent_queue.write(folder, written)
    [taken] = read(folder).entries
    assert taken.body == written
    assert agent_queue.cause(taken.body) == cause


def test_an_entry_of_an_earlier_lado_waits_as_unreachable(folder):
    """Written before the cause was: read as before, its cause an outage's."""
    agent_queue.write(folder, entry())
    [taken] = read(folder).entries
    assert "cause" not in taken.body
    assert agent_queue.cause(taken.body) == agent_queue.UNREACHABLE


def test_an_entry_over_1_mib_on_disk_is_refused_unread(folder):
    path = folder / "1-a-event.json"
    path.write_bytes(b"x" * (agent_queue.ENTRY_MAX + 1))
    [(refused, why)] = read(folder).refused
    assert refused == path and why == "over the cap of an entry"


def test_entries_past_the_launch_s_caps_are_refused_the_oldest_kept(folder, monkeypatch):
    first, second, third = (entry(written=w) for w in (1.0, 2.0, 3.0))
    for e in (third, first, second):  # concurrent clients may pass the cap by a few
        agent_queue.write(folder, e)
    monkeypatch.setattr(agent_queue, "ENTRIES_MAX", 2)
    batch = read(folder)
    assert [e.body["id"] for e in batch.entries] == [first["id"], second["id"]]
    [(refused, why)] = batch.refused
    assert third["id"] in refused.name and why == "over the cap of a launch's queue"


def test_a_refused_entry_is_moved_aside_and_the_20_newest_kept(folder):
    for n in range(agent_queue.REFUSED_KEEP + 3):
        path = folder / f"{n:03d}-bad.json"
        path.write_text("{")
        agent_queue.refuse(path)
    aside = sorted(p.name for p in (folder / agent_queue.REFUSED).iterdir())
    assert len(aside) == agent_queue.REFUSED_KEEP
    assert aside[0] == "003-bad.json" and aside[-1] == "022-bad.json"
    assert entries(folder) == []


def test_the_refused_folder_and_the_dropped_file_are_no_entries(folder):
    agent_queue.write(folder, entry(payload="x" * agent_queue.ENTRY_MAX))
    bad = folder / "1-bad.json"
    bad.write_text("{")
    agent_queue.refuse(bad)
    good = entry()
    agent_queue.write(folder, good)
    batch = read(folder)
    assert [e.body["id"] for e in batch.entries] == [good["id"]] and batch.refused == []


def test_a_missing_folder_reads_as_empty(tmp_path):
    batch = agent_queue.read(tmp_path / "gone", WHO, SERVED)
    assert batch.entries == [] and batch.refused == []


def test_a_folder_waits_with_an_entry_a_drop_or_a_stale_temporary_file(folder, tmp_path):
    assert not agent_queue.waiting(folder)
    assert not agent_queue.waiting(tmp_path / "gone")
    young = folder / ".a.json.tmp"
    young.write_text("{")
    assert not agent_queue.waiting(folder)
    an_hour_ago = time.time() - 3600
    os.utime(young, (an_hour_ago, an_hour_ago))
    assert agent_queue.waiting(folder)
    young.unlink()
    agent_queue.write(folder, entry(payload="x" * agent_queue.ENTRY_MAX))
    assert agent_queue.waiting(folder)
    agent_queue.clear_dropped(folder)
    agent_queue.write(folder, entry())
    assert agent_queue.waiting(folder)


def test_the_dropped_entries_written_times(folder):
    for written in (10.5, 12.25):
        agent_queue.write(folder, entry(written=written, payload="x" * agent_queue.ENTRY_MAX))
    (folder / agent_queue.DROPPED).open("a").write("garbage\n")
    assert agent_queue.dropped_times(folder) == ([10.5, 12.25], 3, False)
