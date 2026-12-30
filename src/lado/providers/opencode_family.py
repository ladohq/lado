"""The OpenCode family: OpenCode and its forks (Kilo CLI) as LADO providers.

They have no command hooks, so LADO ships a small plugin (opencode_plugin.js) that runs
`lado hook <event>` for the CLI's own events, and a TUI plugin (opencode_tui_plugin.js) that
reports when the TUI's prompt has focus, which is the agent's session start. Each agent gets
one config dict: `render` puts it in the agent's config folder, and it goes to the CLI as
text through the environment too (`config_variable`); `write_launch` seeds the agent's own
state folder from the user's.

Forks drift apart. This base holds only what is checked on every CLI of the family, with the
CLI and version it was checked on; what is checked on one CLI only lives in its subclass. A
subclass overrides a method where its CLI differs; once a subclass overrides more than half
of `render`'s steps, split this base instead.
"""

import json
import re
import sys
from abc import abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from lado import places, state
from lado.providers import base

PLUGIN = Path(__file__).with_name("opencode_plugin.js")
TUI_PLUGIN = Path(__file__).with_name("opencode_tui_plugin.js")
TUI_READY = "tui.ready"  # the TUI plugin's one report: the prompt has focus
TUI_CONFIG = "tui.json"  # the agent's TUI config, beside its config
# The server plugin is alive and the TUI said nothing for so long: its plugin did not load (a
# CLI's change), or the TUI is slow, which no sign tells apart. The agent is ready then, so a CLI
# that stopped loading the TUI plugin never leaves it `starting`.
TUI_SILENT = "tui.silent"
TUI_WAIT = 30
# The plugin counts from its own start, 3 to 5 s after the launch, and on a slow machine later:
# a start's limit counted from the launch ends well after it (Provider.start_silence).
START_SILENCE = TUI_WAIT + 15
TUI_SILENT_NOTE = (
    f"no report from its TUI {TUI_WAIT} s after its start; messages are typed in as they come, "
    "and one may be lost"
)

# Events the plugin reports and the neutral events they stand for, by the same names in Kilo
# 7.8.3 and OpenCode 1.18.34. A request for the human and its answer carry the request's id
# (the plugin's "id"), also a subagent's; a refused permission is "permission.replied" too
# (neither has a "permission.rejected"). Both can have several requests open at once (listed
# per session); LADO keeps one key, the latest request's (BACKLOG.md: a set of keys).
EVENTS = {
    # The session start is the TUI's, not the server plugin's: that one's init comes 1.5 to 3 s
    # before the TUI takes input (Kilo 7.8.8, OpenCode 1.18.35).
    TUI_READY: base.SESSION_START,
    TUI_SILENT: base.SESSION_START,
    "chat.message": base.PROMPT_SUBMIT,
    "session.idle": base.TURN_END,
    "permission.asked": base.WAITING,
    "permission.replied": base.RESUMED,
    "question.asked": base.WAITING,
    "question.replied": base.RESUMED,
    "question.rejected": base.RESUMED,
    "dispose": base.SESSION_END,
    # The plugin's own: it could not hand the turn-end hook's output on (promptAsync
    # failed), with the error as a "session.idle"'s.
    "plugin.error": base.HOOK_ERROR,
}
# A turn that ends on an error: the plugin passes the "session.error" before "session.idle"
# on with it (Kilo 7.8.3 and OpenCode 1.18.34 publish one, then the other, read in their
# bundles). The human's Esc is an error too, this one, which their TUIs do not show either.
# No error is Event.transient: which ones reach "session.error" is not checked (BACKLOG.md),
# so LADO resumes none of their agents. Its `isRetryable` is not read: both CLIs have spent
# their repeats by then. An error's status gives a provider's refusal LADO's words.
# No turn's end is Event.background: OpenCode 1.18.35's task tool waits for its subagent
# (background subagents need its experimental OPENCODE_EXPERIMENTAL_BACKGROUND_SUBAGENTS),
# and "session.idle" says nothing of work still running; Kilo is taken to be as its base,
# not checked. So their agents are idle at a turn's end, never `background` (BACKLOG.md).
ABORTED = "MessageAbortedError"
# A stopped turn is the plugin's (its "stopped" counts the attempts); a server's refusal is not an
# overflow to the CLI: LM Studio answers HTTP 400, and both report it as UnknownError with the raw
# JSON (the human's check of LAD-211), so it ends the turn at once and needs no count.
# A model server is a provider of the agent's config, under an id of its own that a rename never
# changes and no provider of the user's has (checked with OpenCode 1.18.35 and Kilo 7.8.8 on two
# servers: `name` of the provider is the group and label in the real /model, `name` of a model
# its row, a model id may hold a slash, a server with no key takes no apiKey).
SERVER_PACKAGE = "@ai-sdk/openai-compatible"  # ships with both; nothing to fetch at a first run
MODEL_MEMORY = "model.json"  # the CLI's last /model picks, in its state folder
TUI_SETTINGS = "kv.json"  # the CLI's TUI settings, beside it


