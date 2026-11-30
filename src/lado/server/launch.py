"""What the New session window asks before a start: a folder's check, a fresh start's
names and folder, the folders of past sessions, the kits a session of a folder can take and
the providers. The decisions stay in the core: whether a folder will do is
runtime.check_repo, a fresh start is lado.scratch, a kit is the one kits.find takes, a
provider's state is doctor.provider_status."""

import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from lado import (
    agent_env,
    commit_authors,
    doctor,
    kits,
    logins,
    project_secrets,
    projects,
    providers,
    runtime,
    scratch,
    setup,
    state,
)
from lado.server import models

SUBFOLDERS = 50  # at most this many subfolders of a folder
RECENT = 10  # at most this many recent folders


def folder_info(path: str, has_db: bool) -> models.FolderInfo:
    path = runtime.full_path(path)
    # Before git: a start there is refused whatever; a missing folder could be made one.
    if refused := projects.refusal(path, fresh=True):
        return models.FolderInfo(
            path=path,
            ok=False,
            problem=str(refused),
            root=None,
            branch=None,
            problem_kind=refused.kind,
            hint=models.hint_info(refused.hint),
            subfolders=[],
            default_name=None,
            name_state=None,
            provider=None,
            project=project_place(path),
        )
    kind, hint = None, None
    try:
        root = runtime.check_repo(path)
        ok, problem = True, None
    except runtime.LadoError as refused:
        ok, problem = False, str(refused)
        if isinstance(refused, runtime.FolderProblem):
            kind = refused.kind
            hint = models.hint_info(refused.hint)
        root = _root_or_none(path)
    fresh = kind in ("missing", "not_repo") and _can_start_from_scratch(path)
    setup = setup_info(path) if kind == "not_repo" and not fresh else None
    # A plain folder becomes its own repository's root once set up: its session's name too.
    named = root or (os.path.realpath(path) if setup else None)
    name = runtime.slug(Path(named).name) if named else None
    return models.FolderInfo(
        path=path,
        ok=ok,
        problem=problem,
        root=root,
        branch=runtime.branch(root) if root else None,
        problem_kind=kind,
        hint=hint,
        subfolders=_subfolders(Path(path)),
        default_name=name,
        free_name=free_name(name, has_db) if name else None,
        name_state=name_state(name, named, has_db) if name and named else None,
        provider=provider_suggestion(root, has_db),
        warning=runtime.outside_workspace(root or path),  # a start judges the root
        scratch=fresh,
        setup=setup,
        commit_author=commit_author(root) if ok and root else None,
    )


def free_name(name: str, has_db: bool) -> str:
    """runtime.free_name; without lado.db every name is free, and none is made to look."""
    return runtime.free_name(name) if has_db else name


def setup_info(path: str) -> models.SetupInfo:
    """What setting the plain folder `path` up would do (lado.setup.preview), for a folder
    `runtime.check_repo` found outside git."""
    found = setup.preview(path)
    refusal = found.refusal
    return models.SetupInfo(
        files=found.files,
        bytes=found.bytes,
        left_out=[
            models.LeftOutInfo(
                path=item.path,
                reason=item.reason,
                size=item.size,
                line=setup.shell_line(item.path),
            )
            for item in found.left_out
        ],
        refusal=(
            models.SetupRefusal(
                kind=refusal.kind, files=refusal.files, bytes=refusal.bytes, line=refusal.line
            )
            if refusal
            else None
        ),
        author=_author(path),
        make=setup.MAKE,
        max_files=setup.MAX_FILES,
    )


def project_place(path: str) -> models.ProjectPlace | None:
    """The project a folder refused inside one is in, for the button that leads to it."""
    place = projects.place(path)
    if place is None:
        return None
    return models.ProjectPlace(id=place.id, title=projects.get(place.id).title, repo=place.repo)


def _can_start_from_scratch(path: str) -> bool:
    try:
        return scratch.check_target(path).state in scratch.CAN_START
    except runtime.LadoError:
        return False


