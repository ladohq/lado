"""A fake agent CLI as a LADO provider, for integration tests. Not shipped with LADO.

The fake agent (fake_agent.py) runs its hooks and MCP server in their own processes, which
must know the fake providers too. So run as a script, this file is `lado` with them registered.
"""

import dataclasses
import json
import os
import sys
import threading
import time
from pathlib import Path

from lado import cli, interpreter, places, providers, runtime, server_start, state
from lado.providers import base, claude, codex, opencode_family

LADO = Path(__file__).resolve()
AGENT = LADO.with_name("fake_agent.py")
# A file (JSON: session -> container): this file's `lado` runs those sessions at the tests'
# container place (container_place.install).
PLACES = "LADO_TEST_PLACES"
HOLD_LIMIT = 30  # seconds a held login status waits at most (FAKE_AGENT_LOGIN_HOLD)
# "1": this file's `lado server` never finishes its exit (hang_at_exit), for a test.
HANG_AT_EXIT = "LADO_TEST_HANG_AT_EXIT"
# A folder: this file's `lado server` holds its resume pass at the container's start in it
# (resume_gate), for a test.
RESUME_GATE = "LADO_TEST_RESUME_GATE"
GATE_LIMIT = 30  # seconds a side of the resume gate waits for the other at most
# An IPv4 address: this file's `lado server` opens the Agent API's TCP listener there too
# (agent_tcp), and writes its address to the file AGENT_TCP_FILE names, for a test.
AGENT_TCP = "LADO_TEST_AGENT_TCP"
AGENT_TCP_FILE = "LADO_TEST_AGENT_TCP_FILE"

# The fake agent reports the neutral events under their own names.
EVENTS = (
    base.SESSION_START,
    base.PROMPT_SUBMIT,
    base.TURN_END,
    base.WAITING,
    base.RESUMED,
    base.SESSION_END,
    base.CONVERSATION_END,
    base.CONVERSATION_START,
)


# The errors of the fake agent's `fail` that pass by themselves (base.Event.transient), as
# Claude Code's overload.
TRANSIENT = frozenset({"overloaded"})


def lado_command(*args: str) -> list[str]:
    return [sys.executable, str(LADO), *args]


def rendered_command(*args: str, script: str = str(LADO)) -> list[str]:
    """lado_command in a rendered launch: its interpreter is the placeholder base.LADO;
    `script`, this file's path at the launch's place."""
    return [base.LADO, script, *args]


def scripts(folder: places.Handle) -> tuple[str, str]:
    """(this file, the fake agent) as paths at the place of the agent's folder: at the tests'
    container place, where this folder is mounted (container_place.MOUNTED)."""
    if folder.place == places.LOCAL:
        return str(LADO), str(AGENT)
    import container_place

    return str(container_place.MOUNTED / LADO.name), str(container_place.MOUNTED / AGENT.name)


def server_command(*args: str) -> list[str]:
    """lado.server_start's command: a `lado server` that knows the fake providers, on a free
    port unless one is named, so that the tests' servers started on demand never meet."""
    if args[:1] == ("server",) and "--port" not in args:
        args = ("server", "--port", "0", *args[1:])
    return lado_command(*args)


