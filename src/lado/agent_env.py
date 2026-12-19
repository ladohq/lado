"""Where an agent's environment comes from.

An agent gets the environment of the user's login shell, as a new terminal sees it,
resolved anew for each launch: the same whichever process starts the agent (`lado start`,
the UI server) and whichever started LADO's tmux server. `LADO_AGENT_ENV=inherit` gives it
the environment of the process that starts it instead.

Over either go the variables of the outside folder `LADO_ENV_DIR` names (LADO's image sets
it to /run/secrets): one file per variable, read anew at each launch (`outside`). A file
it cannot take is named with why, never with its content, and not applied. No folder there,
or the null device (compose binds /dev/null when no secrets are given), is no layer and no
line.

Over those go the variables of the session's project (lado.projects), its plain ones read
from lado.db and its secrets from their folder (lado.project_secrets, by the outside
folder's reader, `read_folder`, which refuses links and loose modes there) at each launch
by whoever launches (lado.runtime.agent_layers); a session without a project has none. LADO's
and the agent CLI's own variables go over all of them (lado.runtime).

A login comes whole from one layer (`merge`): of an agent CLI's login variables (given as
names, so nothing here knows a CLI), the highest layer that sets any gives those it sets,
and none comes from a lower one. A login shell's API key thus never beats a token saved in
LADO's secrets by the CLI's own order of its variables.

LADO's own network git calls (kits, skill packs, marketplaces, a clone of a URL) get the
same layers over LADO's process environment instead of the login shell's (`for_git`), so
they reach what the agents reach: the outside folder's GIT_SSH_COMMAND, a project's secrets.

GitHub's variables (GITHUB_VARIABLES: its tokens, host and the GitHub CLI's config folder)
come from no layer: github.com and GitHub Enterprise get their tokens from the saved git
servers alone (lado.git_servers.gh_variables, laid by lado.runtime). So do GitLab's
(GITLAB_VARIABLES): an agent's glab gets the saved GitLab servers alone
(lado.git_servers.glab_variables).

A tmux window starts with its server's environment, so the launch does not rely on it: the
window runs the module `lado.agent_env <file> <argv>` (`interpreter.run_module`), which
replaces its environment with the one in the file and runs the agent's command.
"""

import contextlib
import contextvars
import json
import os
import re
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from typing import NamedTuple

from lado import agent_client, interpreter, launch_env, state, tmux

SOURCE_VAR = "LADO_AGENT_ENV"
LAUNCH_VARS = launch_env.LAUNCH_VARS
GIT_CONFIG_BASE = launch_env.GIT_CONFIG_BASE
without_launch = launch_env.without_launch
SHELL, INHERIT = "shell", "inherit"
TIMEOUT = 10  # seconds the shell may take
SLOW = 2  # seconds above which `lado doctor` warns
STDERR_LINES = 5  # of the shell's stderr in an error

