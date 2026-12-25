"""`lado doctor`: check that the machine has what LADO needs."""

import contextlib
import os
import platform
import pwd
import re
import shlex
import shutil
import socket
import sqlite3
import stat
import subprocess
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import lado
from lado import (
    agent_client,
    agent_env,
    artifacts,
    commit_authors,
    execution,
    git_kinds,
    git_servers,
    gui_session,
    kits,
    logins,
    loop,
    model_check,
    model_servers,
    model_settings,
    project_secrets,
    projects,
    providers,
    runtime,
    state,
    telemetry,
    terminal,
    tmux,
    update,
)
from lado.git_kinds import github

OK = "ok"
INFO = "info"  # for the human to know; nothing to fix
WARN = "warn"  # worth a look, but LADO works
FAIL = "fail"  # LADO does not work until it is fixed


@dataclass
class Check:
    name: str
    level: str  # OK, INFO, WARN or FAIL
    detail: str
    hint: str = ""


VERSION_TIMEOUT = 10.0  # seconds a `<tool> --version` may take; then it is killed


def _tool_version(path: str, flag: str, timeout: float = VERSION_TIMEOUT) -> str:
    try:
        result = subprocess.run(
            [path, flag], capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"found at {path}, but `{flag}` failed: {exc}"
    output = (result.stdout or result.stderr).strip().splitlines()
    return output[0] if output else f"found at {path}"


def check_tool(
    name: str,
    command: str,
    flag: str,
    hint: str,
    which: Callable[[str], str | None],
    timeout: float = VERSION_TIMEOUT,
) -> Check:
    path = which(command)
    if path is None:
        return Check(name, FAIL, f"`{command}` not found on PATH", hint)
    return Check(name, OK, _tool_version(path, flag, timeout))


@dataclass
class ProviderStatus:
    """Whether a provider's CLI can run here, for `lado doctor` and the UI."""

    installed: bool
    version: str  # x.y.z from `<cli> --version`; "" when unknown
    detail: str  # that command's first line, or why there is none
    tested_version: str  # the version (or prefix) LADO is tested with; "" any
    warning: str  # "" unless the version is not the tested one


def provider_status(
    provider: providers.Provider,
    which: Callable[[str], str | None],
    timeout: float = VERSION_TIMEOUT,
) -> ProviderStatus:
    """`timeout`: the seconds its `--version` may take, killed after them (the statistics
    sender gives less: its threads end with it, and nothing would kill it then)."""
    tool = check_tool(provider.title, provider.command, "--version", "", which, timeout)
    tested = provider.tested_version
    if tool.level == FAIL:
        return ProviderStatus(False, "", tool.detail, tested, "")
    found = re.search(r"\d+\.\d+\.\d+", tool.detail)
    version = found[0] if found else ""
    warning = ""
    if tested and not (version == tested or version.startswith(tested + ".")):
        # A prefix ("7.8") stands for its versions; a full version only for itself.
        shown = tested if tested.count(".") == 2 else f"{tested}.x"
        warning = (
            f"LADO is tested with {provider.title} {shown}; with other versions "
            "agent status and message delivery may break"
        )
    return ProviderStatus(True, version, tool.detail, tested, warning)


def check_providers(which: Callable[[str], str | None]) -> list[Check]:
    """No provider is required, but one is: a missing one is only `info`; with none
    installed there is one failed check with how to install each."""
    registry = [providers.get(name) for name in providers.names()]
    return version_checks(registry, [provider_status(provider, which) for provider in registry])


def version_checks(
    registry: list[providers.Provider], statuses: list[ProviderStatus]
) -> list[Check]:
    """check_providers' lines from the providers' statuses, checked already."""
    if not any(status.installed for status in statuses):
        hints = "; ".join(f"{p.title}: {p.install_hint}" for p in registry)
        return [Check("Agent CLI", FAIL, "no agent CLI installed", hints)]
    return [
        Check(p.title, INFO, s.detail, p.install_hint)
        if not s.installed
        else Check(p.title, WARN if s.warning else OK, s.detail, s.warning)
        for p, s in zip(registry, statuses, strict=True)
    ]


def login_check(found: logins.Login) -> Check:
    """`lado doctor`'s line of one CLI's login, which Settings shows too."""
    provider, status = found.provider, found.status
    name = f"{provider.title} login"
    if status.state == providers.base.YES:
        where = found.where or status.file
        return Check(name, OK, f"{status.method} · {where}" if where else status.method)
    if status.state == providers.base.NO:
        if status.keyring:
            return Check(name, WARN, f"not logged in: {provider.keyring_note}")
        if found.needs_login:
            return Check(
                name,
                WARN,
                "not logged in: only its agents on your model server's models start; log in "
                f"in {logins.SETTINGS} for its own models",
            )
        return Check(name, INFO, "none")
    return Check(name, WARN, f"unknown: {status.problem}")


def check_logins(which: Callable[[str], str | None]) -> list[Check]:
    """A login line per installed agent CLI, read by its own status command in the agents'
    environment (lado.logins); none is a failure."""
    installed = [providers.get(n) for n in providers.names()]
    installed = [p for p in installed if which(p.command)]
    if not installed:
        return []
    try:
        layers = agent_env.layers()
    except agent_env.AgentEnvError as error:
        return [Check(f"{p.title} login", WARN, f"unknown: {error}") for p in installed]
    with ThreadPoolExecutor(len(installed)) as pool:
        found = list(pool.map(lambda p: logins.read(p, layers, full=False), installed))
    return [login_check(f) for f in found]


def with_logins(versions: list[Check], login_lines: list[Check]) -> list[Check]:
    """Each CLI's login line right after its version's."""
    by_name = {check.name: check for check in login_lines}
    return [
        line
        for check in versions
        for line in (check, by_name.get(f"{check.name} login"))
        if line is not None
    ]


def provider_checks(
    versions: list[Check], login_lines: list[Check], which: Callable[[str], str | None]
) -> list[Check]:
    """The checks Settings → Agent CLIs shows (lado.server.launch): each
    CLI's version and login, the graphical session (macOS) and the agents' environment, as
    `lado doctor` prints them."""
    graphical = check_graphical_session(which)
    return [
        *with_logins(versions, login_lines),
        *([graphical] if graphical else []),
        *check_agent_env(),
    ]


def check_tmux(which: Callable[[str], str | None]) -> Check:
    """tmux is required; an old one works without (bordered) gate popups and without agent
    terminals in the web UI."""
    hint = "install it: `brew install tmux` or `sudo apt install tmux`"
    check = check_tool("tmux", "tmux", "-V", hint, which)
    found = tmux.parse_version(check.detail) if check.level == OK else None
    missing = []
    if found and found < tmux.POPUP_VERSION:
        missing.append("no gate popups before tmux 3.2: gates show only in `lado ls`")
    if found and found < terminal.VERSION:
        missing.append("no agent terminals in the web UI before tmux 3.2 (attach -f ignore-size)")
    if missing:
        check.level = WARN
        check.hint = "; ".join(missing)
    elif found and found < tmux.POPUP_BORDER_VERSION:
        check.level = WARN
        check.hint = "gate popups have no coloured border before tmux 3.3"
    return check


def check_git() -> Check:
    """git is required, by the folder check's own look (`runtime.git_version`, on this
    process's PATH); an old one breaks the providers' folder-trust lookup and git servers."""
    try:
        version = runtime.git_version()
    except runtime.FolderProblem as problem:
        return Check("git", FAIL, str(problem), problem.hint.line() if problem.hint else "")
    found = runtime.git_numbers(version)
    if found and found < runtime.GIT_MIN:
        need = ".".join(map(str, runtime.GIT_MIN))
        hint = (
            f"LADO needs git {need} or newer: before it, the providers' folder-trust lookup "
            "(`git rev-parse --path-format=absolute`) and git servers (`lado git-server`) "
            "do not work"
        )
        return Check("git", WARN, version, hint)
    return Check("git", OK, version)


def check_git_author() -> Check | None:
    """Whether anybody signs the agents' commits outside a project and a git server: LADO's
    commit author, else git's own (lado.commit_authors, from `/` as the container's
    entrypoint looks), as a fresh start looks; never the name or the email. None when git
    does not run: the `git` check says why. A busy lado.db counts as no LADO author: the
    git servers' line names it."""
    try:
        runtime.git_version()
    except runtime.FolderProblem:
        return None
    with contextlib.suppress(sqlite3.OperationalError):
        if commit_authors.lado() is not None:
            return Check("git author", OK, "LADO's commit author set")
    try:
        own = commit_authors.git_own("/")
    except commit_authors.Unreadable as error:
        return Check("git author", WARN, f"git cannot read its config: {error}")
    if own is not None:
        return Check("git author", OK, "user.name and user.email set")
    return Check(
        "git author",
        WARN,
        "no LADO commit author and no user.name or user.email: agents cannot commit",
        runtime.AUTHOR_HINT.line(),
    )


def _git_fact() -> str:
    """git's version for the System panel and the report: never a path."""
    try:
        version = runtime.git_version()
    except runtime.FolderProblem as problem:
        return "not installed" if problem.kind == "no_git" else "does not run"
    return version.removeprefix("git version ")


def check_agent_env() -> list[Check]:
    """Where agents' environment comes from; the login shell must give it, and soon. Also
    the PATH it starts from, and on WSL that the Windows PATH is left out of it."""
    name = "Agent environment"
    try:
        if agent_env.source() == agent_env.INHERIT:
            detail = f"from the process that starts each agent ({agent_env.SOURCE_VAR}=inherit)"
            return [Check(name, OK, detail)]
        _, seconds = agent_env.timed()
    except agent_env.AgentEnvError as exc:
        return [Check(name, FAIL, str(exc))]
    base = agent_env.base_path()
    start = "the default" if base.source == "default" else base.source
    if base.reason:
        start += f" ({base.reason})"
    check = Check(
        name,
        OK,
        f"from your login shell {os.environ['SHELL']}, resolved in {seconds:.1f} s; "
        f"starting PATH from {start}",
    )
    if seconds > agent_env.SLOW:
        check.level = WARN
        check.hint = (
            "each agent's start waits for your shell this long; make its startup files faster"
        )
    if not base.wsl:
        return [check]
    windows = Check(
        "Windows PATH",
        INFO,
        "not passed to agents",
        "add a Windows folder to PATH in ~/.profile to give it to them",
    )
    return [check, windows]


def check_config_folders() -> Check:
    """An agent's config folder lives only while the agent runs; one that is left may hold
    an older LADO's kit MCP secrets, or a Codex agent's config.toml with what LADO carried
    from the user's Codex config (its model providers may hold keys)."""
    name = "Agent config folders"
    try:
        stray = runtime.stray_config_dirs()
    except state.SchemaError:
        return Check(name, INFO, NOT_AT_SCHEMA)
    except execution.ExecutionError as exc:
        return Check(name, INFO, f"not checked: {exc}")
    if not stray:
        return Check(name, OK, "only those of running agents")
    paths = ", ".join(map(str, stray))
    return Check(
        name,
        WARN,
        f"left by agents that do not run (they may hold secrets): {paths}",
        f"remove them: rm -rf {shlex.join(map(str, stray))}",
    )


def gui_places() -> tuple[gui_session.Place, gui_session.Place | None] | None:
    """Where this process and LADO's tmux server (None: none runs) are on a Mac; None
    elsewhere."""
    process = gui_session.place()
    if process == gui_session.Place.OTHER:
        return None
    return process, gui_session.server_place(execution.socket())


def check_graphical_session(which: Callable[[str], str | None]) -> Check | None:
    """On a Mac: whether agents run in the graphical session, whose login keychain the
    agent CLIs that keep their login there need (lado.gui_session)."""
    places = gui_places()
    if places is None:
        return None
    name = "Graphical session"
    process, server = places
    detail = f"process: {process.value}, server: {server.value if server else 'none'}"
    if gui_session.Place.UNKNOWN in places:
        return Check(name, INFO, f"not checked: {detail}")
    if server is None:
        text = gui_session.NO_GUI if process == gui_session.Place.NO_GUI else None
    else:
        text = None if server == gui_session.Place.GUI else gui_session.OUTSIDE_GUI
    if text is None:
        return Check(name, OK, detail)
    users = providers.keychain_users(dict(os.environ), which)
    return Check(name, WARN if users else INFO, detail, gui_session.fill(text, users))


def check_artifacts() -> Check:
    """What the artifact store holds, and its content no record refers to that a forget
    would remove (from a crash, or a forget that could not remove it yet)."""
    name = "Artifacts"
    if state.schema_version() is None:
        return Check(name, OK, "none")  # no lado.db: the check makes none
    try:
        usage = artifacts.store().usage()
    except state.SchemaError:
        return Check(name, INFO, NOT_AT_SCHEMA)
    detail = (
        f"{_count(usage.artifacts, 'artifact')}, {_count(usage.records, 'record')}, "
        f"{_megabytes(usage.bytes)}"
    )
    if not usage.orphans:
        return Check(name, OK, detail)
    files = "file" if usage.orphans == 1 else "files"
    return Check(
        name,
        WARN,
        f"{detail}; {usage.orphans} {files} no record refers to ({_megabytes(usage.orphan_bytes)})",
        "removed by the next lado forget",
    )


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def _megabytes(size: int) -> str:
    return f"{size / 2**20:.1f} MB"


# A check that cannot read lado.db for its schema; the line `lado.db` (check_database) says
# why and what to do, once.
NOT_AT_SCHEMA = "not checked: lado.db is not at this LADO's schema (see lado.db)"


def check_database() -> Check | None:
    """lado.db when it is not at this LADO's schema, None when it is or there is none.
    doctor never migrates (cli.NOT_MIGRATING) and this reads only: an older lado.db is
    upgraded by the next `lado ls` or `lado start`, unless sessions run on it
    (runtime.migration_due, by which those commands refuse)."""
    name = "lado.db"
    refused = state.read_schema_refusal()
    if refused is None:
        return None
    kind, text = refused
    if kind == state.NEWER:
        return Check(name, WARN, text)
    if kind == state.INCOMPATIBLE:
        return Check(name, FAIL, text)
    try:
        due = runtime.migration_due()
    except execution.ExecutionError as exc:  # no tmux: the tmux line says so; the rest is reported
        return Check(
            name,
            WARN,
            f"schema {state.schema_version()}, this LADO knows {state.SCHEMA_VERSION}; the "
            f"sessions running on it not checked: {exc}",
        )
    if due is None:  # upgraded since by another lado command
        return None
    version, running = due
    schemas = f"schema {version}, this LADO knows {state.SCHEMA_VERSION}"
    if not running:
        return Check(
            name,
            INFO,
            f"{schemas}: lado ls or lado start upgrades it (its backup goes to backups/)",
        )
    names = ", ".join(f'"{s}"' for s in running)
    return Check(
        name,
        WARN,
        f"{schemas}, and the sessions {names} run on it",
        "stop them with lado stop --all (it upgrades lado.db), then lado start",
    )


HOME_CLOSED = "{path}, closed to other users"
HOME_NOT_MADE = "{path}, not made yet: LADO makes it closed to others"
HOME_OPEN = "{path} is open to other users (mode {mode:o})"
HOME_OPEN_HINT = "close it: chmod 700 {quoted} (lado start does it too)"
HOME_OTHERS = (
    "{path} belongs to {owner}, not to you: LADO leaves it as it is, and other users may read it"
)
HOME_OTHERS_HINT = (
    "make it yours and close it: sudo chown {user} {quoted} && chmod 700 {quoted}, or set "
    "LADO_HOME to a folder of your own"
)


def _account(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def check_home() -> Check:
    """Whether LADO_HOME is closed to other users: its group and others have no permission.
    Reads only: `lado start` and `lado server` close the user's own (state.close_home)."""
    name = "LADO's folder"
    path = state.home_path()
    try:
        st = path.stat()
    except FileNotFoundError:
        return Check(name, OK, HOME_NOT_MADE.format(path=path))
    except OSError as exc:
        return Check(name, WARN, f"{path} cannot be checked ({exc.strerror})")
    if not st.st_mode & 0o077:
        return Check(name, OK, HOME_CLOSED.format(path=path))
    quoted = shlex.quote(str(path))
    if st.st_uid == os.getuid():
        mode = stat.S_IMODE(st.st_mode)
        return Check(
            name, WARN, HOME_OPEN.format(path=path, mode=mode), HOME_OPEN_HINT.format(quoted=quoted)
        )
    return Check(
        name,
        WARN,
        HOME_OTHERS.format(path=path, owner=_account(st.st_uid)),
        HOME_OTHERS_HINT.format(user=_account(os.getuid()), quoted=quoted),
    )


SERVER_TIMEOUT = 2.0  # seconds the Agent API's socket has to answer doctor's one request


def _agent_api_answers(path: os.PathLike) -> str | None:
    """None when the Agent API at the socket `path` answers `GET /` with any status line
    (its entry answers 404 before it reads any state); else why not."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(SERVER_TIMEOUT)
            sock.connect(str(path))
            sock.sendall(b"GET / HTTP/1.1\r\nHost: agent-api\r\nConnection: close\r\n\r\n")
            first = sock.recv(64)
    except TimeoutError:
        return f"no answer in {SERVER_TIMEOUT:g}s"
    except OSError as exc:  # no socket, nothing listening, ...: as the agents' client says
        return agent_client.why_unreachable(exc)
    return None if first.startswith(b"HTTP/") else "no HTTP answer"


def check_server() -> Check:
    """Whether the LADO server of LADO_HOME runs and its Agent API answers on its socket: a
    server that runs must answer (FAIL), and one that does not run is FAIL only while
    sessions run (server_run.sessions_needing), as it runs only while sessions do. Starts
    nothing and makes no LADO_HOME; a server that died is journaled by the look
    (server_run.running)."""
    from lado.server import agent_socket
    from lado.server import run as server_run  # FastAPI loads only for the server's checks

    name = "LADO server"
    made = state.home_path().is_dir()
    info = server_run.running() if made else None
    if info is None:
        # Sessions only from a lado.db there is: reading them would make one.
        has_db = made and state.schema_version() is not None
        if has_db and server_run.sessions_needing():
            return Check(
                name,
                FAIL,
                "not running; the running sessions' agents need it",
                "an agent's hook or lado start starts it; by hand: lado ui",
            )
        return Check(name, INFO, "not running (a session's start starts it)")
    path = agent_socket.socket_path(state.home_path(), os.getuid())
    why = _agent_api_answers(path)
    if why is None:
        detail = f"running at {info['url']} (pid {info['pid']}), its Agent API answers"
        if server_run.other_version(info):
            other = f", but it is version {info.get('version')}, not this LADO's {lado.__version__}"
            hint = "lado start or lado attach restarts it; by hand: lado server stop --force"
            return Check(name, WARN, detail + other, hint)
        return Check(name, OK, detail)
    detail = f"running (pid {info['pid']}), but its Agent API does not answer at {path}: {why}"
    return Check(name, FAIL, detail)


def check_lado() -> Check:
    """This LADO's version, whether a newer one is out (update.check: once a day) and
    whether it runs in a container."""
    checked = update.check()
    version = update.shown(lado.__version__)
    where = ", in a container" if update.in_container() else ""
    if checked is None:
        return Check("LADO", OK, f"{version} (no update check: LADO_NO_UPDATE_CHECK=1){where}")
    hints = [h for h in (update.available_line(checked), checked.error) if h]
    if hints:
        return Check("LADO", WARN, f"{version}{where}", "; ".join(hints))
    return Check("LADO", OK, f"{version}, the latest version{where}")


@dataclass(frozen=True)
class KitFact:
    name: str
    version: str  # "" when it does not load
    origin: str  # "built-in", "<marketplace> marketplace", "git" or "folder": never a path


@dataclass
class System:
    """The facts of this machine and LADO the UI's system panel shows and `report` gives
    for an issue."""

    version: str
    python: str
    os: str
    machine: str
    installer: str | None  # update.Installer.kind, None without one
    home: str
    home_set: bool  # LADO_HOME is set
    schema: int | None  # lado.db's, None without one
    tmux: str  # its version, "version unknown" or "not installed"
    git: str  # its version, "not installed" or "does not run"
    tmux_socket: str
    # Where this process and LADO's tmux server are on a Mac (gui_places); None elsewhere.
    gui_session: tuple[gui_session.Place, gui_session.Place | None] | None
    providers: list[tuple[providers.Provider, ProviderStatus]]
    kits: list[KitFact]
    sessions: dict[str, int]  # running, stopped, gone
    check: update.Check | None
    last: update.Result | None
    statistics: telemetry.State | None = None  # whether LADO sends usage statistics
    container: bool = False  # update.in_container()


def statistics_line(found: telemetry.State) -> str:
    """The report's word on usage statistics: on, off, not chosen, or why off."""
    if found.off_by:
        return f"off by {found.off_by}"
    if not found.endpoint:
        return "off: no endpoint"
    return found.chosen or "not chosen"


def _os_name() -> str:
    if platform.system() == "Darwin":
        return f"macOS {platform.mac_ver()[0]}"
    if platform.system() == "Linux":
        try:
            return platform.freedesktop_os_release()["PRETTY_NAME"]
        except (OSError, KeyError, AttributeError):  # AttributeError: Python 3.10
            return f"Linux {platform.release()}"
    return f"{platform.system()} {platform.release()}"


def _kit_facts() -> list[KitFact]:
    usable = state.schema_version() == state.SCHEMA_VERSION
    facts = []
    for found in [*(kits.installed_kits() if usable else []), *kits.builtin_kits()]:
        try:
            version = found.load().version or ""
        except kits.KitError:
            version = ""
        row = found.installed
        if row is None:
            origin = "built-in"
        elif row.marketplace:
            origin = f"{row.marketplace} marketplace"
        else:
            origin = "git" if row.address else "folder"
        facts.append(KitFact(found.name, version, origin))
    return facts


def _session_counts() -> dict[str, int]:
    counts = {"running": 0, "stopped": 0, "gone": 0}
    if state.schema_version() != state.SCHEMA_VERSION:
        return counts
    for sess in state.list_sessions():
        status = runtime.session_status(sess)
        if status == runtime.SessionStatus.STOPPED:
            counts["stopped"] += 1
        elif status == runtime.SessionStatus.TMUX_GONE:
            counts["gone"] += 1
        else:
            counts["running"] += 1
    return counts


def system_info(which: Callable[[str], str | None] = shutil.which) -> System:
    registry = [providers.get(name) for name in providers.names()]
    with ThreadPoolExecutor(len(registry)) as pool:  # each runs its `--version`
        statuses = list(pool.map(lambda p: provider_status(p, which), registry))
    tmux_check = check_tmux(which)
    found = tmux.parse_version(tmux_check.detail) if tmux_check.level != FAIL else None
    installer = update.installer()
    return System(
        version=lado.__version__,
        python=platform.python_version(),
        os=_os_name(),
        machine=platform.machine(),
        installer=installer.kind if installer else None,
        home=str(state.home()),
        home_set=bool(os.environ.get("LADO_HOME")),
        schema=state.schema_version(),
        # Never the check's detail: it may name tmux's path.
        tmux=tmux_check.detail.removeprefix("tmux ")
        if found
        else "not installed"
        if tmux_check.level == FAIL
        else "version unknown",
        tmux_socket=execution.socket(),
        git=_git_fact(),
        gui_session=gui_places(),
        providers=list(zip(registry, statuses, strict=True)),
        kits=_kit_facts(),
        sessions=_session_counts(),
        check=update.check(),
        last=update.read_result(),
        statistics=telemetry.state(),
        container=update.in_container(),
    )


@dataclass(frozen=True)
class ServerState:
    """The UI server as the report names it: whether it is open to the network, and how
    long it has run (None when the asker cannot tell, as the CLI)."""

    open_to_network: bool
    up_seconds: float | None


def _server_line(server: ServerState | None, container: bool = False) -> str:
    if server is None:
        return "not running"
    if container:  # the port's publication, not the address, decides who reaches it
        place = "in a container"
    else:
        place = "open to the network" if server.open_to_network else "loopback only"
    if server.up_seconds is None:
        return f"running, {place}"
    return f"{place}, up {_duration(server.up_seconds)}"


def report(system: System, server: ServerState | None) -> str:
    """The system info as Markdown for an issue: no address, path, repository, session
    name, token or message (the human's rule), only whether the server runs and is open
    to the network and whether LADO_HOME is set."""
    installer = system.installer or "no uv tool or pipx install"
    if system.container:
        installer += ", in a container"
    lines = [
        "### LADO system info",
        f"- LADO {update.shown(system.version)} ({installer}), Python {system.python}",
        f"- OS: {system.os} ({system.machine})",
        f"- Update: {_update_line(system.check)}",
        *([f"- Statistics: {statistics_line(system.statistics)}"] if system.statistics else []),
        f"- Server: {_server_line(server, system.container)}, "
        f"schema {system.schema if system.schema else 'none'}",
        f"- Home: {'LADO_HOME set' if system.home_set else 'default home'}",
        f"- tmux: {system.tmux}, socket {system.tmux_socket}",
        f"- git: {system.git}",
    ]
    if system.gui_session:
        process, server = system.gui_session
        where = f"server {server.value}" if server else "no tmux server"
        lines.append(f"- Graphical session: process {process.value}, {where}")
    lines.append("- Providers:")
    for provider, status in system.providers:
        if not status.installed:
            lines.append(f"  - {provider.name}: not installed")
            continue
        if not status.version:  # never the check's detail: it may name the CLI's path
            lines.append(f"  - {provider.name}: installed, version unknown")
            continue
        tested = f" (tested {status.tested_version})" if status.tested_version else ""
        untested = ": untested version" if status.warning else ""
        lines.append(f"  - {provider.name}: {status.version}{tested}{untested}")
    kits = ", ".join(
        f"{k.name}{' ' + k.version if k.version else ''} ({k.origin})" for k in system.kits
    )
    lines.append(f"- Kits: {kits or 'none'}")
    counts = system.sessions
    sessions = f"{counts['running']} running, {counts['stopped']} stopped"
    lines.append(f"- Sessions: {sessions}" + (f", {counts['gone']} gone" if counts["gone"] else ""))
    last = system.last
    if last and last.problem:
        lines.append(f"- Last update: {last.problem}")
    elif last:
        day = (last.ended_at or last.started_at)[:10]
        lines.append(f"- Last update: {last.from_} → {last.to}, {last.outcome} ({day})")
    return "\n".join(lines) + "\n"


def _update_line(checked: update.Check | None) -> str:
    if checked is None:
        return "no check (LADO_NO_UPDATE_CHECK=1)"
    when = checked.checked_at[:16].replace("T", " ")
    if checked.error:
        return f"the check failed ({when})"
    if checked.available:
        return f"{checked.available} available (checked {when})"
    return f"up to date (checked {when})"


def _duration(seconds: float) -> str:
    minutes = max(0, int(seconds)) // 60
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 24 * 60:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{minutes // (24 * 60)} d {minutes // 60 % 24} h"


def check_workspace() -> Check:
    """The workspace, the folder the New session window, a clone and projects start from:
    where it comes from (LADO_REPOS or the default), or why LADO ignores LADO_REPOS."""
    name = "Workspace"
    folder = projects.workspace()
    source = projects.workspace_source()
    if source == "ignored":
        value = os.environ[projects.WORKSPACE_VAR]
        return Check(
            name,
            WARN,
            f"LADO_REPOS is not an absolute path: {value}; LADO uses {folder}",
            "set it to a full path, e.g. ~/repos or /Users/me/repos",
        )
    tag = "(LADO_REPOS)" if source == "LADO_REPOS" else "(default)"
    try:
        problem = projects.workspace_problem(folder, projects.workspace_label())
    except FileNotFoundError:
        return Check(
            name, INFO, f"{folder} {tag}, not made yet: the first clone or project makes it"
        )
    if problem:
        return Check(name, WARN, *problem)
    return Check(name, OK, f"{folder} {tag}")


def check_projects() -> Check | None:
    """The projects once LADO has one or projects/ exists: their folders, the entries of
    projects/ that are no project's, and projects/ that is the human's own folder."""
    name = "Projects"
    where = projects.projects_folder()
    try:
        listed = projects.listed()
    except state.SchemaError:  # doctor checks lado.db as it is: no migration
        return Check(name, INFO, NOT_AT_SCHEMA)
    if not listed and not os.path.lexists(where):
        return None
    if not where.is_dir():
        if os.path.lexists(where):
            return Check(name, WARN, f"{where} is not a folder")
    elif own := projects.owned_by_human():
        return Check(
            name,
            WARN,
            f"{where} is your own folder (it holds {projects.names(own)}): LADO cannot make "
            "projects there",
        )
    findings = [f"{p.id}: folder not found {folder}" for p, folder, found in listed if not found]
    if foreign := projects.foreign():
        findings.append(f"foreign folder in projects/: {projects.names(foreign)}")
    if findings:
        return Check(name, WARN, "; ".join(findings))
    return Check(name, OK, f"{len(listed)} in {where}")


SECRETS_HINT = (
    "to give the agents variables: LADO_SECRETS=./secrets in compose's .env and "
    "mkdir -m 700 secrets (docker run: -v <folder>:/run/secrets:ro); "
    "docs/install.md#the-agents-variables"
)


def check_outside() -> Check | None:
    """The outside folder (LADO_ENV_DIR) when it is set: the names it gives the agents,
    never a value, and each file it does not use with why. In LADO's container no secrets
    is the usual start, so the line says how to give them."""
    if not os.environ.get(agent_env.ENV_DIR_VAR):
        return None
    name = "Variables from outside"
    found = agent_env.outside()
    if found.unused and found.unused[0].startswith("variable folder "):
        return Check(name, WARN, found.unused[0])  # the folder itself is not used
    if not os.path.isdir(found.folder):  # none there, or the null device (compose's default)
        if update.in_container():
            return Check(name, INFO, f"{found.folder}: none", SECRETS_HINT)
        return Check(name, INFO, f"{found.folder}: no folder")
    detail = f"{found.folder}: {', '.join(sorted(found.values)) or 'none'}"
    if not found.unused:
        return Check(name, OK, detail)
    # "variable file <name> in <folder> not used: ..." -> "<name> not used: ..."
    files = [
        line.removeprefix("variable file ").replace(f" in {found.folder} not used: ", " not used: ")
        for line in found.unused
    ]
    return Check(name, WARN, "; ".join([detail, *files]))


def check_lado_secrets() -> Check | None:
    """LADO's secrets (the login variables set in Settings) by name, never a value: each
    file the agents do not get with why, else the names that take the place of the outside
    folder's; none without either."""
    found = agent_env.lado_secrets()
    name = "LADO secrets"
    if found.unused:
        where = agent_env.lado_secrets_folder()
        lines = [f"{file or 'the folder'} not used: {reason}" for file, reason in found.unused]
        return Check(name, WARN, f"{'; '.join(lines)} ({where})")
    over = sorted(found.values.keys() & agent_env.outside().values.keys())
    if not over:
        return None
    return Check(name, INFO, f"{', '.join(over)} overrides {agent_env.ENV_DIR_VAR}")


def check_project_variables() -> Check | None:
    """The projects whose variables or secrets take the place of the outside folder's (by
    name, never a value) for their sessions' agents; none without such a name or a lado.db
    to read."""
    if not agent_env.outside().values or state.schema_version() is None:
        return None
    try:
        found = [(p.id, projects.overrides(p.id)) for p in state.list_projects()]
    except state.SchemaError:  # doctor reads lado.db as it is: no migration
        return None
    lines = [
        f"{id} overrides {', '.join(names)} of {agent_env.ENV_DIR_VAR}"
        for id, names in found
        if names
    ]
    return Check("Project variables", INFO, "; ".join(lines)) if lines else None


def check_project_secrets() -> Check | None:
    """Each file of a project's secrets folder its agents do not get, and each such folder
    not used, by project and name with why (lado.project_secrets.read), never a value; none
    when all are used or without a lado.db to read."""
    if state.schema_version() is None:
        return None
    try:
        ids = [p.id for p in state.list_projects()]
    except state.SchemaError:  # doctor reads lado.db as it is: no migration
        return None
    lines = [
        f"{id}: {name or 'secrets folder'} not used: {reason}"
        for id in ids
        for name, reason in project_secrets.unused(id)
    ]
    return Check("Project secrets", WARN, "; ".join(lines)) if lines else None


def check_model_servers(
    probes: dict[str, model_servers.Probe | str] | None = None,
) -> Check | None:
    """The saved model servers (lado.model_settings), all probed at once with their keys:
    which answer, which do not and why, each configured model on a server whose list lacks
    its model, each key file that is not a regular file of mode
    600, and each folder of the keys' that is no saved server's (left over, by a lado.db
    rolled back or a removal the disk refused). Never FAIL: a server in the network being
    off is not LADO's to fix. None with neither a server nor a left-over folder; lado.db is
    read as it is, never made or migrated. `probes` gets each server's probe by its id, or the
    line of why it failed, for check_default_models."""
    name = "Model servers"
    probes = {} if probes is None else probes
    servers: list[state.ModelServer] = []
    if state.schema_version() is not None:
        try:
            servers = state.model_servers()
        except state.SchemaError:
            return Check(name, INFO, NOT_AT_SCHEMA)
    keys = state.home_path() / model_settings.KEYS
    try:
        folders = sorted(os.listdir(keys))
    except OSError:  # none yet, or not a folder: no key was written there
        folders = []
    ids = {server.id for server in servers}
    left = [
        f"left over: {keys / entry} (no saved server's)" for entry in folders if entry not in ids
    ]
    if not servers and not left:
        return None

    models = state.models() if servers else []

    def probed(server: state.ModelServer) -> tuple[bool, list[str]]:
        try:
            found = probes[server.id] = model_settings.probe_saved(server)
        except (model_servers.ProbeError, model_settings.Refused) as exc:
            text = str(exc)
            if text.startswith(server.address + " "):
                why = f"{server.name} {text.removeprefix(server.address + ' ')}"
            else:
                why = f"{server.name}: {text}"
            probes[server.id] = why
            return False, [why]
        gone = [
            f'model "{model.name}" ({model.model}) is not in {server.name}\'s list of models'
            for model in models
            if model.server == server.id
            and found.models is not None
            and model.model not in found.models
        ]
        # The probe reads the list: a server that lists its models may still fail a chat.
        return not gone, [f"{server.name} lists its models ({found.kind})", *gone]

    with ThreadPoolExecutor(max_workers=max(1, len(servers))) as pool:
        answers = list(pool.map(probed, servers))
    files = [line for server in servers if (line := _key_file_problem(server))]
    lines = [text for _, texts in answers for text in texts] + files + left
    fine = all(ok for ok, _ in answers) and not files and not left
    return Check(name, OK if fine else WARN, "; ".join(lines))


def check_default_models(probes: dict[str, model_servers.Probe | str]) -> Check | None:
    """Whether each agent CLI's default model can start, by `probes` of check_model_servers,
    asking no server again: a server whose probe failed, one whose list lacks the model, a
    built-in name its CLI no longer lists, the agents' environment read once for those lists.
    Never FAIL: the start refuses it, with its way out, and `Agent environment` says why an
    environment cannot be read. None with no default; lado.db is read as it is, never made or
    migrated."""
    name = "Default models"
    if state.schema_version() is None:
        return None
    try:
        defaults = model_settings.defaults()
        by_name = {server.name: server for server in state.model_servers()}
    except state.SchemaError:
        return None
    if not defaults:
        return None
    layers: agent_env.Layers | agent_env.AgentEnvError | None = None
    lines = []
    for default in defaults:
        title = model_settings.cli_title(default.ref.cli)
        said = f"{title}'s default {default.name}"
        if default.server is not None:
            found = probes.get(by_name[default.server].id, f"{default.server} was not asked")
            if isinstance(found, str):
                lines.append(f"{said}: {found}")
            elif found.models is not None and default.model not in found.models:
                lines.append(f"{said}: {default.model} is not in {default.server}'s list of models")
        elif default.ref.cli in providers.names():
            if layers is None:
                try:
                    layers = agent_env.layers()
                except agent_env.AgentEnvError as exc:
                    layers = exc
            if isinstance(layers, agent_env.AgentEnvError):
                lines.append(f"{said}: LADO cannot check it: {layers}")
                continue
            provider = providers.get(default.ref.cli)
            listed = provider.model_list(agent_env.merge(layers, provider.login_variables))
            if model_check.verdict(provider, default.model, listed).kind == model_check.REFUSED:
                lines.append(f"{said}: its list no longer has it")
    if lines:
        return Check(name, WARN, "; ".join(lines))
    words = [f"{model_settings.cli_title(d.ref.cli)}: {d.name}" for d in defaults]
    return Check(name, OK, "; ".join(words))


def check_git_servers() -> list[Check]:
    """A line per saved git server, by the check of `lado git-server check`, all asked at
    once (git_servers.check: at most about 10 s each), saving no login: doctor writes
    nothing. Never FAIL: a server that does not answer, a token file that is gone or an
    address this LADO no longer takes is its own warning. No line with no server; lado.db is
    read as it is, never made or migrated."""
    if state.schema_version() is None:
        return []
    try:
        servers = state.git_servers()
    except state.SchemaError:
        return [Check("git servers", INFO, NOT_AT_SCHEMA)]
    if not servers:
        return []

    def checked(server: state.GitServer) -> Check:
        name = f"git server {server.address}"
        try:
            found = git_servers.check(git_servers.address(server.address), save_login=False)
        except git_servers.Refused as refused:
            return Check(name, WARN, str(refused), refused.hint)
        except ValueError as exc:  # BadAddress: the address rule changed since it was saved
            return Check(
                name,
                WARN,
                f"its saved address is not taken any more ({exc})",
                f"remove it: {git_servers.REMOVE} {server.address}",
            )
        except OSError as exc:
            return Check(name, WARN, f"not checked: {exc}")
        if found.outcome == "ok" and found.tool_missing:  # git works, its tool cannot
            at = git_servers.address(server.address)
            return Check(name, WARN, found.text, git_servers.replace_hint(found.kind, at))
        if found.outcome == "ok":
            return Check(name, OK, found.text)
        if found.offer is not None:  # trusted only by the human's choice, never here
            trust = (
                f"trust it: lado git-server check {server.address}, or Check in Settings → "
                "Git servers"
            )
            return Check(name, WARN, found.text, trust)
        return Check(name, WARN, found.text, found.hint)

    def gh(server: state.GitServer) -> list[Check]:
        # gh gets no certificate: said for a GitHub server that has one, as a launch says it.
        return [Check("gh", INFO, line) for line in git_servers.gh_without_certificate([server])]

    with ThreadPoolExecutor(max_workers=len(servers)) as pool:
        lines = list(pool.map(checked, servers))
    return [
        found for server, line in zip(servers, lines, strict=True) for found in (line, *gh(server))
    ]


BUSY = Check("git servers", WARN, "not checked: lado.db is busy")
GITHUB_OUTSIDE = "GitHub login outside LADO"
GIT_SERVERS_PAGE = "Settings → Git servers"
GH_WAIT = 10  # seconds `gh auth token` may take


def _layer_words(layer: int, name: str, folder: str) -> str:
    if layer == 0:
        return f"{name} of your shell"
    if layer == 1:
        return f"{name} in {folder}"
    return f"{name} of LADO's secrets"


def _unused(
    layers: agent_env.Layers | None,
    folder: str,
    found: Mapping[str, Mapping[str, str]],
    names: Sequence[str] | None = None,
) -> list[str]:
    """Each variable of `names` (GitHub's but GH_CONFIG_DIR, which is no login itself) a
    layer of the agents (`layers`, None when the shell could not be read) or a project's
    variables or secrets (`found`, by id) sets, which no agent gets: `GH_TOKEN in <folder>`,
    `GH_TOKEN of your shell`, `GH_TOKEN of project <id>`; never a value."""
    if names is None:
        names = [n for n in agent_env.GITHUB_VARIABLES if n != "GH_CONFIG_DIR"]
    lines = []
    for index, layer in enumerate(layers[:3] if layers else ()):
        lines += [_layer_words(index, n, folder) for n in names if layer.get(n)]
    for id, values in sorted(found.items()):
        lines += [f"{n} of project {id}" for n in names if n in values]
    return lines


def _gh_token(env: Mapping[str, str]) -> str | None:
    """What `gh auth token --hostname github.com` prints in `env`; None for no gh, no login,
    or a gh that fails or does not answer within GH_WAIT seconds."""
    gh = shutil.which("gh", path=env.get("PATH", ""))
    if gh is None:
        return None
    try:
        result = subprocess.run(
            [gh, "auth", "token", "--hostname", "github.com"],
            env=dict(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=GH_WAIT,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    token = result.stdout.strip()
    return token if result.returncode == 0 and token else None


def _own_login(layers: agent_env.Layers) -> bool:
    """Whether the GitHub CLI holds a login of its own in the agents' layers, run without
    their token variables, in their GH_CONFIG_DIR: one agents do not get."""
    env = {k: v for layer in layers[:3] for k, v in layer.items()}
    config = env.get("GH_CONFIG_DIR")
    env = {k: v for k, v in env.items() if k not in agent_env.GITHUB_VARIABLES}
    if config:
        env["GH_CONFIG_DIR"] = config
    env["GH_PROMPT_DISABLED"] = "1"
    return _gh_token(env) is not None


def _github_missing() -> bool:
    """Whether github.com is known not to be saved: no lado.db, or one read as it is without
    it. A lado.db of another schema (before its migration, after going back) is not read, so
    nothing is known."""
    try:
        if state.schema_version() is None:
            return True
        return state.git_server_by_host(git_servers.address(github.DOTCOM).key) is None
    except state.SchemaError:
        return False


def check_github_login() -> list[Check]:
    """Each GitHub variable of the agents' layers or of a project that no agent gets, by
    name, then the GitHub CLI's own login when it holds one, with the way to add github.com
    while it is not saved; never a value. lado.db is read as it is."""
    lines = []
    layers = _agents_layers()
    found = {}
    if state.schema_version() is not None:
        with contextlib.suppress(state.SchemaError):
            found = {p.id: project_secrets.layer(p.id) for p in state.list_projects()}
    names = _unused(layers, agent_env.outside().folder, found)
    if names:
        detail = f"{', '.join(names)} set but not used: github.com takes its token from "
        lines.append(Check(GITHUB_OUTSIDE, WARN, detail + GIT_SERVERS_PAGE))
    if layers is not None and _own_login(layers):
        detail = "the GitHub CLI's own login is not used by agents"
        if _github_missing():
            detail += f": add github.com in {GIT_SERVERS_PAGE}"
        lines.append(Check(GITHUB_OUTSIDE, INFO, detail))
    return lines


def _agents_layers() -> agent_env.Layers | None:
    try:
        return agent_env.layers()
    except agent_env.AgentEnvError:  # the agents' environment line says why
        return None


def check_host_tools() -> list[Check]:
    """A line per tool of the saved servers' kinds (git_kinds), named by the tool, on the
    agents' PATH as a launch finds it (git_servers.tool_state): ok with its `--version`
    line, warn when it is missing or older than its kind's oldest; never FAIL. No line with
    no server; lado.db is read as it is."""
    if state.schema_version() is None:
        return []
    try:
        servers = state.git_servers()
    except state.SchemaError:
        return []
    layers = _agents_layers()
    env = agent_env.merge(layers) if layers is not None else dict(os.environ)
    lines = []
    for kind in git_kinds.KINDS:
        theirs = [s.address for s in servers if s.kind == kind.name]
        if not theirs:
            continue
        found = git_servers.tool_state(kind, env)
        what, hint = git_servers.tool_problem(kind, found, theirs)
        if what:
            lines.append(Check(kind.tool, WARN, what, hint))
        else:
            lines.append(Check(kind.tool, OK, found.line or "on the agents' PATH"))
    return lines


GITLAB_OUTSIDE = "GitLab login outside LADO"
GITLAB_SETTINGS = "a GitLab takes its token from Settings → Git servers"
GLAB_KEPT_TOKENS = ("OAUTH_TOKEN",)  # a token glab reads that agents still get
# A login in glab's own configuration: a token that is not empty, or one in the keyring.
GLAB_LOGIN = re.compile(
    r"^[ \t]*(token:[ \t]*(?!\"\"|''|#)\S|use_keyring:[ \t]*true\b)", re.MULTILINE
)


def _glab_own_config(layers: agent_env.Layers | None) -> str:
    """The text of the human's own glab configuration (its GLAB_CONFIG_DIR, else
    XDG_CONFIG_HOME's or ~/.config's `glab-cli`), "" for none it reads."""
    env: dict[str, str] = dict(os.environ)
    for layer in layers or ():
        env.update(layer)
    folder = env.get("GLAB_CONFIG_DIR") or os.path.join(
        env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", ""), ".config"), "glab-cli"
    )
    try:
        with open(os.path.join(folder, "config.yml"), encoding="utf-8", errors="replace") as file:
            return file.read(1 << 20)
    except OSError:
        return ""


def check_gitlab_login() -> list[Check]:
    """Each GitLab variable of the agents' layers or of a project, which no agent gets
    (agent_env.GITLAB_VARIABLES), by name, then the GitLab CLI's own login when its
    configuration holds one, read as text; never a value, no glab run, no network."""
    layers = _agents_layers()
    found = {}
    if state.schema_version() is not None:
        with contextlib.suppress(state.SchemaError):
            found = {p.id: project_secrets.layer(p.id) for p in state.list_projects()}
    folder = agent_env.outside().folder
    names = _unused(layers, folder, found, agent_env.GITLAB_VARIABLES)
    lines = []
    if names:
        detail = f"{', '.join(names)} set but not used: {GITLAB_SETTINGS}"
        lines.append(Check(GITLAB_OUTSIDE, WARN, detail))
    # Agents keep OAUTH_TOKEN, which other tools read too (agent_env.GITLAB_VARIABLES); glab
    # sends it to a GitLab not in the list.
    if kept := _unused(layers, folder, found, GLAB_KEPT_TOKENS):
        detail = (
            f"{', '.join(kept)} reaches agents: their glab sends it to a GitLab not in "
            "Settings → Git servers (gitlab.com by default)"
        )
        hint = "remove it from the agents' environment unless another tool needs it"
        lines.append(Check(GITLAB_OUTSIDE, WARN, detail, hint))
    if GLAB_LOGIN.search(_glab_own_config(layers)):
        detail = "the GitLab CLI's own login is not used by agents"
        lines.append(Check(GITLAB_OUTSIDE, INFO, detail))
    return lines


def _busy(check: Callable[[], list[Check]]) -> Callable[[], list[Check]]:
    """`check`, whose lado.db locked for longer than its wait is BUSY."""

    def checked() -> list[Check]:
        try:
            return check()
        except sqlite3.OperationalError as exc:
            if not loop.is_locked(exc):
                raise
            return [BUSY]

    return checked


def _key_file_problem(server: state.ModelServer) -> str:
    """What is wrong with the key file of `server`, "" for nothing or no file."""
    path = model_settings.key_folder(server.id) / model_settings.KEY
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return ""
    except OSError as exc:
        return f"the key file of {server.name} cannot be read ({exc.strerror})"
    if not stat.S_ISREG(found.st_mode):
        return f"the key file of {server.name} is not a regular file ({path})"
    mode = stat.S_IMODE(found.st_mode)
    if mode != project_secrets.FILE_MODE:
        return f"the key file of {server.name} has mode {mode:o}, not 600"
    return ""


def run_checks(which: Callable[[str], str | None] = shutil.which) -> list[Check]:
    graphical = check_graphical_session(which)
    projects_found = check_projects()
    outside = check_outside()
    lado_secrets = check_lado_secrets()
    overridden = check_project_variables()
    unused_secrets = check_project_secrets()
    probes: dict[str, model_servers.Probe | str] = {}
    with ThreadPoolExecutor(max_workers=1) as pool:
        # The git servers are asked while the model servers are: doctor waits for the
        # longer of the two, not for both.
        git_lines = pool.submit(_busy(check_git_servers))
        servers = check_model_servers(probes)
        git_servers_found = git_lines.result()
    github = [c for c in _busy(check_github_login)() if c not in git_servers_found]
    host_tools = _busy(check_host_tools)()
    gitlab = _busy(check_gitlab_login)()
    default_models = check_default_models(probes)
    author = check_git_author()
    database = check_database()
    return [
        check_lado(),
        *([database] if database else []),
        check_home(),
        check_server(),
        Check("Python", OK, platform.python_version()),
        check_tmux(which),
        check_git(),
        *([author] if author else []),
        *git_servers_found,
        *[c for c in host_tools if c not in git_servers_found],
        *github,
        *[c for c in gitlab if c not in github],
        check_workspace(),
        *([projects_found] if projects_found else []),
        *([outside] if outside else []),
        *([lado_secrets] if lado_secrets else []),
        *([overridden] if overridden else []),
        *([unused_secrets] if unused_secrets else []),
        *([servers] if servers else []),
        *([default_models] if default_models else []),
        *([graphical] if graphical else []),
        *check_agent_env(),
        check_config_folders(),
        check_artifacts(),
        *with_logins(check_providers(which), check_logins(which)),
    ]


def main() -> int:
    checks = run_checks()
    for check in checks:
        mark = "FAIL" if check.level == FAIL else f"{check.level:<4}"
        print(f"[{mark}] {check.name}: {check.detail}")
        if check.hint:
            print(f"       {check.hint}")
    failed = [c for c in checks if c.level == FAIL]
    if failed:
        print(f"\n{len(failed)} check(s) failed.")
        return 1
    print("\nAll checks passed.")
    return 0