def scratch_target(text: str, path: str | None, has_db: bool) -> models.ScratchTarget:
    """A fresh start of the name `text` in `path` (by default the name's folder in where
    clones go), as the core finds it; it changes nothing."""
    try:
        names, problem = scratch.names(text), None
    except scratch.ScratchError as refused:
        names, problem = None, str(refused)
    if path is not None:
        folder: str | None = runtime.full_path(path)
    else:
        folder = str(scratch.default_folder(names.name)) if names else None
    state, text, hint = None, None, None
    if folder:
        try:
            target = scratch.check_target(folder)
            state, text, hint = target.state, target.text, models.hint_info(target.hint)
        except runtime.FolderProblem:
            pass  # no git that runs: unknown, and `author` says why with its hint
        except runtime.LadoError as refused:  # a folder LADO or git may not read
            text = str(refused)
    return models.ScratchTarget(
        path=folder,
        name=names.name if names else None,
        title=names.title if names else None,
        problem=problem,
        state=state,
        text=text,
        author=_author(folder or str(projects.workspace())),
        name_state=(
            name_state(names.name, os.path.realpath(folder), has_db) if names and folder else None
        ),
        provider=provider_suggestion(None, has_db),  # a new folder has no last session
        warning=runtime.outside_workspace(folder) if folder else None,
        hint=hint,
        project=project_place(folder) if folder and state == "in_project" else None,
    )


def _author(path: str) -> models.ScratchProblem | None:
    """Why nobody signs a fresh start's commit at `path` (the author of the project whose
    folder it is in counts, scratch.author_problem); a git that does not run, or cannot
    read its config, too."""
    place = projects.place(path)
    try:
        problem: runtime.LadoError | None = scratch.author_problem(path, place and place.id)
    except runtime.LadoError as refused:
        problem = refused
    if problem is None:
        return None
    return models.ScratchProblem(
        text=str(problem), hint=models.hint_info(getattr(problem, "hint", None))
    )


def provider_suggestion(root: str | None, has_db: bool) -> models.ProviderSuggestion | None:
    """The provider a new session in `root` takes (runtime.suggested_provider; None: a
    folder with no sessions known), its CLI looked for on the server's PATH; without
    lado.db, by what is installed alone."""
    suggestion = runtime.suggested_provider(root, _installed, history=has_db)
    if suggestion is None:
        return None
    return models.ProviderSuggestion(name=suggestion.provider, reason=suggestion.reason)


def _installed(provider: providers.Provider) -> bool:
    """Whether the server finds the provider's CLI, as GET /api/providers does; no
    `--version`, which each folder check would wait for."""
    return shutil.which(provider.command) is not None


def _root_or_none(path: str) -> str | None:
    if not Path(path).exists():
        return None
    try:
        return runtime.repo_root(path)
    except runtime.LadoError:
        return None


