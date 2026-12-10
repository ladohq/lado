"""The API's models, and each one built from the state: one form of an entity for the REST
API and for the event stream's items (lado.server.feed)."""

import dataclasses
import datetime
import logging
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from lado import (
    artifacts,
    clone,
    flows,
    gitcache,
    gui_session,
    kits,
    logins,
    marketplaces,
    model_settings,
    providers,
    runs,
    runtime,
    scratch,
    self_update,
    state,
    telemetry,
    update,
)

log = logging.getLogger("lado.server")


class Waiting(BaseModel):
    """What in a session not stopped waits for the human, counted: the items of
    /api/waiting (state.waiting_items). A stopped session has none."""

    gates: int  # open gates of its runs
    questions: int  # open questions of its agents (ask_human)
    agents: int  # agents in `waiting`


class SessionInfo(BaseModel):
    name: str
    repo: str
    status: runtime.SessionStatus
    agents: int  # agents the session has now
    waiting: Waiting
    # Whether something moves in it (state.working_agents), only while it runs, else 0: its
    # agents in `busy`, `starting` or `background`.
    busy: int
    # Its settings, as the next resume takes them unless given anew.
    kits: list[str]
    provider: str
    permission_mode: str | None
    without: list[str]  # "agent:x", "skill:y", "mcp:z", "flow:w"
    # How long it ran (runtime.session_time): its closed spans, and the start of the one it
    # runs in now (UTC, ISO 8601), None unless it runs; the UI adds the time since.
    ran_seconds: int
    running_since: str | None
    stopped_at: str | None  # UTC, ISO 8601: when it was stopped; None unless stopped
    # The human's label over its name (runtime.set_title), None for none: the UI shows it
    # in place of the name, the name beside it.
    title: str | None
    # The id of the project it is in (lado.projects), None for none; it never changes, so
    # the links use it.
    project: str | None
    # The model chosen for its agents of its provider's CLI (state.PowerTable's default
    # row), by the saved name of an external one: None for no choice, "" for the CLI's own
    # settings. The Resume window starts with it.
    model: str | None = None
    model_missing: bool = False  # that external model is no longer saved
    # That project's title, None for none: read now, and a rename touches the project's
    # sessions (state.set_project_title), so the feed carries the new one.
    project_title: str | None = None


class TitleChange(BaseModel):
    """A session's new title; None or empty clears it (runtime.set_title's rule)."""

    title: str | None


class Where(BaseModel):
    """Where a session runs: a folder (a full path, `~` allowed), made a repository first
    for "scratch" (lado.scratch.make), or the repository `repo` of the project `project`
    for "project" (lado.projects.repository). The route checks which fields a kind takes."""

    kind: str  # "folder", "scratch", "setup" or "project"; another kind is refused for now
    path: str | None = None  # "folder", "scratch" and "setup" only
    project: str | None = None  # "project" only
    repo: str | None = None  # "project" only
    # "setup" only: the left-out files the human ticked in (lado.setup.make)
    include: list[str] | None = None


NameState = Literal["free", "running", "stopped_here", "taken_elsewhere"]
FolderProblemKind = runtime.FolderProblemKind


class FolderInfo(BaseModel):
    """A folder as the New session window checks it."""

    path: str  # as given, `~` expanded
    ok: bool  # a session can start here
    problem: str | None  # why not, as the core says it (runtime.check_repo)
    root: str | None  # its git repository's root
    branch: str | None  # the repository's current branch
    problem_kind: FolderProblemKind | None  # the problem's kind (runtime.FolderProblem)
    hint: "HintInfo | None"  # what the human can do about it, when they can
    subfolders: list[str]  # its folders' names, no hidden ones, at most SUBFOLDERS
    default_name: str | None  # the name a session started here gets
    # default_name when no session has it, else the first <name>-2, <name>-3, … none has
    # (runtime.free_name): the name the window gives a new session beside a stopped one
    free_name: str | None = None
    # free; running: a session of that name runs; stopped_here: one of this folder can be
    # resumed; taken_elsewhere: a session of another folder has it
    name_state: NameState | None
    # the provider a new session here takes (runtime.suggested_provider); none: the human picks
    provider: "ProviderSuggestion | None"
    # in LADO's container, a folder outside LADO_REPOS: the host does not see it
    # (runtime.outside_workspace); a warning, never a refusal
    warning: str | None = None
    # missing or not_repo, and a fresh start may go on there (lado.scratch: new or empty)
    scratch: bool = False
    # not_repo and not empty: what setting it up would save and leave out (lado.setup)
    setup: "SetupInfo | None" = None
    # refused inside a project's folder: the project and the repository it is in
    # (lado.projects.place); None for any other folder
    project: "ProjectPlace | None" = None
    # ok: who would sign its new session's commits (source none: nobody, and the start is
    # refused, runtime.NoAuthor); None for a folder that will not do
    commit_author: "CommitAuthor | None" = None


class LeftOutInfo(BaseModel):
    """A path the set-up's first commit leaves out (lado.setup.LeftOut)."""

    path: str  # relative to the folder; a repository's ends in "/"
    reason: Literal["secret", "large", "repository"]
    size: int | None  # in bytes; None for a repository
    line: str  # its .gitignore line as one word of the by-hand command (setup.shell_line)


class SetupRefusal(BaseModel):
    """Why a folder may not be set up (lado.setup.Refusal)."""

    # home: the home folder or one holding the workspace; too_big: past the limits;
    # unreadable: git cannot read all of it; odd_name: a path to leave out with a line
    # break or bytes that are no UTF-8
    kind: Literal["home", "too_big", "unreadable", "odd_name"]
    files: int  # counted until the refusal
    bytes: int
    line: str  # git's line for unreadable, the name escaped for odd_name


class SetupInfo(BaseModel):
    """What setting a plain folder up would do (lado.setup.preview), and whether git knows
    the author of its commit."""

    files: int  # the files its first commit would save
    bytes: int
    left_out: list[LeftOutInfo]
    refusal: SetupRefusal | None
    author: "ScratchProblem | None"  # None when git knows the author
    # the by-hand command after the .gitignore lines: the window rebuilds the whole from
    # the lines of what stays left out (`printf '%s\n' <lines> >> .gitignore && <make>`)
    make: str
    max_files: int  # setup.MAX_FILES, for too_big's words


class ProjectPlace(BaseModel):
    """The project a folder is in, and its repository the folder is in (None: none)."""

    id: str
    title: str | None
    repo: str | None


class HintInfo(BaseModel):
    """What the human can do about a folder's problem (runtime.Hint)."""

    text: str  # a sentence
    command: str  # one command to copy


def hint_info(hint: runtime.Hint | None) -> HintInfo | None:
    return HintInfo(text=hint.text, command=hint.command) if hint else None


class RemoteAsk(BaseModel):
    url: str  # a git URL (lado.clone.is_url)
    project: str | None = None  # a listing for a clone into it, in its layer of variables


class RemoteInfo(BaseModel):
    """A remote's branches (lado.clone.list_branches)."""

    url: str  # without a secret (runtime.public_remote)
    branches: list[str]  # the default one first
    default: str | None  # None when the remote does not say
    # the URL's repository name (clone.Address.repo_name): the name Add repository offers;
    # None when the URL names none
    repo_name: str | None = None


CloneTargetState = clone.TargetState


class CloneTarget(BaseModel):
    """The folder a clone would go to, as the core finds it (lado.clone.check_target)."""

    path: str  # `~` expanded; the default folder when none was given
    state: CloneTargetState  # only new and empty take a clone
    text: str  # the state as the core says it
    origin: str | None  # the folder's origin, without a secret
    branch: str | None  # its current branch, for same_repo
    suggestion: str | None  # a free folder beside it, for other_repo
    default_name: str  # the name a session started there gets
    free_name: str | None = None  # as FolderInfo's
    name_state: NameState  # as FolderInfo's, before anything is cloned
    provider: "ProviderSuggestion | None"  # as FolderInfo's for a folder with no sessions
    warning: str | None = None  # as FolderInfo's, for the folder the clone goes to
    hint: "HintInfo | None" = None  # what to do instead, for in_project
    project: "ProjectPlace | None" = None  # for in_project: the project the folder is in
    # as FolderInfo's, the URL counted as the clone's remote, for a target a clone or Use
    # this clone starts in (new, empty, same_repo); None for any other
    commit_author: "CommitAuthor | None" = None


ScratchTargetState = scratch.TargetState


class ScratchProblem(BaseModel):
    """Why git cannot make a fresh start's commit: no author, or no git that runs."""

    text: str
    hint: "HintInfo | None"


class ScratchTarget(BaseModel):
    """A fresh start as the core finds it (lado.scratch): the names from the text typed,
    the folder and git's author; it changes nothing."""

    path: str | None  # `~` expanded; the default folder when none; None: no name, no folder
    name: str | None  # the folder's and the session's name; None when the text is refused
    title: str | None  # the session's title; None when it is the name
    problem: str | None  # why the text gives no name
    # the folder's; only new and empty take a fresh start; None: no folder, or unknown
    state: ScratchTargetState | None
    text: str | None  # the state as the core says it, or why the folder cannot be looked at
    author: ScratchProblem | None  # None when git knows the author
    name_state: NameState | None  # as FolderInfo's, for the name and the folder
    provider: "ProviderSuggestion | None"  # as FolderInfo's for a folder with no sessions
    warning: str | None = None  # as FolderInfo's, for the folder
    hint: "HintInfo | None" = None  # what to do instead, for in_project
    project: "ProjectPlace | None" = None  # for in_project: the project the folder is in


class GitServerWay(BaseModel):
    """An access failure's way out through Settings → Git servers (lado.clone.ServerWay):
    check the saved server git took the token of, or add the unsaved host."""

    way: Literal["check", "add"]
    host: str  # the server's key, host[:port]: `?check=<host>`
    address: str  # its root: `?add=<address>`
    text: str  # the sentence the UI shows instead of the hint's


class CloneRefused(BaseModel):
    """The detail of a 400 to a listing or a clone: why, by kind, and what the human can do."""

    message: str
    # lado.clone's kinds (ssh_denied, login_needed, not_found, ...), a target state, no_git
    kind: str
    hint: "HintInfo | None"
    git_server: GitServerWay | None = None


