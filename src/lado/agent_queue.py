"""The on-disk queue of an agent's launch in `server` mode: what a hook's client could not
hand to `lado server` waits here until the server reads it.

Each launch has a folder of its own (`LADO_AGENT_API_QUEUE`, made by the launch:
lado.providers.base.queue_path), and each entry is one JSON object in one file, written as a
hidden temporary file in the same folder and renamed (`write`), so a reader never sees half
of one. An entry holds what the client learned, never an answer to print: a hook's event as
the CLI gave it (EVENT), the confirmation of a print (PRINTED) or the client's own error
report (ERROR), with the launch's token, the event's id and the client's times: when it was
written (`written`, time.time()) and how long after the hook's start (`age`), and why it
waits (`cause`, optional: LATE, STARTING or UNREACHABLE, none read as UNREACHABLE). The
server dates the batch by the client's differences alone; it compares `written` with its
own clock only to tell an entry that waited long (lado.server.agent_socket).

The caps bound the disk: ENTRY_MAX per entry, ENTRIES_MAX entries and QUEUE_MAX bytes per
launch. An entry over them is not written: one line in the file DROPPED beside the entries,
which the server reads and clears (`dropped`, `clear_dropped`).

The server reads a folder strictly (`read`): an entry over a cap, not JSON, with a field
missing, unknown or of the wrong type, a format or version not served, or naming another
session, agent or launch than the folder's is refused, never applied, and moved to REFUSED
(`refuse`). The token is the server's to check.

The client's process (lado.hook_entry) imports this module: the standard library only.
"""

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

# The variable of the agent's environment naming its launch's folder (server mode only).
VARIABLE = "LADO_AGENT_API_QUEUE"
FORMAT = 1  # the entries' format, `format`
# The kinds of entries: a hook's event, the print's confirmation (`/hook/done`), the client's
# error report (`/errors`).
EVENT, PRINTED, ERROR = "event", "printed", "error"
# Why an entry waits (`cause`, optional in every kind): the server took the connection and
# gave no answer in time or said it is busy (LATE), nothing listened while a server was
# starting (STARTING), anything else (UNREACHABLE). An entry without it, of an earlier LADO,
# is UNREACHABLE (`cause`).
LATE, STARTING, UNREACHABLE = "late", "starting", "unreachable"
CAUSES = (LATE, STARTING, UNREACHABLE)
# The caps: an entry's bytes; a launch's entries and bytes. An entry carries the CLI's payload
# (a turn's last answer, a whole prompt): tens of KB are common.
ENTRY_MAX = 1024 * 1024
ENTRIES_MAX = 1000
QUEUE_MAX = 16 * 1024 * 1024
# Beside the entries: the count of the dropped ones, a line each, and no more than this many
# bytes of them; then the count says "at least".
DROPPED = "dropped"
DROPPED_MAX = 64 * 1024
# Where refused entries go, the newest REFUSED_KEEP of them kept.
REFUSED = "refused"
REFUSED_KEEP = 20
# A temporary file this old is a client killed while it wrote: removed by the reader.
STALE_TMP = 60.0

_ID = re.compile(r"[0-9a-f]{32}")
_NATIVE_MAX = 100  # characters of the CLI's event in a dropped line


def _text(value) -> str | None:
    return None if isinstance(value, str) else "not a string"


def _text_or_null(value) -> str | None:
    return None if value is None or isinstance(value, str) else "not a string or null"


def _number(value) -> str | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    return None if ok else "not a number"


def _integer(value) -> str | None:
    return None if isinstance(value, int) and not isinstance(value, bool) else "not a number"


def _object(value) -> str | None:
    return None if isinstance(value, dict) else "not an object"


def _object_or_null(value) -> str | None:
    return None if value is None or isinstance(value, dict) else "not an object or null"


def _id(value) -> str | None:
    return None if isinstance(value, str) and _ID.fullmatch(value) else "not 32 hex digits"


def _cause(value) -> str | None:
    return None if value in CAUSES else f"not {', '.join(CAUSES[:-1])} or {CAUSES[-1]}"


