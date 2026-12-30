"""The provider interface: what LADO needs from an agent CLI (Claude Code, Codex, ...)."""

import contextlib
import copy
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from lado import (
    agent_client,
    agent_queue,
    agent_token,
    execution,
    git_workspace,
    interpreter,
    places,
    state,
    toml_text,
)
from lado import agent_env as outside_env

# The launch variable of an agent on a server for a CLI of one model per process: the server's
# id. The CLI's own login is then not what the agent runs on (Provider.needs_login).
MODEL_SERVER = "LADO_MODEL_SERVER"
KEY_VARIABLE = "LADO_MODEL_KEY_"  # + the server's id in capitals: an agent's variable of its key
SERVER_PROVIDER = "lado-"  # + the server's id: its name as a provider of a CLI's own config

# Neutral hook events. A provider maps its own hook events onto these; see lado.hooks.
SESSION_START = "session_start"
PROMPT_SUBMIT = "prompt_submit"  # the agent received input, e.g. a typed message
TURN_END = "turn_end"
WAITING = "waiting"  # the agent needs the human, e.g. a permission prompt
RESUMED = "resumed"  # the human answered what the agent waited for; it works again
SESSION_END = "session_end"
# The agent leaves its conversation for another one and its process goes on (Claude Code's
# /clear and /resume): not ready until CONVERSATION_START, but not gone either.
CONVERSATION_END = "conversation_end"
CONVERSATION_START = "conversation_start"  # ready again, in the other conversation
# What LADO runs inside the CLI failed (a plugin could not hand the turn-end hook's output
# on): Event.error says what; lado.hooks writes it to hooks.log.
HOOK_ERROR = "hook_error"

# The class of a hook event. It needs an answer when the CLI waits for the hook and acts on
# what LADO's handling gives back: its printed output, or the hook's end where LADO holds the
# CLI until it is ready. Every other event is a notification. The rule is the same for every
# CLI; an event the code does not settle needs an answer. Nothing acts on the class yet.
NEEDS_ANSWER = "needs_answer"
NOTIFICATION = "notification"
# Each neutral event's class; a provider refines it for its own events (Provider.event_classes).
# The class goes by the native event, so CONVERSATION_START and CONVERSATION_END, which only a
# payload gives for the CLIs LADO supports, take their native event's class there. Their
# entries stay: every neutral event has a default, and a provider may map a native event
# straight onto either (the integration tests' fake agent does).
EVENT_CLASSES = {
    # A start the CLI may hold: Claude Code's first turn waits for LADO's MCP tools.
    SESSION_START: NEEDS_ANSWER,
    CONVERSATION_START: NEEDS_ANSWER,
    # A read-only agent's turn start: the CLI waits while LADO takes the git snapshot of it.
    PROMPT_SUBMIT: NEEDS_ANSWER,
    TURN_END: NEEDS_ANSWER,  # its output hands the agent its queue or tells it to go on
    # LADO prints nothing for these.
    WAITING: NOTIFICATION,
    RESUMED: NOTIFICATION,
    SESSION_END: NOTIFICATION,
    CONVERSATION_END: NOTIFICATION,
    HOOK_ERROR: NOTIFICATION,
}


@dataclass(frozen=True)
class Capabilities:
    status_events: bool  # hooks report when the agent starts, works and stops
    # A hook reports that the agent waits for the human (WAITING). A provider that reports
    # it reports the answer too (RESUMED), with the same key: else the agent would look
    # waiting until its turn ends.
    permission_event: bool
    deliver_on_turn_end: bool  # the turn-end hook can hand the agent its queued messages
    skills: bool  # the agent loads SKILL.md folders that LADO places for it
    # The session-start hook can hold the first turn until the CLI has listed LADO's MCP
    # tools (lado.hooks waits for it); False where that hook would hold the MCP server too.
    hold_first_turn: bool = False
    # The CLI takes its first messages' lines (never a body) on its command line, as the
    # `notice` of render (launch_command), before anything can be typed into it; they are
    # handed over as typed (lado.runtime).
    notice_on_argv: bool = False
    # The CLI starts its session (its session-start hook) only when its first input is
    # submitted: an agent with an empty queue would never be ready, so LADO gives it a line
    # of its own (lado.runtime). Only with notice_on_argv, which takes that line.
    session_start_on_first_input: bool = False
    # The CLI takes what its turn-end hook printed once the hook has ended by itself, goes
    # on with a turn from it, and that turn's end says so (Event.continued): a printed
    # batch waits for that turn's end, not for a delay (lado.hooks marks it printed,
    # lado.runtime._plan). False where more can fail after the print (a plugin's own call).
    output_taken_when_printed: bool = False
    # The CLI's own config can take the agent's edit tools away, also from its subagents and
    # in the permission modes LADO runs it with (AgentSpec.read_only). True only once checked
    # by hand on the CLI's tested version, as its provider's comment says; LADO refuses to
    # launch a read-only agent on a CLI that cannot (lado.runtime).
    deny_edit_tools: bool = False
    # An agent of this CLI cannot work without a login: LADO holds it, waiting, until the
    # CLI's login_status says there is one (lado.runtime, lado.login_wait). False for a CLI
    # that also works with models that need no login. Read through Provider.needs_login,
    # which a CLI whose need follows its model answers from the environment.
    needs_login: bool = False


@dataclass(frozen=True)
class ModeWords:
    """How the UI names a permission mode: its title, its few words in a summary, one line
    of what it does, and whether it puts the folder at risk."""

    title: str
    summary: str
    description: str
    risky: bool = False


@dataclass(frozen=True)
class Event:
    kind: str  # one of the neutral events above
    prompt: str = ""  # the input the agent received, for PROMPT_SUBMIT
    # For WAITING and RESUMED: the provider's id of the request waited for or answered, so
    # that only its answer ends the wait (lado.state.resume); "" where there is none.
    key: str = ""
    # For TURN_END: why the turn ended on an error (an API error, a rate limit), one short
    # line; "" for a turn that ended as usual, or that the human cancelled.
    error: str = ""
    # For TURN_END with an error cut to that line: its whole text, "" for one that fits.
    details: str = ""
    # For TURN_END with an error: the provider says the error passes by itself (an
    # overloaded or failing API), so LADO resumes the agent after a while (lado.hooks).
    transient: bool = False
    # The CLI ignores what the hook prints (Claude Code's StopFailure): the queue cannot go
    # in the hook's output, so it is typed in.
    output_ignored: bool = False
    # For TURN_END: this turn went on from what the previous turn-end hook printed, so the
    # CLI took the messages in that output (lado.hooks). Set by a provider whose CLI runs no
    # prompt-submit hook for that output and says so at the turn's end.
    continued: bool = False
    # For TURN_END: work the agent started still runs after this turn ended (e.g. Claude
    # Code's background subagents and shells), so it is `background`, not idle (lado.hooks).
    # A provider that cannot tell leaves it False.
    background: bool = False
    # The model and the effort the CLI says the agent runs on, in any event that says so
    # (lado.hooks records them: state.report_model). The model: "" where it does not say.
    # The effort: None where it does not say; "" where it says the model runs its default
    # effort, with no name.
    model: str = ""
    effort: str | None = None
    # For SESSION_START: what the lead should know of a start that made the agent ready
    # (lado.hooks); "" for a start with nothing to say.
    note: str = ""
    # For SESSION_START: the CLI says it takes input now, so a wait for messages that went
    # nowhere is over (lado.hooks). A wait with a key is a dialog's, and stays.
    ready: bool = False