class CloneStart(BaseModel):
    url: str
    path: str | None = None  # the default folder when none; none with a project
    branch: str | None = None  # the remote's default when none
    # A repository added to this project, in its folder (lado.projects.add_clone)
    project: str | None = None
    name: str | None = None  # with a project: the repository's name, the URL's when none


class CloneProgress(BaseModel):
    phase: str  # git's, e.g. "Receiving objects"
    percent: int
    detail: str  # the rest of git's line, e.g. "12.30 MiB | 2.10 MiB/s"


class CloneJob(BaseModel):
    """A clone the server runs for the New session window (server/clones.py)."""

    id: str
    url: str  # without a secret
    path: str
    branch: str | None
    state: Literal["running", "done", "failed", "cancelled"]
    progress: CloneProgress | None  # git's latest progress line, none before the first
    error: CloneRefused | None  # why it failed
    seconds: float  # since it started, until it ended


class ProviderSuggestion(BaseModel):
    name: str
    # last_session: the folder's last session's; last_any: the latest started session's of
    # any folder; only_installed: the one CLI installed
    reason: Literal["last_session", "last_any", "only_installed"]


class RecentFolder(BaseModel):
    path: str
    session: SessionInfo  # its latest started session
    # a repository of the project of that session: the project and the repository
    project: ProjectPlace | None = None


class Workspace(BaseModel):
    """The human's workspace (`projects.workspace`: LADO_REPOS, else ~/workspace): the New
    session window's start folder, and whether it exists yet."""

    path: str
    made: bool  # a folder there: the window suggests its subfolders


class KitSummary(BaseModel):
    """A kit as it loads now: what every list of kits shows of it."""

    name: str
    version: str
    description: str
    valid: bool
    problem: str | None  # why it is not valid


class KitInfo(KitSummary):
    """A kit a session of a folder can take: the one of each name that wins the lookup."""


KitKind = Literal["git", "folder", "built-in"]


class InstalledKitInfo(KitSummary):
    """An installed kit (its row in lado.db, its files) or a built-in one: the Kits page's
    Installed list and the `kits` items of the change feed."""

    kind: KitKind
    address: str | None  # from git
    tag: str | None
    commit: str | None
    folder: str | None  # a folder kit's
    marketplace: str | None  # the marketplace it was added from, removed since or not
    installed_at: str | None
    updated_at: str | None
    agents: int
    skills: int
    flows: int
    mcp: list[str]  # the MCP servers its agents start
    missing: bool  # its folder (a folder kit's, or a git kit's clone) is gone


class IndexEntryInfo(BaseModel):
    """A kit as its marketplace's index.json describes it (marketplaces.IndexEntry)."""

    address: str
    latest: str | None
    commit: str | None
    lado: str | None
    description: str | None
    agents: dict[str, str] | None
    skills: list[str] | None
    flows: list[str] | None
    mcp: dict[str, str] | None


class OfferInfo(BaseModel):
    """A kit an enabled marketplace lists (the Available list)."""

    name: str
    marketplace: str
    address: str
    installed: bool  # a kit of that name is installed
    index: IndexEntryInfo | None  # None without an index.json entry


class McpInfo(BaseModel):
    name: str
    command: str  # one line


class KitUsersInfo(BaseModel):
    """The sessions that use an installed kit (runtime.kit_users), and what the core says of
    them."""

    running: list[str]
    stopped: list[str]
    running_line: str | None
    stopped_line: str | None


class KitContentsInfo(BaseModel):
    """What a version of a kit holds, by name: an update plan's installed version."""

    agents: list[str]
    skills: list[str]  # its own and its packs'
    flows: list[str]
    mcp: list[str]


class PlanInfo(BaseModel):
    """What an add or update would do (kits.Install), as the CLI shows it before it asks."""

    name: str
    version: str
    description: str
    spec: str  # what an install gives for this plan: its tag pinned
    address: str  # the git address, or the folder
    tag: str | None  # None for a folder
    commit: str | None
    source: str  # "official", "marketplace <name>", "git" or "folder"
    marketplace: str | None
    installed: str | None  # an update's: the tag installed now
    needs_confirmation: bool  # the human must confirm (not official, or a folder)
    current: bool  # an update to the installed version: nothing to do
    versions: list[str]  # from git: the tags it could take, newest first
    agents: list[str]
    skills: list[str]
    flows: list[str]
    mcp: list[McpInfo]
    new_mcp: list[str]  # an update's MCP servers the installed version did not start
    warnings: list[str]  # a moved tag, new MCP servers
    notes: list[str]  # what the core says besides: who gets an update, or that it is current
    users: KitUsersInfo | None  # an update's: the sessions that use the kit
    # An update's installed version (kits.Install.before); null for an add, and when that
    # version or one of its packs is not in the cache: what changes is then not known.
    before: KitContentsInfo | None


class PlanAsk(BaseModel):
    spec: str  # a git address[@tag], a folder, or with `marketplace` a kit's name[@tag]
    marketplace: str | None = None
    pre: bool = False


class InstallKit(BaseModel):
    """An install of what a plan showed: its `spec`, and the commit (git) or the MCP servers
    (a folder) the human saw; another one is 409."""

    spec: str
    marketplace: str | None = None
    commit: str | None = None
    mcp: list[str] | None = None


class PlanUpdateAsk(BaseModel):
    tag: str | None = None  # None: the latest
    pre: bool = False


class UpdateKit(BaseModel):
    tag: str
    commit: str  # the plan's; another one is 409


class OutdatedInfo(BaseModel):
    """An installed kit against its repository's tags now (kits.Outdated)."""

    name: str
    installed: str
    latest: str | None
    pre: str | None
    note: str  # why it was not checked; '' when it was
    warnings: list[str]
    newer: str | None  # the latest release when it is above the installed version


class MarketplaceInfo(BaseModel):
    """A kit marketplace: its row in lado.db and what its clone says (the `marketplaces`
    items of the change feed)."""

    name: str
    url: str  # its address; the official one's too
    enabled: bool
    updated_at: str | None
    official: bool
    kits: int | None  # how many it lists; None without a clone
    index: bool  # its clone has index.json
    problem: str | None  # not fetched, a list or index.json LADO cannot read


class NewMarketplace(BaseModel):
    name: str
    url: str


class MarketplaceChange(BaseModel):
    enabled: bool


class MarketplaceUpdateAsk(BaseModel):
    name: str | None = None  # None: each enabled one


class MarketplaceUpdate(BaseModel):
    """One marketplace's update: the marketplace now, or why it failed."""

    name: str
    marketplace: MarketplaceInfo | None
    error: str | None


class ModeWordsInfo(BaseModel):
    """A permission mode as the UI names it (providers.base.ModeWords)."""

    value: str  # the CLI's own value, as permission_modes has it
    title: str
    summary: str  # its few words in Team's summary
    description: str  # "" for a mode named by its value
    risky: bool  # its description shows even when another mode is chosen


class ProviderInfo(BaseModel):
    """A provider of LADO's registry and whether its CLI can run here."""

    name: str
    title: str
    permission_modes: list[str]
    mode_words: list[ModeWordsInfo]  # permission_modes in their order, each with its words
    install_hint: str
    installed: bool
    version: str
    detail: str  # its `--version` line, or why there is none
    tested_version: str
    warning: str  # "" unless its version is not the tested one
    # Its agents need a login and it has none, in the environment of the agents of the
    # project asked for (or of none): a new session or worker of it is refused
    # (lado.logins.refusal) on the CLI's own models, whatever its default model. False when
    # the login cannot be read.
    login_missing: bool = False
    # With login_missing, its agents can still start on a saved model of a server: the CLI
    # takes that server's whole process (runtime.check_login) and has a saved model.
    starts_on_server: bool = False


class ModelCheck(BaseModel):
    """lado.model_check's verdict on a model: its kind and its line for the human; for a
    refusal of a configured model (lado.model_settings), the field of the form it concerns
    ("" for none)."""

    kind: Literal["default", "ok", "warn", "refused"]
    text: str
    field: str = ""
    # The name a save would take: the one given, else its default ("" for a refusal); said
    # by the check of a model only (Settings → Model servers' `would be <name>`).
    name: str = ""


class SessionModelAsked(BaseModel):
    """A model for a session of the agent CLI `cli`, as `lado start --model` reads it, in the
    environment of the agents of `project` (or of none)."""

    cli: str
    model: str
    project: str | None = None


class SessionModelCheck(ModelCheck):
    """The check a start would make of a model, for the launch window: `text` the line under
    its field. For a refusal, `short` the same to point at the field, `retry` whether a new
    check can help. `peek` a few words for the folded Advanced, of a refusal or of the
    `warnings`, those of the chosen model's server only; `server` its name. `login`: refused
    because the CLI's own login is missing (runtime.check_login), a server's model needs none."""

    retry: bool = False
    login: bool = False
    short: str = ""
    peek: str = ""
    warnings: list[str] = []
    server: str | None = None


class ModelRefusal(BaseModel):
    """The detail of a 409 to a start or resume refused for its model: the core's line, and
    what the launch window shows (SessionModelCheck)."""

    message: str
    field: Literal["model"] = "model"
    text: str
    short: str
    peek: str
    retry: bool


# Settings → Model servers and Agent CLIs' default models (lado.server.model_entries over
# lado.model_settings).


class ConfiguredModelInfo(BaseModel):
    """A configured model: its id, which references hold, its name, CLI (a provider's name,
    and its title), the model as the CLI names it, and its server's name."""

    id: str
    name: str
    cli: str
    cli_title: str
    model: str
    server: str


class ModelServerInfo(BaseModel):
    """A saved model server as lado.db keeps it, asking it nothing, and whether it has a key
    file (never the key)."""

    name: str
    address: str
    kind: str
    has_key: bool


class CliDefault(BaseModel):
    """An agent CLI's default model: `external` the configured model's id or `builtin` the
    CLI's name for it, its name as shown, the model as the CLI names it, the server's name
    (None for a built-in one), and whether a model on a server takes the CLI's whole process:
    the page says so with no list read."""

    cli: str
    external: str | None
    builtin: str | None
    name: str
    model: str
    server: str | None
    whole_process: bool


class ModelSettings(BaseModel):
    """The human's configured models and model servers, each by name ignoring case, and the
    agent CLIs' default models, by CLI."""

    models: list[ConfiguredModelInfo]
    servers: list[ModelServerInfo]
    defaults: list[CliDefault]