class FakeProvider(base.Provider):
    title = "Fake agent"
    command = sys.executable
    install_hint = "part of the LADO tests"
    permission_modes = ()  # the fake agent asks for no permissions
    # Its native events are the neutral ones (EVENTS), as a CLI's map onto them.
    events = {event: event for event in EVENTS}
    # Its hooks without the arguments LADO adds now (base.hook_argv), as an agent launched
    # by an earlier LADO has them: a test sets it.
    previous_argv = False

    def __init__(
        self,
        name: str,
        deliver_on_turn_end: bool,
        says_continued: bool = False,
        output_taken_when_printed: bool = False,
    ):
        self.name = name
        # Like Claude Code: no prompt-submit hook for the turn-end hook's output, and the
        # turn's end says the turn went on from it (Event.continued).
        self.says_continued = says_continued
        self.capabilities = base.Capabilities(
            status_events=True,
            permission_event=False,
            deliver_on_turn_end=deliver_on_turn_end,
            skills=True,
            hold_first_turn=True,
            output_taken_when_printed=output_taken_when_printed,
            # It has no edit tools to take away: read-only agents run on it for the
            # repository check and LADO's command tools.
            deny_edit_tools=True,
        )

    def render(
        self,
        agent: state.Agent,
        session: state.Session,
        spec: base.AgentSpec,
        folder: places.Handle,
        notice: str | None = None,
    ) -> base.Bundle:
        # Its own logs outlive it, for the tests (agent_helpers.fake_logs): LADO removes
        # the config folder when the agent stops. The fake agent makes their folder. At
        # another place, in its folder there (the host's LADO_HOME is not there).
        logs = state.home() / "fake-agents" / agent.session / agent.name
        if folder.place != places.LOCAL:
            logs = Path(base.in_folder(folder, "logs"))
        ids = ["--session", agent.session, "--agent", agent.name, "--instance", agent.instance]
        script, fake_agent = scripts(folder)

        def hook(event: str) -> list[str]:
            if self.previous_argv:
                return rendered_command("hook", event, *ids, script=script)
            # LADO's argv after its entry, through this file's `lado hook`, which runs the same
            # entry with the fake providers known.
            entry = interpreter.run_module("lado.hook_entry", python=base.LADO)
            argv = base.hook_argv(agent, event, base.LADO)
            return rendered_command("hook", *argv[len(entry) :], script=script)

        # The LADO MCP server has to know the fake providers too.
        lado = base.McpServer(rendered_command("mcp", script=script), spec.mcp["lado"].env)
        config = {
            "hooks": {e: hook(e) for e in EVENTS},
            "prompt": spec.prompt,
            "skills": base.in_folder(folder, "skills"),
            "mcp": {
                name: {"command": s.command, "env": s.env}
                for name, s in {**spec.mcp, "lado": lado}.items()
            },
            "human_hint": runtime.HUMAN_REPLY_HINT,
            "continue_on_turn_end": self.capabilities.deliver_on_turn_end,
            "says_continued": self.says_continued,
            "inputs": str(logs / "inputs.jsonl"),
            "seen": str(logs / "seen.json"),
        }
        links = {f"skills/{name}": path for name, path in spec.skills.items()}
        # The fake agent names FAKE_AGENT_MODEL in its hooks, as a CLI names its model.
        env = {"FAKE_AGENT_MODEL": spec.model} if spec.model else {}
        argv = [base.LADO, fake_agent, base.in_folder(folder, "fake.json")]
        launch = base.Launch(argv, env, model=self.session_choice(spec))
        servers = {**spec.mcp, "lado": lado}
        run = [("hooks", e, 0) for e in EVENTS]
        run += [("mcp", name, "command", 0) for name in base.lado_servers(servers)]
        fake = base.Json(config, lado=tuple(run))
        return base.Bundle(launch, {"fake.json": fake}, links, clear=("skills",))

    def materialize(self, bundle, folder, cwd, env):
        # At the tests' container place: written into a staging folder with the image's
        # interpreter for LADO, then copied into the agent's folder there; it asks nothing
        # first there. Here, as every provider.
        if folder.place == places.LOCAL:
            return super().materialize(bundle, folder, cwd, env)
        import tempfile

        import container_place

        with tempfile.TemporaryDirectory() as staging:
            launch = base.write(bundle, Path(staging), python=container_place.PYTHON)
            container_place.copy_in(folder.place.container, Path(staging), folder)
        return launch, base.Blocker()

    def parse_event(self, native: str, payload: str, launch: base.HookLaunch) -> base.Event | None:
        if native not in EVENTS:
            return None
        data = json.loads(payload) if payload.strip() else {}
        error = data.get("error", "")
        return base.Event(
            native,
            data.get("prompt", ""),
            data.get("key", ""),
            error=error,
            transient=error.split(":")[0] in TRANSIENT,
            output_ignored=data.get("output_ignored", False),
            continued=data.get("continued", False),
            background=data.get("background", False),
            model=data.get("model", ""),
            effort=data.get("effort"),
            note=data.get("note", ""),
            ready=data.get("ready", False),
        )

    def first_hook_blocker(self, cwd: str, env: dict[str, str]) -> base.Blocker:
        # The fake agent asks first when its environment says so (fake_agent.py); under
        # FAKE_AGENT_TRUST it asks as Claude Code does, so LADO records the trust as for
        # Claude Code, in the test's CLAUDE_CONFIG_DIR, and its lines name the fake agent.
        if env.get("FAKE_AGENT_ASKS_FIRST") == "1":
            return base.Blocker(reason=ASKS_FIRST)
        if env.get("FAKE_AGENT_TRUST") == "1":
            return claude.ClaudeProvider.first_hook_blocker(self, cwd, env)
        return base.Blocker()

    def continue_output(self, text: str) -> str | None:
        return text

    def model_list(self, env) -> base.ModelList:
        # Its list is FAKE_AGENT_MODELS of the agents' environment (comma-separated), or the
        # text of the file FAKE_AGENT_MODELS_FILE names (a gateway's list: no source of it);
        # none without them. Each read adds the provider's name as a line to the file
        # FAKE_AGENT_LIST_READS names.
        if env.get("FAKE_AGENT_LIST_READS"):
            with open(env["FAKE_AGENT_LIST_READS"], "a") as reads:
                reads.write(f"{self.name}\n")
        listed = env.get("FAKE_AGENT_MODELS")
        if env.get("FAKE_AGENT_MODELS_FILE"):
            listed = Path(env["FAKE_AGENT_MODELS_FILE"]).read_text()
        if listed is None:
            return base.ModelList(why="the fake agent gives no list of models")
        models = tuple(m.strip() for m in listed.split(",") if m.strip())
        return base.ModelList(models=models, command="FAKE_AGENT_MODELS")

    def model_list_sources(self, env) -> tuple[Path, ...]:
        # The file FAKE_AGENT_LIST_SOURCE names, as a CLI's config.
        source = env.get("FAKE_AGENT_LIST_SOURCE")
        return (Path(source),) if source else ()