ERROR_LIMIT = 160  # characters of an Event.error


def error_line(kind: str, details: str = "") -> str:
    """An Event.error: the error's kind and the first line of its details, cut short."""
    first = (details.strip().splitlines() or [""])[0].strip()
    text = f"{kind}: {first}" if first else kind
    return text if len(text) <= ERROR_LIMIT else text[: ERROR_LIMIT - 1] + "…"


# What a model provider's refusal means, by its status: someone must act, so such a turn is never
# temporary. 403 has words of its own: a provider also uses it for a quota. The words stand before
# the first colon, which `lado stats` takes for the error's kind: no server's text in there.
REFUSALS = {
    401: "the model provider refused the key",
    402: "the model provider asks for payment",
    403: "the model provider refused access",
    429: "the model provider limits requests, or the quota is spent",
}
REFUSED_REQUEST = "the model provider refused the request"  # any other status of is_refusal
# cloud.ru answers a wrong key with 400 and `invalid api key secret` (the human's check of LAD-220).
ABOUT_THE_KEY = re.compile(r"api[ _-]?key", re.IGNORECASE)
# LADO's words of a context too small live here alone, before any other words of a refusal.
OVERFLOW = "ContextOverflowError"
TOO_SMALL = "the model's context is too small for the agent's request"
REFUSED_FOR_CONTEXT = "exceed_context_size_error"
SERVER_SIZES = re.compile(
    r"request \(\d+ tokens\) exceeds the available context size \(\d+ tokens\)"
)


def is_refusal(status: object) -> bool:
    """Whether `status` says a provider will not do it until someone acts: any 4xx but a 408, a
    request that took too long."""
    return isinstance(status, int) and 400 <= status < 500 and status != 408


def refusal_line(status: int, text: str) -> str:
    """The Event.error of a turn a provider refused with `status`, by is_refusal."""
    words = REFUSALS.get(status, REFUSED_REQUEST)
    if words == REFUSED_REQUEST and status == 400 and ABOUT_THE_KEY.search(text):
        words = REFUSALS[401]
    return error_line(f"{words} ({status})", text)


def context_line(text: str) -> str | None:
    """The Event.error of a server's refusal for the context, in `text`; None for any other."""
    if REFUSED_FOR_CONTEXT not in text:
        return None
    sizes = SERVER_SIZES.search(text)
    return error_line(OVERFLOW, f"{TOO_SMALL}; {sizes[0]}" if sizes else TOO_SMALL)


def without_keys(text: str, keys: Iterable[str]) -> str:
    """`text` with each of `keys` taken out, the longest first: a server may repeat the key in
    its refusal. Before any cut, as half a key would pass this. The caller says which keys
    (HookLaunch.keys, Provider.failed_turn's): this reads no environment."""
    for key in sorted(filter(None, keys), key=len, reverse=True):
        text = text.replace(key, "***")
    return text


@dataclass(frozen=True)
class HookLaunch:
    """What a hook event's server half knows of the agent's launch, for parse_event: the id of
    the model server it runs on (None for none, or not known) and the keys to take out of an
    error's text (without_keys), read only when called, for an error. In the agent's process
    both are its environment's (`environment`); in `lado server`, whose environment is no
    agent's, what LADO recorded of the launch (lado.agent_api)."""

    server: str | None
    keys: Callable[[], Iterable[str]]

    @classmethod
    def environment(cls, env: Mapping[str, str] = os.environ) -> "HookLaunch":
        """The launch as the agent's own environment `env` has it: LADO_MODEL_SERVER, and the
        value of each server's key variable at the call, so a key changed since is found."""
        return cls(
            env.get(MODEL_SERVER),
            lambda: [v for name, v in env.items() if name.startswith(KEY_VARIABLE)],
        )


@dataclass(frozen=True)
class McpServer:
    """A stdio MCP server: the command that starts it and its environment."""

    command: list[str]
    env: dict[str, str] = field(default_factory=dict)
    # The names of the agent's variables the server reads (lado.mcp_exec fills its env from
    # them): a CLI that starts a server with only some of its environment passes these on.
    env_vars: list[str] = field(default_factory=list)


# `max_tokens` of a model with no output reported. OpenCode compacts near context - output and
# sends output as max_tokens (1.18.35, Kilo 7.8.8 alike): their default of 32000 leaves a small
# model nothing, as Claude Code's does, so it is a quarter of the context at most.
DEFAULT_OUTPUT = 8192
# The same on a large context: the CLIs' own default, as a cloud model's long answer or reasoning
# has room there.
LARGE_CONTEXT = 131072
LARGE_OUTPUT = 32000