def without_servers(found: object) -> object:
    """`found`, a CLI's model memory, without what names a provider of LADO's servers: an entry
    `{"providerID": "lado-…"}` or a key `lado-…/<model>`, at any depth: its shape is the CLI's."""

    def ours(entry: object) -> bool:
        return isinstance(entry, dict) and str(entry.get("providerID", "")).startswith(
            base.SERVER_PROVIDER
        )

    if isinstance(found, dict):
        return {
            key: without_servers(value)
            for key, value in found.items()
            if not key.startswith(base.SERVER_PROVIDER) and not ours(value)
        }
    if isinstance(found, list):
        return [without_servers(item) for item in found if not ours(item)]
    return found


def model_entry(name: str, limit: base.Limit | None) -> dict:
    """A model of a server in the config. `limit` holds both numbers or is left out: OpenCode
    1.18.35 refuses a config whose `limit` has no `output`."""
    if limit is None:
        return {"name": name}
    output = limit.output_room()
    return {"name": name, "limit": {"context": limit.context, "output": output}}


def turn_error(error: Mapping, keys: Iterable[str]) -> tuple[str, str]:
    """The line of the error a turn ended on and the message's body (Event.error and .details),
    without `keys`: LADO's words go first, as the core cuts a line short (base.error_line)."""
    name = error.get("name") or "UnknownError"
    message = base.without_keys(error.get("message", ""), keys)
    if error.get("stopped"):
        words = f"LADO stopped the turn after {error['stopped']} attempts: {base.TOO_SMALL}"
        return base.error_line(name, f"{words}; {message}" if message else words), message
    if line := base.context_line(message):
        return line, f"{name}: {message}"
    if base.is_refusal(error.get("status")):
        return base.refusal_line(error["status"], message), message
    whole = f"{name}: {message}"
    return base.error_line(name, message), whole if len(whole) > base.ERROR_LIMIT else ""


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")  # the colours of `auth list`


@dataclass(frozen=True)
class OpenCodeBundle(base.Bundle):
    """An OpenCode or Kilo agent's launch as data (OpenCodeFamily.render), with what its
    write_launch seeds outside the agent's folder: the agent's own state folder (its
    XDG_STATE_HOME) and the user's state root it is seeded from, None for none."""

    state: str = ""
    user_state: str | None = None