class ModelChoices(BaseModel):
    """What an agent CLI can run (lado.model_settings.choices): its aliases and own list
    (`models` None for no full list, `why` saying so), its configured models, whether a name
    outside the list may be given, whether a model on a server takes its whole process,
    whether reading the list again may change the answer, and the check of the built-in model
    asked about against this list."""

    aliases: list[str]
    models: list[str] | None
    why: str
    external: list[ConfiguredModelInfo]
    other_name: bool
    whole_process: bool
    read_again: bool
    check: ModelCheck


class ModelRemoved(ModelSettings):
    """The settings after a model was removed, and the agent CLIs whose default it was: a page
    gone stale knows of no default to ask about, so the answer says one went."""

    cleared: list[str]


class ModelDefaultSet(BaseModel):
    """The default model to set, exactly one of: a row picked, by reference (`external` a
    configured model's id, `builtin` the CLI's name for it), or `typed`, a name read as `lado
    model default` reads it."""

    external: str | None = None
    builtin: str | None = None
    typed: str | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> "ModelDefaultSet":
        if sum(given is not None for given in (self.external, self.builtin, self.typed)) != 1:
            raise ValueError("give external, builtin or typed, exactly one")
        return self


class ModelDefaultCheck(BaseModel):
    """A name typed for a default model, to check before it is set."""

    name: str


class CliApi(BaseModel):
    """An agent CLI (a provider's name and title) and the model server API it speaks."""

    name: str
    title: str
    api: str


class CliCannot(BaseModel):
    """An agent CLI that cannot use a model server, and why, as the end of a sentence."""

    name: str
    title: str
    why: str


class ProbeInfo(BaseModel):
    """What a probe found on a model server (lado.model_servers.Probe): its type, the
    address that answered (the typed one with its scheme and path filled in), its models
    (None for no list, why in `models_why`), those it types as embeddings, why its APIs
    could not be told ("" when they could), the CLIs that can use it, for each CLI that has
    its API and refuses its type a line of why, and each CLI that cannot use it with why
    (`Probe.cannot`), both lists of CLIs in LADO's order."""

    kind: str
    address: str
    models: list[str] | None
    models_why: str
    embeddings: list[str]
    apis_why: str
    clis: list[CliApi]
    cli_notes: list[str]
    cannot: list[CliCannot]


class ModelServerAdd(BaseModel):
    """A model server to save, or with `replace` a saved one's new address and key; `key`
    None for none (with `replace`: the kept key). No answer gives the key back."""

    name: str
    address: str
    key: str | None = None
    replace: bool = False


class ModelServerCheck(BaseModel):
    """The server form as typed, for its check before Add: the name, the address, whether a
    key is typed (`key_typed`), and the key itself only when the human pressed Check key;
    `replace` for Change, where the name is the saved server's own. No answer gives the key
    back."""

    name: str
    address: str
    key: str | None = None
    key_typed: bool = False
    replace: bool = False


class ModelServerAdded(BaseModel):
    """A server saved or replaced: as saved, the probe that found it, the notes (another
    server at its address) and the warnings (its key over plain http://)."""

    server: ModelServerInfo
    probe: ProbeInfo
    notes: list[str]
    warnings: list[str]


class ModelAdd(BaseModel):
    """A configured model to check or save: `name` None for its default name."""

    name: str | None = None
    cli: str
    model: str
    server: str


class ModelAdded(BaseModel):
    model: ConfiguredModelInfo
    check: ModelCheck


class ModelDefaultSaved(BaseModel):
    """A default model set: the settings after it and, for a built-in model, the check's
    verdict (None for an external one, which asks no server)."""

    settings: ModelSettings
    check: ModelCheck | None


class ModelRename(BaseModel):
    name: str


class EntryRefused(BaseModel):
    """The detail of a 400 that the model settings' API answers for a refusal: the line the
    matching command prints, its hint ("" for none), the field of the form it concerns (""
    for none), and the warnings given before it (a key over plain http://)."""

    message: str
    hint: str
    field: str
    warnings: list[str]


class GitEntryRefused(EntryRefused):
    """A refusal of Settings → Git servers' API; `choose_kind` for a server that gave no
    HTTP answer, whose kind may be chosen to save it without a check."""

    choose_kind: bool


class ServerCheck(BaseModel):
    """What the server form says before Add: the probe of its address (None when it was not
    probed or failed), the refusals Add would meet, each under its field, the warnings (a
    key over plain http://) and the notes (another server at its address)."""

    probe: ProbeInfo | None
    refusals: list[EntryRefused]
    warnings: list[str]
    notes: list[str]


class GitServerCertificate(BaseModel):
    """The certificate trusted for a saved server, from its file: its name, the date its
    validity ends (YYYY-MM-DD) and whether it has."""

    name: str
    not_after: str
    expired: bool


class CertificateOffer(BaseModel):
    """A certificate a check shows (lado.git_certificates.Certificate): its subject, its
    issuer's organization, its validity (YYYY-MM-DD), its SHA-256 as colon hex, whether it
    is the server's own signed by itself (`own`), the server's own at all (`leaf`: renewed
    with the server) or an authority below the root (`intermediate`), and its PEM, which `PUT
    /api/git-servers/{host}/certificate` takes back when the human trusts it."""

    subject: str
    issuer: str
    valid_from: str
    valid_until: str
    sha256: str
    own: bool
    intermediate: bool
    leaf: bool
    pem: str


class GitServerInfo(BaseModel):
    """A saved git server as lado.db keeps it, asking it nothing: `host` its key (host and a
    port other than the scheme's), `login` None for one saved without a check, whether
    its token file is there (never the token), its commit author (both or neither), and
    the certificate trusted for it (None for none)."""

    address: str
    host: str
    kind: str
    kind_title: str
    login: str | None
    has_token: bool
    author_name: str | None
    author_email: str | None
    certificate: GitServerCertificate | None = None


class GitKindInfo(BaseModel):
    """A kind of git server: its token page under a server's root and what a token needs."""

    name: str
    title: str
    token_path: str
    scopes: str


class AuthorInfo(BaseModel):
    """A commit author (lado.commit_authors)."""

    name: str
    email: str


def author_info(author: state.Author | None) -> AuthorInfo | None:
    return AuthorInfo(name=author.name, email=author.email) if author else None


CommitAuthorSource = Literal["project", "server", "lado", "git", "none"]


class CommitAuthor(BaseModel):
    """The author a place's commits carry and where it comes from
    (lado.commit_authors.in_effect); `author` None for none."""

    author: AuthorInfo | None
    source: CommitAuthorSource


class GitServers(BaseModel):
    """The saved git servers, by host, and the kinds LADO knows; LADO's own commit author,
    git's own outside any repository (`git_author`, what agents commit as without LADO's),
    and the names of the variables of the agents' environment that win over every author
    (`author_variables`, never their values)."""

    servers: list[GitServerInfo]
    kinds: list[GitKindInfo]
    author: AuthorInfo | None = None
    git_author: AuthorInfo | None = None
    author_variables: list[str] = []


class GitAuthorDone(BaseModel):
    """LADO's commit author set or cleared: as it is now, git's own, and the line of `lado
    git-server author` that says so."""

    author: AuthorInfo | None
    git_author: AuthorInfo | None
    line: str


class GitServerRemoved(GitServers):
    """The git servers left after a removal, and why a folder of the removed one stayed
    (`could not remove <path>: <why>`; None when none did)."""

    warning: str | None


class GitServerCheckAsked(BaseModel):
    """An address the add form checks; `certificate` the PEM the human trusted for it,
    which the check trusts alone."""

    address: str
    certificate: str | None = None


class GitServerCheck(BaseModel):
    """What the add form says of an address before Add, asking the server with no token:
    its root (None when it is no address), the kind it looks like (a hint only) with its
    token page and scopes, whether the kind must be chosen and why (`unchecked`), whether the
    address is saved already, the refusals Add would meet and the plain-http warning; for a
    certificate not trusted, the authority to trust (`certificate_offer`) and the one given
    that did not fit (`certificate_before`)."""

    address: str | None
    hint: str | None
    token_page: str | None
    scopes: str | None
    choose_kind: bool
    unchecked: GitEntryRefused | None
    saved: bool
    refusals: list[GitEntryRefused]
    warnings: list[str]
    certificate_offer: CertificateOffer | None = None
    certificate_before: CertificateOffer | None = None


class GitServerAdd(BaseModel):
    """A git server to check and save with its token; `kind` only when the human chose one
    (--kind); `certificate` the PEM the human trusted for it, saved with it. No answer gives
    the token back."""

    address: str
    token: str
    kind: str | None = None
    certificate: str | None = None


class GitServerCertificateSet(BaseModel):
    """The certificate to trust for a saved server: the PEM a check offered (or Undo gives
    back)."""

    pem: str


class GitServerCertificateRemoved(BaseModel):
    """A server's certificate removed: the server as saved and the PEM it held, for Undo
    (None when it held none)."""

    server: GitServerInfo
    pem: str | None


class GitServerAdded(BaseModel):
    """A git server saved or replaced: as saved, the line that says so, the warnings (its
    token over plain http://), for a token that lacks a right agents need, the page's
    `warning` and the rights it lacks (`missing_scopes`), and, for one that leaves the
    kind's tool without its changes, what the tool cannot do (`tool_cannot`)."""

    server: GitServerInfo
    line: str
    replaced: bool
    warnings: list[str]
    warning: str | None
    missing_scopes: list[str]
    tool_cannot: str | None = None


class GitServerChecked(BaseModel):
    """A saved git server checked again with its saved token (lado.git_servers.check):
    `outcome` one of git_servers.OUTCOMES, its saved kind, the login seen (ok,
    scopes_missing), the rights the token lacks, whether the server told them, whether it
    had a login before, the page's line (`message`) and its info tip (`hint`, "" for none),
    and the server as saved after it (a passing check saves its login; None when it was
    removed meanwhile); for a certificate not trusted or changed, the authority to trust and
    the saved one that no longer fits."""

    outcome: Literal[
        "ok",
        "token_refused",
        "scopes_missing",
        "no_answer",
        "cert_untrusted",
        "cert_changed",
        "cert_name",
        "cert_expired",
        "redirect",
        "other_kind",
        "unrecognised",
    ]
    kind: str
    login: str | None
    missing_scopes: list[str]
    rights_checked: bool
    was_checked: bool
    message: str
    hint: str
    server: GitServerInfo | None
    certificate_offer: CertificateOffer | None = None
    certificate_before: CertificateOffer | None = None