@dataclass(frozen=True)
class Limit:
    """What a server reports of a model: its context in tokens, its output when it says."""

    context: int
    output: int | None = None

    def output_room(self) -> int:
        """The tokens a CLI may ask for as its output: what the server reports, else
        DEFAULT_OUTPUT or on a large context LARGE_OUTPUT, at most a quarter of the context,
        which the prompt needs too."""
        default = LARGE_OUTPUT if self.context >= LARGE_CONTEXT else DEFAULT_OUTPUT
        return max(1, min(self.output or default, self.context // 4))


@dataclass(frozen=True)
class ServerEntry:
    """A model server for an agent's config: its id, name, base URL and root (the address a
    CLI that adds /v1 itself is told), the variable that carries its key to the agent ("" for
    a server with no key), the key, its models as (model, saved name), and the limits it
    reported, by model, read at this start."""

    id: str
    name: str
    base_url: str
    root: str
    key_variable: str
    key: str | None = field(repr=False)
    models: tuple[tuple[str, str], ...]
    limits: Mapping[str, Limit] = field(default_factory=dict, hash=False)


@dataclass(frozen=True)
class GitFolders:
    """Where the agent's folder sits in its git repository, as git printed it (rev-parse
    --path-format=absolute): its work tree's top, its git folder and the repository's common
    one (a linked worktree's main repository's); each None where git gave none, all of them
    outside git (lado.providers.gitpaths.folders)."""

    top: git_workspace.ReportedPath | None = None
    git_dir: git_workspace.ReportedPath | None = None
    common_dir: git_workspace.ReportedPath | None = None


@dataclass(frozen=True)
class AgentSpec:
    """Everything an agent is given, independent of the CLI that runs it (see lado.kits)."""

    prompt: str  # the role, added to the system prompt
    skills: dict[str, Path] = field(default_factory=dict)  # name -> SKILL.md folder
    mcp: dict[str, McpServer] = field(default_factory=dict)  # name -> server, incl. "lado"
    # Folders the agent reads without asking, never loaded as skills (e.g. the skills a
    # lead skill names, lado.runtime).
    read: list[Path] = field(default_factory=list)
    # The agent's environment before LADO's and the provider's variables (lado.agent_env),
    # where a CLI that keeps the user's settings in its own home finds that home. Read only:
    # it holds the user's keys.
    environ: dict[str, str] = field(default_factory=dict, repr=False)
    # Its role changes nothing in the repository (lado.kits): the CLI's edit tools are taken
    # away. Only for a CLI with Capabilities.deny_edit_tools.
    read_only: bool = False
    # The model the agent starts on, as its CLI is told it (lado.model_settings.start_model);
    # None for the CLI's own choice. A provider that applies it returns it in Launch.model
    # with the source `model_source`.
    model: str | None = None
    model_source: str = state.SESSION
    # The model servers of its config: for a CLI whose models on a
    # server sit beside its own all of them, for a CLI of one model per process the one it
    # starts on; each key reaches the agent in its environment only.
    servers: tuple[ServerEntry, ...] = ()
    # Its own temporary folder (make_temp_dir), the TMPDIR LADO gives it; for a CLI that
    # keeps its own temporary files by another variable as well.
    temp_dir: Path | None = None
    # Its folder's git folders, read before the render, which starts no git (lado.runtime);
    # None where nobody read them, which a provider takes as outside git.
    git: GitFolders | None = None


@dataclass(frozen=True)
class Launch:
    """How to start an agent: its argv and the environment its CLI needs on top of
    agent_env."""

    argv: list[str]
    env: dict[str, str] = field(default_factory=dict)
    # What the provider could not do as asked and did otherwise, told whoever starts the
    # agent (e.g. a user setting it could not read).
    warnings: list[str] = field(default_factory=list)
    # The model and the effort the launch set up, with where they came from; None for
    # nothing set up: the CLI chooses (lado.runtime records them: state.set_model).
    model: state.Choice | None = None
    effort: state.Choice | None = None
    # The names the CLI itself gives the processes it starts, from the config the launch wrote:
    # a worker spawned through its `lado mcp` must not take them over (lado.runtime._launch_env).
    cli_env: tuple[str, ...] = ()


# LADO's interpreter in a rendered launch (Provider.render): `materialize` puts the place's
# own in, only where the bundle says, in two forms: an argv element that is it whole becomes
# its path; at a place a JSON or TOML file lists (`lado`), a string that is it whole becomes
# its path, and one that starts with it and a space (a shell command) has it quoted for the
# shell there. Anywhere else it is text, a kit's argument or variable too; never a variable.
LADO = "${LADO}"

# A place in a file's data: its keys and indexes from the top, e.g. ("hooks", "Stop", 0).
Place = tuple[str | int, ...]


# A file of a bundle is written with its `mode` when it has one, an existing file too (a file
# that may hold credentials); else as a new file is, by the umask.
@dataclass(frozen=True)
class Text:
    """A file of a bundle, written as it is."""

    text: str
    mode: int | None = None


@dataclass(frozen=True)
class Json:
    """A file of a bundle, written as `json.dumps(data, indent=2)` once LADO is put in at
    the places `lado` lists."""

    data: object
    lado: tuple[Place, ...] = ()
    mode: int | None = None


@dataclass(frozen=True)
class Toml:
    """A file of a bundle, written as TOML (lado.toml_text) once LADO is put in at the
    places `lado` lists."""

    data: dict
    lado: tuple[Place, ...] = ()
    mode: int | None = None


@dataclass(frozen=True)
class Bundle:
    """An agent's launch as data (Provider.render): the files under its folder, the links in
    it to absolute targets (skill folders), the folders and files in it removed first and the
    folders made in it, empty when nothing else is put there, each by its path relative to the
    folder, and the Launch, its argv with LADO for the interpreter. `file_env` names the
    variables whose value is the text of one of its files as written (a CLI that takes its
    config as text), by the file's path."""

    launch: Launch
    files: Mapping[str, Text | Json | Toml] = field(default_factory=dict)
    links: Mapping[str, Path] = field(default_factory=dict)
    clear: tuple[str, ...] = ()
    folders: tuple[str, ...] = ()
    file_env: Mapping[str, str] = field(default_factory=dict)


def _check_inside(relative: str) -> None:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"{relative} is not a path in the agent's folder")


def _lado_put(value: object, python: str) -> str | None:
    """`value` with LADO put in as `python` (its two forms); None when it holds neither."""
    if value == LADO:
        return python
    if isinstance(value, str) and value.startswith(f"{LADO} "):
        return shlex.quote(python) + value[len(LADO) :]
    return None


def put_lado(data, listed: Iterable[Place], python: str, file: str):
    """A copy of `data`, the data of the bundle's `file`, with LADO put in as `python` at each
    place `listed`; ValueError naming the file and the place for a place that holds no LADO (a
    renderer's mistake: nothing would run it)."""
    data = copy.deepcopy(data)
    for place in listed:
        *parents, last = place
        inner = data
        try:
            for key in parents:
                inner = inner[key]
            put = _lado_put(inner[last], python)
        except (KeyError, IndexError, TypeError):
            put = None
        if put is None:
            where = ".".join(map(str, place))
            raise ValueError(f"{file}: {where} holds no {LADO}, which the bundle lists there")
        inner[last] = put
    return data


def _text(relative: str, content: Text | Json | Toml, python: str) -> str:
    """The text a file of a bundle is written as, with `python` for LADO; ValueError for a
    listed place without it, Unwritable (one too) for a TOML file's value TOML cannot hold."""
    if isinstance(content, Json):
        return json.dumps(put_lado(content.data, content.lado, python, relative), indent=2)
    if isinstance(content, Toml):
        return toml_text.toml_text(put_lado(content.data, content.lado, python, relative))
    return content.text


def write(bundle: Bundle, folder: Path, python: str = sys.executable) -> Launch:
    """Write `bundle` into the agent's `folder` with `python` for LADO, after removing the
    folders and files it clears; its Launch with `python` for each argv element that is LADO,
    and each variable of `file_env` set to its file's written text. Raises ValueError, writing
    nothing, for a path out of the folder, a variable with LADO in it, a variable of
    `file_env` the Launch sets too or whose file the bundle lacks, or a place a file lists
    without LADO (put_lado)."""
    for relative in [*bundle.files, *bundle.links, *bundle.clear, *bundle.folders]:
        _check_inside(relative)
    for name, value in bundle.launch.env.items():
        if LADO in value:
            raise ValueError(f"variable {name} holds {LADO}: only argv and listed places may")
    for name, relative in bundle.file_env.items():
        if name in bundle.launch.env:
            raise ValueError(f"variable {name} is set by the launch and by the file {relative}")
        if relative not in bundle.files:
            raise ValueError(f"variable {name} names {relative}, which is not in the bundle")
    texts = {name: _text(name, content, python) for name, content in bundle.files.items()}
    folder.mkdir(parents=True, exist_ok=True)
    for relative in bundle.clear:
        path = folder / relative
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    # Each folder in it once, from the top: one mkdir each.
    made = [*bundle.files, *bundle.links]
    levels = [p for r in made for p in reversed(Path(r).parents)]
    levels += [p for r in bundle.folders for p in [*reversed(Path(r).parents), Path(r)]]
    for level in dict.fromkeys(levels):
        if level.parts:
            (folder / level).mkdir(exist_ok=True)
    for relative, content in bundle.files.items():
        path = folder / relative
        if content.mode is None:
            path.write_text(texts[relative])
            continue
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, content.mode)
        os.fchmod(fd, content.mode)  # the mode above is only for a new file
        with os.fdopen(fd, "w") as file:
            file.write(texts[relative])
    for relative, target in bundle.links.items():
        path = folder / relative
        try:
            path.symlink_to(target, target_is_directory=True)
        except FileExistsError:  # a link left there: replaced
            path.unlink()
            path.symlink_to(target, target_is_directory=True)
    argv = [python if arg == LADO else arg for arg in bundle.launch.argv]
    env = {**bundle.launch.env, **{name: texts[f] for name, f in bundle.file_env.items()}}
    return replace(bundle.launch, argv=argv, env=env)


