"""The agent CLIs' lists of models, kept by the process between calls (LAD-399).

A CLI's list (Provider.model_list) runs its list command, seconds for some (`kilo models`
asks its gateway). `read` keeps each list once read, under the CLI's name and a SHA-256 of the
environment it was read with (held in memory only: the environment may hold secrets), and
gives it again while all of this holds:

- nothing it rests on changed: the CLI's program on the environment's PATH, resolved, and
  the files and folders its provider names (Provider.model_list_sources), compared by a stat
  of each (inode, size, mtime and ctime: npm installs files with fixed times), taken just
  before the read; no CLI runs for that;
- KEPT seconds have not passed since the read: a gateway may add a model with no local file
  changing;
- the caller did not ask for it `fresh` (the launch window's Read again, a name a kept list
  lacks: lado.model_settings reads the list anew before it refuses one).

A list that could not be read (`models` None and not `fixed`) is never kept and drops the
kept one, so every call shows its own failure and the next reads again; a `fixed` answer is
kept, as reading again cannot change it. One key is read once at a time: a caller of a key
being read waits for that read and takes its result; a read holds no other key.

`Lists` is one call's view: each CLI's list at most once, from the store, read at once for
several CLIs (`read_all`), or anew (`anew`). The store lives as long as the process: the
`lado server` of every session in server mode, an agent's `lado mcp` in inprocess mode.
"""

import hashlib
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from lado import providers
from lado.providers import base

KEPT = 600  # seconds a list is kept at most since its read
clock = time.monotonic

Key = tuple[str, str]
Fingerprint = tuple[tuple, ...]


@dataclass(frozen=True)
class _Entry:
    listed: base.ModelList
    fingerprint: Fingerprint
    at: float  # clock() of the read
    read: int  # the number of the read (_reads), to tell a read begun after a caller asked


_kept: dict[Key, _Entry] = {}
_reading: dict[Key, threading.Lock] = {}
_lock = threading.Lock()  # guards _kept, _reading and _reads
_reads = 0


def forget() -> None:
    """Drop every kept list (for tests)."""
    with _lock:
        _kept.clear()


def _key(provider: providers.Provider, env: Mapping[str, str]) -> Key:
    digest = hashlib.sha256()
    for name, value in sorted(env.items()):
        digest.update(f"{name}\0{value}\0".encode("utf-8", "surrogateescape"))
    return provider.name, digest.hexdigest()


def _stat(path: Path | str) -> tuple:
    try:
        found = os.stat(path)
    except OSError:
        return (str(path), None)
    return (str(path), found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns)


def _fingerprint(provider: providers.Provider, env: Mapping[str, str]) -> Fingerprint:
    program = shutil.which(provider.command, path=env.get("PATH", os.defpath))
    resolved = os.path.realpath(program) if program else provider.command
    return (_stat(resolved), *map(_stat, provider.model_list_sources(env)))


def _holds(listed: base.ModelList) -> bool:
    return listed.models is not None or listed.fixed


def read(
    provider: providers.Provider, env: Mapping[str, str], fresh: bool = False
) -> tuple[base.ModelList, bool]:
    """`provider`'s list of models with `env`, and whether it was kept (no command ran for
    it): kept while it holds, else read now and kept if it was read (module docstring);
    `fresh` reads now, or takes a read begun after this call."""
    global _reads
    key = _key(provider, env)
    with _lock:
        asked = _reads
        one = _reading.setdefault(key, threading.Lock())
    with one:
        fingerprint = _fingerprint(provider, env)
        with _lock:
            entry = _kept.get(key)
        if (
            entry is not None
            and (not fresh or entry.read > asked)
            and entry.fingerprint == fingerprint
            and clock() - entry.at < KEPT
        ):
            return entry.listed, entry.read <= asked
        with _lock:
            _reads += 1
            number = _reads
        at = clock()
        listed = provider.model_list(env)
        with _lock:
            if _holds(listed):
                _kept[key] = _Entry(listed, fingerprint, at, number)
            else:
                _kept.pop(key, None)
    return listed, False


class Lists:
    """The lists of models of one call (a lado.model_settings.Listing): each CLI's from the
    store at most once, with `env(provider)`'s environment, which is resolved in the caller's
    thread (it may depend on the call's context, lado.runtime.acting_for)."""

    def __init__(self, env: Callable[[providers.Provider], Mapping[str, str]]):
        self._env = env
        self._got: dict[str, tuple[base.ModelList, bool]] = {}

    def __call__(self, provider: providers.Provider) -> base.ModelList:
        if provider.name not in self._got:
            self._got[provider.name] = read(provider, self._env(provider))
        return self._got[provider.name][0]

    def anew(self, provider: providers.Provider) -> base.ModelList:
        """`provider`'s list read now, unless this call read it already."""
        got = self._got.get(provider.name)
        if got is None or got[1]:
            self._got[provider.name] = read(provider, self._env(provider), fresh=True)
        return self._got[provider.name][0]

    def read_all(self, chosen: Iterable[providers.Provider]) -> None:
        """Take the lists of `chosen` this call has not, read at the same time."""
        todo = [p for p in dict.fromkeys(chosen) if p.name not in self._got]
        if len(todo) < 2:
            for provider in todo:
                self(provider)
            return
        envs = [self._env(provider) for provider in todo]
        with ThreadPoolExecutor(len(todo)) as pool:
            for provider, got in zip(todo, pool.map(read, todo, envs), strict=True):
                self._got[provider.name] = got