class GitServerAuthor(BaseModel):
    """A git server's commit author to set: both its name and its email."""

    name: str
    email: str


class GitServerAuthorDone(BaseModel):
    """A git server's commit author set or cleared: the server as saved and the line of
    `lado git-server author` that says so."""

    server: GitServerInfo
    line: str


class LoginInfo(BaseModel):
    """A CLI's login as its own status command says (Provider.login_status); no value."""

    state: Literal["yes", "no", "unknown"]
    method: str  # for humans: "Subscription (Max)", "Pay per use (API key)", "2 credentials"
    # Where the login comes from, for the state line: the layer of its variable
    # (lado.logins.layer), else the CLI's own file in its provider's words ("Claude Code's
    # login file"); "" when neither says (Login.where).
    where: str
    choice: str  # the id of the choice (ProviderLogins.choices) this login is; "" for none
    problem: str  # why unknown


class LoginActionInfo(BaseModel):
    """A command the login window can run (Provider.login_actions)."""

    id: str
    label: str
    help: str  # the window's help line while it runs; "" for the window's own
    # The window shows the link and the code its command prints instead of a terminal
    # (the login socket's `prompt` frame, lado.server.terminals).
    shows_code: bool


class LoginChoiceInfo(BaseModel):
    """A way to log the CLI in (Provider.login_choices): a pasted value kept as LADO's
    secret, or the login window running one of `actions`."""

    id: str
    title: str
    detail: str  # where the value comes from, or what the action does
    variable: str  # the login variable the value is saved as; "" for an action
    action: str  # the login action's id; "" for a value


class AgentRefInfo(BaseModel):
    session: str
    agent: str


class ProviderLogins(BaseModel):
    """One agent CLI in Settings → Agent CLIs (lado.logins)."""

    cli: ProviderInfo
    login: LoginInfo
    needs_login: bool  # its agents need a login in their environment (Provider.needs_login)
    actions: list[LoginActionInfo]  # the login window's commands
    question: str  # what the login sheet asks (Provider.login_question); "" for none
    choices: list[LoginChoiceInfo]  # its answers, each a value to paste
    from_lado: bool  # the login comes from LADO's secrets: the sheet offers Log out
    # The login is the CLI's own file and its `logout` action logs out of it: the choice
    # sheet offers Log out, which runs that action in the login window.
    logout_file: bool
    note: str  # Provider.login_note
    waiting: list[AgentRefInfo]  # live agents that wait for its login
    running: list[AgentRefInfo]  # its live agents, for Log out's confirmation
    projects: list[str]  # projects that set a login variable of their own, by id
    window: bool  # its login window is open
    # Read at least once (lado.server.provider_check); false: only `cli`'s name and title
    # say anything yet.
    ready: bool


class ProvidersPage(BaseModel):
    """The section's data, from the server's last check of the CLIs
    (lado.server.provider_check)."""

    providers: list[ProviderLogins]
    checking: bool  # a check runs: the rows change as each CLI is read
    environment: str  # why the agents' environment could not be read; "" when it could


class LoginOpen(BaseModel):
    """The login action a window runs (LoginActionInfo.id)."""

    action: str


class SessionCommand(BaseModel):
    name: str
    command: str  # the `lado start` that resumes it


class UpdateResultInfo(BaseModel):
    """The latest update's outcome, as update-result.json keeps it (lado.update)."""

    model_config = ConfigDict(populate_by_name=True)

    id: str | None  # the id the server gave the update it started
    outcome: str  # running, ok, partial, failed, rolled_back, rollback_failed; "" unknown
    from_: str = Field(alias="from")
    to: str
    started_at: str
    ended_at: str | None
    sessions_failed: list[SessionCommand]
    reason: str | None
    database: str | None  # kept, restored, or None
    log: str | None
    tail: list[str]
    problem: str | None  # "written by a newer LADO": nothing else is read


def update_result_info(result: update.Result | None) -> UpdateResultInfo | None:
    if result is None:
        return None
    return UpdateResultInfo(
        id=result.id,
        outcome=result.outcome,
        from_=result.from_,
        to=result.to,
        started_at=result.started_at,
        ended_at=result.ended_at,
        sessions_failed=[SessionCommand(**one) for one in result.sessions_failed],
        reason=result.reason,
        database=result.database,
        log=result.log,
        tail=result.tail,
        problem=result.problem,
    )


class UpdateInfo(BaseModel):
    """This LADO's version, what the update check found (lado.update.check), whether this
    LADO can update itself now (self_update.refusal) and the latest update's result."""

    current: str
    prerelease: bool  # `current` is a pre-release (a release candidate)
    container: bool  # LADO runs in its container (update.in_container): a new image updates it
    # The latest release this LADO is offered (update.offered: a final release's newest final,
    # a pre-release's newest of all); None before a look found one or with the check off.
    latest: str | None
    available: str | None  # the latest release when it is newer than this LADO
    available_prerelease: bool  # `available` is a pre-release (offered only to a pre-release)
    released: str | None  # `latest`'s day, YYYY-MM-DD
    checked_at: str | None  # when the check last looked; None with the check off
    error: str | None  # why the latest look failed
    running: bool  # an update holds its lock
    can_update: bool
    why_not: str | None  # why it cannot
    # Without an installer: the commands that update to `available`; in a container the
    # host's `docker compose` command.
    by_hand: list[str]
    last: UpdateResultInfo | None


class PlanAgent(BaseModel):
    name: str
    status: str


class PlanSession(BaseModel):
    name: str
    repo: str
    agents: list[PlanAgent]
    open_runs: int


class UpdatePlan(BaseModel):
    """What an update would do, as `lado update` prints it (self_update.plan)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    released: str
    installer: str | None  # its kind; None: only by hand
    command: str | None  # the installer's command
    lost: list[str]  # what that command does not keep of the install
    downgrade: bool  # an older LADO may refuse lado.db
    sessions: list[PlanSession]  # restarted
    gone: list[SessionCommand]  # not stopped, their tmux gone: not restarted
    server: str | None  # the UI server's url, restarted
    socket: str  # the tmux socket a session that recorded none is looked for on
    # On a Mac outside the graphical session: the core's line on where the resumed agents
    # run (self_update.agents_note); None elsewhere.
    agents_note: str | None
    by_hand: list[str]


def update_plan(plan: self_update.Plan) -> UpdatePlan:
    installer = plan.installer
    return UpdatePlan(
        from_=plan.current,
        to=plan.to.version,
        released=plan.to.date,
        installer=installer.kind if installer else None,
        command=plan.command,
        lost=list(installer.lost) if installer else [],
        downgrade=plan.downgrade,
        sessions=[
            PlanSession(
                name=sess.name,
                repo=sess.repo,
                agents=[
                    PlanAgent(name=a.name, status=a.status) for a in state.list_agents(sess.name)
                ],
                open_runs=self_update.open_runs(sess.name),
            )
            for sess in plan.sessions
        ],
        gone=[
            SessionCommand(name=s.name, command=f"lado start {s.repo} --name {s.name}")
            for s in plan.gone
        ],
        server=plan.server["url"] if plan.server else None,
        socket=plan.socket,
        agents_note=plan.agents_note,
        by_hand=plan.by_hand(),
    )


class UpdateAsk(BaseModel):
    to: str  # the plan's version


class UpdateStarted(BaseModel):
    id: str  # the result of this update carries it
    requested_at: str
    log: str  # update.log, for when the server does not come back


class TmuxInfo(BaseModel):
    version: str  # or why there is none
    socket: str


class GuiSession(BaseModel):
    """On a Mac: where the server's process and LADO's tmux server run (lado.gui_session's
    places: gui, remote, no-gui, unknown)."""

    process: str
    server: str | None  # None when no tmux server runs


def gui_session_info(
    places: tuple[gui_session.Place, gui_session.Place | None] | None,
) -> GuiSession | None:
    if places is None:
        return None
    process, server = places
    return GuiSession(process=process.value, server=server.value if server else None)


class KitFactInfo(BaseModel):
    name: str
    version: str
    origin: str  # built-in, "<name> marketplace", git or folder


class SessionCounts(BaseModel):
    running: int
    stopped: int
    gone: int


class AccessInfo(BaseModel):
    """The link that opens LADO on another device, token included, or why there is none
    (share-access): `listen` is LADO_LISTEN as a container has it, `note` the container's
    note when who reaches the server is unknown."""

    link: str | None
    reason: Literal["loopback", "no-address", "unknown"] | None
    port: int
    container: bool
    listen: str | None
    note: str | None


class SystemInfo(BaseModel):
    """The system panel's facts (doctor.system_info) and the server's own."""

    version: str
    python: str
    os: str
    machine: str
    installer: str | None  # its kind, None without one (UpdateInfo.why_not says why)
    started_at: str  # the server's start
    open_to_network: bool  # it listens beyond loopback
    home: str
    home_set: bool  # LADO_HOME is set
    schema_: int | None = Field(alias="schema")
    tmux: TmuxInfo
    git: str  # its version, "not installed" or "does not run"; never a path
    gui_session: GuiSession | None  # None but on a Mac
    providers: list[ProviderInfo]
    kits: list[KitFactInfo]
    sessions: SessionCounts
    last: UpdateResultInfo | None
    telemetry: "TelemetryInfo"  # the panel's row Statistics
    report: str  # Markdown for an issue: no address, path, session name or token

    model_config = ConfigDict(populate_by_name=True)


class BugReport(BaseModel):
    """The Report a bug page (lado.bug_report.Report): the whole report to show and copy,
    and GitHub's new issue form with it, the oldest kinds of errors left out until the link
    fits."""

    title: str  # "<type> at <where>" of the newest error, "" with none
    text: str  # Markdown: no address, path, session name, message or token
    url: str  # https://github.com/ladohq/lado/issues/new?title=…&body=…
    left_out: int  # kinds of errors left out of the link's body


class TelemetryInfo(BaseModel):
    """Whether LADO sends usage statistics and its errors (lado.telemetry.State), whether
    the UI asks (its banner), and how the last try went."""

    choice: Literal["on", "off"] | None  # as it counts: None while not made, also a yes
    # to an older list of fields (new_fields)
    on: bool  # it sends
    ask: bool  # the banner shows
    off_by: str | None  # the variable that switches it off, NAME=value
    endpoint: bool  # this LADO has a statistics endpoint
    last_sent: str | None  # UTC, YYYY-MM-DDTHH:MM:SSZ
    last_error: str | None  # why the last try failed
    waiting: int  # queued errors
    new_fields: list[str]  # the fields a stored yes does not cover


class TelemetryChoice(BaseModel):
    choice: Literal["on", "off"]


GuideId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,64}$")]


class GuideFacts(BaseModel):
    """What the first-run guide skips (lado.guide.Facts)."""

    model: bool | None  # a model is connected; None: the first login check has not ended
    author: bool  # LADO's or git's own author signs commits


class GuideInfo(BaseModel):
    """The first-run guide's record and facts (lado.guide), read once per page load."""

    auto: bool  # the guide may start by itself: no LADO_GUIDE=0
    completed: bool  # the main guide is completed (also while its first record waits)
    shown: list[str]  # the ids of the hints shown, each once
    tips_off: bool
    telemetry_asked: bool  # the statistics banner still asks: the welcome waits for it
    facts: GuideFacts | None  # while not completed