@dataclass(frozen=True)
class Blocker:
    """What holds an agent before its first hook (Provider.first_hook_blocker)."""

    # Why the agent will wait for the human from its start, and what the human does about
    # it; None when nothing is known to hold it.
    reason: str | None = None
    # Why the provider cannot tell whether something holds it; None when it can.
    warning: str | None = None
    # What the provider did so that nothing holds it (e.g. recorded an answer in the CLI's
    # config), one line per write; LADO writes it to the session's loop.log only, never
    # tells it whoever starts the agent: it is no problem.
    notes: tuple[str, ...] = ()


# A CLI's login, as its own status command says (Provider.login_status).
YES, NO, UNKNOWN = "yes", "no", "unknown"
LOGIN_TIMEOUT = 10  # seconds a status command may take; then it is killed
NO_LOGIN_READER = "LADO cannot read this CLI's login"


@dataclass(frozen=True)
class LoginItem:
    """One login of a CLI that keeps several (OpenCode's and Kilo's credentials): the model
    provider it is for, and its kind (`api`, `oauth`, ...) or, for one a variable gives,
    that variable."""

    name: str
    kind: str
    variable: str = ""


@dataclass(frozen=True)
class LoginStatus:
    """Whether a CLI is logged in and how; never a secret's value."""

    state: str  # YES, NO or UNKNOWN
    method: str = ""  # for humans: "Subscription (Max)", "Pay per use (API key)", "2 credentials"
    file: str = ""  # the CLI's own login file (or "the login keychain"), when it names one
    # Where a login of `file` is, for the state line ("Claude Code's login file"); "" when
    # the line names no place for it.
    file_words: str = ""
    variable: str = ""  # the variable that logs it in, when one does
    items: tuple[LoginItem, ...] = ()
    problem: str = ""  # why UNKNOWN
    choice: str = ""  # the id of the LoginChoice this login is; "" for none
    # For NO: the CLI's own login is where its agents cannot read it (Codex's system
    # keyring); Settings says so with Provider.keyring_note.
    keyring: bool = False


@dataclass(frozen=True)
class LoginChoice:
    """A way to log the CLI in that Settings offers (Provider.login_choices): a value of
    `variable`, one of the provider's login variables, pasted and kept as LADO's secret, or
    the login window running `action`, one of the provider's login_actions (Codex's sign-in
    code); exactly one of them."""

    id: str
    title: str
    detail: str  # where the value comes from, or what the action does
    variable: str = ""
    action: str = ""


@dataclass(frozen=True)
class LoginAction:
    """A command of the login window (lado.logins): its id in the API, its label, its argv,
    and the window's help line while it runs ("" for the window's own). With `shows_code`
    the window shows the link and the code its provider reads from the command's output
    (Provider.login_prompt) instead of a terminal."""

    id: str
    label: str
    argv: tuple[str, ...]
    help: str = ""
    shows_code: bool = False


@dataclass(frozen=True)
class LoginPrompt:
    """What a login command asks the human to do, read from its output: open `link` (https)
    and enter `code` there before it `expires` ("" when it does not say), with the
    command's own `lines` (a warning) as it wrote them."""

    link: str
    code: str
    expires: str = ""
    lines: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelList:
    """The models a CLI takes (Provider.model_list): its own aliases, and the names of its
    own list, from `command` (what the human runs to print it); `models` None when there is
    no list, with `why`; `fixed` when reading again cannot change the answer (no list is what
    the CLI gives, not a read that failed)."""

    aliases: tuple[str, ...] = ()
    models: tuple[str, ...] | None = None
    command: str = ""
    why: str = ""
    fixed: bool = False


# The APIs of a model server an agent CLI can speak (lado.model_servers), in the order they
# are named.
CHAT_COMPLETIONS = "chat completions"  # OpenAI's POST /v1/chat/completions
RESPONSES = "Responses API"  # OpenAI's POST /v1/responses
ANTHROPIC_MESSAGES = "Anthropic Messages API"  # POST /v1/messages
SERVER_APIS = (CHAT_COMPLETIONS, RESPONSES, ANTHROPIC_MESSAGES)
LM_STUDIO = "LM Studio"  # the type of a server (lado.model_servers), which a CLI may refuse

MODEL_LIST_TIMEOUT = 15  # seconds a CLI's list command may take; then it is killed
NO_MODEL_LIST = "LADO knows no list of this CLI's models"


