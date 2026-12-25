"""LADO's own git in a session's repository, an agent's worktree or a run's worktree: the
one place that builds those commands (docs/design/agents.md, "LADO's own git").

Agents write to those folders and to the repository's common git folder, which every
worktree shares, so its config, hooks and attributes may name a program of an agent's
choosing. No command built here runs one:

- every command gets the fixed `-c` overrides of FIXED, which switch off every program a
  fixed key names (fsmonitor, a hooks folder, pager, editors, the network's programs and
  every transport, signature checks on `log`), and `--no-optional-locks`, but a `status`,
  which stores the index it refreshed as git's own does (the next one reads no file again);
- the commands that read or write file contents or change a ref (`status`, `reset`,
  `worktree add` and `remove`, `branch -d`/`-D`) also run with GIT_COMMON_DIR on a common
  folder made for the call: the real one's entries linked but its config, hooks and info/
  (info/exclude linked), and a config of the ALLOW keys of the real one only, read here
  without its includes. A filter driver's name is the agent's choice, so no fixed key
  reaches it, nor the hooks git 2.54 reads from its config; in that folder neither exists.

A command the module does not know raises ValueError: a new one is classified here on
purpose. The standard library only: the providers use it too.
"""

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

FIXED = (
    "core.fsmonitor=",
    "core.hooksPath=/dev/null",
    "core.pager=cat",
    "core.editor=:",
    "sequence.editor=:",
    "diff.external=",
    "log.showSignature=false",
    "core.sshCommand=ssh",
    "core.askPass=",
    "credential.helper=",
    # No transport at all: a partial clone fetches a missing object on any command that
    # reads one, by its remote's upload-pack, a program the config names. A protocol's own
    # key in the repository's config beats protocol.allow, so each one is named too.
    "protocol.allow=never",
    "protocol.file.allow=never",
    "protocol.git.allow=never",
    "protocol.ssh.allow=never",
    "protocol.http.allow=never",
    "protocol.https.allow=never",
    "protocol.ext.allow=never",
)

# The keys of the repository's own config the replaced common folder keeps: how to read the
# repository and its files. None names a program, a file to run or a file to include; a key
# left out is ignored by LADO's content commands, never run. extensions.worktreeConfig stays
# out: it would make git read the worktree's own config.worktree, which the agent writes.
ALLOW = frozenset(
    {
        "core.repositoryformatversion",
        "branch.autosetupmerge",
        "branch.autosetuprebase",
        "core.bare",
        "core.filemode",
        "core.symlinks",
        "core.ignorecase",
        "core.precomposeunicode",
        "core.protecthfs",
        "core.protectntfs",
        "core.autocrlf",
        "core.eol",
        "core.safecrlf",
        "core.checkstat",
        "core.trustctime",
        "core.quotepath",
        "core.logallrefupdates",
        "core.untrackedcache",
        "core.splitindex",
        "core.sparsecheckout",
        "core.sparsecheckoutcone",
        "core.commitgraph",
        "core.multipackindex",
        "index.version",
        "index.skiphash",
        "feature.manyfiles",
        "extensions.objectformat",
        "extensions.refstorage",
    }
)
_SECTIONS = frozenset(key.partition(".")[0] for key in ALLOW)
_NOT_LINKED = frozenset({"config", "config.worktree", "hooks", "info"})

# The commands that read no file content and ran nothing with the fixed overrides.
_PLAIN = frozenset({"rev-parse", "rev-list", "log", "merge-base", "for-each-ref", "symbolic-ref"})
_CONFIG_READS = frozenset({"--get", "--get-all", "--get-regexp", "--list", "-l"})


def argv(folder: str, *args: str, store_index: bool = False) -> list[str]:
    """git in `folder` with the fixed overrides; `store_index`: a `status` may store the
    index it refreshed, as git's own does."""
    locks = [] if store_index else ["--no-optional-locks"]
    pairs = [part for pair in FIXED for part in ("-c", pair)]
    return ["git", *locks, *pairs, "-C", folder, *args]


def _content(args: tuple[str, ...]) -> bool:
    """Whether `args` runs on a replaced folder: it reads or writes file contents, or it
    changes a ref, which runs hooks (git 2.54 also runs the hooks its config names, which
    no fixed key switches off); ValueError for a command the module does not know. A
    worktree is added by add_worktree."""
    command = args[0] if args else ""
    sub = args[1] if len(args) > 1 else ""
    if (
        command in ("status", "reset")
        or (command, sub) == ("worktree", "remove")
        or (command == "branch" and {"-d", "-D"} & set(args))
    ):
        return True
    if (
        command in _PLAIN
        or (command, sub) in (("stash", "list"), ("remote", "get-url"))
        or (command == "config" and _CONFIG_READS & set(args))
        or (command == "worktree" and sub in ("list", "prune"))
        or (command == "branch" and "--list" in args)
    ):
        return False
    raise ValueError(f"git {' '.join(args[:2])} is not one LADO runs in a session's repository")