# What a new terminal starts the shell with; its startup files do the rest.
SHELL_BASE = ("HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "SSH_AUTH_SOCK")
# The PATH a new terminal has before its shell starts (`base_path`). On macOS
# /etc/profile's path_helper builds the system PATH from any start; on Linux what logs
# the user in sets it: pam_env from /etc/environment, else the login default.
SHELL_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
ENVIRONMENT_FILE = Path("/etc/environment")
LINUX_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# WSL: told by these files, never by variables. Its init also puts the Windows PATH in a
# new terminal's; agents do not get it (a Windows node.exe or git.exe found first breaks
# tools, and lookups through /mnt/c are slow), only WSL's own libraries.
WSL_INTEROP = Path("/proc/sys/fs/binfmt_misc/WSLInterop")
PROC_VERSION = Path("/proc/version")
WSL_LIB = Path("/usr/lib/wsl/lib")
# Not taken from the source: the tmux server of the caller, if any, and the source shell's
# own (an agent's working directory and depth are its window's).
EXCLUDED = ("TMUX", "TMUX_PANE")
SHELL_OWN = ("PWD", "OLDPWD", "SHLVL", "_")
# Set by tmux in the agent's window: kept over the resolved environment.
PANE_VARS = ("TERM", "TERM_PROGRAM", "TERM_PROGRAM_VERSION", "TMUX", "TMUX_PANE")

# The outside folder: one file per variable (Docker's /run/secrets form), laid over the
# source's environment at each launch; LADO's image sets it. A name the login shell must
# keep (its identity, PATH, tmux's) is reserved, and so is LADO's own namespace.
ENV_DIR_VAR = "LADO_ENV_DIR"
MAX_VALUE = 65536  # bytes of one file
VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
RESERVED = frozenset({"HOME", "USER", "LOGNAME", "SHELL", "PATH", *SHELL_OWN, *PANE_VARS})
RESERVED_PREFIX = "LADO_"
SUBFOLDER = "in a subfolder"

# The GitHub CLI's (and git's helper's) login and host: taken from no layer (`merge`,
# `for_git`), as github.com and GitHub Enterprise get their tokens from the saved git
# servers alone (lado.git_servers.gh_variables).
GITHUB_VARIABLES = (
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_ENTERPRISE_TOKEN",
    "GITHUB_ENTERPRISE_TOKEN",
    "GH_HOST",
    "GH_CONFIG_DIR",
)
# The GitLab CLI's login, host and config folder: taken from no layer (`merge`), as a
# GitLab gets its token from the saved git servers alone (lado.git_servers.glab_variables).
# OAUTH_TOKEN, CA_CERT and API_PROTOCOL, which glab reads too, are other tools' as well.
# GITLAB_API_HOST sends a saved server's requests, its header too, to another host;
# GITLAB_REPO another project. GITLAB_URL moves no request (glab 1.131), so it stays.
GITLAB_VARIABLES = (
    "GITLAB_TOKEN",
    "GITLAB_ACCESS_TOKEN",
    "GITLAB_HOST",
    "GITLAB_URI",
    "GL_HOST",
    "GLAB_CONFIG_DIR",
    "GITLAB_API_HOST",
    "GITLAB_REPO",
)

INHERIT_HINT = (
    f"set {SOURCE_VAR}={INHERIT} to give agents the environment of the process that starts them"
)
HINT = f"fix your shell's startup files, or {INHERIT_HINT}"
# What to do about a command not on the agents' PATH (an agent's CLI, a kit's expects).
PATH_ADVICE = (
    f"add its folder to PATH in your shell's startup files, or with {SOURCE_VAR}={INHERIT} to "
    "the PATH of the process that starts LADO"
)


class AgentEnvError(RuntimeError):
    pass


class NotRecorded(AgentEnvError):
    """The session a resolve acts for (`acting_for`) recorded no source of its agents'
    environment: it was started by an earlier LADO."""


# What a session records of where its agents' environment comes from (`recorded`,
# lado.runtime.recorded_environment): the sources of the layers, never a value of the outside
# folder, of LADO's secrets or of a project's. `lado server`, whose own environment is no
# session's, resolves a session's layers from it (`acting_for`).
WORKSPACE_VAR = "LADO_REPOS"  # lado.projects' workspace
SETTINGS = (SOURCE_VAR, ENV_DIR_VAR, WORKSPACE_VAR)
RECORDED = (*SETTINGS, *SHELL_BASE)


def recorded(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """What a session records of `environ` (the process's own by default), as a resolve in
    that process reads it: LADO_AGENT_ENV always (`shell` when unset or empty) and the rest
    of SETTINGS that are set, also when the launch of the agent it may run in set them
    (they are LADO's, launch_env.SERVER_SETTINGS); those of SHELL_BASE set, without what
    that launch set (`from_shell`). While acting for a session (`acting_for`) and given no
    `environ`, the record's own keys of RECORDED: the session's sources, never this
    process's; NotRecorded for a record without them."""
    bound = _bound.get(None)
    if environ is None and bound is not None:
        if bound.environ is None:
            raise NotRecorded(bound.refusal)
        return {name: bound.record[name] for name in RECORDED if name in bound.record}
    raw = os.environ if environ is None else environ
    caller = without_launch(raw)
    found = {name: caller[name] for name in SHELL_BASE if name in caller}
    found.update({name: raw[name] for name in SETTINGS if name in raw})
    found[SOURCE_VAR] = raw.get(SOURCE_VAR) or SHELL
    return found


class _Bound(NamedTuple):
    environ: Mapping[str, str] | None  # None: refused, by `refusal`
    refusal: str
    record: Mapping[str, str] = {}  # the session's, for LADO's own settings (`setting`)


# The environment the resolves of the current context act for (`acting_for`); unset, the
# process's own. A thread starts unbound.
_bound: contextvars.ContextVar[_Bound] = contextvars.ContextVar("lado_agent_env")


@contextlib.contextmanager
def acting_for(
    session: str, record: Mapping[str, str], sent: Mapping[str, str] | None, tool: str
) -> Iterator[None]:
    """Resolve the agents' layers in the block, in this context, for `session` from its
    `record` (state.Session.environment), never from this process's environment: a tool's
    call in `lado server`. With LADO_AGENT_ENV=inherit the environment is `sent`, that of the
    agent's `lado mcp` sent with the call (kept nowhere), with the record's SETTINGS over it;
    else the record's alone, a key it lacks unset. A record without the source (an earlier
    LADO's), or an inherit one with nothing sent, makes the first read NotRecorded, naming
    `tool`."""
    token = _bound.set(_bound_for(session, record, sent, tool)._replace(record=record))
    try:
        yield
    finally:
        _bound.reset(token)


def acting() -> bool:
    """Whether the resolves of this context act for a session (`acting_for`): a tool's call
    in `lado server`, also one whose resolve is refused."""
    return _bound.get(None) is not None


def setting(name: str) -> str | None:
    """LADO's own setting `name` (LADO_AGENT_API, LADO_ENV_DIR, LADO_REPOS, LADO_TEMP_PARENT)
    for a launch: the record's while acting for a session (`acting_for`), a name it lacks
    unset, never `lado server`'s own; else the process's."""
    bound = _bound.get(None)
    return os.environ.get(name) if bound is None else bound.record.get(name)


def agent_api_mode() -> str:
    """The Agent API mode a launch of this process gives its agents: LADO_AGENT_API as LADO's
    setting has it (`setting`: the record's while acting for a session), `server` when it is
    unset, LADO's default; a value LADO does not know as it is, which the launch refuses
    (lado.providers.base.agent_api_env). An agent's own client keeps reading an unset
    variable as `inprocess` (lado.agent_client.mode): every launch writes its mode."""
    return setting(agent_client.MODE_VARIABLE) or agent_client.SERVER


def _bound_for(
    session: str, record: Mapping[str, str], sent: Mapping[str, str] | None, tool: str
) -> _Bound:
    restart = f"restart it: lado stop {session}, then lado start"
    if SOURCE_VAR not in record:
        return _Bound(
            None,
            f'session "{session}" was started by an earlier LADO and has no recorded '
            f"environment for {tool}; {restart}",
        )
    if record[SOURCE_VAR] != INHERIT:
        return _Bound({k: record[k] for k in RECORDED if k in record}, "")
    if sent is None:
        return _Bound(
            None,
            f'session "{session}" runs with {SOURCE_VAR}={INHERIT}, and its call of {tool} '
            f"came without its agent's environment; {restart}",
        )
    env = {k: v for k, v in without_launch(sent).items() if k not in SETTINGS}
    env.update({k: record[k] for k in SETTINGS if k in record})
    return _Bound(env, "")


def _environ() -> Mapping[str, str]:
    """The environment the resolves act for: the bound one (`acting_for`), else the
    process's."""
    bound = _bound.get(None)
    if bound is None:
        return os.environ
    if bound.environ is None:
        raise NotRecorded(bound.refusal)
    return bound.environ


def source() -> str:
    value = _environ().get(SOURCE_VAR) or SHELL
    if value not in (SHELL, INHERIT):
        raise AgentEnvError(f'{SOURCE_VAR}="{value}" is not known; use "{INHERIT}" or unset it')
    return value


class Layers(NamedTuple):
    """The layers of an agent's environment, lowest first (`merge` lays them)."""

    shell: dict[str, str]  # the login shell's, or the starting process's
    outside: dict[str, str]
    secrets: dict[str, str]  # LADO's secrets
    project: dict[str, str]


def layers(project: Mapping[str, str] | None = None) -> Layers:
    """The layers of an agent's environment, read now: the login shell's (or the starting
    process's), the outside folder's, LADO's secrets (`lado_secrets`), and `project`, the
    variables of its session's project (lado.projects)."""
    env = from_shell() if source() == SHELL else without_launch(_environ())
    dropped = (*EXCLUDED, *SHELL_OWN)
    base = {k: v for k, v in tmux.without_agent_vars(env).items() if k not in dropped}
    return Layers(base, outside().values, lado_secrets().values, dict(project or {}))


def merge(
    found: Layers | tuple[Mapping[str, str], ...], login: Iterable[str] = ()
) -> dict[str, str]:
    """`found`'s layers, each over the one before, but for the names of `login` (an agent
    CLI's login variables): a login comes whole from one layer, the highest that sets any
    of them, and none of them is taken from a lower one. Without `login`, name by name. No
    GITHUB_VARIABLES nor GITLAB_VARIABLES from any layer."""
    env: dict[str, str] = {}
    for layer in found:
        env.update(layer)
    for name in (*GITHUB_VARIABLES, *GITLAB_VARIABLES):
        env.pop(name, None)
    names = set(login)
    if names:
        top = next((layer for layer in reversed(found) if any(layer.get(n) for n in names)), {})
        for name in names:
            env.pop(name, None)
        env.update({name: top[name] for name in names if name in top})
    return env


def resolve(project: Mapping[str, str] | None = None, login: Iterable[str] = ()) -> dict[str, str]:
    """The environment for an agent, before LADO's and its provider's variables: `layers`
    merged, with the login names of its provider (`login`) taken whole from one layer."""
    return merge(layers(project), login)


def for_git(project: Mapping[str, str] | None = None, remote: str | None = None) -> dict[str, str]:
    """The environment of LADO's own network git calls (lado.gitcache, lado.clone): LADO's
    process environment, then the outside folder's variables read now, then `project`, a
    project's layer for a clone into it (lado.project_secrets.layer). No login shell: it
    would cost a shell's start per call; the folder's unused files are named by `lado
    doctor` and each launch, not here. A call to a `remote` gets git's way to the saved git
    servers, read now (lado.git_servers.variables); lado.git_servers.Refused when the
    remote is a saved server's and the git on that PATH is older than 2.31. No
    GITHUB_VARIABLES of any layer: git reaches github.com by its saved server, and `gh`
    gets LADO's own empty config folder (`<LADO_HOME>/gh`)."""
    env = {**os.environ, **outside().values, **(project or {})}
    for name in GITHUB_VARIABLES:
        env.pop(name, None)
    env["GH_CONFIG_DIR"] = str(state.home_path() / "gh")
    if remote is None:
        return env
    from lado import git_servers  # it builds on this module's secrets reader

    servers = state.git_servers()
    if git_servers.server_for(remote, servers) is not None:
        git_servers.check_git(env)
    return {**env, **git_servers.variables(env, servers)}


class Outside(NamedTuple):
    """The variables of the outside folder, and one line per file (or the folder) not
    used, with why. No line holds a value."""

    folder: str
    values: dict[str, str]
    unused: list[str]


def outside(environ: Mapping[str, str] | None = None) -> Outside:
    """The folder `LADO_ENV_DIR` names, read now: a new file reaches the next launch.
    Unset, empty, missing or the null device (compose's default with no secrets): no
    layer and no line."""
    folder = (_environ() if environ is None else environ).get(ENV_DIR_VAR, "")
    if not folder:
        return Outside("", {}, [])
    where = f"variable folder {folder} ({ENV_DIR_VAR}) not used"
    if not os.path.isabs(folder):
        return Outside(folder, {}, [f"{where}: not an absolute path"])
    found = read_folder(folder)
    unused = [
        f"{where}: {reason}" if not name else f"variable file {name} in {folder} not used: {reason}"
        for name, reason in found.unused
    ]
    return Outside(folder, found.values, unused)


# A project's secrets folder (lado.project_secrets) is read by the same reader, which also
# refuses there what others may read and every link: LADO alone writes that folder.
LINK = "a symbolic link"
LOOSE_FILE = "readable or writable by others: chmod 600 it"
LOOSE_FOLDER = "readable or writable by others: chmod 700 it"
OTHERS = 0o077  # the group's and the others' bits of a mode


class Folder(NamedTuple):
    """What a folder of variables gives: the values by name, and each file (its name, with
    `/` for a subfolder) or the folder itself (the name "") not used, with why."""

    values: dict[str, str]
    unused: list[tuple[str, str]]


def read_folder(folder: str, *, own: Callable[[str], bool] | None = None) -> Folder:
    """The variables of `folder`, one file per variable, read now; missing or the null
    device: none and no line. `own`, for a folder only LADO writes (a project's secrets),
    says which further names are reserved, and turns the folder and its files down when
    they are links or others may use them; the outside folder follows links and keeps its
    modes (Docker's and Kubernetes' secrets are links)."""
    if own is not None:
        reason = check_own_folder(folder)
        if reason is None:
            return Folder({}, [])
        if reason:
            return Folder({}, [("", reason)])
    try:
        with os.scandir(folder) as found:
            entries = sorted(found, key=lambda entry: entry.name)
    except FileNotFoundError:
        return Folder({}, [])
    except NotADirectoryError:
        if null_device(folder):
            return Folder({}, [])
        return Folder({}, [("", "not a folder")])
    except OSError as exc:
        return Folder({}, [("", f"cannot be listed: {exc.strerror}")])
    values: dict[str, str] = {}
    unused: list[tuple[str, str]] = []
    for entry in entries:
        if entry.name.startswith("."):
            continue  # Docker's and editors' own files, and a secret's file being written
        reason, value = _take(entry, own)
        if reason:
            unused.append((f"{entry.name}/" if reason == SUBFOLDER else entry.name, reason))
        else:
            values[entry.name] = value
    return Folder(values, unused)


def value_problem(name: str, value: str) -> str | None:
    """Why `value` cannot be the variable `name` that a folder of variables gives (no text of
    at most 64 KiB: the reader would not give it), for a project's secret or LADO's; None
    when it can."""
    try:
        data = value.encode()
    except UnicodeEncodeError:
        data = None  # lone surrogates, as argv gives bytes that are no UTF-8
    if data is None or "\0" in value:
        return f"the value of {name} is not UTF-8 text"
    if len(data) > MAX_VALUE:
        return f"the value of {name} is larger than 64 KiB"
    return None


def nothing_more(name: str) -> bool:
    """`own` of a folder only LADO writes whose names have no further reservation."""
    return False


# LADO's secrets: the agent CLIs' login variables the human sets in Settings, one file per
# variable in this folder of LADO_HOME, written by lado.project_secrets and read as a
# project's secrets folder is (no link, no loose mode). A layer of every agent, not of
# LADO's own git calls (for_git): an agent CLI's login means nothing to git.
LADO_SECRETS = "secrets"


def lado_secrets_folder() -> Path:
    return state.home_path() / LADO_SECRETS


def lado_secrets() -> Folder:
    """LADO's secrets, read now; no folder: none and no line."""
    return read_folder(str(lado_secrets_folder()), own=nothing_more)


def null_device(path: str) -> bool:
    """Whether the null device is at `path` (links followed): by the device, not the name,
    so /dev/null bound at /run/secrets is one. Any other device is not."""
    try:
        found, null = os.stat(path), os.stat(os.devnull)
    except OSError:
        return False
    return stat.S_ISCHR(found.st_mode) and found.st_rdev == null.st_rdev


def check_own_folder(folder: str) -> str | None:
    """Why a folder only LADO writes is not used ("" when it may be, None when it is
    missing): a link, or a mode others may use."""
    try:
        mode = os.lstat(folder).st_mode
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"cannot be listed: {exc.strerror}"
    if stat.S_ISLNK(mode):
        return LINK
    if stat.S_ISDIR(mode) and mode & OTHERS:
        return LOOSE_FOLDER
    return ""


def check_entry(entry: os.DirEntry, own: Callable[[str], bool] | None = None) -> str:
    """Why the file `entry` is not given, by what needs no content ("" when it may be):
    its kind, its name and, in an `own` folder (read_folder), a link or a loose mode."""
    try:
        if own is not None and entry.is_symlink():
            return LINK
        if entry.is_dir():
            return SUBFOLDER
        regular = entry.is_file()
    except OSError as exc:
        return f"cannot be read: {exc.strerror}"
    if not regular:
        return "not a regular file"
    if not VARIABLE_NAME.fullmatch(entry.name):
        return "not a variable name"
    if entry.name in RESERVED or entry.name.startswith(RESERVED_PREFIX):
        return "a reserved name"
    if own is not None and own(entry.name):
        return "a reserved name"
    if own is not None:
        try:
            if entry.stat(follow_symlinks=False).st_mode & OTHERS:
                return LOOSE_FILE
        except OSError as exc:
            return f"cannot be read: {exc.strerror}"
    return ""


def _take(entry: os.DirEntry, own: Callable[[str], bool] | None = None) -> tuple[str, str]:
    """("", value) for a file used, (why, "") for one not. Outside an `own` folder symbolic
    links are followed: Docker's and Kubernetes' secrets are such links."""
    reason = check_entry(entry, own)
    if reason:
        return reason, ""
    # In an own folder, a link put there after the check is not followed either.
    flags = os.O_RDONLY | (os.O_NOFOLLOW if own is not None else 0)
    try:
        fd = os.open(entry.path, flags)
        with open(fd, "rb") as file:
            data = file.read(MAX_VALUE + 1)
    except OSError as exc:
        return f"cannot be read: {exc.strerror}", ""
    if len(data) > MAX_VALUE:
        return "larger than 64 KiB", ""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "not UTF-8 text", ""
    if "\0" in text:
        return "not UTF-8 text", ""
    for end in ("\r\n", "\n"):
        if text.endswith(end):
            return "", text[: -len(end)]
    return "", text


def timed() -> tuple[dict[str, str], float]:
    """`resolve()` and the seconds it took."""
    began = time.monotonic()
    env = resolve()
    return env, time.monotonic() - began


class BasePath(NamedTuple):
    """The PATH the login shell starts from, where it came from (`path_helper`, the
    environment file, `default`), why the default was taken, and whether this is WSL."""

    path: str
    source: str
    reason: str
    wsl: bool


def base_path() -> BasePath:
    if sys.platform == "darwin":
        return BasePath(SHELL_PATH, "path_helper", "", False)
    path, reason = _environment_path()
    source = str(ENVIRONMENT_FILE) if path else "default"
    path = path or LINUX_PATH
    wsl = is_wsl()
    if wsl and WSL_LIB.is_dir():
        path = f"{path}:{WSL_LIB}"
    return BasePath(path, source, reason, wsl)


def _environment_path() -> tuple[str, str]:
    """The PATH of ENVIRONMENT_FILE in pam_env's simple form (`[export ]KEY=value`, the
    value maybe in double quotes, `#` comments, the last one wins), or "" and why not."""
    try:
        text = ENVIRONMENT_FILE.read_text(errors="replace")
    except FileNotFoundError:
        return "", f"no {ENVIRONMENT_FILE}"
    except OSError as exc:
        return "", f"cannot read {ENVIRONMENT_FILE}: {exc}"
    path = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        if sep and key == "PATH":
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            path = value
    if not path:
        return "", f"no PATH in {ENVIRONMENT_FILE}"
    # pam_env expands nothing here; LADO's choice: a `$` is taken as a mistake.
    if "$" in path:
        return "", f"a `$` in the PATH of {ENVIRONMENT_FILE}"
    return path, ""


def is_wsl() -> bool:
    if WSL_INTEROP.exists():
        return True
    try:
        return "microsoft" in PROC_VERSION.read_text(errors="replace").lower()
    except OSError:
        return False


def dump_script() -> tuple[str, str, str]:
    """A shell command that prints the environment as JSON between two markers, and the
    markers. The command holds them only in halves, so a shell that echoes its commands
    does not print them."""
    tag = uuid.uuid4().hex
    begin, end = f"LADO-ENV-BEGIN-{tag}", f"LADO-ENV-END-{tag}"
    dump = "import json, os, sys; sys.stdout.write(json.dumps(dict(os.environ)))"
    # -I: the shell's PYTHONPATH or PYTHONHOME do not reach this Python.
    python = f"{shlex.quote(sys.executable)} -I -c {shlex.quote(dump)}"
    script = f"printf '%s%s' LADO-ENV-BEGIN- {tag}; {python}; printf '%s%s' LADO-ENV-END- {tag}"
    return script, begin, end


def from_shell() -> dict[str, str]:
    environ = _environ()
    shell = environ.get("SHELL")
    if not shell:
        raise AgentEnvError(
            "$SHELL is not set: LADO takes the agents' environment from your login shell; "
            f"set SHELL, or {INHERIT_HINT}"
        )
    script, begin, end = dump_script()
    argv = [shell, "-ilc", script]
    # Not what LADO set for the launch of the agent this may run in (its `lado mcp`): its own
    # TMPDIR would become the parent of the folder of the worker it spawns.
    caller = without_launch(environ)
    base = {k: caller[k] for k in SHELL_BASE if k in caller}
    base.update(PATH=base_path().path, TERM="dumb")
    command = shlex.join(argv)
    # stderr goes to a file: a program the startup files leave running in the background
    # may keep the shell's outputs open, so neither is read to its end.
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=errors,
                env=base,
                cwd=base.get("HOME"),
                # No controlling terminal: an interactive shell must not take the caller's.
                start_new_session=True,
            )
        except OSError as exc:
            raise AgentEnvError(
                f"cannot run your shell for the agents' environment: {exc}\n{HINT}"
            ) from exc
        deadline = time.monotonic() + TIMEOUT
        with process.stdout:
            fd = process.stdout.fileno()
            out = _read_until(fd, end.encode(), deadline)
            if out is None or not _drain_until_exit(process, fd, deadline):
                _kill(process)
                out = None
        errors.seek(0)
        err = errors.read()
    if out is None:
        raise AgentEnvError(
            f"your shell did not finish in {TIMEOUT:g} s: {command}{_tail(err)}\n{HINT}"
        )
    if process.returncode != 0:
        raise AgentEnvError(
            f"your shell failed with exit status {process.returncode}: {command}{_tail(err)}"
            f"\n{HINT}"
        )
    text = out.decode(errors="surrogateescape")
    start, stop = text.find(begin), text.find(end)
    if start < 0 or stop < start:
        raise AgentEnvError(f"your shell printed no environment: {command}{_tail(err)}\n{HINT}")
    try:
        return json.loads(text[start + len(begin) : stop])
    except ValueError as exc:
        raise AgentEnvError(
            f"cannot read the environment from your shell: {exc}: {command}"
        ) from exc


def _read_until(fd: int, end: bytes, deadline: float) -> bytes | None:
    """What `fd` gives until `end` or its end of file; None when the deadline comes first."""
    out = b""
    while end not in out:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            return None
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        out += chunk
    return out


def _drain_until_exit(process: subprocess.Popen, fd: int, deadline: float) -> bool:
    """Wait for the shell to exit, reading and dropping what it still prints (so it is
    never stopped by a full or closed pipe); whether it exited before the deadline."""
    while process.poll() is None:
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        if select.select([fd], [], [], min(left, 0.05))[0] and not os.read(fd, 65536):
            # End of file: the shell is ending, with nothing left running that holds it.
            try:
                process.wait(max(deadline - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                return False
    return True


def _kill(process: subprocess.Popen) -> None:
    """End the shell and what it started."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _tail(err: bytes) -> str:
    lines = err.decode(errors="replace").strip().splitlines()[-STDERR_LINES:]
    return "".join(f"\n  {line}" for line in lines)


def command(file: Path, env: Mapping[str, str], argv: list[str]) -> list[str]:
    """The window's command that runs `argv` with exactly `env` (and tmux's own variables
    of the window). `env` goes into `file`, readable by the user only, until the window
    reads it. Fails when `argv[0]` is not on `env`'s PATH: the window would close at once."""
    check_program(argv[0], env)
    write_private(file, dict(env))
    return interpreter.run_module("lado.agent_env", str(file), *argv)


def check_program(program: str, env: Mapping[str, str]) -> None:
    """AgentEnvError when `program` is not on `env`'s PATH."""
    path = env.get("PATH", os.defpath)
    if shutil.which(program, path=path) is None:
        raise AgentEnvError(f"`{program}` is not on the agents' PATH ({path}): {PATH_ADVICE}")


def write_private(file: Path, data: object) -> None:
    """Write `data` as JSON to `file`, readable by the user only: it holds the user's keys
    until the window reads and removes it."""
    fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)  # the mode above is only for a new file
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)


def main(args: list[str]) -> None:
    file, *argv = args
    env = json.loads(Path(file).read_text())
    Path(file).unlink()  # it holds the user's keys
    env.update({k: os.environ[k] for k in PANE_VARS if k in os.environ})
    os.execvpe(argv[0], argv, env)


if __name__ == "__main__":
    main(sys.argv[1:])