def run_status(argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess | str:
    """Run a CLI's login status command with `env` within LOGIN_TIMEOUT, from the home
    folder (no repository's config is read): its result, or why it has none, for an
    UNKNOWN status. Never prints or keeps the output."""
    return _run_quietly(argv, env, LOGIN_TIMEOUT)


def _run_quietly(
    argv: list[str], env: Mapping[str, str], timeout: float
) -> subprocess.CompletedProcess | str:
    """run_status within `timeout` seconds, for any of a CLI's read-only commands."""
    path = env.get("PATH", os.defpath)
    found = shutil.which(argv[0], path=path)
    if found is None:
        return f"`{argv[0]}` is not on the agents' PATH"
    home = env.get("HOME")
    try:
        process = subprocess.Popen(
            [found, *argv[1:]],
            env=env,
            cwd=home if home and os.path.isdir(home) else None,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            # Its own group: a timeout kills what it started too, which holds its outputs.
            start_new_session=True,
        )
    except OSError as error:
        return f"`{shlex.join(argv)}` failed: {error.strerror or error}"
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return f"`{shlex.join(argv)}` timed out after {timeout:g} s"
    return subprocess.CompletedProcess(argv, process.returncode, out, err)


def run_list(argv: list[str], env: Mapping[str, str]) -> str:
    """The output of a CLI's list command (run_status, within MODEL_LIST_TIMEOUT); raises
    ValueError with why there is none: it could not run, or it failed."""
    found = _run_quietly(argv, env, MODEL_LIST_TIMEOUT)
    if isinstance(found, str):
        raise ValueError(found)
    if found.returncode:
        first = (found.stderr.strip().splitlines() or [f"exit status {found.returncode}"])[0]
        raise ValueError(f"`{shlex.join(argv)}` failed: {first.strip()}")
    return found.stdout


class Provider(ABC):
    name: str  # stored in the state, e.g. "claude"
    title: str  # for humans, e.g. "Claude Code"
    command: str  # the CLI executable
    install_hint: str  # shown by `lado doctor` when the command is missing
    # The version LADO is tested with, e.g. "2.1.287", or a prefix, e.g. "7.8"; "" for any.
    tested_version: str = ""
    capabilities: Capabilities
    # Its native hook events and the neutral events they stand for.
    events: Mapping[str, str]
    # The class of a native event where its neutral event's (EVENT_CLASSES) is wrong for the
    # CLI; read through event_class.
    event_classes: Mapping[str, str] = {}
    # The values of `lado start --permission-mode` this provider honours.
    permission_modes: tuple[str, ...]
    # The words of each mode the CLI's own behaviour confirms (mode_words); a mode without
    # them is named by its value.
    permission_mode_words: Mapping[str, ModeWords] = {}
    # Other names the CLI takes for one of its modes (alias -> mode): taken, stored as the
    # mode, never listed.
    permission_mode_aliases: Mapping[str, str] = {}
    # The model server API its CLI speaks (one of SERVER_APIS); "" for none.
    server_api: str = ""
    # Whether a model on a server takes the CLI's whole process (its one endpoint), rather
    # than being one provider among the others in its config.
    external_whole_process: bool = True
    # The context in tokens an agent of this CLI needs to take a turn, 0 for no number known.
    min_context: int = 0
    # Seconds from an agent's launch to its first hook before LADO shows it as held by a
    # question it does not know (lado.runtime.check_starts).
    start_silence: float = 30.0

    def mode_words(self) -> list[tuple[str, ModeWords]]:
        """Each permission mode with its words, in `permission_modes`' order; a mode without
        words is named by its value, never dropped."""
        return [
            (mode, self.permission_mode_words.get(mode) or ModeWords(mode, mode, ""))
            for mode in self.permission_modes
        ]

    def resolve_permission_mode(self, mode: str | None) -> str | None:
        """The mode an alias names (permission_mode_aliases); any other value as it is."""
        return self.permission_mode_aliases.get(mode, mode)

    def check_permission_mode(self, mode: str | None) -> None:
        """Raise ValueError for a permission mode this provider cannot honour."""
        if mode and self.resolve_permission_mode(mode) not in self.permission_modes:
            raise ValueError(
                f'permission mode "{mode}" is not supported by {self.title} ({self.name}); '
                f"supported: {', '.join(self.permission_modes)}"
            )

    def render(
        self,
        agent: state.Agent,
        session: state.Session,
        spec: AgentSpec,
        folder: places.Handle,
        notice: str | None = None,
    ) -> Bundle | None:
        """The agent's launch as a Bundle for its config folder `folder` (its config files:
        MCP servers, skills, hooks; and how to start it), LADO for the interpreter (the spec's
        MCP servers name it so too: lado.runtime). Pure: it may read LADO's database, and
        writes, removes or links nothing, nor makes `folder`, nor starts a process. `folder`
        is a handle of the place the agent runs at: a path in it is written as text for the
        process there (in_folder).

        `spec.prompt` is the agent's role, added to the system prompt in a way that keeps it
        off the command line, which `ps` shows to every user of the machine. The agent gets
        its first input through LADO's queue, as any message; only for a provider with
        `capabilities.notice_on_argv`, `notice` holds the lines of its first messages (never
        a body), which it takes as its first input. LADO checks `spec` against
        `capabilities` before the call.

        None by default: a provider that does not render yet (OpenCode, Kilo) writes
        its files at once in launch_command, which `prepare` calls instead.
        """
        return None

    def launch_command(
        self,
        agent: state.Agent,
        session: state.Session,
        spec: AgentSpec,
        notice: str | None = None,
    ) -> Launch:
        """The launch of a provider that does not render yet: write the agent's config files
        now and return how to start it; the rest as `render` says, with the interpreter's
        path where it has LADO."""
        raise NotImplementedError(f"{self.title} implements neither render nor launch_command")

    def materialize(
        self, bundle: Bundle, folder: places.Handle, cwd: places.Handle, env: dict[str, str]
    ) -> tuple[Launch, Blocker]:
        """Write `bundle` into the agent's config folder `folder` here, with this LADO's
        interpreter for LADO (write_launch), then settle the CLI's own config for its start in
        `cwd` with `env` (first_hook_blocker); the Launch to start it with and what holds it.
        Called before the agent's window starts. Both folders are handles of this machine:
        anything else is refused (places.served) before anything is written or run."""
        here = places.served("materialize", folder, places.LOCAL).local_path()
        start = places.served("materialize", cwd, places.LOCAL).local_path()
        launch = self.write_launch(bundle, here, start, env)
        return launch, self.first_hook_blocker(str(start), env)

    def write_launch(
        self,
        bundle: Bundle,
        folder: Path,
        cwd: Path,
        env: dict[str, str],
        python: str = sys.executable,
    ) -> Launch:
        """The file step of materialize: `bundle` written into the agent's `folder` with
        `python` for LADO (`write`), its Launch. A provider whose launch needs facts only the
        place where the agent runs has (its CLI's own answers there, in `cwd` with `env`, the
        agent's environment) takes them here, around `write`. By default `write`."""
        return write(bundle, folder, python)

    @abstractmethod
    def parse_event(self, native: str, payload: str, launch: HookLaunch) -> Event | None:
        """Translate a native hook event and its input into a neutral event, or None to
        ignore it. `launch` is what the server half knows of the agent's launch: its model
        server and the keys no error's text may hold."""

    def failed_turn(self, agent: state.Agent, keys: Callable[[], Iterable[str]]) -> Event | None:
        """The end of a turn of the busy `agent` that no hook reports, as a TURN_END with its
        error, once; None for none, and by default: a CLI's hooks report it. `keys` gives what
        to take out of the error (without_keys): the session loop asks this on every pass, and
        reads a key only for an error (lado.runtime.check_turns)."""
        return None

    def turn_open(self, agent: state.Agent) -> bool:
        """Whether the CLI still holds `agent`'s latest turn open though its turn-end hook ran,
        read from the CLI's own files: input typed meanwhile would join the ending turn and be
        lost, so LADO types none (lado.runtime.hand_over). False by default: a CLI's turn-end
        hook comes once its turn is closed."""
        return False

    def first_hook_blocker(self, cwd: str, env: dict[str, str]) -> Blocker:
        """What the CLI, started in `cwd` with `env`, will ask the human before any hook
        runs (e.g. whether to trust the folder), read from the CLI's own files; by default
        nothing. It may first settle what LADO answers itself (Blocker.note). Called before
        the agent's window starts."""
        return Blocker()

    # A line about the login for the human, shown under its state in Settings (e.g. that
    # the CLI's agents do not get it); "" for none.
    login_note: str = ""
    # The line Settings and `lado doctor` show instead when the CLI's own login is where its
    # agents cannot read it (LoginStatus.keyring), with what to do; "" for none.
    keyring_note: str = ""
    # The variables that log the CLI in, which the human may set as LADO's secrets in
    # Settings (lado.project_secrets, LADO's folder); the first one is named in the reason
    # of an agent that waits for a login.
    login_variables: tuple[str, ...] = ()
    # What Settings asks to log the CLI in by a pasted value or a login action, and its
    # answers; none for a CLI that logs in by its own command only (login_actions) or not
    # from the page.
    login_question: str = ""
    login_choices: tuple[LoginChoice, ...] = ()

    def needs_login(self, env: Mapping[str, str]) -> bool:
        """Whether the CLI's agents, started with `env`, need a login: a new one is refused
        and a resumed one waits without it (lado.logins, lado.runtime). By default
        Capabilities.needs_login."""
        return self.capabilities.needs_login

    def login_value_problem(self, variable: str, value: str) -> str | None:
        """Why `value`, pasted for `variable`, one of login_variables, cannot be the CLI's
        login, as a sentence for the human that quotes no part of it; None when it may be.
        Asked before the value is kept as LADO's secret (lado.logins.check_secret). By
        default None."""
        return None

    def login_status(self, env: dict[str, str]) -> LoginStatus:
        """Whether the CLI, started with `env`, is logged in, as its own status command says
        (run_status); a failure, a timeout or output it cannot read is UNKNOWN with why,
        never NO. By default UNKNOWN."""
        return LoginStatus(UNKNOWN, problem=NO_LOGIN_READER)

    def login_actions(self) -> tuple[LoginAction, ...]:
        """The commands the login window runs for the human (the CLI's own login and, where
        it asks which one, logout); by default none."""
        return ()

    def login_prompt(self, text: str) -> LoginPrompt | None:
        """The link and the code in `text`, the output of a login action that `shows_code`
        so far (wrapped lines joined, colours or none); None until both are there, and for
        output it does not know. By default None."""
        return None

    def keychain_login(self, env: dict[str, str]) -> str | None:
        """None when the CLI, started with `env`, does not read its login from the macOS
        login keychain, which only the graphical session opens (lado.gui_session); else
        how else to log it in, as the end of a sentence ("" when there is no other way).
        By default None."""
        return None

    def hook_limit(self, native: str) -> float | None:
        """The seconds the CLI gives LADO's hook of the native event `native` before it
        stops waiting for it; None when it waits with no limit. By default None."""
        return None

    def model_list(self, env: Mapping[str, str]) -> ModelList:
        """The models the CLI, started with `env`, takes: its aliases and its own list,
        from its own command or local files, never a request to a model API; a list that
        cannot be read is none, with why (lado.model_check). By default none."""
        return ModelList(why=NO_MODEL_LIST)

    def model_list_sources(self, env: Mapping[str, str]) -> tuple[Path, ...]:
        """The files and folders `model_list` with `env` rests on besides the CLI's program:
        its list is read again once one of them changes (lado.model_lists). A folder shows a
        file added or removed in it, a file its edits. By default none."""
        return ()

    @staticmethod
    def session_choice(spec: AgentSpec) -> state.Choice | None:
        """Launch.model for a launch that applied `spec.model`."""
        return state.Choice(spec.model, spec.model_source) if spec.model else None

    def refuses_server(self, kind: str) -> str:
        """Why the CLI cannot use a server of the type `kind`, whatever API it proves, as the end
        of a sentence; "" for a type it can (lado.model_servers.suiting)."""
        return ""

    def server_model(self, server: str, model: str) -> str:
        """The model `model` of the server of id `server`, as the CLI is told it."""
        raise NotImplementedError(f"{self.title} runs on no model server")

    def reserved_model(self, model: str) -> bool:
        """Whether the CLI reads the name `model` as one of its own, so that a server's model
        of that name would never reach the server. By default none is."""
        return False

    def on_server(self, reported: str) -> tuple[str, str] | None:
        """The id of the server and the model of `reported`, a model as the CLI names it, when
        it is one of a server LADO put into the agent; None for any other."""
        return None

    def launched_on(self, agent: state.Agent) -> str | None:
        """The id of the server `agent`'s launch runs on, for a CLI whose names of a model say
        no server (on_server), read from what the launch wrote; None for any other, and for an
        agent that does not run any more."""
        return None

    def same_model(self, chosen: str, reported: str) -> bool:
        """Whether the model the CLI names in an event, `reported`, is the one LADO chose,
        `chosen`, by another name (an alias's full name): its source stays
        (state.report_model). By default only the same name is."""
        return chosen == reported

    def continue_output(self, text: str) -> str | None:
        """Hook output that makes the agent continue with `text` when its turn ends.

        Only called when capabilities.deliver_on_turn_end is set.
        """
        return None


def event_class(provider: Provider, native: str) -> str:
    """The class of the provider's native hook event (NEEDS_ANSWER or NOTIFICATION): its
    refinement, else its neutral event's class. ValueError for an event it does not have."""
    if native not in provider.events:
        raise ValueError(f'{provider.name} has no hook event "{native}"')
    return provider.event_classes.get(native) or EVENT_CLASSES[provider.events[native]]


def in_folder(folder: places.Handle, name: str) -> str:
    """The path `name` in the agent's config folder `folder` (Provider.render's), as text for
    the process at its place; TypeError for a folder that is not a handle."""
    if not isinstance(folder, places.Handle):
        raise TypeError(f"render takes a handle of a place, not {type(folder).__name__}")
    return str((folder / name).path)


def renders(provider: Provider) -> bool:
    """Whether `provider` renders its launch (Provider.render), rather than writing it in
    launch_command."""
    return type(provider).render is not Provider.render


def prepare(
    provider: Provider,
    agent: state.Agent,
    session: state.Session,
    spec: AgentSpec,
    notice: str | None = None,
) -> Bundle:
    """The agent's launch as a Bundle for `materialize`: rendered, or for a provider that does
    not render yet its launch_command's, which wrote its files now, in a bundle of no files;
    such a provider starts only on this machine, refused by name for another place. A
    provider that renders but gave no bundle is refused by name: its spec names the
    interpreter by LADO, which its launch_command would leave in."""
    folder = places.agent_folder(agent, session)
    bundle = provider.render(agent, session, spec, folder, notice)
    if bundle is not None:
        return bundle
    if renders(provider):
        raise ValueError(f"{provider.title} renders its launch but gave none")
    if folder.place != places.LOCAL:
        raise places.ForeignPlace(
            f"{provider.title} does not render its launch: it starts only on this machine"
        )
    if notice is None:
        return Bundle(provider.launch_command(agent, session, spec))
    return Bundle(provider.launch_command(agent, session, spec, notice=notice))


def lado_command(*args: str) -> list[str]:
    # The same interpreter that runs this code, so agents use the same LADO install.
    return interpreter.run_module("lado.cli", *args)


# The names LADO sets for the agent CLIs (a provider's Launch.env), and those that would
# take the CLI's login or config from LADO's: reserved, so a project's variable never takes
# their place (lado.projects.RESERVED_NAMES). A provider that sets another name adds it here;
# tests/test_project_variables_core.py fails until it does.
CLI_VARIABLES = frozenset(
    {
        "ANTHROPIC_UNIX_SOCKET",
        "CLAUDE_CONFIG_DIR",
        "CODEX_HOME",
        "OPENCODE_CONFIG",
        "OPENCODE_CONFIG_CONTENT",
        "OPENCODE_DISABLE_AUTOUPDATE",
        "OPENCODE_TUI_CONFIG",
        "KILO_CONFIG",
        "KILO_CONFIG_CONTENT",
        "KILO_DISABLE_AUTOUPDATE",
        "KILO_NO_DAEMON",
        "KILO_TUI_CONFIG",
        "XDG_STATE_HOME",
    }
)


def agent_api_env() -> dict[str, str]:
    """Where the agent's hooks and `lado mcp` find the server half: the Agent API's socket,
    the path the server binds (lado.server.agent_socket.socket_path)."""
    from lado.server import agent_socket  # it imports this module

    address = agent_socket.socket_path(state.home(), os.getuid())
    return {agent_client.ADDRESS_VARIABLE: str(address)}


# The seconds each CLI waits for a call of LADO's own MCP server: above the longest deadline
# the front polls a long call for (lado.agent_client.LONG_TOOLS), so no CLI gives up on a
# call LADO still polls. Kilo and OpenCode cut a call at 60 s without it (Kilo 7.8.40,
# OpenCode 1.18.35); Codex 0.162 and Claude Code 2.1.295 wait (checked by hand).
TOOL_TIMEOUT = max(agent_client.LONG_TOOLS.values()) + 30


def agent_env(agent: state.Agent) -> dict[str, str]:
    token = agent_token.mint(agent.session, agent.name, agent.instance)
    # Beside the token, the id of its key, which tells that key gone (agent_token.key_gone).
    agent_token.record_key(config_dir(agent), token)
    return _agent_env(agent, token)


def agent_env_names(agent: state.Agent) -> list[str]:
    """The names of agent_env's variables, in its order, with no token minted and nothing
    written: for a render, which only names them (Codex's MCP servers' env_vars)."""
    return list(_agent_env(agent, ""))


def _agent_env(agent: state.Agent, token: str) -> dict[str, str]:
    env = {
        "LADO_HOME": str(state.home()),
        "LADO_SESSION": agent.session,
        "LADO_AGENT": agent.name,
        # Which launch it is, for its hooks and `lado mcp` to prove (lado.agent_token): only
        # in the launch file env.json, never in a CLI's config file (mcp_server).
        agent_token.VARIABLE: token,
        # Hooks and the MCP server type messages into agents' windows on the same tmux server.
        "LADO_TMUX_SOCKET": execution.socket(),
        **agent_api_env(),
        # Where its hooks keep what the server did not take (lado.agent_queue).
        agent_queue.VARIABLE: str(queue_path(agent)),
    }
    # A supervisor's `lado mcp` launches workers from the same outside folder, and starts
    # sessions in a project or refuses them inside projects/ by the same workspace
    # (lado.projects); its environment is its login shell's, which may name neither. In
    # `lado server` they are the session's record's (lado.agent_env.setting).
    for name in (outside_env.ENV_DIR_VAR, outside_env.WORKSPACE_VAR):
        if value := outside_env.setting(name):
            env[name] = value
    return env


def configs_root() -> Path:
    """Where the agents' config folders are: one per running agent, <session>/<agent>.
    Each launch writes its folder anew; it is removed when the agent stops (lado.runtime)."""
    return state.home() / "agents"


def config_path(agent: state.Agent) -> Path:
    """The agent's config folder, not made."""
    return configs_root() / agent.session / agent.name


def config_dir(agent: state.Agent) -> Path:
    path = config_path(agent)
    path.mkdir(parents=True, exist_ok=True)
    return path


def remove_config_dir(agent: state.Agent) -> None:
    """Remove what the launch wrote for an agent that does not run (any more)."""
    shutil.rmtree(config_path(agent), ignore_errors=True)


def remove_session_config_dirs(session: str) -> None:
    """Remove the config folders of all the session's agents, when none of them runs."""
    shutil.rmtree(configs_root() / session, ignore_errors=True)


def state_path(agent: state.Agent) -> Path:
    """Where the agent's CLI keeps what it remembers, not made. Beside the config folders, not
    in them: it stays over a stop and a resume, and goes with the agent or its session."""
    return state.home() / "agent-state" / agent.session / agent.name


# In the agent's state folder: the on-disk queues of its launches (lado.agent_queue), one
# folder per launch, named by its instance.
QUEUES = "agent-api-queue"


def queue_path(agent: state.Agent) -> Path:
    """The queue folder of the agent's launch, not made."""
    return queue_folder(agent.session, agent.name, agent.instance)


def queue_folder(session: str, name: str, instance: str) -> Path:
    """The queue folder of the launch `instance` of `session`'s agent `name`, not made (nor
    LADO_HOME: the server reads it under a home that may be gone)."""
    return state.home_path() / "agent-state" / session / name / QUEUES / instance


def make_queue_dir(agent: state.Agent) -> Path:
    """Make the queue folder of the agent's launch, for its owner only (0700), and remove
    the folders of its earlier launches: their facts say nothing of this one, as a hook of
    an earlier launch changes nothing (lado.agent_api)."""
    path = queue_path(agent)
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError):
        path.mkdir(mode=0o700)
    path.chmod(0o700)
    for other in path.parent.iterdir():
        if other.name != path.name:
            shutil.rmtree(other, ignore_errors=True)
    return path