class GuideAction(BaseModel):
    """A mark of the guide: `shown` its `ids`, `complete`, `tips_off`, `restart`, or
    `missing`: the `ids`' `marker` was not on screen (to LADO's error journal)."""

    action: Literal["shown", "complete", "tips_off", "restart", "missing"]
    ids: list[GuideId] = Field(default_factory=list, max_length=64)
    marker: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{0,64}$")] = ""


class TelemetryPreview(BaseModel):
    """What the next send posts (lado.telemetry.preview): the daily report, also when it
    is not due yet, and the queued errors, one event per kind."""

    report: dict
    errors: list[dict]


def telemetry_info(found: telemetry.State) -> TelemetryInfo:
    sent, error = telemetry.last_sent()
    return TelemetryInfo(
        choice=found.chosen,
        on=found.on,
        ask=found.ask,
        off_by=found.off_by,
        endpoint=found.endpoint,
        last_sent=sent,
        last_error=error,
        waiting=len(telemetry.queued()),
        new_fields=found.new_fields,
    )


class RepoInfo(BaseModel):
    """A repository of a session: now its one folder; a project will have several."""

    path: str
    remote: str | None  # origin's URL through runtime.public_remote; None without one
    branch: str | None  # None on a detached HEAD, or with the folder gone


class SessionKitInfo(BaseModel):
    """A kit of a session as the next agent would take it now (kits.find in its repo)."""

    name: str
    version: str  # "" unless valid
    source: str  # where it is, as `lado kits` says it; "" when it is not found
    valid: bool
    problem: str | None  # why it is not found or does not load
    flows: list[str]  # its flows' names; none unless valid


class SessionAbout(BaseModel):
    """What the session's head shows besides its settings: read from git, the kits and
    the provider's CLI when asked, never in the change feed (docs/design/ui.md, Session
    head)."""

    repos: list[RepoInfo]
    kits: list[SessionKitInfo]
    provider: ProviderInfo
    project: "ProjectRef | None" = None  # the project it is in, its title read now


class ProjectRef(BaseModel):
    """A project as a session's head names it."""

    id: str
    title: str | None  # None: the id is shown


class ProjectRepo(RepoInfo):
    """A repository of a project, read from its folder (lado.projects.repositories); on
    the project's page (ProjectInfo), the author its agents commit as."""

    name: str
    commit_author: CommitAuthor | None = None


class ProjectVariable(BaseModel):
    """A plain variable of a project (lado.projects.set_variable): its value is shown."""

    name: str
    value: str


class UnusedSecret(BaseModel):
    """An entry of a project's secrets folder its agents do not get, with why; `name` None
    for the folder itself. Never a value."""

    name: str | None
    reason: str


class ProjectInfo(BaseModel):
    """A project with its repositories as the disk has them now, its variables and the
    names of its secrets."""

    id: str
    title: str | None
    folder: str  # <workspace>/projects/<id>, derived
    found: bool  # whether that folder is there
    repos: list[ProjectRepo]
    variables: list[ProjectVariable]  # by name
    secrets: list[str]  # names only (lado.project_secrets.names): no value is ever given
    running: list[str]  # its sessions not stopped, by name
    overrides: list[str]  # names the outside folder gives too (lado.projects.overrides)
    unused: list[UnusedSecret]  # what its agents do not get (lado.project_secrets.unused)
    author: AuthorInfo | None = None  # its own commit author
    # GIT_AUTHOR_* and GIT_COMMITTER_* its agents' environment holds, its variables among
    # them: they win over every author; names only
    author_variables: list[str] = []
    # the author a new repository of it commits as (no remote: no server's)
    commit_author: CommitAuthor | None = None


class ProjectSummary(BaseModel):
    """A project in the list of the Projects section."""

    id: str
    title: str | None
    folder: str
    found: bool
    repos: int  # how many repositories its folder has now (0 when it is not found)
    running: list[str]  # its sessions not stopped, by name


class ProjectLaunch(BaseModel):
    """What the New session window's Project way shows (server.launch.project_launch): the
    projects, the project and repository chosen, and for that repository what a start
    there takes, as the folder check gives it for a folder."""

    projects: list[ProjectSummary]  # by title, the id without one, case aside
    project: str | None  # None: no projects
    repos: list[ProjectRepo]  # the chosen project's, by name
    repo: str | None  # None: the project has none
    # the chosen repository's git root, links resolved: the folder its sessions have
    # (SessionInfo.repo, Taken.repo); its listed path may go through a link
    root: str | None
    default_name: str | None  # runtime.project_session_name: <project>-<repo>, no repeat
    free_name: str | None = None  # as FolderInfo's
    name_state: "NameState | None"  # a session of the name in no or another project: elsewhere
    provider: "ProviderSuggestion | None"
    last: SessionInfo | None  # the repository's latest started session of this project
    # what was asked and is gone: "project", no such project; "repo", no such repository
    # in the chosen project; None: nothing asked is gone
    gone: Literal["project", "repo"] | None = None
    commit_author: "CommitAuthor | None" = None  # as FolderInfo's, for the chosen repository


class ProjectNew(BaseModel):
    """A project to make, as `lado project create` makes it."""

    id: str
    title: str | None = None


class ProjectTitle(BaseModel):
    """A project's new title, as `lado project rename` takes it; empty or None clears it."""

    title: str | None = None


class ProjectId(BaseModel):
    """The id New project offers for a title (or the one typed), its folder, and why
    `lado project create` would refuse it; asking makes nothing."""

    id: str | None
    folder: str | None
    problem: str | None


class VariableValue(BaseModel):
    """The value a project's variable is set to."""

    value: str


class SecretValue(BaseModel):
    """The value a project's secret is set to; no answer gives it back."""

    value: str


class VariableChange(BaseModel):
    """A project after a change of its variables, and its sessions that run: their agents
    keep the old environment until restarted."""

    project: ProjectInfo
    running: list[str]  # by name


class RepoNew(BaseModel):
    """A repository of a project made from scratch (lado.projects.add_new)."""

    name: str


class SessionToForget(BaseModel):
    name: str
    open_runs: int
    project: str | None  # None: a session from before projects, matched by its folder


class RepoRemoval(BaseModel):
    """What removing an entry of a project's folder does (lado.projects.removal)."""

    name: str
    kind: Literal["repository", "link"]  # a link loses the link only
    path: str
    target: str | None  # a link's target as written
    sessions: list[SessionToForget]  # its stopped sessions of the project or of none, forgotten
    unpushed: list[str]  # what its folder loses, as `lado project repo remove` shows it


class ProjectDeletion(BaseModel):
    """What deleting a project does (lado.projects.deletion), the preview `lado project
    delete` prints: names only, never a value."""

    id: str
    folder: str
    kind: Literal["folder", "link", "missing"]  # a link loses the link only
    target: str | None  # a link's target as written
    sessions: list[SessionToForget]  # its own and, in a real folder, those of none there
    unpushed: list[str]  # what a real folder loses; none for a link or a missing folder
    variables: list[str]  # the names of its plain variables
    secrets: list[str]  # the names of its secrets


class Launch(BaseModel):
    """A new session, as `lado start` takes it."""

    where: Where
    name: str | None = None
    kits: list[str] | None = None
    provider: str | None = None
    permission_mode: str | None = None
    without: list[str] | None = None
    prompt: str | None = None  # the human's first message to the supervisor (check_prompt)
    title: str | None = None  # the session's title (runtime.check_title)
    # The session's model, checked before the start: None for none, "" the CLI's own settings.
    model: str | None = None


class Resume(BaseModel):
    """A stopped session started again; what is given replaces its stored settings."""

    kits: list[str] | None = None
    provider: str | None = None
    permission_mode: str | None = None
    without: list[str] | None = None
    prompt: str | None = None  # the human's first message to the supervisor (check_prompt)
    # The session's model: None keeps its own (none after a change of provider), "" is the
    # CLI's own settings.
    model: str | None = None


class Taken(BaseModel):
    """The detail of a 409 to a new session: the session that has the name."""

    message: str
    status: runtime.SessionStatus
    repo: str


class Refused(BaseModel):
    """The detail of a 400 to a start or resume that the session's kits refuse: why, and
    the --without items that would each resolve it (a name in two kits), if any."""

    message: str
    switch_off: list[str]


class Started(BaseModel):
    session: SessionInfo
    resumed: bool
    changes: list[str]  # the settings a resume replaced
    problems: list[str]  # open runs that cannot go on as they are
    lead: str  # who leads the session, as `lado start` prints it
    # What `lado start` prints as warnings: the kits' supervisors not used, what holds the
    # supervisor before its first hook (e.g. a question of its CLI for the human).
    warnings: list[str]


class Worktree(BaseModel):
    path: str
    branch: str