def _subfolders(path: Path) -> list[str]:
    """Its folders but hidden ones, and but LADO's projects/, where no folder is a start."""
    try:
        found = [p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")]
    except OSError:
        return []
    owned = projects.lados_folder()
    names = sorted(p.name for p in found if not owned or os.path.realpath(p) != str(owned))
    return names[:SUBFOLDERS]


def name_state(name: str, root: str, has_db: bool, project: str | None = None) -> models.NameState:
    """Who has the name `name` of a new session in `root`; with `project`, a session of the
    name that is not of that project is elsewhere too: the core resumes none such."""
    sess = state.get_session(name) if has_db else None
    if sess is None:
        return "free"
    if sess.repo != root or (project is not None and sess.project != project):
        return "taken_elsewhere"
    running = (runtime.SessionStatus.RUNNING, runtime.SessionStatus.LOOP_DOWN)
    return "running" if runtime.session_status(sess) in running else "stopped_here"


def recent_folders() -> list[models.RecentFolder]:
    """The folders of past sessions that are still there, each with its latest started
    session, latest first. Inside LADO's projects/, where a new session without a project
    is refused, only a repository of the project of its session, with that project."""
    owned = projects.lados_folder()
    found: dict[str, models.RecentFolder] = {}
    seen: set[str] = set()
    for sess in state.sessions_by_start():
        if sess.repo in seen:
            continue
        seen.add(sess.repo)
        if not Path(sess.repo).is_dir():
            continue
        place = None
        if owned and Path(os.path.realpath(sess.repo)).is_relative_to(owned):
            place = project_place(sess.repo)
            if place is None or place.repo is None or place.id != sess.project:
                continue
        found[sess.repo] = models.RecentFolder(
            path=sess.repo, session=models.session_info(sess), project=place
        )
        if len(found) == RECENT:
            break
    return list(found.values())


def kit_infos(has_db: bool) -> list[models.KitInfo]:
    """The kit of each name the lookup takes, the same for every folder; one that does not
    load is there too, with why. Without lado.db no kit is installed (and none is made)."""
    try:
        listed = kits.available(with_installed=has_db)
    except kits.KitError as exc:
        raise runtime.LadoError(str(exc)) from exc
    infos = []
    for found, shadowed_by in listed:
        if shadowed_by is not None:
            continue
        try:
            kit = found.load()
        except kits.KitError as exc:
            infos.append(
                models.KitInfo(
                    name=found.name, version="", description="", valid=False, problem=str(exc)
                )
            )
            continue
        infos.append(
            models.KitInfo(
                name=kit.name,
                version=kit.version,
                description=kit.description,
                valid=True,
                problem=None,
            )
        )
    return infos


def provider_infos(project: str | None = None, has_db: bool = True) -> list[models.ProviderInfo]:
    """Each provider of the registry, its CLI checked anew (`<cli> --version`), all at once,
    and whether it lacks the login its agents need in the environment the agents of
    `project` (or of no project) start from, as a new session's start reads it
    (runtime.check_login) for the CLI's own models, whatever its default; and whether it can
    still start without it on a saved model of a server that takes the CLI's whole process,
    which needs none. The model picked in the window is checked by its own call
    (model_entries.check_session_model). NoSuchProject for an unknown `project`."""
    if project is not None:
        projects.get(project)
    registry = [providers.get(name) for name in providers.names()]
    try:
        layers: agent_env.Layers | None = runtime.agent_layers(project)
    except runtime.LadoError:
        layers = None  # the start says why itself
    # Read here, not in `one`: its threads must not all open a lado.db that may be new.
    saved = {m.cli for m in state.models()} if has_db else set()

    def one(provider: providers.Provider) -> models.ProviderInfo:
        info = provider_info(provider)
        if layers is not None and info.installed:
            env = runtime.agents_env(layers, provider)
            info.login_missing = logins.refusal(provider, env, logins.SESSION) is not None
            info.starts_on_server = (
                info.login_missing and provider.external_whole_process and provider.name in saved
            )
        return info

    with ThreadPoolExecutor(len(registry)) as pool:
        return list(pool.map(one, registry))


# Seconds the server keeps a provider's list of models (Provider.model_list): typing in the
# Model field checks each text against it, without running the CLI's command again. Only a
# list it could read: one that could not be read (a command that failed or ran over its
# time, a CLI with aliases only) is read again at the next check, as the CLI may be fixed.
MODEL_LIST_KEPT = 60
_model_lists: dict[tuple[str, str | None], tuple[float, providers.base.ModelList]] = {}
_model_lists_lock = threading.Lock()


def forget_model_lists() -> None:
    with _model_lists_lock:
        _model_lists.clear()


def model_list(
    provider: providers.Provider, project: str | None = None, fresh: bool = False
) -> providers.base.ModelList:
    """The CLI's aliases and list of models in the environment of the agents of `project`
    (or of none), kept MODEL_LIST_KEPT seconds once read (`fresh`: read now, and kept);
    LadoError for an environment that cannot be read. Settings → Agent CLIs' picker takes it too
    (lado.server.model_entries)."""
    key, now = (provider.name, project), time.monotonic()
    with _model_lists_lock:
        kept = _model_lists.get(key)
    if kept and now - kept[0] < MODEL_LIST_KEPT and not fresh:
        return kept[1]
    env = runtime.agents_env(runtime.agent_layers(project), provider)
    listed = provider.model_list(env)
    if listed.models is not None:
        with _model_lists_lock:
            _model_lists[key] = (now, listed)
    return listed


def mode_words(provider: providers.Provider) -> list[models.ModeWordsInfo]:
    """The provider's permission modes in its own words (Provider.mode_words)."""
    return [
        models.ModeWordsInfo(
            value=mode,
            title=words.title,
            summary=words.summary,
            description=words.description,
            risky=words.risky,
        )
        for mode, words in provider.mode_words()
    ]


def provider_info(
    provider: providers.Provider, status: doctor.ProviderStatus | None = None
) -> models.ProviderInfo:
    """The provider and its CLI as the server finds it, checked anew (`<cli> --version`)
    unless `status` is that check."""
    status = status or doctor.provider_status(provider, shutil.which)
    return models.ProviderInfo(
        name=provider.name,
        title=provider.title,
        permission_modes=list(provider.permission_modes),
        mode_words=mode_words(provider),
        install_hint=provider.install_hint,
        installed=status.installed,
        version=status.version,
        detail=status.detail,
        tested_version=status.tested_version,
        warning=status.warning,
    )


def provider_logins(found: logins.Login, cli: models.ProviderInfo) -> models.ProviderLogins:
    """Settings → Agent CLIs' row of a provider (lado.server
    .provider_check keeps them). The agents that wait for its login are named only while
    it has none: one that waits still when the login is there starts within its window's
    next look (lado.login_wait), so a logged-in row never names one."""
    provider, status = found.provider, found.status
    waiting = found.waiting if status.state != providers.base.YES else []
    return models.ProviderLogins(
        cli=cli,
        login=models.LoginInfo(
            state=status.state,
            method=status.method,
            where=found.where,
            choice=status.choice,
            problem=status.problem,
        ),
        needs_login=found.needs_login,
        actions=[
            models.LoginActionInfo(id=a.id, label=a.label, help=a.help, shows_code=a.shows_code)
            for a in provider.login_actions()
        ],
        question=provider.login_question,
        choices=[
            models.LoginChoiceInfo(
                id=c.id, title=c.title, detail=c.detail, variable=c.variable, action=c.action
            )
            for c in provider.login_choices
        ],
        from_lado=found.layer == logins.SECRET,
        logout_file=status.state == providers.base.YES
        and not status.variable
        and any(a.id == "logout" for a in provider.login_actions()),
        note=provider.keyring_note if status.keyring else provider.login_note,
        waiting=[models.AgentRefInfo(session=a.session, agent=a.agent) for a in waiting],
        running=[models.AgentRefInfo(session=a.session, agent=a.agent) for a in found.running],
        projects=found.projects,
        window=found.window,
        ready=True,
    )


def provider_login(name: str) -> models.ProviderLogins:
    """One provider's row, read now (after an action on it); ValueError for no such."""
    provider = providers.get(name)
    status = doctor.provider_status(provider, shutil.which)
    env, problem = environment()
    return provider_logins(read(provider, status, env, problem), provider_info(provider, status))


NO_LAYERS = agent_env.Layers({}, {}, {}, {})


def environment() -> tuple[agent_env.Layers, str]:
    """The layers of the agents' environment (lado.agent_env.layers), or none and why."""
    try:
        return agent_env.layers(), ""
    except agent_env.AgentEnvError as error:
        return NO_LAYERS, str(error)


def read(
    provider: providers.Provider,
    status: doctor.ProviderStatus,
    env: agent_env.Layers,
    problem: str,
) -> logins.Login:
    """The provider's login; unknown with why when its CLI is not installed or the agents'
    environment cannot be had (`problem`)."""
    why = problem if status.installed else "not installed"
    if why:
        unknown = providers.base.LoginStatus(providers.base.UNKNOWN, problem=why)
        return logins.read(provider, env, status=unknown)
    return logins.read(provider, env)


def session_about(sess: state.Session) -> models.SessionAbout:
    """What the session's head shows besides its settings, read now: its repository's
    remote and branch, its kits as the next agent would take them, its provider's CLI."""
    remote = runtime.remote(sess.repo)
    repo = models.RepoInfo(
        path=sess.repo,
        remote=runtime.public_remote(remote) if remote else None,
        branch=runtime.branch(sess.repo),
    )
    found = state.get_project(sess.project) if sess.project else None
    return models.SessionAbout(
        repos=[repo],
        kits=[_session_kit(name) for name in sess.kits],
        provider=provider_info(providers.get(sess.provider)),
        project=models.ProjectRef(id=found.id, title=found.title) if found else None,
    )


def author_variables(project: str | None = None) -> list[str]:
    """The names of GIT_AUTHOR_* and GIT_COMMITTER_* the agents' environment holds
    (lado.commit_authors.author_variables), a `project`'s variables among them; none when
    the environment cannot be had (the launch says why)."""
    try:
        layers = agent_env.layers(project_secrets.layer(project) if project else None)
    except agent_env.AgentEnvError:
        return []
    return commit_authors.author_variables(agent_env.merge(layers))


def commit_author(
    path: str, project: str | None = None, remote: str | None = None
) -> models.CommitAuthor:
    """The author a commit at `path` carries (`remote`: a clone's URL, before the clone),
    and its source; none for a git that does not run or cannot read its config, which a
    start there then refuses with why (runtime.check_author)."""
    try:
        found = commit_authors.in_effect(path, project, remote)
    except (runtime.LadoError, commit_authors.Unreadable):
        found = commit_authors.InEffect(None, commit_authors.NONE)
    return models.CommitAuthor(author=models.author_info(found.author), source=found.source)


def project_info(id: str) -> models.ProjectInfo:
    """A project with its repositories as the disk has them now, and who its agents commit
    as in each; NoSuchProject else."""
    project = projects.get(id)
    where = projects.folder(id)
    own = commit_authors.project(id)
    return models.ProjectInfo(
        id=project.id,
        title=project.title,
        folder=str(where),
        found=where.is_dir(),
        repos=[
            project_repo(r).model_copy(update={"commit_author": commit_author(str(r.path), id)})
            for r in projects.repositories(id)
        ],
        variables=[
            models.ProjectVariable(name=name, value=value)
            for name, value in state.project_variables(id).items()
        ],
        secrets=project_secrets.names(id),
        running=projects.running(id),
        overrides=projects.overrides(id),
        unused=[
            models.UnusedSecret(name=name, reason=reason)
            for name, reason in project_secrets.unused(id)
        ],
        author=models.author_info(own),
        author_variables=author_variables(id),
        # a folder of no repository: the author a new one gets
        commit_author=commit_author(str(where / ".new"), id),
    )


def project_summaries() -> list[models.ProjectSummary]:
    """Every project by id for the Projects section's list."""
    return [
        models.ProjectSummary(
            id=project.id,
            title=project.title,
            folder=str(where),
            found=found,
            repos=len(projects.repositories(project.id)) if found else 0,
            running=projects.running(project.id),
        )
        for project, where, found in projects.listed()
    ]


def project_launch(asked: str | None, asked_repo: str | None, has_db: bool) -> models.ProjectLaunch:
    """What the Project way shows: the projects by title, the project `asked` (else that of
    the latest started session in a project whose folder is found, else the first found,
    else the first), its repository `asked_repo` (else that of the project's latest started
    session still there, else the first), and what a start there takes; `gone` names what
    was asked and is not there. Makes nothing."""
    listed = project_summaries() if has_db else []
    listed.sort(key=lambda p: (p.title or p.id).casefold())
    started = state.sessions_by_start() if listed else []
    found = [p.id for p in listed if p.found]
    gone: Literal["project", "repo"] | None = None
    if asked in {p.id for p in listed}:
        project = asked
    else:
        gone = "project" if asked is not None else None
        used = (s.project for s in started if s.project in found)
        project = next(used, None) or next(iter(found + [p.id for p in listed]), None)
    nothing = models.ProjectLaunch(
        projects=listed,
        project=project,
        repos=[],
        repo=None,
        root=None,
        default_name=None,
        name_state=None,
        provider=None,
        last=None,
        gone=gone,
    )
    if project is None:
        return nothing
    repos = projects.repositories(project)
    in_project = [s for s in started if s.project == project]
    by_folder = {os.path.realpath(r.path): r for r in repos}
    named = {r.name: r for r in repos}
    if asked_repo in named:
        repo = named[asked_repo]
    else:
        if asked_repo is not None and gone is None:
            nothing = nothing.model_copy(update={"gone": "repo"})
        still_there = (by_folder.get(os.path.realpath(s.repo)) for s in in_project)
        repo = next((r for r in still_there if r), None) or next(iter(repos), None)
    if repo is None:
        return nothing
    real = os.path.realpath(repo.path)
    last = next((s for s in in_project if os.path.realpath(s.repo) == real), None)
    root = _root_or_none(str(repo.path)) or str(repo.path)
    name = runtime.project_session_name(project, repo.name)
    return nothing.model_copy(
        update={
            "repos": [project_repo(r) for r in repos],
            "repo": repo.name,
            "root": root,
            "default_name": name,
            "free_name": free_name(name, has_db),
            "name_state": name_state(name, root, has_db, project=project),
            "provider": provider_suggestion(root, has_db),
            "last": models.session_info(last) if last else None,
            "commit_author": commit_author(root, project),
        }
    )


def project_id(title: str | None, typed: str | None) -> models.ProjectId:
    """The id New project offers for `title`, or `typed` as the human typed it, with its
    folder and the core's refusal of it (projects.check_new); makes nothing."""
    try:
        id = typed if typed is not None else projects.suggest_id(title or "")
    except runtime.LadoError as error:  # the fresh start's: no name for a folder
        return models.ProjectId(id=None, folder=None, problem=str(error))
    try:
        projects.check_id(id)
    except projects.ProjectError as error:
        return models.ProjectId(id=id, folder=None, problem=str(error))
    try:
        projects.check_new(id)
        problem = None
    except runtime.LadoError as error:
        problem = str(error)
    return models.ProjectId(id=id, folder=str(projects.folder(id)), problem=problem)


def project_repo(repo: projects.Repository) -> models.ProjectRepo:
    return models.ProjectRepo(
        name=repo.name, path=str(repo.path), remote=repo.remote, branch=repo.branch
    )


def _sessions_to_forget(
    sessions: list[tuple[str, int, str | None]],
) -> list[models.SessionToForget]:
    return [
        models.SessionToForget(name=name, open_runs=runs, project=project)
        for name, runs, project in sessions
    ]


def repo_removal(found: projects.Removal) -> models.RepoRemoval:
    return models.RepoRemoval(
        name=found.name,
        kind=found.kind,
        path=str(found.path),
        target=found.target,
        sessions=_sessions_to_forget(found.sessions),
        unpushed=found.unpushed,
    )


def project_deletion(found: projects.Deletion) -> models.ProjectDeletion:
    return models.ProjectDeletion(
        id=found.id,
        folder=str(found.path),
        kind=found.kind,
        target=found.target,
        sessions=_sessions_to_forget(found.sessions),
        unpushed=found.unpushed,
        variables=found.variables,
        secrets=found.secrets,
    )


def _session_kit(name: str) -> models.SessionKitInfo:
    try:
        found = kits.find(name)
    except kits.KitError as exc:
        return models.SessionKitInfo(
            name=name, version="", source="", valid=False, problem=str(exc), flows=[]
        )
    try:
        kit = found.load()
    except kits.KitError as exc:
        return models.SessionKitInfo(
            name=name, version="", source=found.source, valid=False, problem=str(exc), flows=[]
        )
    return models.SessionKitInfo(
        name=name,
        version=kit.version,
        source=kit.source,
        valid=True,
        problem=None,
        flows=list(kit.flows),
    )


def set_project_author(id: str, name: str, email: str) -> models.ProjectInfo:
    """Set the project's commit author as `lado project author --name --email` does;
    NoSuchProject for none, a model_entries.Refusal under its field for a refused one."""
    from lado import git_servers
    from lado.server import git_entries

    projects.get(id)
    try:
        if commit_authors.set_project(id, name, email) is None:
            raise projects.NoSuchProject(f'unknown project "{id}"')
    except git_servers.Refused as exc:
        raise git_entries.refusal(exc) from None
    return project_info(id)


def clear_project_author(id: str) -> models.ProjectInfo:
    """Clear the project's commit author as `lado project author --clear` does."""
    projects.get(id)
    commit_authors.clear_project(id)
    return project_info(id)