class OpenCodeFamily(base.Provider):
    plugin = PLUGIN
    server_api = base.CHAT_COMPLETIONS  # an OpenAI-compatible provider in its config
    external_whole_process = False
    start_silence = START_SILENCE
    config_file_name: str  # the agent's config in its config folder, e.g. "opencode.json"
    tui_config_variable: str  # the CLI's variable for a TUI config, e.g. "OPENCODE_TUI_CONFIG"
    # The CLI's variable of its config's text, e.g. "OPENCODE_CONFIG_CONTENT": the config file
    # as written (base.Bundle.file_env).
    config_variable: str
    # Text typed into the TUI before its prompt has focus is lost whole (Kilo 7.8.8, OpenCode
    # 1.18.35), so the session start waits for that (opencode_tui_plugin.js). The first
    # messages' lines still go in as --prompt (notice_on_argv), taken at launch: their
    # chat.message may come before or after tui.ready.
    capabilities = base.Capabilities(
        status_events=True,
        permission_event=True,
        deliver_on_turn_end=True,
        skills=True,
        notice_on_argv=True,
        deny_edit_tools=True,  # see deny_edits
    )
    events = EVENTS
    # The TUI plugin and the server plugin's timer drop the hook's stdout; nothing waits for it.
    event_classes = {TUI_READY: base.NOTIFICATION, TUI_SILENT: base.NOTIFICATION}
    permission_modes = ("default", "acceptEdits", "bypassPermissions", "plan")
    # As `permission` and `argv` make them: default asks before edits and commands,
    # acceptEdits before commands only, plan runs the CLI's plan agent with edits denied,
    # bypassPermissions approves every request at once.
    permission_mode_words = {
        "default": base.ModeWords(
            "Ask before changes (recommended)",
            "Asks before changes",
            "Asks before it edits files or runs commands.",
        ),
        "acceptEdits": base.ModeWords(
            "Edit files without asking", "Edits without asking", "Still asks before commands."
        ),
        "bypassPermissions": base.ModeWords(
            "Full access, never ask ⚠",
            "Full access ⚠",
            "Does anything, deleting files too. Only for a folder you can afford to lose.",
            risky=True,
        ),
        "plan": base.ModeWords(
            "Plan only, no changes", "Plan only", "Reads and proposes a plan; changes nothing."
        ),
    }

    def login_status(self, env: dict[str, str]) -> base.LoginStatus:
        # `<cli> auth list` (OpenCode 1.18.35, Kilo 7.8.8): `Credentials <file>`, a line
        # `● <Provider> <kind>` per credential, then, when a provider's key variable is set,
        # a section `Environment` with `● <Provider> <VARIABLE>`; ANSI colours throughout.
        # Both work with no login on their free models, so none is NO, not a problem.
        argv = [self.command, "auth", "list"]
        found = base.run_status(argv, env)
        if isinstance(found, str):
            return base.LoginStatus(base.UNKNOWN, problem=found)
        section, file, items = None, None, []
        for raw in ANSI.sub("", found.stdout).splitlines():
            line = raw.strip(" │┌└")
            if raw.lstrip().startswith("┌"):
                section, _, rest = line.partition(" ")
                if section == "Credentials":
                    file = rest.strip()
            elif line.startswith("●") and section in ("Credentials", "Environment"):
                name, _, kind = line[1:].strip().rpartition(" ")
                if not name:
                    continue
                if section == "Credentials":
                    items.append(base.LoginItem(name.strip(), kind))
                else:
                    items.append(base.LoginItem(name.strip(), "variable", kind))
        if file is None:
            why = (found.stderr.strip() or found.stdout.strip()).splitlines()
            command = " ".join(argv)
            return base.LoginStatus(
                base.UNKNOWN,
                problem=base.error_line(
                    f"cannot read `{command}`", ANSI.sub("", why[-1]) if why else ""
                ),
            )
        if not items:
            return base.LoginStatus(base.NO, file=file)
        credentials = sum(1 for item in items if not item.variable)
        variables = len(items) - credentials
        counts = [
            f"{n} {word}{'s' if n != 1 else ''}"
            for n, word in ((credentials, "credential"), (variables, "variable"))
            if n
        ]
        return base.LoginStatus(base.YES, ", ".join(counts), file=file, items=tuple(items))

    def model_list(self, env: Mapping[str, str]) -> base.ModelList:
        # `<cli> models` prints one `provider/model` a line, of the providers the CLI can
        # use (OpenCode 1.18.35 from its cache; Kilo 7.8.8 refreshes its gateway's list
        # itself, from its cache when offline).
        command = f"{self.command} models"
        try:
            out = base.run_list([self.command, "models"], env)
        except ValueError as error:
            return base.ModelList(command=command, why=str(error))
        return base.ModelList(
            models=tuple(line.strip() for line in out.splitlines() if line.strip()), command=command
        )

    def model_list_sources(self, env: Mapping[str, str]) -> tuple[Path, ...]:
        # `<cli> debug paths` (Kilo 7.8.8, OpenCode 1.18.35): the config folder, the data
        # folder's auth.json (the logins) and the cache's models.json (the catalogue), each
        # under its XDG_* folder, else the home's; `<CLI>_CONFIG` names a config file and
        # `<CLI>_CONFIG_DIR` another config folder (both read by `<cli> debug config`). The
        # list command runs from the home folder, so no repository's config counts. Not the
        # data folder itself: the CLI's database changes it at every run.
        home = Path(env.get("HOME") or Path.home())

        def xdg(variable: str, default: str) -> Path:
            return Path(env.get(variable) or home / default) / self.name

        def config(folder: Path) -> tuple[Path, ...]:
            names = ("config.json", f"{self.name}.json", f"{self.name}.jsonc")
            return (folder, *(folder / name for name in names))

        prefix = self.name.upper()
        given = env.get(f"{prefix}_CONFIG")
        folder = env.get(f"{prefix}_CONFIG_DIR")
        return (
            *config(xdg("XDG_CONFIG_HOME", ".config")),
            xdg("XDG_DATA_HOME", ".local/share") / "auth.json",
            xdg("XDG_CACHE_HOME", ".cache") / "models.json",
            *((Path(given),) if given else ()),
            *(config(Path(folder)) if folder else ()),
        )

    def login_actions(self) -> tuple[base.LoginAction, ...]:
        # Both ask which provider (and how) in their own menus.
        return (
            base.LoginAction("login", "Add a login…", (self.command, "auth", "login")),
            base.LoginAction("logout", "Log out of one…", (self.command, "auth", "logout")),
        )

    def render(
        self,
        agent: state.Agent,
        session: state.Session,
        spec: base.AgentSpec,
        folder: places.Handle,
        notice: str | None = None,
    ) -> OpenCodeBundle:
        mode = session.permission_mode
        role = base.in_folder(folder, "role.md")
        config, run = self.config(agent, mode, spec, role, base.in_folder(folder, "skills"))
        # The CLI merges this file with the user's and the repository's tui.json, and passes the
        # entry's options as the plugin's second argument (Kilo 7.8.8, OpenCode 1.18.35).
        options = {"hook": base.hook_argv(agent, TUI_READY, base.LADO)}
        tui = {"plugin": [[TUI_PLUGIN.as_uri(), options]]}
        files: dict[str, base.Text | base.Json | base.Toml] = {
            "role.md": base.Text(spec.prompt),
            self.config_file_name: base.Json(config, lado=run),
            TUI_CONFIG: base.Json(tui, lado=(("plugin", 0, 1, "hook", 0),)),
        }
        argv = self.argv(mode, spec.model)
        if notice:
            argv[1:1] = ["--prompt", notice]
        keys = {s.key_variable: s.key for s in spec.servers if s.key is not None}
        own = str(base.state_path(agent))
        env = {
            **self.env(),
            self.tui_config_variable: base.in_folder(folder, TUI_CONFIG),
            **keys,
            "XDG_STATE_HOME": own,
            **self.server_env(spec),
        }
        # The user's state root, read here from the environment the agent's CLI would have
        # had: the agent's own has LADO's XDG_STATE_HOME.
        home = spec.environ.get("HOME")
        users = spec.environ.get("XDG_STATE_HOME") or (home and str(Path(home, ".local/state")))
        return OpenCodeBundle(
            base.Launch(argv, env, model=self.session_choice(spec)),
            files,
            {f"skills/{name}": path for name, path in spec.skills.items()},
            clear=("skills",),
            folders=("skills",),
            # The config goes to the CLI as text too (`env`), the interpreter put in.
            file_env={self.config_variable: self.config_file_name},
            state=own,
            user_state=users or None,
        )

    def write_launch(
        self,
        bundle: base.Bundle,
        folder: Path,
        cwd: Path,
        env: dict[str, str],
        python: str = sys.executable,
    ) -> base.Launch:
        # The bundle's files, then the agent's state folder seeded where it lacks the user's.
        if not isinstance(bundle, OpenCodeBundle):
            raise TypeError(f"{self.title} writes an OpenCode bundle, not {type(bundle).__name__}")
        launch = base.write(bundle, folder, python)
        seeded = self.seed_state(Path(bundle.state), bundle.user_state)
        return replace(launch, warnings=[*launch.warnings, *seeded])

    def seed_state(self, folder: Path, users: str | None) -> list[str]:
        """Make the agent's own state folder `folder` (its XDG_STATE_HOME) and seed it from the
        user's state root `users`; what the launch has to say. Both CLIs keep the last /model
        pick in `<state>/<cli>/model.json` of the user, shared by every run, and an agent would
        write a provider there that only its own config has: LADO's own session on the CLI's
        settings, and the user's own CLI, then start from it. `debug paths` (OpenCode 1.18.35,
        Kilo 7.8.8): this variable moves `state` alone; logins and sessions stay. A new folder
        starts from the user's memory, without LADO's servers, so a session with no model
        behaves as the user's CLI, and takes a copy of the TUI settings, which name no
        provider; the user's files are only read."""
        own = folder / self.name / MODEL_MEMORY
        warnings = []
        if users and not own.exists():
            source = Path(users, self.name, MODEL_MEMORY)
            try:
                text = source.read_text()
                remembered = json.loads(text)
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as error:
                warnings.append(f"{source} cannot be read, so the agent starts without it: {error}")
            else:
                own.parent.mkdir(parents=True, exist_ok=True)
                own.write_text(json.dumps(without_servers(remembered)))
        settings = folder / self.name / TUI_SETTINGS
        if users and not settings.exists():
            source = Path(users, self.name, TUI_SETTINGS)
            try:
                data = source.read_bytes()
            except FileNotFoundError:
                pass
            except OSError as error:
                warnings.append(f"{source} cannot be read, so the agent starts without it: {error}")
            else:
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_bytes(data)
        folder.mkdir(parents=True, exist_ok=True)
        return warnings

    def server_env(self, spec: base.AgentSpec) -> dict[str, str]:
        """What an agent's environment needs for a start on a model server."""
        return {}

    def server_model(self, server: str, model: str) -> str:
        return f"{base.SERVER_PROVIDER}{server}/{model}"

    def on_server(self, reported: str) -> tuple[str, str] | None:
        provider, slash, model = reported.partition("/")
        if not (slash and model and provider.startswith(base.SERVER_PROVIDER)):
            return None
        return provider.removeprefix(base.SERVER_PROVIDER), model

    @staticmethod
    def server_provider(server: base.ServerEntry) -> dict:
        """The server as a provider of the config; its key by name, never by value."""
        options = {"baseURL": server.base_url}
        if server.key_variable:
            options["apiKey"] = f"{{env:{server.key_variable}}}"
        return {
            "npm": SERVER_PACKAGE,
            "name": f"LADO · {server.name}",
            "options": options,
            "models": {
                model: model_entry(name, server.limits.get(model)) for model, name in server.models
            },
        }

    def config(
        self, agent: state.Agent, mode: str | None, spec: base.AgentSpec, role: str, skills: str
    ) -> tuple[dict, tuple[base.Place, ...]]:
        """The agent's config, with `role` its role's file and `skills` its skills' folder as
        the place's paths, and the places in it that LADO's interpreter runs (base.LADO): the
        plugin's hooks and the commands of the MCP servers it starts."""
        events = [event for event in EVENTS if event != TUI_READY]
        if mode == "bypassPermissions":
            # --auto approves each permission at once, with no dialog: not a wait (Kilo
            # 7.8.3, which still announces them; OpenCode 1.18.34, checked by hand in a
            # session of mode bypassPermissions, see opencode.py).
            events.remove("permission.asked")
            events.remove("permission.replied")
        config = {
            "instructions": [role],
            # A local server gets the CLI's whole environment, the agent's, also names
            # `environment` does not list, AWS_SECRET_ACCESS_KEY included: a kit's secrets
            # reach it through lado.mcp_exec, never through this config. Both expand
            # {env:VAR} in the command, so the wrapper's args hold none (checked by hand
            # with Kilo 7.8.3 and OpenCode 1.18.34, `run` with the config in the env).
            "mcp": {
                name: {"type": "local", "command": s.command, "environment": s.env}
                for name, s in spec.mcp.items()
            },
            # Both find every **/SKILL.md under each path, at any depth (`kilo debug skill`,
            # Kilo 7.8.3, symlinks included; `opencode debug skill`, OpenCode 1.18.34): a
            # skill folder must hold no other skill. The links live under LADO_HOME, which
            # external_directory allows, so the agent can also read and run a skill's other
            # files.
            "skills": {"paths": [skills]},
            # The plugin gets the entry's options as its second argument (Kilo 7.8.3,
            # OpenCode 1.18.34).
            "plugin": [
                [
                    self.plugin.as_uri(),
                    {
                        "hooks": {e: base.hook_argv(agent, e, base.LADO) for e in events},
                        "tuiWait": TUI_WAIT * 1000,
                    },
                ]
            ],
            "permission": self.permission(mode, spec),
            # An update during a session can break the global install (Kilo 7.8.3 emptied it
            # once) and the plugin API: the agent's CLI must not update itself.
            "autoupdate": False,
            # Snapshots are the CLI's undo; git keeps the history in LADO's worktrees. On a
            # slow repo their setup asks "Continue with snapshots / Disable for this project"
            # and the agent waits for the human. The top-level boolean `snapshot` is in the
            # config schema of Kilo 7.8.1 and OpenCode 1.18.34; Kilo's Snapshot.track returns
            # before that dialog when it is false (read in the binary).
            "snapshot": False,
        }
        if "lado" in config["mcp"]:
            # In milliseconds; without it a call is cut at the MCP SDK's 60 s (Kilo 7.8.40,
            # OpenCode 1.18.35, by hand). It also bounds the tool list at the start, which
            # `lado mcp` answers within its own 10 s or exits.
            config["mcp"]["lado"]["timeout"] = int(base.TOOL_TIMEOUT * 1000)
        if spec.model:
            # `provider/model`; the config text wins over the user's and the repository's
            # config (as for the rest of it).
            config["model"] = spec.model
        if spec.servers:
            config["provider"] = {
                f"{base.SERVER_PROVIDER}{s.id}": self.server_provider(s) for s in spec.servers
            }
        if mode == "plan":
            # The plan agent denies every tool it does not list, LADO's MCP tools too (Kilo
            # 7.8.1); its own rules come after the global ones (`opencode debug agent plan`,
            # OpenCode 1.18.34), so this allow wins.
            config["agent"] = {"plan": {"permission": self.plan_permission()}}
        if spec.read_only:
            self.deny_edits(config)
        run = [("plugin", 0, 1, "hooks", event, 0) for event in events]
        run += [("mcp", name, "command", 0) for name in base.lado_servers(spec.mcp)]
        return config, tuple(run)

    # A read-only agent (AgentSpec.read_only), checked by hand with OpenCode 1.18.35 and Kilo
    # 7.8.8 under --auto (`run --auto --format json`): with `edit: deny` the edit, write and
    # patch tools are not in the agent's tool list ("Model tried to call unavailable tool
    # 'write'"), nor in the built-in subagents' its task tool starts (asked to write, they
    # used bash). An agent's own rules come after the global ones (`debug agent`): a repo's
    # or the user's `agent.<name>.permission.edit: allow` beats the global deny, so each
    # built-in agent gets the deny too; LADO's config text is merged last, so it wins there.
    # Not covered: an agent of the repo's or the user's own config with its own edit rule
    # (a subagent, or `default_agent`). The shell stays, as for every read-only agent.
    BUILT_IN_AGENTS: tuple[str, ...]  # `<cli> agent list`, but those that run no tools

    def deny_edits(self, config: dict) -> None:
        config["permission"]["edit"] = "deny"
        agents = config.setdefault("agent", {})
        for name in self.BUILT_IN_AGENTS:
            agents.setdefault(name, {}).setdefault("permission", {})["edit"] = "deny"

    def plan_permission(self) -> dict:
        """The plan agent's own rules; a subclass adds what its plan agent lacks."""
        return {"lado_*": "allow"}

    def permission(self, mode: str | None, spec: base.AgentSpec) -> dict:
        """The agent's `permission` rules; a subclass adds what its modes ask."""
        # spec.read is read without asking too; it is not in skills.paths.
        readable = [state.home(), *spec.read]
        # The agent's own temporary folder is no outside folder to ask about: without it each
        # write to $TMPDIR waited for the human (LAD-328); the mode's own rules stay. As
        # given, not resolved: both CLIs match the path the tool gives (OpenCode 1.18.35).
        if spec.temp_dir is not None:
            readable.append(spec.temp_dir)
        return {"external_directory": {f"{p}/**": "allow" for p in readable}}

    def argv(self, mode: str | None, model: str | None = None) -> list[str]:
        argv = [self.command]
        if mode == "bypassPermissions":
            argv += self.bypass_argv()
        elif mode == "plan":
            argv += ["--agent", "plan"]
        if model:
            # Kilo 7.8.8 keeps the last /model pick in its user state and prefers it to `model`
            # of the config; this beats it (OpenCode 1.18.35 prefers the config, this is the
            # same there).
            argv += ["--model", model]
        return argv

    @abstractmethod
    def bypass_argv(self) -> list[str]:
        """The arguments for bypassPermissions."""

    @abstractmethod
    def env(self) -> dict[str, str]:
        """The CLI's switches in its environment; its config goes in as `config_variable`."""

    def parse_event(self, native: str, payload: str, launch: base.HookLaunch) -> base.Event | None:
        if native not in EVENTS:
            return None
        if native == TUI_READY:
            return base.Event(EVENTS[native], ready=True)
        if native == TUI_SILENT:
            return base.Event(EVENTS[native], note=TUI_SILENT_NOTE)
        data = json.loads(payload) if payload.strip() else {}
        error = data.get("error") or {}
        if error and error.get("name") != ABORTED:
            line, details = turn_error(error, launch.keys())
            return base.Event(EVENTS[native], error=line, details=details)
        # The plugin's chat.message names the model of the prompt and its variant, the
        # reasoning effort (opencode_plugin.js). A model with no variant runs its default
        # one: OpenCode drops the variant when the human picks the default (1.18.35, read
        # in its bundle), so the effort is the CLI's default then, not the one before.
        model, variant = data.get("model"), data.get("variant")
        model = model if isinstance(model, str) else ""
        effort = None
        if model:
            effort = variant if isinstance(variant, str) else ""
        return base.Event(
            EVENTS[native],
            data.get("prompt", ""),
            data.get("id") or "",
            model=model,
            effort=effort,
        )

    def continue_output(self, text: str) -> str | None:
        # The plugin sends whatever the turn-end hook prints as the next user message
        # (promptAsync), for which "chat.message" runs as for typed text, so its lines
        # confirm the messages (Kilo 7.8.3 and OpenCode 1.18.34, read in their bundles; the
        # live test checks it). No turn end says it went on from the output (no
        # Event.continued).
        return text