class StopPreview(BaseModel):
    agents: list[str]  # the agents a stop closes
    dropped: int  # messages no agent got, dropped by a stop now
    questions: int  # open questions to the human, closed by a stop now
    open_runs: list[str]  # they stay
    worktrees: list[Worktree]  # they stay on disk


class Stopped(BaseModel):
    dropped: int


class ForgetPreview(BaseModel):
    open_runs: list[str]  # dropped with the session (force)
    worktrees: list[Worktree]  # left on disk


class Forgotten(BaseModel):
    open_runs: list[str]
    worktrees: list[Worktree]


AgentStatus = Literal["starting", "busy", "idle", "background", "waiting", "stopped"]


class ModelInfo(BaseModel):
    """An agent's model or effort, and where it came from."""

    name: str | None  # None while unknown: the CLI's default
    source: str  # one of state.MODEL_SOURCES, or a newer LADO's token
    detail: str | None  # which part of the source, e.g. "profile work"
    words: str  # what the UI shows for the source (state.source_words)
    # A model of a saved server (lado.model_settings.shown): `name` is then the model as the
    # server names it, this its saved name, read now.
    configured: str | None = None
    server: str | None = None  # that server's name
    address: str | None = None  # and address


class AgentInfo(BaseModel):
    name: str
    role: str
    provider: str
    status: AgentStatus
    run: str | None  # the flow run it works for
    task: str | None  # the first line of its task; None for none
    # Why it has its status, as far as LADO knows (runtime.status_reason): in `waiting`, why
    # it waits after failed messages and what the human can do (None when it waits for the
    # human in its terminal, a prompt); in `stopped`, why its process ended. Else None.
    status_reason: str | None
    # The provider whose CLI's login it waits for (lado.logins.waits_for), so the UI offers
    # "Log in…" without reading the reason; None for any other status or reason.
    login_wait: str | None
    branch: str | None  # a worker's; None for the supervisor, which works in the repo
    worktree: str | None  # a worker's folder; None for the supervisor
    spawned_at: str  # UTC, ISO 8601: its latest spawn
    since: str  # UTC, ISO 8601: when it got its status, as `lado ls` says
    model: ModelInfo  # the model it runs on
    effort: ModelInfo  # its reasoning effort


class CommitInfo(BaseModel):
    sha: str
    subject: str
    at: str  # UTC, ISO 8601


class WorkInfo(BaseModel):
    """Where a worker's work stands in git when asked (runtime.work_state): what finishing
    it goes by."""

    branch: str
    base: str  # the repo's current branch
    ahead: int  # commits not in base: 0 means merged
    behind: int
    uncommitted: int  # paths with changes in its worktree
    # With its branch gone, ahead, behind and the last commit are its worktree's HEAD's;
    # None when both are gone
    last_commit: CommitInfo | None
    # "worktree", "branch": those no longer there (deleted by hand, or by an end that
    # stopped half way); finishing the worker removes what is left
    gone: list[str]


class AgentDetails(BaseModel):
    task: str | None  # the whole task
    # The state of its work now; None for an agent without a branch of its own (the
    # supervisor), or when git cannot tell, and then work_problem says why.
    work: WorkInfo | None
    work_problem: str | None


class FinishPreviewInfo(BaseModel):
    """What finishing the worker would do now (runtime.finish_preview)."""

    removes_worktree: bool  # else only its window closes: its run keeps the worktree
    refused: str | None  # why it cannot finish without discarding its work
    work: WorkInfo | None


class Finish(BaseModel):
    discard: bool = False


class Transition(BaseModel):
    """A flow event's move, as state.transition reads its detail."""

    from_state: str
    outcome: str
    to_state: str


class RunEventInfo(BaseModel):
    """What happened to a flow run: its start, a transition, a gate, its end."""

    id: int
    run: str
    kind: str  # flow_start | flow | flow_end | flow_cancel | flow_set | gate_open | ...
    actor: str  # the agent that did it, or lado
    # As the core wrote it. The server does not parse it, but for a transition: read by
    # state.transition next to its writer, so the UI gets the move without a parser of its own.
    detail: str
    transition: Transition | None  # only of a flow event whose detail is one
    created_at: str  # UTC, ISO 8601


class RecordInfo(BaseModel):
    """One write of an artifact's content; never changed (docs/design/artifacts.md)."""

    id: str
    media_type: str
    size: int  # bytes
    hash: str  # sha256 hex of the content
    author: str
    run: str | None  # in a run's scope: the run and its state it was written in
    state: str | None
    summary: str | None  # what changed, one line
    created_at: str  # UTC, ISO 8601


class ArtifactInfo(BaseModel):
    """A named document of the session, as of its latest record."""

    id: str
    session: str
    scope: str  # the run's name, '' for the session's
    name: str
    full_name: str  # <run>/<name>, or <name> in the session's scope
    title: str | None
    latest: RecordInfo


class RecordView(BaseModel):
    """A record with its artifact as it is now."""

    artifact: ArtifactInfo
    record: RecordInfo


class AttachmentInfo(BaseModel):
    """An artifact as a message or a note has it attached: the record it was at then. It
    changed since when its artifact's latest record has another hash (the UI compares)."""

    artifact: str  # the artifact's id
    record: str  # the attached record's id
    full_name: str
    name: str
    scope: str
    title: str | None
    media_type: str
    size: int
    hash: str


class NoteInfo(BaseModel):
    """A note a run's step reported, with the state it was reported from: the record of
    the step (state.NOTES_STEP)."""

    id: int
    run: str
    state: str
    kind: Literal["report", "override"]  # override: kept, but never a state's report
    actor: str  # who reported it; '' in notes from before LADO 0.18
    outcome: str  # '' in notes from before LADO 0.18 and for the human's flow-set
    # Where the outcome leads; a loop limit kept the run out of it when its next note is
    # the loop gate's answer. '' in notes from before LADO 0.18.
    target: str
    summary: str
    body: str
    attachments: list[AttachmentInfo]
    created_at: str  # UTC, ISO 8601


class FlowStateInfo(BaseModel):
    """A state of a run's flow, as the run's snapshot has it."""

    name: str
    kind: Literal["work", "gate", "end"]
    agent: str | None  # work: the role that acts
    gate: Literal["approval", "choice"] | None
    ask: str | None  # gate: the question for the human
    outcomes: dict[str, str]  # outcome -> the state it leads to
    max_visits: int | None
    reads: list[str]  # the run's artifacts it shows, by their bare names
    produces: list[str]  # work: the artifacts its step must write


class RunInfo(BaseModel):
    """A flow run: where it is, who acts and its flow."""

    name: str
    flow: str
    kit: dict[str, str]  # name, version and source of the flow's kit
    task: str
    state: str
    status: Literal["active", "waiting", "ended", "cancelled"]
    reason: str  # why it waits for the human, or was cancelled
    # Who acts next, as the core says it (runs.acting): the supervisor, a worker,
    # "<role> (not spawned)", "human", or '' for a closed run. The UI does not parse it.
    acting: str
    visits: dict[str, int]  # state -> times entered
    gate: int | None  # the id of its open gate
    worktree: str
    branch: str
    language: str  # the human's language, for the notes; '' for none given
    created_at: str  # UTC, ISO 8601
    since: str  # UTC, ISO 8601: its latest event, since when it is where it is
    ended_at: str | None  # an ended or cancelled run's: its latest event
    states: list[FlowStateInfo]  # in the order the flow declares them; [] with a problem
    problem: str | None  # why its flow snapshot cannot be read; None when it can


class RecommendationInfo(BaseModel):
    """The lead's recommendation on a gate or on another agent's question to the human
    (lado.runtime.recommend): asked for, given, or not given when the lead's turn (or the
    lead) ended without it."""

    state: Literal["asked", "given", "missing"]
    text: str  # Markdown; '' until given
    choice: str | None  # the option it recommends, if any
    disagrees: bool  # with `by`
    by: str | None  # who reported the note that led to the gate, or who asks; None for none
    at: str | None  # UTC, ISO 8601: when it was given


def recommendation_info(
    item: state.Gate | state.Message, by: str | None
) -> RecommendationInfo | None:
    """The item's recommendation; None when it was never asked for."""
    if item.recommendation_state is None:
        return None
    return RecommendationInfo(
        state=item.recommendation_state,
        text=item.recommendation,
        choice=item.recommended_choice,
        disagrees=item.recommendation_disagrees,
        by=by,
        at=_utc(item.recommended_at) if item.recommended_at else None,
    )


class GateInfo(BaseModel):
    """A flow run's question to the human: open while `answer` is None."""

    id: int
    run: str
    state: str  # the gate state, or the state a loop limit kept the run out of
    kind: Literal["approval", "choice", "loop"]
    question: str
    options: list[str]
    note: str  # the note of the step that led to the gate
    note_body: str
    attachments: list[AttachmentInfo]  # that note's, kept with it (by its id)
    # The full names of the run's artifacts the gate state reads, but those attached to the
    # note (runs.gate_reads): only while it is open, since what the human saw when
    # answering is not kept. Names only: the UI shows each one's latest record from the
    # feed's artifacts. A loop limit reads none; None too when its run's flow cannot be
    # read (problem).
    reads: list[str] | None
    answer: str | None  # an option, or how it was closed otherwise (overridden, cancelled)
    comment: str
    answered_by: str | None
    created_at: str  # UTC, ISO 8601
    answered_at: str | None
    # The id of the run's event its closing wrote (a flow move, a flow_set or a
    # flow_cancel; state.GATES_CLOSED_EVENT): the chat links the answer's comment to that
    # move. None while open, and for an older gate whose event was not found.
    closed_by_event: int | None
    # The files the human's answer gave the next step (runs.gate_answer_attachments): the
    # attachments of the note it kept. Empty while open, for a gate closed otherwise, and
    # for one closed before schema 31.
    answer_attachments: list[AttachmentInfo]
    problem: str | None  # why its run's flow snapshot cannot be read; None when it can
    # Who reported the note that led to the gate (runs.recommendation_by); None without one.
    note_by: str | None
    recommendation: RecommendationInfo | None  # the lead's; None when never asked


class GateAnswer(BaseModel):
    """The human's answer to a gate: an option, a comment for the next step, and the full
    names of the files uploaded for it (POST …/artifacts)."""

    option: str
    comment: str = ""
    artifacts: list[str] = []


