"""A log's bounded append and an error's scrubbed form, of the standard library only.

lado.telemetry keeps the error journal and the usage statistics with them, and re-exports
them under the same names; the hook's client (lado.agent_client) writes `hooks.log` and
sends its errors to the server with them, where LADO's state (lado.state, which telemetry
imports) is out of reach.
"""

import contextlib
import hashlib
import os
import traceback
from pathlib import Path

JOURNAL_MAX = 1 << 20  # bytes of a log before it is rotated to <name>.1
PACKAGE = Path(__file__).resolve().parent
EXTERNAL = "<external>"


def bounded_append(path: Path, text: str, limit: int | None = None, mode: int = 0o644) -> None:
    """Append `text` to `path` in one write, first renaming a file over `limit` bytes
    (JOURNAL_MAX) to `<name>.1` (replacing an older one). Never raises: a log must not break
    its writer."""
    try:
        rotate(path, limit)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, mode)
        try:
            os.write(fd, text.encode())
        finally:
            os.close(fd)
    except Exception:
        pass


def rotate(path: Path, limit: int | None = None) -> None:
    """Rename `path` to `<name>.1` (replacing an older one) when it is over `limit` bytes
    (JOURNAL_MAX). Never raises."""
    with contextlib.suppress(OSError):
        if path.stat().st_size > (JOURNAL_MAX if limit is None else limit):
            os.replace(path, path.with_name(path.name + ".1"))


def trim(path: Path, limit: int | None = None) -> None:
    """Bound a log another process keeps open with O_APPEND (the UI server's output): over
    `limit` (JOURNAL_MAX), copy it to `<name>.1` and empty it in place, so that process's
    next write lands at its new end. A line written during the copy may be lost. Never
    raises."""
    try:
        if path.stat().st_size <= (JOURNAL_MAX if limit is None else limit):
            return
        rotated = path.with_name(path.name + ".1")
        temporary = rotated.with_name(rotated.name + ".tmp")
        with open(path, "rb") as source, open(temporary, "wb") as target:
            while chunk := source.read(1 << 16):
                target.write(chunk)
        os.chmod(temporary, os.stat(path).st_mode & 0o777)
        os.replace(temporary, rotated)
        os.truncate(path, 0)
    except Exception:
        pass


def type_name(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}".removeprefix("builtins.")


def frames(exc: BaseException) -> list[str]:
    """The traceback's frames of LADO's package, as `lado/<file>:<function>:<line>`; each run
    of other frames one EXTERNAL."""
    stack: list[str] = []
    for frame, line in traceback.walk_tb(exc.__traceback__):
        try:
            relative = Path(frame.f_code.co_filename).resolve().relative_to(PACKAGE)
        except (ValueError, OSError):
            if not stack or stack[-1] != EXTERNAL:
                stack.append(EXTERNAL)
            continue
        stack.append(f"lado/{relative.as_posix()}:{frame.f_code.co_name}:{line}")
    return stack


def fingerprint(type_: str, stack: list[str]) -> str:
    """The error's group: its type and LADO's frames by file and function, not by line, so a
    line that moves keeps the group."""
    places = [frame.rsplit(":", 1)[0] for frame in stack if frame != EXTERNAL]
    return hashlib.sha256("\n".join([type_, *places]).encode()).hexdigest()[:16]


def scrub(where: str, exc: BaseException, provider: str | None) -> dict:
    """What an error event carries: its type, its causes' types, LADO's frames, where, the
    provider, its fingerprint. Never its text, locals or arguments."""
    type_ = type_name(type(exc))
    chain = []
    cause = exc.__cause__ or exc.__context__
    while cause is not None and len(chain) < 3:
        chain.append(type_name(type(cause)))
        cause = cause.__cause__ or cause.__context__
    stack = frames(exc)
    return {
        "type": type_,
        "chain": chain,
        "stack": stack,
        "where": where[:200],
        "provider": provider,
        "fingerprint": fingerprint(type_, stack),
    }