def remove_agent_state(agent: state.Agent) -> None:
    """Remove the agent's state folder and its temporary folder, for an agent LADO
    forgets."""
    folder = state_path(agent)
    if made := _made_temp_dir(folder):
        shutil.rmtree(made, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)


def remove_session_state(session: str) -> None:
    """Remove the state folders of all the session's agents and their session's temporary
    folders, for a session LADO forgets."""
    folder = state.home() / "agent-state" / session
    with contextlib.suppress(OSError):
        for agent_state in folder.iterdir():
            if made := _made_temp_dir(agent_state):
                shutil.rmtree(made.parent, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)


# An agent's temporary folder (LAD-247). All agents of a machine run as one user with one
# /tmp; each gets a folder of its own as TMPDIR (lado.runtime), so two agents' files of the
# same name (a draft `pr.md`) never meet. It is no security boundary: an agent may still go
# to another's folder on purpose. The parent is the TMPDIR of the agent's layers, else /tmp,
# not LADO_HOME: the config folder is written anew at each launch, and in LADO's container
# LADO_HOME is the home volume. `lado-<uid>` keeps the users of a shared host apart.
DEFAULT_TEMP_PARENT = "/tmp"
# Stands for /tmp in the tests (conftest.agents_tmp), which never write to the real one; in
# the launching process's environment, as LADO_TMUX_SOCKET is, and recorded by a session's
# start for its launches in `lado server` (lado.runtime.recorded_environment).
TEMP_PARENT_VAR = "LADO_TEMP_PARENT"
# In the agent's state folder: a link to the temporary folder its launch made, so it goes
# with the agent's state even when the parent is other by then.
TEMP_RECORD = "temp-dir"