class MessageInfo(BaseModel):
    """A message, a question to the human (kind "question") or an answer to one."""

    model_config = ConfigDict(populate_by_name=True)

    id: int
    from_: str = Field(alias="from")
    to: str
    kind: Literal["message", "question"]
    summary: str
    body: str
    state: Literal["pending", "sent", "delivered", "read", "dropped", "failed"]
    choices: list[str] | None
    free_answer: bool
    question_state: Literal["open", "answered", "dismissed", "closed", "stopped"] | None
    # The answer's or dismissal's id; of a stopped question, LADO's message to the supervisor
    # about it, no reply.
    answered_by: int | None
    reply_to: int | None  # an answer's or dismissal's: the question's id
    choice: str | None
    reply_state: Literal["replied", "missing"] | None  # missing: replied only in its terminal
    attachments: list[AttachmentInfo]
    created_at: str  # UTC, ISO 8601
    # A question's: the lead's recommendation on it; None when never asked, and for every
    # message that is no question.
    recommendation: RecommendationInfo | None


class MessagePage(BaseModel):
    """A page of a session's messages, oldest first, and whether messages that match come
    before its first one."""

    items: list[MessageInfo]
    earlier: bool


class MessageText(BaseModel):
    """The human's text from the composer, with the full names of the files uploaded for
    it (POST …/artifacts); the text may be empty when there are some."""

    to: str = "supervisor"
    text: str
    artifacts: list[str] = []


class Limits(BaseModel):
    """What the composer checks before an upload and how it marks a file, all the core's
    (lado.artifacts, lado.runtime): the UI keeps no copy."""

    extensions: dict[str, str]  # a file name's extension -> its media type
    text_types: list[str]  # read as text besides text/*
    agent_images: list[str]  # the images read_artifact shows an agent
    max_size: int  # bytes of a file
    max_files: int  # files of a message
    image_limit: int  # bytes of an image an agent is shown
    image_max_side: int  # px
    max_message: int  # characters of a message's text; a longer paste becomes a file
    max_title: int  # characters of a session's title, after trimming


class Reply(BaseModel):
    """The human's reply to one open question: one of its choices, own words, or with
    `skip` a dismissal, `text` then its comment; with the full names of the files uploaded
    for it (POST …/artifacts), with which own words may be empty."""

    question: int
    choice: str | None = None
    text: str | None = None
    skip: bool = False
    artifacts: list[str] = []


class Replies(BaseModel):
    """The replies of a tab of the waiting card: open questions of one agent."""

    answers: list[Reply]


class Sent(BaseModel):
    result: str  # what became of it: delivered, sent or queued, and why


class WaitingItem(BaseModel):
    """One thing that waits for the human (Needs you): an open gate, an open question to
    the human or an agent in `waiting`, with the one of `gate`, `question`, `agent` its
    kind names."""

    session: str
    kind: Literal["gate", "question", "agent"]
    # gate:<id>, question:<id>, agent:<session>/<name>@<since>: a new wait of the same agent
    # is a new item
    key: str
    since: str  # UTC, ISO 8601: when it opened, or the agent got `waiting`
    gate: GateInfo | None = None
    question: MessageInfo | None = None
    agent: AgentInfo | None = None


def message_info(message: state.Message) -> MessageInfo:
    return MessageInfo(
        id=message.id,
        from_=message.sender,
        to=message.recipient,
        kind=message.kind,
        summary=message.title,
        body=message.body,
        state=message.state,
        choices=message.choices,
        free_answer=message.free_answer,
        question_state=message.question_state,
        answered_by=message.answered_by,
        reply_to=message.reply_to,
        choice=message.choice,
        # Reminded: the verdict waits for the reminder's turn (state.check_replies).
        reply_state=None if message.reply_state == state.REMINDED else message.reply_state,
        attachments=attachment_infos(state.message_attachments(message.id))
        if message.attachments
        else [],
        created_at=_utc(message.created_at),
        recommendation=recommendation_info(message, message.sender)
        if message.kind == state.QUESTION
        else None,
    )


def record_info(record: artifacts.Record) -> RecordInfo:
    return RecordInfo(
        id=record.id,
        media_type=record.media_type,
        size=record.size,
        hash=record.hash,
        author=record.author,
        run=record.run,
        state=record.state,
        summary=record.summary,
        created_at=_utc(record.created_at),
    )


def artifact_info(artifact: artifacts.Artifact, latest: artifacts.Record) -> ArtifactInfo:
    return ArtifactInfo(
        id=artifact.id,
        session=artifact.session,
        scope=artifact.scope,
        name=artifact.name,
        full_name=artifact.full_name,
        title=artifact.title,
        latest=record_info(latest),
    )


def attachment_infos(rows: list[tuple[str, str]]) -> list[AttachmentInfo]:
    """The attachments of a message or a note, by the core's one builder."""
    return [attachment_info(a) for a in artifacts.attached(rows)]


def attachment_info(attached: artifacts.Attachment) -> AttachmentInfo:
    artifact, record = attached.artifact, attached.record
    return AttachmentInfo(
        artifact=artifact.id,
        record=record.id,
        full_name=artifact.full_name,
        name=artifact.name,
        scope=artifact.scope,
        title=artifact.title,
        media_type=record.media_type,
        size=record.size,
        hash=record.hash,
    )


def _utc(created_at: str) -> str:
    """A time as lado.db keeps it ("YYYY-MM-DD HH:MM:SS", UTC) in ISO 8601."""
    return created_at.replace(" ", "T") + "Z"


def db_second(when: datetime.datetime, after: bool = False) -> str:
    """The start of the second of `when` (UTC when it names no zone), or with `after` of the
    next second, as lado.db keeps times: a time from the UI has milliseconds that a row of
    the same second may not have."""
    if when.tzinfo is not None:
        when = when.astimezone(datetime.timezone.utc)
    second = when.replace(microsecond=0, tzinfo=None)
    if after:
        second += datetime.timedelta(seconds=1)
    return second.strftime("%Y-%m-%d %H:%M:%S")


def _first_line(text: str | None) -> str | None:
    lines = (text or "").strip().splitlines()
    return lines[0].strip() if lines else None


def _iso(when: datetime.datetime) -> str:
    """A UTC time in ISO 8601, as _utc gives lado.db's."""
    return when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def agent_info(agent: state.Agent) -> AgentInfo:
    spawned, since = state.agent_times(agent.session, agent.name)
    added = _utc(agent.created_at)  # an agent written without LADO's runtime has no events
    worker = agent.branch is not None
    reason = (
        runtime.status_reason(agent.session, agent.name)
        if agent.status in (state.WAITING, state.STOPPED)
        else None
    )
    return AgentInfo(
        name=agent.name,
        role=agent.role,
        provider=agent.provider,
        status=agent.status,
        run=agent.run,
        task=_first_line(agent.task),
        status_reason=reason,
        login_wait=logins.waits_for(agent, reason) if agent.status == state.WAITING else None,
        branch=agent.branch,
        worktree=agent.cwd if worker else None,
        spawned_at=_iso(spawned) if spawned else added,
        since=_iso(since) if since else added,
        model=_agent_model(agent),
        effort=_model_info(agent, agent.effort, agent.effort_source, agent.effort_detail),
    )


def _agent_model(agent: state.Agent) -> ModelInfo:
    info = _model_info(agent, agent.model, agent.model_source, agent.model_detail)
    found = model_settings.agent_shown(agent)
    if found is None:
        return info
    return info.model_copy(
        update={
            "name": found.model,
            "configured": found.name,
            "server": found.server,
            "address": found.address,
        }
    )


def _model_info(agent: state.Agent, name: str | None, source: str, detail: str | None) -> ModelInfo:
    try:
        title = providers.get(agent.provider).title
    except ValueError:  # a newer LADO's provider
        title = agent.provider
    words = state.source_words(source, detail, title)
    return ModelInfo(name=name, source=source, detail=detail, words=words)


def work_info(work: runtime.WorkState) -> WorkInfo:
    last = work.last_commit
    return WorkInfo(
        branch=work.branch,
        base=work.base,
        ahead=work.ahead,
        behind=work.behind,
        uncommitted=work.uncommitted,
        last_commit=CommitInfo(sha=last.sha, subject=last.subject, at=_iso(last.at))
        if last
        else None,
        gone=work.gone,
    )


def agent_details(agent: state.Agent) -> AgentDetails:
    if agent.branch is None:
        return AgentDetails(task=agent.task, work=None, work_problem=None)
    try:
        work = runtime.work_state(agent.session, agent.name)
    except runtime.LadoError as error:
        return AgentDetails(task=agent.task, work=None, work_problem=str(error))
    return AgentDetails(task=agent.task, work=work_info(work), work_problem=None)


def finish_preview_info(preview: runtime.FinishPreview) -> FinishPreviewInfo:
    return FinishPreviewInfo(
        removes_worktree=preview.removes_worktree,
        refused=preview.refused,
        work=work_info(preview.work) if preview.work else None,
    )


def waiting_item(waits: state.Waits) -> WaitingItem:
    since = _utc(waits.since)
    if waits.gate is not None:
        key, kind = f"gate:{waits.gate.id}", "gate"
    elif waits.question is not None:
        key, kind = f"question:{waits.question.id}", "question"
    else:
        assert waits.agent is not None, "a wait is a gate, a question or an agent"
        key, kind = f"agent:{waits.session}/{waits.agent.name}@{since}", "agent"
    return WaitingItem(
        session=waits.session,
        kind=kind,
        key=key,
        since=since,
        gate=gate_info(waits.gate) if waits.gate else None,
        question=message_info(waits.question) if waits.question else None,
        agent=agent_info(waits.agent) if waits.agent else None,
    )


def run_event_info(event: state.Event) -> RunEventInfo:
    assert event.run is not None, "only a run's event is a RunEventInfo"
    move = state.transition(event.detail) if event.kind == state.FLOW else None
    return RunEventInfo(
        id=event.id,
        run=event.run,
        kind=event.kind,
        actor=event.agent,
        detail=event.detail,
        transition=None
        if move is None
        else Transition(from_state=move[0], outcome=move[1], to_state=move[2]),
        created_at=_utc(event.created_at),
    )