ASKS_FIRST = 'Fake agent asks a question first: type "yes" in its terminal'

# The login of "fake-login" (lado.logins, lado.login_wait), like Claude Code's: logged in
# while the file FAKE_AGENT_LOGIN names exists (its own login file), or with FAKE_AGENT_TOKEN
# or FAKE_AGENT_KEY, in Claude Code's order (the key first); unknown with
# FAKE_AGENT_LOGIN_STATUS=unknown. It runs no login command: the page offers its choices.
LOGIN_SCRIPT = LADO.with_name("fake_login.py")
TOKEN, KEY = "FAKE_AGENT_TOKEN", "FAKE_AGENT_KEY"
FILE_WORDS = "the fake CLI's login file"


def _file_login(env: dict[str, str]) -> base.LoginStatus:
    marker = env.get("FAKE_AGENT_LOGIN")
    if marker and Path(marker).exists():
        return base.LoginStatus(base.YES, "fake login", file=marker, file_words=FILE_WORDS)
    return base.LoginStatus(base.NO)


CODE_HELP = "This window closes by itself once you are signed in."
CODE, CODE_LINK = "FAKE-C0DE7", "https://login.example.invalid/device"  # fake_login.py's


# "fake-login" logs in like Claude Code by a pasted token or key, and like Codex by a
# sign-in code: its choice "code" runs `fake_login.py --code` in the login window, which
# prints a link and a code in Codex's words, read as Codex's are, and writes its login file
# once the code is entered; "logout" removes that file.
class FakeLoginProvider(FakeProvider):
    login_variables = (TOKEN, KEY)
    login_question = "How do you pay for the fake agent?"
    login_choices = (
        base.LoginChoice("token", "A token", "Paste a fake token.", TOKEN),
        base.LoginChoice("key", "A key", "Paste a fake key.", KEY),
        base.LoginChoice("code", "A sign-in code", "Get a fake code.", action="login"),
    )

    def login_actions(self) -> tuple[base.LoginAction, ...]:
        script = (sys.executable, str(LOGIN_SCRIPT))
        return (
            base.LoginAction(
                "login", "Get a sign-in code", (*script, "--code"), CODE_HELP, shows_code=True
            ),
            base.LoginAction("logout", "Log out…", (*script, "--logout")),
        )

    def login_prompt(self, text: str) -> base.LoginPrompt | None:
        return providers.get("codex").login_prompt(text)

    def __init__(self, name: str):
        super().__init__(name, True)
        self.capabilities = dataclasses.replace(self.capabilities, needs_login=True)

    def needs_login(self, env) -> bool:
        # As Codex's model decides: a "local model" in the agents' environment needs none.
        return not env.get("FAKE_AGENT_LOCAL_MODEL")

    def login_status(self, env: dict[str, str]) -> base.LoginStatus:
        # A slow status command: it answers once the file FAKE_AGENT_LOGIN_HOLD names is
        # gone (at most HOLD_LIMIT seconds).
        hold, deadline = env.get("FAKE_AGENT_LOGIN_HOLD"), time.monotonic() + HOLD_LIMIT
        while hold and Path(hold).exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        if env.get("FAKE_AGENT_LOGIN_STATUS") == "unknown":
            return base.LoginStatus(base.UNKNOWN, problem="`fake auth status` timed out")
        if env.get(KEY):
            return base.LoginStatus(base.YES, "key", variable=KEY, choice="key")
        if env.get(TOKEN):
            return base.LoginStatus(base.YES, "token", variable=TOKEN, choice="token")
        found = _file_login(env)  # its own file: the sign-in code's, as Codex's ChatGPT login
        return dataclasses.replace(found, choice="code") if found.state == base.YES else found