class UnsafeTempDir(Exception):
    """`lado-<uid>` is not a folder of the user's own: no agent gets a folder under it.
    `kind` says what it is instead: LINK, FILE (anything but a folder) or OTHER_OWNER."""

    def __init__(self, text: str, kind: str):
        super().__init__(text)
        self.kind = kind


LINK, FILE, OTHER_OWNER = "link", "file", "other-owner"  # UnsafeTempDir.kind


def temp_path(agent: state.Agent, env: Mapping[str, str]) -> Path:
    """The agent's temporary folder, not made: `<parent>/lado-<uid>/<session>/<agent>`, the
    parent `env`'s TMPDIR (the agent's layers merged), else /tmp (TEMP_PARENT_VAR, read as
    LADO's settings are: lado.agent_env.setting)."""
    parent = env.get("TMPDIR") or outside_env.setting(TEMP_PARENT_VAR) or DEFAULT_TEMP_PARENT
    return Path(parent) / f"lado-{os.getuid()}" / agent.session / agent.name


def own_folder(root: Path) -> None:
    """Make `root` (a `lado-<uid>`) for its owner only (0700) when missing, its parent
    present. Raises UnsafeTempDir, changing nothing, when it is a link, not a folder, or
    another user's: the agents' temporary folders and the Agent API's socket share it."""
    with contextlib.suppress(FileExistsError):  # two makers may race
        root.mkdir(mode=0o700)
    found = root.lstat()
    if stat.S_ISLNK(found.st_mode):
        raise UnsafeTempDir(f"{root} is a link", LINK)
    if not stat.S_ISDIR(found.st_mode):
        raise UnsafeTempDir(f"{root} is not a folder", FILE)
    if found.st_uid != os.getuid():
        raise UnsafeTempDir(f"{root} belongs to uid {found.st_uid}", OTHER_OWNER)
    root.chmod(0o700)