def note_info(note: state.Note) -> NoteInfo:
    return NoteInfo(
        id=note.id,
        run=note.run,
        state=note.state,
        kind=note.kind,
        actor=note.actor,
        outcome=note.outcome,
        target=note.target,
        summary=note.summary,
        body=note.body,
        attachments=attachment_infos(state.note_attachments(note.id)) if note.attachments else [],
        created_at=_utc(note.created_at),
    )


def flow_state_info(found: flows.State) -> FlowStateInfo:
    return FlowStateInfo(
        name=found.name,
        kind=found.kind,
        agent=found.agent or None,
        gate=found.gate or None,
        ask=found.ask or None,
        outcomes=found.outcomes,
        max_visits=found.max_visits,
        reads=list(found.reads),
        produces=list(found.produces),
    )


_logged: set[tuple[str, str]] = set()  # (session, message) of the problems logged already


def _unreadable(session: str, error: runs.SnapshotError) -> str:
    """The problem of an item built without its run's flow, logged once: the feed builds
    the item again on every change of the run or of its session's agents."""
    problem = str(error)
    if (session, problem) not in _logged:
        _logged.add((session, problem))
        log.warning("session %s: %s", session, problem)
    return problem


def run_info(run: state.Run) -> RunInfo:
    last = state.last_run_event(run.session, run.name)
    since = _utc(last.created_at if last else run.created_at)
    gate = state.open_gate(run.session, run.name) if run.status == state.WAITING else None
    acting, _ = runs.acting_or_problem(run)
    problem = None
    try:
        states = [flow_state_info(s) for s in runs.flow_of(run).states.values()]
    except runs.SnapshotError as error:
        problem = _unreadable(run.session, error)
        states = []
    return RunInfo(
        name=run.name,
        flow=run.flow,
        kit=run.kit,
        task=run.task,
        state=run.state,
        status=run.status,
        reason=run.reason,
        acting=acting,
        visits=run.visits,
        gate=gate.id if gate else None,
        worktree=run.worktree,
        branch=run.branch,
        language=run.language,
        created_at=_utc(run.created_at),
        since=since,
        ended_at=since if run.status not in state.OPEN else None,
        states=states,
        problem=problem,
    )


def gate_info(gate: state.Gate) -> GateInfo:
    reads = problem = None
    if gate.answer is None:
        try:
            reads = [artifacts.full_name(gate.run, name) for name in runs.gate_reads(gate)]
        except runs.SnapshotError as error:
            problem = _unreadable(gate.session, error)
    note_by = runs.recommendation_by(gate)
    return GateInfo(
        id=gate.id,
        run=gate.run,
        state=gate.state,
        kind=gate.kind,
        question=gate.question,
        options=gate.options,
        note=gate.note,
        note_body=gate.note_body,
        attachments=[attachment_info(a) for a in runs.gate_attachments(gate)],
        reads=reads,
        answer=gate.answer,
        comment=gate.comment,
        answered_by=gate.answered_by or None,
        created_at=_utc(gate.created_at),
        answered_at=_utc(gate.answered_at) if gate.answered_at else None,
        closed_by_event=gate.closed_event,
        answer_attachments=[attachment_info(a) for a in runs.gate_answer_attachments(gate)],
        problem=problem,
        note_by=note_by,
        recommendation=recommendation_info(gate, note_by) if gate.recommendation_state else None,
    )


def session_info(sess: state.Session) -> SessionInfo:
    project = state.get_project(sess.project) if sess.project else None
    gates, questions, agents = state.waiting_for_human(sess.name)
    status = runtime.session_status(sess)
    ran = runtime.session_time(sess, status)
    busy = state.working_agents(sess.name) if status == runtime.SessionStatus.RUNNING else 0
    return SessionInfo(
        name=sess.name,
        repo=sess.repo,
        status=status,
        agents=len(state.list_agents(sess.name)),
        waiting=Waiting(gates=gates, questions=questions, agents=agents),
        busy=busy,
        kits=sess.kits,
        provider=sess.provider,
        permission_mode=sess.permission_mode,
        without=sess.without,
        ran_seconds=ran.ran_seconds,
        running_since=_iso(ran.running_since) if ran.running_since else None,
        stopped_at=_utc(sess.stopped_at) if sess.stopped_at else None,
        title=sess.title,
        project=sess.project,
        project_title=project.title if project else None,
        **_session_model(sess),
    )


def _session_model(sess: state.Session) -> dict:
    """SessionInfo's `model` and `model_missing`; a table that cannot be read says nothing: a
    resume that keeps it is refused with its reason."""
    if sess.power is None or not sess.power.readable:
        return {"model": None, "model_missing": False}
    row = sess.power.row()
    if row.model_id is None:
        return {"model": row.model, "model_missing": False}
    saved = state.model_by_id(row.model_id)
    return {"model": saved.name if saved else row.shown, "model_missing": saved is None}


def model_refusal(refused: runtime.ModelRefused) -> ModelRefusal:
    return ModelRefusal(
        message=str(refused),
        text=refused.refused.window,
        short=refused.refused.short,
        peek=refused.refused.peek,
        retry=refused.refused.retry,
    )


def worktrees(found: dict[str, str]) -> list[Worktree]:
    return [Worktree(path=path, branch=branch) for path, branch in found.items()]


def started(done: runtime.Started) -> Started:
    return Started(
        session=session_info(state.get_session(done.session.name) or done.session),
        resumed=done.resumed,
        changes=done.changes,
        problems=done.problems,
        lead=done.lead,
        warnings=done.warnings,
    )


def _skill_names(kit: kits.Kit) -> list[str]:
    """Its own skills and those of its packs that are fetched."""
    packs = [name for pack in kit.packs.values() for name in (pack.skills or {})]
    return [*kit.skills, *packs]


def installed_kit_info(found: kits.Found) -> InstalledKitInfo:
    """An installed kit (`found.installed`) or a built-in one, loaded from its files; one
    that does not load says why. Reads only its own row and files."""
    row = found.installed
    try:
        kit: kits.Kit | None = found.load()
        problem = None
    except kits.KitError as exc:
        kit, problem = None, str(exc)
    kind: KitKind = "built-in" if row is None else "git" if row.address else "folder"
    return InstalledKitInfo(
        name=found.name,
        version=kit.version if kit else "",
        description=kit.description if kit else "",
        valid=kit is not None,
        problem=problem,
        kind=kind,
        address=row.address if row else None,
        tag=row.tag if row else None,
        commit=row.commit if row else None,
        folder=row.folder if row else None,
        marketplace=row.marketplace if row else None,
        installed_at=_utc(row.installed_at) if row and row.installed_at else None,
        updated_at=_utc(row.updated_at) if row and row.updated_at else None,
        agents=len(kit.agents) if kit else 0,
        skills=len(_skill_names(kit)) if kit else 0,
        flows=len(kit.flows) if kit else 0,
        mcp=kits.mcp_names(kit) if kit else [],
        missing=row is not None and not found.path.is_dir(),
    )


def kit_users_info(kit: str, users: runtime.KitUsers) -> KitUsersInfo:
    return KitUsersInfo(
        running=users.running,
        stopped=users.stopped,
        running_line=users.running_line(kit),
        stopped_line=users.stopped_line(kit),
    )


def plan_info(plan: kits.Install, users: runtime.KitUsers | None = None) -> PlanInfo:
    """A plan as the UI shows it; an update's with the sessions that use the kit."""
    if plan.tag is None:
        spec = plan.address
    elif plan.marketplace and plan.installed is None:
        spec = f"{plan.name}@{plan.tag}"
    else:
        spec = f"{plan.address}@{plan.tag}"
    notes = []
    if plan.current:
        notes.append(kits.current_line(plan))
    elif users is not None:
        notes.append(kits.update_line(plan, users.running))
    return PlanInfo(
        name=plan.name,
        version=plan.kit.version,
        description=plan.kit.description,
        spec=spec,
        address=plan.address,
        tag=plan.tag,
        commit=plan.commit,
        source=plan.source,
        marketplace=plan.marketplace,
        installed=plan.installed,
        needs_confirmation=plan.needs_confirmation,
        current=plan.current,
        versions=list(plan.versions),
        agents=list(plan.kit.agents),
        skills=_skill_names(plan.kit),
        flows=list(plan.kit.flows),
        mcp=[McpInfo(name=name, command=" ".join(m.command)) for name, m in plan.mcp.items()],
        new_mcp=list(plan.new_mcp),
        warnings=[*plan.warnings, *kits.new_mcp_warnings(plan)],
        notes=notes,
        users=None if users is None else kit_users_info(plan.name, users),
        before=None if plan.before is None else kit_contents_info(plan.before),
    )


def kit_contents_info(kit: kits.Kit) -> KitContentsInfo:
    return KitContentsInfo(
        agents=list(kit.agents),
        skills=_skill_names(kit),
        flows=list(kit.flows),
        mcp=kits.mcp_names(kit),
    )


def outdated_info(row: kits.Outdated) -> OutdatedInfo:
    above = (
        row.latest
        and row.latest != row.installed
        and gitcache.sorted_versions([row.installed, row.latest])[-1] == row.latest
    )
    return OutdatedInfo(
        newer=row.latest if above else None,
        name=row.name,
        installed=row.installed,
        latest=row.latest,
        pre=row.pre,
        note=row.note,
        warnings=list(row.warnings),
    )


def offer_info(offer: marketplaces.Offer, installed: set[str]) -> OfferInfo:
    entry = offer.entry
    return OfferInfo(
        name=offer.name,
        marketplace=offer.marketplace,
        address=offer.address,
        installed=offer.name in installed,
        index=None if entry is None else IndexEntryInfo(**dataclasses.asdict(entry)),
    )


def marketplace_info(market: state.Marketplace) -> MarketplaceInfo:
    """A marketplace and what its clone says now; never the network."""
    problems = []
    try:
        listed = marketplaces.listed(market)
    except marketplaces.MarketplaceError as exc:
        listed, problems = None, [str(exc)]
    found = marketplaces.index(market)
    if found.problem and found.problem not in problems:
        problems.append(found.problem)
    return MarketplaceInfo(
        name=market.name,
        url=marketplaces.url(market),
        enabled=market.enabled,
        updated_at=_utc(market.updated_at) if market.updated_at else None,
        official=market.name == marketplaces.OFFICIAL,
        kits=None if listed is None else len(listed),
        index=found.present,
        problem="; ".join(problems) or None,
    )