def _git(
    cmd: list[str], env: Mapping[str, str] | None, timeout: float | None
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, capture_output=True, text=True, check=False, env=env, timeout=timeout
    )


def run(
    folder: str,
    *args: str,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """`git <args>` in `folder` on `env` (None: this process's), the way its command needs;
    a `status` as status() runs it. OSError and TimeoutExpired pass up."""
    if not _content(args):
        return _git(argv(folder, *args), env, timeout)
    if args[0] == "status":
        return status(folder, *args[1:], env=env, timeout=timeout)
    return _replaced(folder, args, env, timeout)


def _replaced(
    folder: str, args: tuple[str, ...], env: Mapping[str, str] | None, timeout: float | None
) -> subprocess.CompletedProcess:
    """`git <args>` in `folder` with its common folder replaced (module docstring)."""
    dirs = git_dirs(folder, env)
    if isinstance(dirs, subprocess.CompletedProcess):
        return dirs  # git's own refusal of the folder
    shadow = tempfile.mkdtemp(prefix="lado-git-")
    try:
        _fill(Path(shadow), *dirs)
        base = os.environ if env is None else env
        cmd = argv(folder, *args, store_index=args[0] == "status")
        done = _git(cmd, {**base, "GIT_COMMON_DIR": shadow}, timeout)
        if done.returncode == 0 and (args[0] == "branch" or args[:2] == ("worktree", "add")):
            _branch_config(folder, args, Path(shadow, "config"), dirs[1], env)
        return done
    finally:
        shutil.rmtree(shadow, ignore_errors=True)


def _branch_config(
    folder: str, args: tuple[str, ...], shadow: Path, common: Path, env: Mapping[str, str] | None
) -> None:
    """What git's own branch commands write to the repository's config, which went to the
    replaced one: a deleted branch's `[branch "<name>"]` section removed from the real
    config, a new branch's keys (its upstream, as branch.autoSetupMerge sets it) written
    there. Only those sections, by the names LADO gave."""
    real = _text(common / "config")
    if args[0] == "branch" and {"-D", "-d"} & set(args):
        for name in [a for a in args[1:] if not a.startswith("-")]:
            if f'[branch "{name}"]' in real:
                _git(argv(folder, "config", "--remove-section", f"branch.{name}"), env, None)
    if args[:2] == ("worktree", "add") and "-b" in args:
        name = args[args.index("-b") + 1]
        if f'[branch "{name}"]' not in _text(shadow):
            return
        if f'[branch "{name}"]' in real:  # left behind: git's own add replaces it
            _git(argv(folder, "config", "--remove-section", f"branch.{name}"), env, None)
        listed = _git(argv(folder, "config", "--file", str(shadow), "-z", "--list"), env, None)
        for item in filter(None, listed.stdout.split("\0")):
            key, _, value = item.partition("\n")
            if key.startswith(f"branch.{name}.") and key.count(".") == name.count(".") + 2:
                _git(argv(folder, "config", "--add", key, value), env, None)


def git_dirs(
    folder: str, env: Mapping[str, str] | None
) -> tuple[Path, Path] | subprocess.CompletedProcess:
    """The real paths of `folder`'s git folder and git common folder, read from its `.git`
    (a linked worktree's file `gitdir: <dir>`, whose `commondir` names the common folder,
    or the folder itself) without starting git; for a folder with no `.git` entry, or one
    that names no folder, asked of git (`rev-parse` runs nothing), whose refusal is
    returned. The files are the agent's and may point anywhere: git then reads other data,
    never runs a program."""
    dotgit = Path(folder, ".git")
    gitdir = None
    try:
        if dotgit.is_dir():
            gitdir = dotgit
        elif dotgit.is_file():
            line = dotgit.read_text(errors="surrogateescape").partition("\n")[0]
            if line.startswith("gitdir:"):
                gitdir = Path(folder, line[len("gitdir:") :].strip())
        if gitdir is not None:
            common = gitdir
            if (gitdir / "commondir").is_file():
                common = gitdir / (gitdir / "commondir").read_text(errors="surrogateescape").strip()
            if gitdir.is_dir() and common.is_dir():
                return gitdir.resolve(), common.resolve()
    except OSError:
        pass
    asked = _git(
        argv(folder, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"),
        env,
        None,
    )
    if asked.returncode:
        return asked
    gitdir_line, _, common_line = asked.stdout.strip().partition("\n")
    return Path(gitdir_line).resolve(), Path(common_line).resolve()


def _fill(shadow: Path, gitdir: Path, common: Path) -> None:
    """The replaced common folder in `shadow` (private: mkdtemp's 0700), built from files.
    With extensions.worktreeConfig on, the allowed keys of the worktree's own
    config.worktree (`gitdir`'s) count too, over the common ones: sparse checkout keeps
    its keys there, and `worktree add` copies them to a new worktree."""
    for entry in os.listdir(common):
        if entry not in _NOT_LINKED:
            os.symlink(common / entry, shadow / entry)
    (shadow / "hooks").mkdir()
    (shadow / "info").mkdir()
    if (common / "info" / "exclude").exists():  # LADO's own ignore lines (exclude_worktrees)
        os.symlink(common / "info" / "exclude", shadow / "info" / "exclude")
    keys = read_config(_text(common / "config"))
    if ("extensions", "worktreeconfig") in {(s, n) for s, n, v in keys if _true(v)}:
        keys += read_config(_text(gitdir / "config.worktree"))  # the last value wins
    allowed = [key for key in keys if _allowed(key)]
    (shadow / "config").write_text(_config_text(allowed), errors="surrogateescape")


def _allowed(key: tuple[str, str, str]) -> bool:
    return f"{key[0]}.{key[1]}" in ALLOW


def _config_text(keys: list[tuple[str, str, str]]) -> str:
    sections: dict[str, list[str]] = {}
    for section, name, value in keys:
        sections.setdefault(section, []).append(f"\t{name} = {_quoted(value)}\n")
    return "".join(f"[{s}]\n" + "".join(lines) for s, lines in sections.items())


def _text(path: Path) -> str:
    try:
        return path.read_text(errors="surrogateescape")
    except OSError:
        return ""


def _true(value: str) -> bool:
    return value.lower() in ("true", "yes", "on", "1")


def _quoted(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


_NAME = re.compile(r"([A-Za-z][A-Za-z0-9-]*)[ \t]*")
_ESCAPES = {"n": "\n", "t": "\t", "b": "\b", "\\": "\\", '"': '"'}


def read_config(text: str) -> list[tuple[str, str, str]]:
    """(section, name, value) of each key of a plain section that ALLOW's keys live in
    (`[core]`, not `[core "x"]` or `[core.x]`), names lowercased; a bare key is "true". An
    include is a key of another section, never followed. A line it cannot read is skipped:
    its key is left out, as a key off the list is."""
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    found = []
    section = None
    i = 0
    while i < len(lines):
        rest = lines[i].lstrip(" \t")
        i += 1
        if rest.startswith("["):
            end = rest.find("]")
            header = rest[1:end] if end > 0 else ""
            section = header.lower() if header.lower() in _SECTIONS else None
            if end < 0:
                continue
            rest = rest[end + 1 :].lstrip(" \t")
        if not rest or rest[0] in "#;" or section is None:
            continue
        match = _NAME.match(rest)
        if not match:
            continue
        name, after = match.group(1).lower(), rest[match.end() :]
        if not after or after[0] in "#;":
            found.append((section, name, "true"))
            continue
        if after[0] != "=":
            continue
        value, i = _value(after[1:], lines, i)
        if value is not None:
            found.append((section, name, value))
    return found


def _value(text: str, lines: list[str], i: int) -> tuple[str | None, int]:
    """A value from `text` on (a line continued by a trailing `\\` takes the next one, line
    `i`): quotes and escapes as git reads them, a comment cut, the spaces around trimmed;
    None when git would not read it."""
    out, space, quoted, j = [], "", False, 0
    while True:
        if j >= len(text):
            if quoted:
                return None, i
            return "".join(out), i
        char = text[j]
        j += 1
        if char == "\\":
            if j >= len(text):  # continued on the next line
                if i >= len(lines):
                    return None, i
                text, j, i = lines[i], 0, i + 1
                continue
            escaped = _ESCAPES.get(text[j])
            if escaped is None:
                return None, i
            j += 1
            out.append(space + escaped)
            space = ""
        elif char == '"':
            quoted = not quoted
        elif not quoted and char in "#;":
            return "".join(out), i
        elif not quoted and char in " \t":
            if out:
                space += char
        else:
            out.append(space + char)
            space = ""


def status(
    folder: str,
    *flags: str,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """`git status <flags>` in `folder` on a replaced folder. git's own look into a
    submodule would start a status there with the submodule's own config, so it is told to
    skip their content (`--ignore-submodules=dirty`) and each checked-out submodule is asked
    here, on its own replaced folder, recursively: one with changes or untracked files adds
    ` M <path>`, as git's porcelain output marks it, unless git listed it already. Flags
    after `--` are pathspecs: they pick the submodules too, and a submodule is asked
    without them."""
    outer = _replaced(folder, ("status", "--ignore-submodules=dirty", *flags), env, timeout)
    if outer.returncode or not Path(folder, ".gitmodules").exists():
        return outer
    cut = flags.index("--") if "--" in flags else len(flags)
    listed = _git(argv(folder, "ls-files", "--stage", "-z", *flags[cut:]), env, timeout)
    if listed.returncode:
        return listed
    paths = {
        entry.partition("\t")[2]
        for entry in listed.stdout.split("\0")
        if entry.startswith("160000 ")
    }
    named = {line[3:] for line in outer.stdout.splitlines()}
    # git's own look into a submodule skips its ignored files
    inner = [flag for flag in flags[:cut] if flag != "--ignored"]
    added = ""
    for path in sorted(paths - named):
        if not Path(folder, path, ".git").exists():
            continue  # not checked out
        sub = status(str(Path(folder, path)), *inner, env=env, timeout=timeout)
        if sub.returncode or sub.stdout.strip():
            added += f" M {path}\n"
    if not added:
        return outer
    return subprocess.CompletedProcess(outer.args, 0, outer.stdout + added, outer.stderr)


def add_worktree(
    repo: str,
    path: str,
    start: str,
    new_branch: str | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """A worktree of `repo` at `path` on `start` (with `new_branch` made there), added and
    then checked out by `reset --hard`, both on a replaced folder, so the repository's own
    filters and hooks do not run (a filter of the user's global config does). `worktree
    add` there writes the new worktree's links through the replaced folder: they are
    written again to the real one, and the allowed keys of the repository's own
    config.worktree, which git copies only with extensions.worktreeConfig in force, are
    copied to the new one. A failed step removes the worktree and the branch the call made;
    git's result of the step that failed, else of the checkout."""
    dirs = git_dirs(repo, env)
    if isinstance(dirs, subprocess.CompletedProcess):
        return dirs
    gitdir, common = dirs
    (common / "worktrees").mkdir(exist_ok=True)  # linked, so git's new entry lands there
    made = ["-b", new_branch] if new_branch else []
    add = ("worktree", "add", "--no-checkout", *made, path, start)
    try:
        added = _replaced(repo, add, env, None)
        if added.returncode:
            return added  # git made nothing
        _relink(Path(path), gitdir, common)
        checkout = _replaced(path, ("reset", "--hard", "-q"), env, None)
    except OSError as error:
        checkout = subprocess.CompletedProcess(list(add), 128, "", f"fatal: {error}\n")
    if checkout.returncode and Path(path, ".git").is_file():  # made by this call
        with contextlib.suppress(OSError):  # the step's own failure is the one to tell
            _relink(Path(path), gitdir, common)
            _replaced(repo, ("worktree", "remove", "--force", path), env, None)
            if new_branch:
                _replaced(repo, ("branch", "-D", new_branch), env, None)
    return checkout


def _relink(path: Path, gitdir: Path, common: Path) -> None:
    """The new worktree at `path` tied to the real common folder: its `.git` names its
    folder under the real `worktrees/`, which names it back by absolute paths, and gets
    the allowed keys of `gitdir`'s config.worktree when the extension is on."""
    line = (path / ".git").read_text().partition("\n")[0]
    own = common / "worktrees" / Path(line.removeprefix("gitdir:").strip()).name
    (path / ".git").write_text(f"gitdir: {own}\n")
    (own / "gitdir").write_text(f"{os.path.realpath(path)}/.git\n")
    (own / "commondir").write_text("../..\n")
    keys = read_config(_text(common / "config"))
    if ("extensions", "worktreeconfig") in {(s, n) for s, n, v in keys if _true(v)}:
        allowed = [k for k in read_config(_text(gitdir / "config.worktree")) if _allowed(k)]
        if allowed:
            (own / "config.worktree").write_text(_config_text(allowed), errors="surrogateescape")