# "fake-window" logs in by its own command, like OpenCode and Kilo: its login action
# (fake_login.py) prints a link, reads one line and writes the file FAKE_AGENT_LOGIN names,
# which logs "fake-login" in too (its own login file). Its agents need no login.
class FakeWindowProvider(FakeProvider):
    title = "Fake window agent"

    def login_status(self, env: dict[str, str]) -> base.LoginStatus:
        return _file_login(env)

    def login_actions(self) -> tuple[base.LoginAction, ...]:
        return (base.LoginAction("login", "Add a login…", (sys.executable, str(LOGIN_SCRIPT))),)


# "fake-claude" holds one model per process, as Claude Code does: a model of a server is its whole
# process, written into its settings by Claude Code's own code, and then it needs no login.
class FakeClaudeProvider(FakeLoginProvider):
    title = "Fake Claude"
    server_api = base.ANTHROPIC_MESSAGES
    min_context = 32768
    server_model = claude.ClaudeProvider.server_model
    launched_on = claude.ClaudeProvider.launched_on

    def needs_login(self, env) -> bool:
        return not env.get(base.MODEL_SERVER) and super().needs_login(env)

    def render(self, agent, session, spec, folder, notice=None) -> base.Bundle:
        bundle = super().render(agent, session, spec, folder, notice)
        settings = claude._server_settings(spec.servers[0]) if spec.servers else {}
        # As Claude Code hands the `env` of its settings to the processes it starts.
        handed = settings.get("env", {})
        fake = bundle.files["fake.json"]
        config = dict(fake.data)
        lado = config["mcp"]["lado"]
        config["mcp"] = {**config["mcp"], "lado": {**lado, "env": {**lado["env"], **handed}}}
        fake = dataclasses.replace(fake, data=config)
        files = {"fake.json": fake, "settings.json": base.Json(settings)}
        env = dict(bundle.launch.env)
        for server in spec.servers:
            env[base.MODEL_SERVER] = server.id
            if server.key is not None:
                env[server.key_variable] = server.key
        launch = dataclasses.replace(bundle.launch, env=env, cli_env=tuple(handed))
        return dataclasses.replace(bundle, launch=launch, files=files)


# "fake-codex" holds one model per process, as Codex does: a model of a server goes into its
# config.toml, and its failed turn and its turn still open are read from its journal, all by
# Codex's own code. The tests write the journal.
class FakeCodexProvider(FakeLoginProvider):
    title = "Fake Codex"
    server_api = base.RESPONSES
    server_model = codex.CodexProvider.server_model
    launched_on = codex.CodexProvider.launched_on
    failed_turn = codex.CodexProvider.failed_turn
    turn_open = codex.CodexProvider.turn_open

    def needs_login(self, env) -> bool:
        return not env.get(base.MODEL_SERVER) and super().needs_login(env)

    # Its config.toml is Codex's own code on the fake agent's files: rendered as Codex renders
    # a server, and written by Codex's write_launch, which runs Codex for its list of models.
    write_launch = codex.CodexProvider.write_launch

    def render(self, agent, session, spec, folder, notice=None) -> codex.CodexBundle:
        bundle = super().render(agent, session, spec, folder, notice)
        config: dict = {}
        env = dict(bundle.launch.env)
        catalogue, server_name = None, ""
        if spec.servers:
            server = spec.servers[0]
            catalogue, server_name = codex._on_server(config, folder, server), server.name
            env[base.MODEL_SERVER] = server.id
            if server.key is not None:
                env[server.key_variable] = server.key
        files = {**bundle.files, "config.toml": base.Toml(config, mode=0o600)}
        return codex.CodexBundle(
            dataclasses.replace(bundle.launch, env=env),
            files,
            bundle.links,
            bundle.clear,
            bundle.folders,
            catalogue=catalogue,
            server=server_name,
            warned_at=len(bundle.launch.warnings),
            agent=agent.name,
        )


# "fake-server" takes the model servers of its launch as OpenCode and Kilo do: beside its own
# models, each key in its environment. FAKE_AGENT_SERVERS says what it got, for the tests.
class FakeServerProvider(FakeProvider):
    title = "Fake server agent"
    server_api = base.CHAT_COMPLETIONS
    external_whole_process = False
    min_context = 32768
    server_model = opencode_family.OpenCodeFamily.server_model
    on_server = opencode_family.OpenCodeFamily.on_server

    def render(self, agent, session, spec, folder, notice=None) -> base.Bundle:
        bundle = super().render(agent, session, spec, folder, notice)
        launch = bundle.launch
        got = [
            {
                "id": s.id,
                "name": s.name,
                "models": s.models,
                "key_variable": s.key_variable,
                "entries": {
                    model: opencode_family.model_entry(name, s.limits.get(model))
                    for model, name in s.models
                },
            }
            for s in spec.servers
        ]
        keys = {s.key_variable: s.key for s in spec.servers if s.key is not None}
        env = {**launch.env, "FAKE_AGENT_SERVERS": json.dumps(got), **keys}
        return dataclasses.replace(bundle, launch=dataclasses.replace(launch, env=env))