# The fields of every entry, then of each kind; each check returns why a value is wrong.
_COMMON = {
    "format": _integer,
    "api": _integer,
    "kind": _text,
    "session": _text,
    "agent": _text,
    "instance": _text,
    "token": _text,
    "id": _id,
    "written": _number,
    "age": _number,
}
_KINDS = {
    # `class`: the event's class as the hook's `--class` gave it, null for none.
    EVENT: {"native": _text, "payload": _text, "snapshot": _object_or_null, "class": _text_or_null},
    PRINTED: {"native": _text, "answer": _object_or_null, "failure": _text_or_null},
    ERROR: {"error": _object},
}
# The fields an entry may leave out, of every kind.
_OPTIONAL = {"cause": _cause}


def write(folder: str | os.PathLike, entry: dict) -> bool:
    """Write `entry` (its `written`, `id` and `kind` name its file) into the launch's
    `folder`: whole, as a 600 file renamed into place. False, with a line in DROPPED, when
    it would pass a cap. OSError when it cannot be written (a missing folder, a full disk)."""
    folder = Path(folder)
    data = json.dumps(entry).encode()
    count = total = 0
    with os.scandir(folder) as found:
        for item in found:
            if _is_entry(item):
                count += 1
                total += item.stat(follow_symlinks=False).st_size
    if len(data) > ENTRY_MAX or count >= ENTRIES_MAX or total + len(data) > QUEUE_MAX:
        _drop(folder, entry)
        return False
    name = f"{int(entry['written'] * 1e9):019d}-{entry['id']}-{entry['kind']}.json"
    temporary = folder / f".{name}.{os.getpid()}.tmp"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        os.replace(temporary, folder / name)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return True


def _drop(folder: Path, entry: dict) -> None:
    """One line `<written> <kind> <native>` in DROPPED, appended whole (a line under 512
    bytes is one write on every POSIX system), until the file holds DROPPED_MAX bytes."""
    path = folder / DROPPED
    try:
        if path.stat().st_size >= DROPPED_MAX:
            return
    except FileNotFoundError:
        pass
    native = str(entry.get("native", "-"))[:_NATIVE_MAX].replace("\n", " ") or "-"
    line = f"{entry['written']!r} {entry['kind']} {native}\n".encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def dropped(folder: str | os.PathLike) -> tuple[int, bool]:
    """How many entries the launch's clients dropped since the count was cleared, and
    whether it is a lower bound (DROPPED stopped growing)."""
    try:
        data = (Path(folder) / DROPPED).read_bytes()
    except FileNotFoundError:
        return 0, False
    return data.count(b"\n"), len(data) >= DROPPED_MAX


def dropped_times(folder: str | os.PathLike) -> tuple[list[float], int, bool]:
    """The written times of the dropped entries that say one, their count with those that
    do not, and whether the count is a lower bound (`dropped`)."""
    try:
        data = (Path(folder) / DROPPED).read_bytes()
    except FileNotFoundError:
        return [], 0, False
    times = []
    for line in data.decode(errors="replace").splitlines():
        try:
            times.append(float(line.split(" ", 1)[0]))
        except ValueError:
            pass
    return times, data.count(b"\n"), len(data) >= DROPPED_MAX


def waiting(folder: str | os.PathLike) -> bool:
    """Whether the server has something to read in the launch's `folder`: an entry, a
    dropped count, or a client's temporary file to remove. One listing of the folder."""
    try:
        found = list(os.scandir(folder))
    except FileNotFoundError:
        return False
    now = time.time()
    for item in found:
        if item.name == DROPPED or _is_entry(item):
            return True
        if item.name.startswith(".") and item.name.endswith(".tmp"):
            try:
                if now - item.stat(follow_symlinks=False).st_mtime > STALE_TMP:
                    return True
            except FileNotFoundError:
                pass
    return False


def clear_dropped(folder: str | os.PathLike) -> None:
    (Path(folder) / DROPPED).unlink(missing_ok=True)


def _is_entry(item: os.DirEntry) -> bool:
    return (
        not item.name.startswith(".")
        and item.name != DROPPED
        and item.is_file(follow_symlinks=False)
    )