def make_temp_dir(agent: state.Agent, env: Mapping[str, str]) -> Path:
    """Make the agent's temporary folder (temp_path) when missing, each level for its owner
    only (0700), and record it in its state folder; at each launch, so one deleted is made
    again. Raises UnsafeTempDir when `lado-<uid>` is a link, not a folder, or another user's:
    one made in a shared /tmp by someone else must not get the agents' files."""
    path = temp_path(agent, env)
    root = path.parent.parent
    root.parent.mkdir(parents=True, exist_ok=True)
    own_folder(root)
    for level in (path.parent, path):
        level.mkdir(mode=0o700, exist_ok=True)
        level.chmod(0o700)
    record = state_path(agent) / TEMP_RECORD
    record.parent.mkdir(parents=True, exist_ok=True)
    record.unlink(missing_ok=True)
    record.symlink_to(path, target_is_directory=True)
    return path


def recorded_temp_dir(agent: state.Agent) -> Path | None:
    """The temporary folder the agent's launch made, by LADO's record, not by an
    environment the CLI may change; None for an agent never launched with one."""
    return _made_temp_dir(state_path(agent))


def _made_temp_dir(agent_state: Path) -> Path | None:
    """The temporary folder recorded in an agent's state folder, when the record names one
    of that agent (`lado-<uid>/<session>/<agent>`): a record changed by hand removes nothing
    else."""
    try:
        made = Path(os.readlink(agent_state / TEMP_RECORD))
    except OSError:
        return None
    expected = (f"lado-{os.getuid()}", agent_state.parent.name, agent_state.name)
    return made if (made.parent.parent.name, made.parent.name, made.name) == expected else None


# Seconds a turn-end hook may run before its CLI kills it, given explicitly where the CLI
# takes the hook's output once printed (Capabilities.output_taken_when_printed): a batch the
# hook never printed is typed in once this is over and a margin (lado.runtime
# HOOK_OUTPUT_WAIT). Both CLIs take it in seconds and kill a hook that runs longer, then go
# on (checked by hand with a Stop hook that sleeps 20 s under a limit of 3 s: Claude Code
# 2.1.296, `claude -p` on a local endpoint, and Codex CLI 0.162.0, `codex exec` on Ollama,
# each went on after 3 s and the hook never finished; Claude Code waited the 20 s under 30).
TURN_END_HOOK_TIMEOUT = 60


def hook_argv(agent: state.Agent, event: str, python: str = sys.executable) -> list[str]:
    """Command that reports a native hook event of `agent` to LADO: the hook's light entry
    (lado.hook_entry), not lado.cli. Each carries what the client half (lado.agent_client)
    cannot know without the providers: the event's class and, when the CLI limits the hook,
    its limit, for its budget. A read-only agent's hooks of its turn's start and end carry
    its folder and the session's repository too, for the fingerprint. The agent's stop
    (SESSION_END) carries `--stop`: its client starts no server for it, so a
    session stopped while the server is down leaves none behind (its event waits in the
    queue). `python` is the interpreter that runs it (LADO for a rendered launch)."""
    from lado import providers  # the registry imports this module

    provider = providers.get(agent.provider)
    ids = ("--session", agent.session, "--agent", agent.name, "--instance", agent.instance)
    argv = interpreter.run_module("lado.hook_entry", event, *ids, python=python)
    argv += ["--class", event_class(provider, event)]
    if (limit := provider.hook_limit(event)) is not None:
        argv += ["--limit", f"{limit:g}"]
    if agent.read_only and provider.events.get(event) in (PROMPT_SUBMIT, TURN_END):
        argv += ["--read-only", agent.cwd, state.get_session(agent.session).repo]
    if provider.events[event] == SESSION_END:
        argv.append("--stop")
    return argv


def hook_command(agent: state.Agent, event: str, python: str = sys.executable) -> str:
    """hook_argv as a shell command; LADO for `python` stays bare in front, for `write` to
    put the interpreter in quoted."""
    argv = hook_argv(agent, event, python)
    return f"{LADO} {shlex.join(argv[1:])}" if python == LADO else shlex.join(argv)


def mcp_server(agent: state.Agent, python: str = sys.executable) -> McpServer:
    """The LADO MCP server of the agent. It records which launch it serves when the CLI
    lists its tools (lado.hooks waits for that). Its lean front straight away, which is
    `lado mcp` without lado.cli's imports. Its `env` goes into the CLI's config file, so it
    leaves out the agent's token: the server gets it from the CLI's environment (Codex's by
    its name, which it names with the agent's other variables). `python` runs it."""
    command = interpreter.run_module("lado.mcp_stdio", python=python)
    env = {k: v for k, v in agent_env(agent).items() if k != agent_token.VARIABLE}
    return McpServer(command, {**env, "LADO_INSTANCE": agent.instance})


def lado_servers(servers: Mapping[str, McpServer]) -> list[str]:
    """The names of the MCP servers of a rendered spec that LADO's interpreter runs: its own
    and a kit's started by lado.mcp_exec (lado.kits), whose command is LADO; a render lists
    their commands as places of LADO, and nothing else of a server."""
    return [name for name, server in servers.items() if server.command[:1] == [LADO]]


def link_skills(target: Path, skills: dict[str, Path]) -> Path:
    """Make `target` a folder of symlinks <name> -> skill folder, replacing what was there.

    A skill stays one folder (SKILL.md, scripts/, ...), so links keep its files and their
    modes as they are in the kit.
    """
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name, path in skills.items():
        (target / name).symlink_to(path, target_is_directory=True)
    return target