# "fake-path" is installed when a program of its name is on the agents' PATH, as a real CLI
# is (lado.model_settings._installed): a test puts one there to see whose PATH a lookup took.
# Its agents run the fake agent all the same.
class FakePathProvider(FakeProvider):
    title = "Fake agent on the PATH"
    command = "lado-fake-path-cli"


# "fake" gets queued messages from its turn-end hook and confirms them by its prompt-submit
# hook, like OpenCode and Kilo; "fake-stop" by the next turn's end, like Claude Code;
# "fake-paste" has them typed into its window; "fake-printed" as "fake-stop", and its CLI
# takes what the hook printed (output_taken_when_printed), like Claude Code and Codex;
# "fake-login" as "fake", and its agents need a login, like Claude Code's; "fake-window" as
# "fake", with a login command, like OpenCode's.
FAKES = (
    FakeProvider("fake", True),
    FakeProvider("fake-stop", True, says_continued=True),
    FakeProvider("fake-printed", True, says_continued=True, output_taken_when_printed=True),
    FakeProvider("fake-paste", False),
    FakeLoginProvider("fake-login"),
    FakeWindowProvider("fake-window", True),
    FakeServerProvider("fake-server", True),
    FakeClaudeProvider("fake-claude"),
    FakeCodexProvider("fake-codex"),
    FakePathProvider("fake-path", True),
)


def register(registry: dict[str, base.Provider]) -> None:
    registry.update({p.name: p for p in FAKES})


def hang_at_exit() -> None:
    """A thread that never ends and is no daemon: the interpreter's exit waits for it, as a
    stop that hangs after the server's planned waits (lado.server.run's own deadline)."""
    threading.Thread(target=threading.Event().wait, name="hangs-at-exit").start()


def wait_file(path: Path) -> bool:
    """Whether `path` came to exist within GATE_LIMIT."""
    deadline = time.monotonic() + GATE_LIMIT
    while not path.exists():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


def resume_gate(folder: Path) -> None:
    """The resume pass at the container's start (runtime.resume_at_start) lists the sessions
    only once `<folder>/go` exists (or GATE_LIMIT passed), and writes its first decision on
    each session, "True" or "False", into `<folder>/decided-<name>`."""
    listed, decides = state.resumable, runtime._to_resume

    def resumable() -> list[state.Session]:
        wait_file(folder / "go")
        return listed()

    def to_resume(sess, *args, **kwargs) -> bool:
        decided = decides(sess, *args, **kwargs)
        file = folder / f"decided-{sess.name}" if sess is not None else None
        if file is not None and not file.exists():
            written = file.with_name(f".{file.name}")
            written.write_text(str(decided))
            written.replace(file)  # whole when seen
        return decided

    state.resumable, runtime._to_resume = resumable, to_resume


def agent_tcp(host: str, file: Path) -> None:
    """The server's Agent API listens on TCP at `host` too (Entry.listen_tcp, which no path of
    LADO calls), its address written whole to `file` once it listens."""
    from lado.server import run as server_run

    opened = server_run.open_agent_api

    def open_agent_api():
        entry = opened()
        address = entry.listen_tcp(host)
        written = file.with_name(f".{file.name}")
        written.write_text(address)
        written.replace(file)
        return entry

    server_run.open_agent_api = open_agent_api


if __name__ == "__main__":
    register(providers._PROVIDERS)
    server_start.command = server_command
    if os.environ.get(HANG_AT_EXIT) == "1" and sys.argv[1:2] == ["server"]:
        hang_at_exit()
    if os.environ.get(RESUME_GATE) and sys.argv[1:2] == ["server"]:
        resume_gate(Path(os.environ[RESUME_GATE]))
    if os.environ.get(AGENT_TCP) and sys.argv[1:2] == ["server"]:
        agent_tcp(os.environ[AGENT_TCP], Path(os.environ[AGENT_TCP_FILE]))
    if os.environ.get(PLACES):
        sys.path.insert(0, str(LADO.parents[1]))  # tests/, where container_place is
        import container_place

        container_place.install(Path(os.environ[PLACES]))
    sys.exit(cli.main())