@dataclass
class Entry:
    """An entry the reader took: its file and its JSON object."""

    path: Path
    body: dict


@dataclass
class Batch:
    """A launch's folder as read: its valid entries in order, and the refused ones with
    why (each still where it was: the server moves it aside, `refuse`, once it said why)."""

    entries: list[Entry] = field(default_factory=list)
    refused: list[tuple[Path, str]] = field(default_factory=list)


def read(folder: str | os.PathLike, who: tuple[str, str, str], served) -> Batch:
    """The entries of the launch `who` (session, agent, instance) in its `folder`, in the
    order of their written times, then their names; the API versions `served`. Removes the
    temporary files of clients killed while they wrote. A missing folder is an empty one."""
    folder = Path(folder)
    batch = Batch()
    taken = []
    try:
        found = list(os.scandir(folder))
    except FileNotFoundError:
        return batch
    now = time.time()
    for item in found:
        if item.name.startswith(".") and item.name.endswith(".tmp"):
            try:
                if now - item.stat(follow_symlinks=False).st_mtime > STALE_TMP:
                    os.unlink(item.path)
            except FileNotFoundError:
                pass
            continue
        if not _is_entry(item):
            continue
        path = Path(item.path)
        try:
            size = item.stat(follow_symlinks=False).st_size
            if size > ENTRY_MAX:
                batch.refused.append((path, "over the cap of an entry"))
                continue
            data = path.read_bytes()
        except FileNotFoundError:  # applied and removed meanwhile
            continue
        body, why = _parse(data, who, served)
        if why is not None:
            batch.refused.append((path, why))
        else:
            taken.append((body["written"], path.name, len(data), Entry(path, body)))
    total = 0
    for n, (_, _, size, entry) in enumerate(sorted(taken, key=lambda t: t[:2])):
        total += size
        if n >= ENTRIES_MAX or total > QUEUE_MAX:
            batch.refused.append((entry.path, "over the cap of a launch's queue"))
        else:
            batch.entries.append(entry)
    return batch


def _parse(data: bytes, who: tuple[str, str, str], served) -> tuple[dict | None, str | None]:
    """The entry in `data` and None, or None and why it is refused."""
    try:
        body = json.loads(data.decode(), parse_constant=_no_constant)
    except (ValueError, RecursionError):  # not UTF-8 too
        return None, "not JSON"
    if not isinstance(body, dict):
        return None, "not a JSON object"
    kind = body.get("kind")
    if "kind" not in body:
        return None, "kind: missing"
    if not isinstance(kind, str) or kind not in _KINDS:
        return None, "kind: unknown"
    shape = {**_COMMON, **_KINDS[kind]}
    for name in body:
        if name not in shape and name not in _OPTIONAL:
            return None, f"{name}: unknown field"
    for name, check in shape.items():
        if name not in body:
            return None, f"{name}: missing"
        if (why := check(body[name])) is not None:
            return None, f"{name}: {why}"
    for name, check in _OPTIONAL.items():
        if name in body and (why := check(body[name])) is not None:
            return None, f"{name}: {why}"
    if body["format"] != FORMAT:
        return None, f"format: {body['format']} not served"
    if body["api"] not in served:
        return None, f"api: {body['api']} not served"
    if (body["session"], body["agent"], body["instance"]) != tuple(who):
        return None, "names another session, agent or launch"
    return body, None


def cause(body: dict) -> str:
    """Why the entry `body`, as read, waits: its `cause`, UNREACHABLE without one."""
    return body.get("cause", UNREACHABLE)


def _no_constant(name: str):
    raise ValueError(f"{name} is not JSON")


def refuse(path: Path) -> None:
    """Move the refused entry at `path` aside into its folder's REFUSED, keeping the newest
    REFUSED_KEEP there by name. A file gone meanwhile is nothing to move."""
    aside = path.parent / REFUSED
    aside.mkdir(mode=0o700, exist_ok=True)
    try:
        os.replace(path, aside / path.name)
    except FileNotFoundError:
        return
    kept = sorted(aside.iterdir(), key=lambda p: p.name)
    for old in kept[:-REFUSED_KEEP]:
        old.unlink(missing_ok=True)
