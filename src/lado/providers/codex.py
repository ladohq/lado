"""Codex CLI as a LADO provider.

Codex keeps everything it reads and writes in one home, CODEX_HOME: config.toml, its
sessions and state databases, its skills. The only file key that adds a role and keeps
Codex's base prompt is `developer_instructions` in config.toml (`model_instructions_file`
replaces the base prompt), and Codex writes into config.toml itself (trust, TUI state). So
each agent gets a home of its own, its config folder, with a config.toml LADO writes anew
at each launch, and what of the user's own Codex config the agent needs is read, never
written (`CARRIED`, the trust of the folder and of the repository's own hooks). What would
make a fresh home stop the agent at its start is settled in the agent's home: the trust of
the repository and of its hooks (render), and the login, a link to the user's login file or
the agent's own key file (_settle_login).

The launch is rendered as data (render, a CodexBundle) and written where the agent runs
(write_launch), which takes what only that place knows: the installed Codex's own list of
models for a model server's catalogue, the hashes Codex trusts LADO's hooks by, over their
commands with the place's interpreter, and whether Codex's sandbox starts there.

An agent on a model server runs on an entry of its own config (_on_server), and nothing of the
user's login reaches it. The server's facts come from Codex CLI 0.162.0 on a fake server and on
OpenRouter (docs/superpowers/specs/2026-11-07-codex-model-server-design.md).

Checked by hand with Codex CLI 0.162.0 on a local model (Ollama, qwen3-coder:30b), in
throwaway homes; where Codex's open source was read for a behaviour, the comment says so.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from lado import agent_env, places, state
from lado.providers import base, gitpaths
from lado.toml_text import Unwritable, value_text

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

# `lado doctor` warns when the installed Codex CLI is not this version.
TESTED_VERSION = "0.162"

# The sign-in code's output (login_prompt): colours, the link, a code such as UBSY-FIU1O.
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LINK = re.compile(r"https://\S+")
CODE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)+")
EXPIRES = re.compile(r"\((expires [^)]*)\)")
WARNING = "Continue only if"

# Codex hook events and the neutral events they stand for (0.162.0, checked by hand).
#
# SessionStart runs only when the first input is submitted, just before its
# UserPromptSubmit, not when the TUI starts (session_start_on_first_input). /new does not
# run it at the command; the next prompt does, with source "clear", /resume's next prompt
# with source "resume": a session start only makes a starting or held agent ready
# (lado.hooks), so these change nothing.
#
# SessionEnd is not used: after /resume, Codex runs it for the conversation it left (reason
# "other", the only reason it gives) once the next one has started, which would end a
# running agent. An agent whose Codex exits is ended by the session loop's window check
# (lado.runtime.check_windows), also when `required` lado MCP server fails at the start:
# Codex then exits with "required MCP servers failed to initialize".
#
# A turn ends with Stop; a turn the human interrupts (Esc), or whose approval the human
# refuses, ends with Interrupt and no Stop. Codex reads Interrupt's output only for a
# message to the human (read in its source, hooks/src/events/interrupt.rs): the queue is
# typed in after it (output_ignored). A turn that ends on a model or API error runs no hook
# and no `notify`: the agent of a server hears of it from its journal (failed_turn), and
# one on a built-in model stays busy (BACKLOG.md).
#
# No turn's end is Event.background: Stop's input (session, turn, transcript, cwd, model,
# permission mode, stop_hook_active, last_assistant_message) says nothing of work still
# running, though Codex can move a shell command to a background terminal; its own
# subagents are off (BACKLOG.md).
#
# PermissionRequest runs just before an approval dialog (a shell command that asks to leave
# the sandbox, an MCP tool call); its tool call's PostToolUse is the answer. It has no
# tool_use_id: the key is the tool and its input, which PostToolUse gets the same. A
# cancelled MCP call runs no PostToolUse: the wait ends with the turn's Stop.
EVENTS = {
    "SessionStart": base.SESSION_START,
    "UserPromptSubmit": base.PROMPT_SUBMIT,
    "Stop": base.TURN_END,
    "Interrupt": base.TURN_END,
    "PermissionRequest": base.WAITING,
    "PostToolUse": base.RESUMED,
}
# Codex gives Interrupt's hook 1 s by default, at most 3 s; it hands the queue over. Stop
# gets LADO's limit for a turn-end hook (60 s; Codex's own default without a timeout is 600 s).
HOOK_TIMEOUTS = {"Interrupt": 3, "Stop": base.TURN_END_HOOK_TIMEOUT}

# How Codex names each hook event in a hook's trust key and hash (its hook_event_key_label).
LABELS = {
    "PreToolUse": "pre_tool_use",
    "PermissionRequest": "permission_request",
    "PostToolUse": "post_tool_use",
    "PreCompact": "pre_compact",
    "PostCompact": "post_compact",
    "SessionStart": "session_start",
    "SessionEnd": "session_end",
    "UserPromptSubmit": "user_prompt_submit",
    "SubagentStart": "subagent_start",
    "SubagentStop": "subagent_stop",
    "Stop": "stop",
    "Interrupt": "interrupt",
}
UNMATCHED = ("UserPromptSubmit", "Stop", "Interrupt")  # a group's matcher is ignored
SHORT = ("SessionEnd", "Interrupt")  # timeout 1 s by default, at most 3 s
CONTEXT_EVENTS = ("PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit", "SubagentStart")
DEFAULT_CONTEXT_LIMIT = 2500

# The user's settings an agent needs to reach its model, carried as they are.
CARRIED = (
    "model",
    "model_provider",
    "model_providers",
    "oss_provider",
    "profile",
    "profiles",
    "model_reasoning_effort",
)
PROFILE = "lado"  # LADO's permission profile (see _git_profile)
# Codex sends a server's MCP tools as one tool of type `namespace` (0.162.0, no setting changes
# it), which LM Studio's Responses API drops: such an agent has no LADO tools
# (tests/live_models.py).
LOSES_TOOLS = "its Responses API loses Codex CLI's MCP tools, so the agent could not talk to LADO"
CATALOGUE = "models.json"  # in the agent's home: its list of models on a server
# In the agent's home, so that it outlives a restart of the session loop: which journal
# failed_turn read, and how far.
JOURNAL_OFFSET = "journal-offset"
# The journal's events that start and close a turn (Codex 0.162.0; an Esc or a refused approval
# closes it by `turn_aborted`), and the bytes turn_open reads at a time, from the end back to the
# latest of them: a closed turn's lies at the very end, an open one's may lie megabytes back.
TURN_EVENTS = ("task_started", "task_complete", "turn_aborted")
JOURNAL_CHUNK = 64 * 1024
# What LADO decides for an agent on a server, at the top level alone: in a carried profile it
# would win (_setting). A server may refuse an effort (`reasoning_effort='xhigh' is not
# supported`) and a tool of type web_search, or bill it.
SERVER_SETTINGS = (
    "model_reasoning_effort",
    "web_search",
    "model_catalog_json",
    "model_context_window",
    "model_auto_compact_token_limit",
)
# What of the catalogue's entry would add a tool or a parameter a server does not know, or offer
# what only OpenAI has.
PLAIN_MODEL = {
    "apply_patch_tool_type": None,
    "supports_search_tool": False,
    "experimental_supported_tools": [],
    "multi_agent_version": None,
    "supported_reasoning_levels": [],
    "default_reasoning_level": None,
    "supports_reasoning_effort_updates": False,
    "support_verbosity": False,
    "default_verbosity": None,
    "service_tiers": [],
    "additional_speed_tiers": [],
    "availability_nux": None,
    "upgrade": None,
    "input_modalities": ["text"],
}
# An error of Codex's journal (0.162.0, a fake server, every POST answered alike; OpenRouter's
# wrong key): `<status text>, url: <the address>` and on a real server `, cf-ray: <id>`. An address
# may hold a password, and a ray is noise.
ADDRESS = re.compile(r", (?:url|cf-ray): ")
UNEXPECTED = re.compile(r"unexpected status \d+[^:]*(?:: (.*))?", re.DOTALL)
NO_WORDS = "Codex CLI's turn ended on an error"
TEMPORARY = ("internal_server_error", "server_overloaded")  # kinds with no status in the journal
USING = "Logged in using "  # the start of `codex login status`'s line for a login

# Codex's login (0.162.0, checked by hand): its file CODEX_HOME/auth.json, the system
# keyring (cli_auth_credentials_store `keyring`, or `auto` with a keyring that works) under a
# key made of the home's path, or CODEX_ACCESS_TOKEN, read before the file. Its agents keep
# theirs in the file (STORE), which they share with the user's own Codex.
KEY, TOKEN = "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN"
STORE = "file"
FILE_STORE = ["-c", f'cli_auth_credentials_store="{STORE}"']
KEYRING_STORES = ("keyring", "auto")
LOGIN_FILE = "Codex's login file"
USER_HOME = "user-codex-home"  # in the agent's home: the user's Codex home, one line
API_KEY = "Pay per use (API key)"
# `codex login status`'s ways (after "Logged in using", the article dropped): the method
# for humans and the login choice.
METHODS = {
    "ChatGPT": ("ChatGPT plan", "chatgpt"),
    "API key": (API_KEY, "usage"),
    "personal access token": ("ChatGPT access token", "token"),
    "access token": ("ChatGPT access token", "token"),
}


@dataclass(frozen=True)
class CodexBundle(base.Bundle):
    """A Codex agent's launch as data (CodexProvider.render), with what its write_launch needs
    to take what only the place knows: the server's part of its one model's catalogue entry
    (None without a model server), the server's name and the index in the warnings where one
    about a list it cannot make goes; for an agent whose sandbox is probed (None in bypass
    mode), how many argv elements at its end `--sandbox danger-full-access` goes before (the
    notice), so that an element put in further up does not move it; the agent's name, for
    the warnings."""

    catalogue: dict | None = None
    server: str = ""
    warned_at: int = 0
    sandbox_before: int | None = None
    agent: str = ""


class CodexProvider(base.Provider):
    name = "codex"
    title = "Codex CLI"
    command = "codex"
    install_hint = "install it: `npm install -g @openai/codex`"
    tested_version = TESTED_VERSION
    server_api = base.RESPONSES
    # Text typed in right after the start: not checked, so the first lines go on the command
    # line as Codex's own [PROMPT], submitted once the TUI is ready (after any dialog).
    capabilities = base.Capabilities(
        status_events=True,
        permission_event=True,
        deliver_on_turn_end=True,
        skills=True,
        notice_on_argv=True,
        session_start_on_first_input=True,
        output_taken_when_printed=True,
        # Read-only agents (AgentSpec.read_only), checked by hand with 0.162.0 on LM Studio's
        # qwen/qwen3.5-35b-a3b through a Responses-to-Chat bridge, every tool of the request
        # read in the bridge, in the TUI with `-a on-request` and with
        # `--dangerously-bypass-approvals-and-sandbox` alike: exec_command, write_stdin,
        # request_user_input, view_image, web_search, the MCP servers' tools and, with
        # features.worktrees on, the namespace codex_worktrees, whose create_worktree changes
        # the repository (switched off for a read-only agent). No apply_patch: Codex has no
        # metadata for the model ("Defaulting to fallback metadata"), and its fallback has
        # none; a model Codex has metadata for (OpenAI's) may get one, which no config key
        # takes away (`apply_patch_tool_type` is model metadata; `apply_patch_freeform` and
        # `js_repl` are removed features): a launch warning says so. A shell `apply_patch
        # <<EOF` runs as Codex's own apply_patch and changes the file, as any shell command
        # may: the shell stays, and lado.fingerprint reports the change.
        deny_edit_tools=True,
    )
    events = EVENTS
    # Codex reads Interrupt's output only for a message to the human (Event.output_ignored).
    # LADO prints nothing for SessionStart and holds no first turn there (no hold_first_turn):
    # Codex's first turn waits for its required MCP server by itself.
    event_classes = {"Interrupt": base.NOTIFICATION, "SessionStart": base.NOTIFICATION}
    # No mode: Codex's own approvals (on-request in a trusted folder) and LADO's permission
    # profile. `default` asks for approvals as Codex's on-request does.
    permission_modes = ("default", "bypassPermissions")
    permission_mode_words = {
        "default": base.ModeWords(
            "Work inside this folder (recommended)",
            "Works inside the folder",
            "Asks before going outside it.",
        ),
        "bypassPermissions": base.ModeWords(
            "Full access, never ask ⚠",
            "Full access ⚠",
            "No limits, outside this folder too.",
            risky=True,
        ),
    }
    # Every agent shares the user's login file, or gets the key of OPENAI_API_KEY in a file
    # of its own (first_hook_blocker); Codex reads CODEX_ACCESS_TOKEN itself. The first one
    # is named where a login is missing: the one a container's user most likely has.
    login_variables = (KEY, TOKEN)
    login_question = "How do you pay for Codex?"
    login_choices = (
        base.LoginChoice(
            "chatgpt",
            "ChatGPT plan — Plus, Pro, Business or Enterprise",
            "Sign in with your ChatGPT account by a one-time code: LADO shows a link and a "
            "code, you open the link on any device and enter the code.",
            action="login",
        ),
        # Made in ChatGPT's admin console; Codex checks it with OpenAI's server and never
        # refreshes it: Codex's counterpart of `claude setup-token`.
        base.LoginChoice(
            "token",
            "ChatGPT Business or Enterprise — access token",
            "Paste an access token your workspace admin made in ChatGPT's admin console "
            "(Codex access tokens).",
            TOKEN,
        ),
        base.LoginChoice(
            "usage",
            "Pay per use — OpenAI API key",
            "Paste an API key from platform.openai.com.",
            KEY,
        ),
    )
    keyring_note = (
        "Your Codex keeps its login in the system keyring, which Codex agents cannot read. "
        "Log in here: the login goes to Codex's login file, and your own Codex keeps using "
        "the keyring."
    )

    def refuses_server(self, kind: str) -> str:
        return LOSES_TOOLS if kind == base.LM_STUDIO else ""

    def server_model(self, server: str, model: str) -> str:
        return model

    def launched_on(self, agent: state.Agent) -> str | None:
        # A model's name says no server: only the launch knows.
        try:
            provider = _model_provider(_read_toml(base.config_path(agent) / "config.toml"))
        except (OSError, ValueError):
            return None
        if provider.startswith(base.SERVER_PROVIDER):
            return provider.removeprefix(base.SERVER_PROVIDER)
        return None

    def needs_login(self, env: Mapping[str, str]) -> bool:
        # An agent on a server needs none. Else the model provider of the user's config, as
        # carried to the agents (in an agent's launch environment CODEX_HOME is its own home,
        # whose config.toml carries it): OpenAI's, and a provider that asks for OpenAI's login,
        # need one. A config that cannot be read is read as none: the status then decides.
        if env.get(base.MODEL_SERVER):
            return False
        config, _ = _user_config(env, [])
        name = _model_provider(config)
        provider = _as_table(_as_table(config.get("model_providers")).get(name))
        return name == "openai" or bool(provider.get("requires_openai_auth"))

    def model_list(self, env: Mapping[str, str]) -> base.ModelList:
        # The catalogue shipped in the binary (`--bundled`: no network; without it Codex
        # fetches the account's over the network, 0.162.0) and the account's, as Codex
        # cached it in the user's home; read only. Another model provider has neither.
        command = "codex debug models"
        config, _ = _user_config(env, [])
        provider = _model_provider(config)
        if provider != "openai":
            why = f"{self.title} gives no list of models for the model provider `{provider}`"
            return base.ModelList(command=command, why=why, fixed=True)
        argv = [self.command, "debug", "models", "--bundled"]
        try:
            models = _slugs(base.run_list(argv, env))
        except ValueError as error:
            return base.ModelList(command=command, why=str(error))
        if models is None:
            why = f"`{' '.join(argv)}` printed no list LADO can read"
            return base.ModelList(command=command, why=why)
        try:
            cached = _slugs((_codex_home(env) / "models_cache.json").read_text())
        except (OSError, ValueError):
            cached = None
        models += [m for m in cached or () if m not in models]
        return base.ModelList(models=tuple(models), command=command)

    def model_list_sources(self, env: Mapping[str, str]) -> tuple[Path, ...]:
        # What model_list reads besides the binary's catalogue (0.162.0): the config's model
        # provider, the login, and the account's catalogue Codex caches.
        codex_home = _codex_home(env)
        return tuple(
            codex_home / name for name in ("config.toml", "auth.json", "models_cache.json")
        )

    def login_actions(self) -> tuple[base.LoginAction, ...]:
        # Into the file the agents share, whatever store the user's own Codex keeps. The
        # device code needs no browser on this machine: `--device-auth` prints a link and a
        # code and ends once the code is entered; the window shows them (login_prompt).
        # `codex logout` removes the file and, for a ChatGPT login, revokes its tokens:
        # every agent's and the user's own Codex's.
        return (
            base.LoginAction(
                "login",
                "Get a sign-in code",
                (self.command, "login", "--device-auth", *FILE_STORE),
                "This window closes by itself once you are signed in.",
                shows_code=True,
            ),
            base.LoginAction("logout", "Log out…", (self.command, "logout", *FILE_STORE)),
        )

    def login_prompt(self, text: str) -> base.LoginPrompt | None:
        # 0.162.0 prints "1. Open this link …", the link on the next line, "2. Enter this
        # one-time code (expires in 15 minutes)", the code on the next line, then a
        # paragraph "Continue only if you started this login in Codex. …".
        lines = [ANSI.sub("", line).strip() for line in text.splitlines()]
        named = next((i for i, line in enumerate(lines) if "one-time code" in line), None)
        if named is None:
            return None
        link = next((found[0] for line in lines[:named] if (found := LINK.search(line))), None)
        code = next((line for line in lines[named + 1 :] if line), "")
        if link is None or not CODE.fullmatch(code):
            return None
        expires = EXPIRES.search(lines[named])
        after = lines[lines.index(code, named + 1) + 1 :]
        while after and not after[0]:
            after.pop(0)
        paragraph = " ".join(after[: after.index("")] if "" in after else after)
        warned = paragraph.startswith(WARNING)  # not an error printed at the end instead
        return base.LoginPrompt(
            link, code, expires[1] if expires else "", (paragraph,) if warned else ()
        )

    def login_status(self, env: dict[str, str]) -> base.LoginStatus:
        # Codex's TUI and its status ignore OPENAI_API_KEY; LADO hands it to the agents
        # (_settle_login), so it is their login whatever Codex's file holds.
        if env.get(KEY) and not env.get(TOKEN):
            return base.LoginStatus(base.YES, API_KEY, variable=KEY, choice="usage")
        found = self._status(env, FILE_STORE)
        if found.state == base.NO and _user_store(env) in KEYRING_STORES:
            # The user's own Codex may keep its login in the keyring, under a key of its
            # home's path, which no agent's home reaches.
            if self._status(env, []).state == base.YES:
                return base.LoginStatus(base.NO, keyring=True)
        return found

    def _status(self, env: dict[str, str], store: list[str]) -> base.LoginStatus:
        # `codex login status` (0.162.0) reads CODEX_ACCESS_TOKEN, then CODEX_HOME/auth.json
        # (~/.codex without it) or the keyring as `store` says, and prints, on stderr after
        # warnings of its own, `Not logged in` (exit 1) or `Logged in using <how>`, for a
        # key with ` - ` and the key masked: nothing after ` - ` is kept. The ways it
        # names are read in its source (cli/src/login.rs, run_login_status).
        found = base.run_status([self.command, "login", "status", *store], env)
        if isinstance(found, str):
            return base.LoginStatus(base.UNKNOWN, problem=found)
        lines = [line.strip() for line in f"{found.stdout}\n{found.stderr}".splitlines()]
        home = _codex_home(env)
        for line in lines:
            if line == "Not logged in":
                return base.LoginStatus(base.NO)
            if line.startswith(USING):
                how = line[len(USING) :].split(" - ", 1)[0].strip()
                for article in ("an ", "a "):
                    how = how.removeprefix(article)
                method, choice = METHODS.get(how, (how, ""))
                if choice == "token" and env.get(TOKEN):
                    return base.LoginStatus(base.YES, method, variable=TOKEN, choice=choice)
                file = str(home / "auth.json")
                return base.LoginStatus(base.YES, method, file, LOGIN_FILE, choice=choice)
        last = next((line for line in reversed(lines) if line), "")
        return base.LoginStatus(
            base.UNKNOWN, problem=base.error_line("cannot read `codex login status`", last)
        )

    def render(
        self,
        agent: state.Agent,
        session: state.Session,
        spec: base.AgentSpec,
        folder: places.Handle,
        notice: str | None = None,
    ) -> "CodexBundle":
        # The agent's home is its folder, a path at its place (base.in_folder refuses a plain
        # path); the place's real path of it, its trust key and its repository's folders are
        # read here, as only this machine is a place yet.
        home = Path(base.in_folder(folder, "config.toml")).parent
        cwd = Path(agent.cwd)
        git = spec.git
        warnings: list[str] = []
        own = _own_environ(spec)
        user, user_path = _user_config(own, warnings)
        dropped: list[str] = []
        config = {}
        for key in CARRIED:
            if key in user and (value := _keep(user[key], key, dropped)) is not None:
                config[key] = value
        config.update(
            developer_instructions=spec.prompt,
            check_for_update_on_startup=False,
            # Codex's own subagents: an agent that starts them talks to nobody, and one that
            # waits for them (`wait_agent`, "Waiting for agents") never ends its turn, so
            # LADO never delivers its messages (LAD-167). `multi_agent` switches the first
            # version off; newer models turn the second on through their metadata, over
            # `multi_agent_v2`, and only `agents.enabled` wins over the model. Codex checks
            # `multi_agent_v2` before it, so that stays off too. Its shell
            # snapshot writes the agent's whole environment, a kit's MCP secrets too, into
            # shell_snapshots/ of its home: no such value may go on disk (lado.mcp_exec).
            # Its goals (`update_goal`, on by default in 0.162): an agent gets its task as
            # messages, and local models loop on the tool.
            # Its plugins: Codex clones OpenAI's catalogue (about 100 MB) into each new home
            # at the start; the user's installed plugins live in the user's home anyway.
            features={
                "multi_agent": False,
                "multi_agent_v2": False,
                "shell_snapshot": False,
                "goals": False,
                "plugins": False,
            },
            agents={"enabled": False},
            analytics={"enabled": False},
            feedback={"enabled": False},
            # Its login stays in the file every agent and the user's own Codex share
            # (_settle_login): in the keyring it would be under a key of this home's path.
            cli_auth_credentials_store=STORE,
        )
        if spec.read_only:
            config["features"]["worktrees"] = False
            warnings.append(
                f"Codex CLI gives a model it has metadata for (OpenAI's) an apply_patch tool "
                f"that LADO cannot take away from read-only agent {agent.name}; its shell "
                "stays too, and LADO reports any change of the repository"
            )
        # The user's entry for the folder as it is (untrusted too), else LADO trusts the
        # repository's main root, which covers a worker's worktree: no question at the start.
        trust = _trust_entry(user.get("projects"), cwd, git) or (
            str(gitpaths.main_root_of(git, cwd)),
            "trusted",
        )
        config["projects"] = {trust[0]: {"trust_level": trust[1]}}
        config["hooks"] = _hooks(agent, home)
        user_trust = _as_table(_as_table(user.get("hooks")).get("state"))
        for path in _repo_hook_files(cwd, home, git):
            for key, entry in user_trust.items():
                kept = _keep(entry, key, dropped) if key.startswith(f"{path}:") else None
                if isinstance(kept, dict):  # an entry of another type is no trust
                    config["hooks"]["state"][key] = kept
            # The repository's own hooks, which load in a trusted folder only, trusted as a
            # human who trusts the folder takes them; one the user disabled stays so.
            for key, digest in _hook_handlers(path) if trust[1] == "trusted" else ():
                if _as_table(config["hooks"]["state"].get(key)).get("enabled") is not False:
                    config["hooks"]["state"][key] = {"trusted_hash": digest}
        if spec.model:
            _choose_model(config, spec.model)
        env = {"CODEX_HOME": str(folder.path)}
        catalogue, server_name, warned_at = None, "", 0
        if spec.servers:  # one: its start model's (lado.model_settings.agent_servers)
            server = spec.servers[0]
            catalogue = _on_server(config, folder, server)
            server_name, warned_at = server.name, len(warnings)
            env[base.MODEL_SERVER] = server.id
            if server.key is not None:
                env[server.key_variable] = server.key
        if dropped:
            warnings.append(
                f"cannot write {', '.join(dropped)} of {user_path} into the config of Codex "
                f"agent {agent.name}: left out"
            )
        # The variables Codex's own environment has, as the agent's window gets them.
        environ = [*own, *base.agent_env_names(agent), "CODEX_HOME"]
        config["mcp_servers"] = _mcp_servers(spec.mcp, environ)
        if session.permission_mode != "bypassPermissions" and (profile := _git_profile(git)):
            config["default_permissions"] = PROFILE
            config["permissions"] = {PROFILE: profile}
        # LADO's interpreter runs its MCP servers and its hooks (base.LADO).
        run = [("mcp_servers", name, "command") for name in base.lado_servers(spec.mcp)]
        run += [("hooks", event, 0, "hooks", 0, "command") for event in EVENTS]
        files: dict[str, base.Text | base.Json | base.Toml] = {
            # The carried settings may hold credentials (model_providers): only the user
            # reads it.
            "config.toml": base.Toml(config, lado=tuple(run), mode=0o600),
            # For _settle_login, which also runs where CODEX_HOME is the agent's own.
            USER_HOME: base.Text(f"{_codex_home(own)}\n"),
        }
        # Codex loads SKILL.md folders from $CODEX_HOME/skills, links followed. It also
        # reads the user's $HOME/.agents/skills, whatever CODEX_HOME is (BACKLOG.md).
        links = {f"skills/{name}": path for name, path in spec.skills.items()}
        # Without a server, an earlier launch's list of models goes.
        cleared = ("skills",) if spec.servers else ("skills", CATALOGUE)
        # --no-daemon: else Codex starts a background app server for the home, which runs
        # the hooks with its own environment, copies the CLI into the home and outlives the
        # agent.
        argv = [self.command, "--no-daemon"]
        # In a trusted folder the repository's .codex/config.toml wins over the agent's
        # config.toml, and -m over both (Codex CLI 0.162.0, checked by hand): the model the
        # config was given goes on the command line too, so a repository's own never replaces
        # it. With none there, the agent runs on the repository's, shown from its launch.
        model, _ = _setting(config, "model")
        if isinstance(model, str) and model:
            argv += ["-m", model]
            chosen = self.session_choice(spec) or _carried(config, "model")
        elif trust[1] == "trusted" and (model := _repo_model(cwd, home)):
            chosen = state.Choice(model, state.CLI_DEFAULT, "the repository's .codex/config.toml")
        else:
            chosen = None
        if session.permission_mode == "default":
            argv += ["-a", "on-request"]
        elif session.permission_mode == "bypassPermissions":
            argv += ["--dangerously-bypass-approvals-and-sandbox"]
        if notice:
            argv.append(notice)
        # Where the sandbox's probe is due (write_launch), its flag's place: before the notice.
        probed = session.permission_mode != "bypassPermissions"
        sandbox_before = (1 if notice else 0) if probed else None
        launch = base.Launch(
            argv,
            env,
            warnings,
            model=chosen,
            effort=_carried(config, "model_reasoning_effort"),
        )
        return CodexBundle(
            launch,
            files,
            links,
            clear=cleared,
            folders=("skills",),
            catalogue=catalogue,
            server=server_name,
            warned_at=warned_at,
            sandbox_before=sandbox_before,
            agent=agent.name,
        )

    def write_launch(
        self,
        bundle: base.Bundle,
        folder: Path,
        cwd: Path,
        env: dict[str, str],
        python: str = sys.executable,
    ) -> base.Launch:
        # What only the place knows, in the order the launch has taken it: the installed
        # Codex's list of models before config.toml is written, the interpreter and the
        # hashes Codex trusts LADO's hooks by, then whether its sandbox starts. Its commands
        # run in the agent's environment `env`, which names the agent's home.
        if not isinstance(bundle, CodexBundle):
            raise TypeError(f"{self.title} writes a Codex bundle, not {type(bundle).__name__}")
        folder.mkdir(parents=True, exist_ok=True)
        files = dict(bundle.files)
        clear = bundle.clear
        toml = files["config.toml"]
        config = base.put_lado(toml.data, toml.lado, python, "config.toml")
        warnings = list(bundle.launch.warnings)
        if bundle.catalogue is not None:
            try:
                listed = {**_bundled_model(folder, env), **bundle.catalogue}
            except ValueError as error:
                config.pop("model_catalog_json", None)
                clear = (*clear, CATALOGUE)
                warnings.insert(
                    bundle.warned_at,
                    f"cannot make the list of models of a Codex agent on {bundle.server} "
                    f"({error}): its /model shows OpenAI's models, which its server does not "
                    "have",
                )
            else:
                models = json.dumps({"models": [listed]}, ensure_ascii=False)
                files[CATALOGUE] = base.Text(models)
        _trust_own_hooks(config, folder)
        files["config.toml"] = base.Toml(config, mode=toml.mode)
        launch = replace(bundle.launch, warnings=warnings)
        written = base.write(
            replace(bundle, launch=launch, files=files, clear=clear), folder, python
        )
        # Codex's sandbox where it may not start (_sandbox_error): in LADO's container the
        # agent runs without it, the container its boundary as for every other agent CLI; on
        # a host it stays, as dropping it there opens the user's home.
        if bundle.sandbox_before is None or sys.platform != "linux":
            return written
        from lado import update  # only here: the CLI's commands do not import it (cli.py)

        error = _sandbox_error(folder, cwd, env)
        if not error:
            return written
        cause = f"Codex's sandbox cannot start here ({error}): Codex agent {bundle.agent}"
        if not update.in_container():
            warnings.append(
                f"{cause} asks before each shell command; docs/install.md says how to "
                "allow it, or use bypassPermissions"
            )
            return replace(written, warnings=warnings)
        config.pop("default_permissions", None)
        config.pop("permissions", None)
        _write_config(folder, config)
        warnings.append(f"{cause} runs without it, and LADO's container is its only boundary")
        # On the command line, where it shows and wins over a carried sandbox_mode.
        argv = list(written.argv)
        at = len(argv) - bundle.sandbox_before
        argv[at:at] = ["--sandbox", "danger-full-access"]
        return replace(written, argv=argv, warnings=warnings)

    def parse_event(self, native: str, payload: str, launch: base.HookLaunch) -> base.Event | None:
        # `launch` goes unused: a failed turn's error comes by the session loop (failed_turn).
        if native not in EVENTS:
            return None
        data = json.loads(payload) if payload.strip() else {}
        neutral = EVENTS[native]
        # Every hook's input names the model the agent runs (0.162.0, its hook input
        # schemas); none names the reasoning effort.
        model = data.get("model") if isinstance(data.get("model"), str) else ""
        if native == "Interrupt":
            return base.Event(neutral, output_ignored=True, model=model)
        if native == "Stop":
            return base.Event(neutral, continued=bool(data.get("stop_hook_active")), model=model)
        if neutral in (base.WAITING, base.RESUMED):
            about = ["tool", data.get("tool_name", ""), data.get("tool_input")]
            digest = hashlib.sha256(json.dumps(about, sort_keys=True).encode()).hexdigest()
            return base.Event(neutral, key=digest[:16], model=model)
        return base.Event(neutral, data.get("prompt", ""), model=model)

    def hook_limit(self, native: str) -> float | None:
        # The timeout of LADO's handler (_handler), as Codex normalizes it.
        return _timeout(native, {"timeout": HOOK_TIMEOUTS.get(native)})

    def continue_output(self, text: str) -> str | None:
        # Blocking the stop makes Codex go on with `reason` as the next input, with no
        # UserPromptSubmit for it; the Stop that ends that turn has stop_hook_active true.
        return json.dumps({"decision": "block", "reason": text})

    def failed_turn(
        self, agent: state.Agent, keys: Callable[[], Iterable[str]]
    ) -> base.Event | None:
        # Only the journal has such a turn: a `task_complete` with an `error`. An agent on a
        # built-in model has nothing read (the human's decision of 2026-10-09 stands for it).
        if self.launched_on(agent) is None:
            return None
        home = base.config_path(agent)
        try:
            journal = _newest_journal(home)
            if journal is None:
                return None
            start = _journal_offset(home, journal)
            new = _whole_lines(journal, start)
        except OSError:  # the agent stopped meanwhile, and its home went with it
            return None
        if not new:
            return None
        error = _last_error(new)
        # Before the offset moves: an error whose keys cannot be read now is read again.
        event = None if error is None else _failed_event(error, keys())
        try:
            _keep_offset(home, journal, start + len(new))
        except OSError:  # told only once it is kept: else every pass would tell it again
            return None
        return event

    def turn_open(self, agent: state.Agent) -> bool:
        # Codex 0.162.0 runs its Stop hook before it writes the turn's `task_complete` (LAD-431).
        # Read for an agent on a built-in model too: it only delays typing. Any doubt about the
        # journal is a closed turn, so typing goes on as before.
        try:
            journal = _newest_journal(base.config_path(agent))
            if journal is None:
                return False
            with journal.open("rb") as file:
                for line in _lines_backwards(file):
                    try:
                        entry = _as_table(json.loads(line))
                    except ValueError:  # a line in writing, or no journal of Codex's
                        return False
                    kind = _as_table(entry.get("payload")).get("type")
                    if entry.get("type") == "event_msg" and kind in TURN_EVENTS:
                        return kind == "task_started"
        except OSError:  # the agent stopped meanwhile, and its home went with it
            return False
        return False

    def first_hook_blocker(self, cwd: str, env: dict[str, str]) -> base.Blocker:
        # The agent's login first: its own home has none, and the login's state is read
        # there (lado.runtime, lado.login_wait); on a server none, and nothing of an earlier
        # launch's. Then what Codex asks, read from the agent's own config.toml, which LADO
        # wrote with what it carried: it is what the agent's Codex reads.
        folder = Path(cwd)
        home = Path(env.get("CODEX_HOME") or "")
        try:
            if env.get(base.MODEL_SERVER):
                (home / "auth.json").unlink(missing_ok=True)
                notes: tuple[str, ...] = ()
            else:
                notes = tuple(_settle_login(home, env))
        except OSError as error:
            return base.Blocker(
                warning=f"cannot give the agent its {self.title} login in {home}: {error}; "
                "an agent whose model needs a login waits for one until it starts again with "
                "its folder writable"
            )
        path = home / "config.toml"
        try:
            config = _read_toml(path)
        except (OSError, ValueError) as error:
            return base.Blocker(
                warning=f"cannot tell whether {self.title} asks the human before its first "
                f"hook in {folder}: {path}: {error}",
                notes=notes,
            )
        git = gitpaths.folders(folder)
        trust = _trust_entry(config.get("projects"), folder, git)
        hooks: list[Path] = []
        if trust is None or trust[1] == "trusted":  # an untrusted folder's hooks do not load
            hooks = _unreviewed(
                folder, home, git, _as_table(_as_table(config.get("hooks")).get("state"))
            )
        review = (
            f"the repository's own hooks in {', '.join(map(str, hooks))}: in its terminal "
            'choose "Trust all and continue" or "Continue without trusting (hooks won\'t '
            'run)"; reviewing them once in your own Codex there stops the question'
        )
        if trust is None:
            reason = (
                f"{self.title} asks whether to trust {gitpaths.main_root_of(git, folder)}: in its "
                'terminal choose "Trust and continue" ("Quit" closes the agent); trusting it '
                "once in your own Codex (`codex` in that folder) stops the question"
            )
            return base.Blocker(
                reason=f"{reason}; then it asks to review {review}" if hooks else reason,
                notes=notes,
            )
        if hooks:
            return base.Blocker(reason=f"{self.title} asks to review {review}", notes=notes)
        return base.Blocker(notes=notes)


def _write_config(home: Path, config: dict) -> None:
    """`config` written as the agent's config.toml in `home`, as its launch writes it."""
    file = base.Toml(config, mode=0o600)
    base.write(base.Bundle(base.Launch([]), files={"config.toml": file}), home)


def _settle_login(home: Path, env: Mapping[str, str]) -> list[str]:
    """Make the agent's auth.json its login: with OPENAI_API_KEY (and no
    CODEX_ACCESS_TOKEN, which Codex reads itself and prefers) a file of its own with that
    key, as `codex login --with-api-key` writes it (Codex's TUI does not read the
    variable); else a link to the user's auth.json, also before it exists, which every
    agent and the user's own Codex share. Codex writes that file in place, so a refresh in
    one reaches all (0.162.0, checked by hand on a ChatGPT login: three agents refreshing at
    once). The notes of what LADO wrote; OSError when it cannot."""
    auth = home / "auth.json"
    key = env.get(KEY)
    if key and not env.get(TOKEN):
        if auth.is_symlink():
            auth.unlink()  # never write through the link into the user's file
        fd = os.open(auth, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)  # the mode above is only for a new file
        with os.fdopen(fd, "w") as file:
            json.dump({"auth_mode": "apikey", KEY: key}, file)
        return [f"LADO wrote the API key of {KEY} into {auth}"]
    target = _user_codex_home(home, env) / "auth.json"
    if auth.is_symlink() and os.readlink(auth) == str(target):
        return []
    beside = home / ".auth.json.lado"
    beside.unlink(missing_ok=True)
    beside.symlink_to(target)
    os.replace(beside, auth)  # a key file or another link, replaced at once
    return [f"LADO linked {auth} to {target}"]


def _user_codex_home(home: Path, env: Mapping[str, str]) -> Path:
    """The user's Codex home as the launch wrote it into the agent's `home`; without
    that file (an agent of an older LADO), the default one of `env`'s HOME."""
    try:
        written = (home / USER_HOME).read_text().strip()
    except FileNotFoundError:
        written = ""
    return Path(written) if written else Path(env.get("HOME") or Path.home()) / ".codex"


def _own_environ(spec: base.AgentSpec) -> Mapping[str, str]:
    """The environment Codex's config is written from: the agent's (AgentSpec.environ), else
    the launching process's; in `lado server`, acting for a session (lado.agent_env.acting),
    the agent's alone, never the server's own."""
    return spec.environ if spec.environ or agent_env.acting() else os.environ


def _codex_home(environ) -> Path:
    """The user's own Codex home: CODEX_HOME of the agent's environment, else ~/.codex."""
    if environ.get("CODEX_HOME"):
        return Path(environ["CODEX_HOME"])
    return Path(environ.get("HOME") or Path.home()) / ".codex"


def _user_config(environ, warnings: list[str]) -> tuple[dict, Path]:
    """The user's own Codex config (in _codex_home) and its path; {} when there is none,
    or with a warning when it cannot be read."""
    path = _codex_home(environ) / "config.toml"
    try:
        return _read_toml(path), path
    except (OSError, ValueError) as error:
        warnings.append(
            f"cannot read {path}: {error}; nothing of it is carried into the Codex agents' config"
        )
        return {}, path


def _newest_journal(home: Path) -> Path | None:
    """The session journal Codex writes now in the agent's `home`; None before its first."""
    found = [
        (path.stat().st_mtime_ns, path.name, path)
        for path in (home / "sessions").glob("**/rollout-*.jsonl")
    ]
    return max(found)[2] if found else None


def _journal_offset(home: Path, journal: Path) -> int:
    """How far failed_turn read `journal`: 0 for a journal it has not read."""
    try:
        read = json.loads((home / JOURNAL_OFFSET).read_text())
    except (OSError, ValueError):
        return 0
    return _as_table(read).get("offset", 0) if _as_table(read).get("file") == journal.name else 0


def _keep_offset(home: Path, journal: Path, offset: int) -> None:
    beside = home / f"{JOURNAL_OFFSET}.lado"
    beside.write_text(json.dumps({"file": journal.name, "offset": offset}))
    os.replace(beside, home / JOURNAL_OFFSET)


def _whole_lines(journal: Path, start: int) -> bytes:
    """What `journal` holds after `start`, as whole lines: a line in writing waits for the next
    pass. A journal that did not grow costs one stat."""
    if journal.stat().st_size <= start:
        return b""
    with journal.open("rb") as file:
        file.seek(start)
        new = file.read()
    return new[: new.rfind(b"\n") + 1]


def _lines_backwards(file: BinaryIO) -> Iterator[bytes]:
    """The lines of `file`, last first, read JOURNAL_CHUNK bytes at a time from its end: a line
    cut by a read is whole once the read before it comes. Empty lines are passed over; a last
    line with no newline yet (in writing) comes as it is."""
    end = file.seek(0, os.SEEK_END)
    rest = b""  # the start of a line whose beginning lies further back
    while end:
        start = max(0, end - JOURNAL_CHUNK)
        file.seek(start)
        lines = (file.read(end - start) + rest).split(b"\n")
        rest = lines.pop(0) if start else b""
        yield from (line for line in reversed(lines) if line)
        end = start


def _last_error(lines: bytes) -> dict | None:
    """The error of the last failed turn in `lines` of a journal; None for none, and for one a
    later turn follows: the human's next turn has begun, and the agent is busy with it."""
    error = None
    for line in lines.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if _as_table(entry).get("type") != "event_msg":
            continue
        payload = _as_table(entry.get("payload"))
        if payload.get("type") == "task_started":
            error = None
        elif payload.get("type") == "task_complete" and payload.get("error"):
            error = _as_table(payload["error"])
    return error


def _body(text: str) -> dict:
    """The JSON object `text` is; {} for any other text."""
    try:
        return _as_table(json.loads(text))
    except ValueError:
        return {}


def _server_words(text: str) -> str:
    """What a server said in `text`, a body as it came: its message in OpenAI's shape, or in
    cloud.ru's, else `text`."""
    body = _body(text)
    inner = body.get("error")
    said = _as_table(inner).get("message") or inner or body.get("message")
    return said if isinstance(said, str) else text


def _failed_event(error: dict, keys: Iterable[str]) -> base.Event:
    """The turn's end for `error` of a journal, with no key and no address. How Codex reports a
    server's answer, by its `codex_error_info`: most statuses as `http_connection_failed` with
    the server's text in `message`, one after its repeats with the status alone, a 500 and a model
    at capacity in Codex's own words. A 400 comes at once as `other` with the body as `message`
    and no address, and no status: `other` is more than a 400, so only a JSON object is read as
    one. Any other `other` keeps LADO's words before the colon, which `lado stats` takes for the
    error's kind. Every 5xx passes by itself."""
    message = base.without_keys(str(error.get("message") or ""), keys)
    info = error.get("codex_error_info")
    body = _body(message) if info == "other" else {}
    text = message.strip() if body else ADDRESS.split(message, maxsplit=1)[0].strip()
    status, said = None, text
    failed = _as_table(_as_table(info).get("http_connection_failed")).get("http_status_code")
    gave_up = _as_table(_as_table(info).get("response_too_many_failed_attempts")).get(
        "http_status_code"
    )
    if base.is_refusal(failed):
        found = UNEXPECTED.fullmatch(text)
        status, said = failed, _server_words(found[1] or "") if found else text
    elif base.is_refusal(gave_up):
        status, said = gave_up, ""
    elif body:
        status, said = 400, _server_words(text)
    if line := base.context_line(text):
        return base.Event(base.TURN_END, error=line, details=said, output_ignored=True)
    if status is not None:
        line = base.refusal_line(status, said)
        return base.Event(base.TURN_END, error=line, details=said, output_ignored=True)
    if info == "other":
        line = base.error_line(NO_WORDS, text)
    else:
        line = base.error_line((text.splitlines() or [NO_WORDS])[0])
    return base.Event(
        base.TURN_END,
        error=line,
        details=text,
        transient=info in TEMPORARY or _server_failed(failed) or _server_failed(gave_up),
        output_ignored=True,
    )


def _server_failed(status: object) -> bool:
    return isinstance(status, int) and 500 <= status < 600


def _slugs(text: str) -> list[str] | None:
    """The models' slugs of a Codex catalogue (`{"models": [{"slug": ...}, ...]}`); None for
    text that is not one."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        return None
    models = [m.get("slug") for m in data["models"] if isinstance(m, dict)]
    return [m for m in models if isinstance(m, str) and m]


def _model_provider(config: dict) -> str:
    """The model provider Codex runs with `config`: the chosen profile's, else the top
    level's, else OpenAI's."""
    return str(_setting(config, "model_provider")[0] or "openai")


def _setting(config: dict, key: str) -> tuple[object, str | None]:
    """The value of `key` Codex runs with `config`: the chosen profile's (`profile`), else
    the top level's; with the profile's name when it came from the profile."""
    chosen = config.get("profile")
    profile = (
        _as_table(_as_table(config.get("profiles")).get(chosen)) if isinstance(chosen, str) else {}
    )
    if profile.get(key):
        return profile[key], chosen
    return config.get(key), None


def _chosen_profile(config: dict) -> dict:
    """The table of the profile `config` chooses, to change; a new one, unused, for none."""
    chosen = config.get("profile")
    profiles = config.get("profiles")
    if isinstance(chosen, str) and isinstance(profiles, dict):
        if isinstance(profiles.get(chosen), dict):
            return profiles[chosen]
    return {}


def _choose_model(config: dict, model: str) -> None:
    """Make `model` the one Codex runs with the agent's `config`: at the top level and in
    the chosen profile, whose value wins over the top level's (_setting)."""
    config["model"] = model
    _chosen_profile(config)["model"] = model


def _on_server(config: dict, folder: places.Handle, server: base.ServerEntry) -> dict:
    """Put the agent's `config` on `server`, over what was carried: the server as a provider, its
    one model, what a server may refuse switched off, and its list of models in the agent's
    `folder`; the server's part of that list's one entry (_bundled_model gives the rest, at
    the place). The key stays out: Codex reads the variable `env_key` names, and with no
    `env_key` it sends no Authorization, also with OPENAI_API_KEY set and a key in
    auth.json."""
    model, _ = server.models[0]
    name = f"{base.SERVER_PROVIDER}{server.id}"
    entry = {"name": f"LADO · {server.name}", "base_url": server.base_url, "wire_api": "responses"}
    if server.key_variable:
        entry["env_key"] = server.key_variable
    config["model_providers"] = {**_as_table(config.get("model_providers")), name: entry}
    profile = _chosen_profile(config)
    for key in SERVER_SETTINGS:
        config.pop(key, None)
        profile.pop(key, None)
    config["model_provider"] = profile["model_provider"] = name
    _choose_model(config, model)
    config["web_search"] = "disabled"
    limit = server.limits.get(model)
    if limit is not None:
        # Past the limit the next turn starts with a compaction, an ordinary request. Codex has
        # no key for its output, so nothing caps it: the room is only left free.
        config["model_context_window"] = limit.context
        config["model_auto_compact_token_limit"] = limit.context - limit.output_room()
    # Dropped at the place when the installed Codex gives no entry to build on (write_launch).
    config["model_catalog_json"] = base.in_folder(folder, CATALOGUE)
    context = limit.context if limit is not None else None
    return {
        **PLAIN_MODEL,
        "slug": model,
        "display_name": server.models[0][1],
        "description": f"On {server.name}",
        "context_window": context,
        "max_context_window": context,
    }


def _bundled_model(home: Path, environ: Mapping[str, str]) -> dict:
    """The entry of Codex's catalogue an agent's one model on a server is built on (the list
    replaces Codex's whole one and needs every field): the last entry of the installed binary's
    own that has no `tool_mode`, so that its format is that binary's; asked in the agent's
    `home` with its `environ`. ValueError with why there is none."""
    argv = [CodexProvider.command, "debug", "models", "--bundled"]
    data = json.loads(base.run_list(argv, {**environ, "CODEX_HOME": str(home)}))
    listed = _as_table(data).get("models")
    listed = listed if isinstance(listed, list) else []
    plain = [m for m in listed if isinstance(m, dict) and "slug" in m and not m.get("tool_mode")]
    if not plain:
        raise ValueError(f"`{' '.join(argv)}` printed no model LADO can use")
    return plain[-1]


def _carried(config: dict, key: str) -> state.Choice | None:
    """The model or effort (`key`) of the carried `config`, as the user's Codex config chose
    it; None when it names none."""
    value, profile = _setting(config, key)
    if not isinstance(value, str) or not value:
        return None
    return state.Choice(value, state.CLI_CONFIG, f"profile {profile}" if profile else None)


def _as_table(value) -> dict:
    """`value` when it is a TOML table, else an empty one: a value of another type where
    Codex has a table (a hand-edited config) is read as none, never a crash."""
    return value if isinstance(value, dict) else {}


def _user_store(env) -> str:
    """Where the user's own Codex keeps its login (cli_auth_credentials_store)."""
    config, _ = _user_config(env, [])
    return str(config.get("cli_auth_credentials_store") or STORE)


def _read_toml(path: Path) -> dict:
    """A TOML file's table; {} when there is no file."""
    try:
        text = path.read_text()
    except FileNotFoundError:
        return {}
    return tomllib.loads(text)


# A folder's trust (Codex 0.162.0, checked by hand; the order read in its source,
# config/src/loader/mod.rs): Codex looks up the folder it runs in, its project root (the
# nearest folder up with a .git), then its repository's main root (a linked worktree's main
# repo), each by its real path, then as spelled; the first entry with a trust level decides,
# trusted or untrusted. An entry above the git root covers nothing. With none, Codex asks:
# so LADO writes one for the main root when the user's config has none (render).
# The agent's Codex uses the default project_root_markers (.git): the user's are not
# carried.
def _trust_keys(cwd: Path, git: base.GitFolders | None) -> list[str]:
    folders = [cwd, _project_root(cwd)]
    if git and git.common_dir:
        folders.append(gitpaths.main_root_of(git, cwd))
    keys: list[str] = []
    for folder in folders:
        for spelling in (str(folder.resolve()), str(folder)):
            if spelling not in keys:
                keys.append(spelling)
    return keys


def _project_root(cwd: Path) -> Path:
    for folder in (cwd.resolve(), *cwd.resolve().parents):
        git = folder / ".git"
        if git.is_file() or (git / "HEAD").exists():
            return folder
    return cwd.resolve()


def _trust_entry(projects, cwd: Path, git: base.GitFolders | None) -> tuple[str, str] | None:
    """The projects entry Codex goes by in `cwd`, whose git folders are `git`: its key and
    trust level."""
    if not isinstance(projects, dict):
        return None
    for key in _trust_keys(cwd, git):
        entry = projects.get(key)
        if isinstance(entry, dict) and isinstance(entry.get("trust_level"), str):
            return key, entry["trust_level"]
    return None


# The repository's own hooks (read in Codex's source, config/src/loader/mod.rs): from each
# folder from the project root down to the agent's folder that has a .codex folder (not the
# Codex home), its hooks.json and the [hooks] of its config.toml, only in a trusted folder.
# In a linked worktree they are the main checkout's, read from there, so the trust the user
# gave them in the main checkout holds; LADO trusts the rest by their hashes in the agent's
# config (render). Plugins' hooks come from plugins installed in the Codex home,
# which is new for each agent, with plugins off: none.
def _repo_hook_files(cwd: Path, home: Path, git: base.GitFolders | None) -> list[Path]:
    top = git.top if git else None
    checkout = Path(top).resolve() if top else None
    main = gitpaths.main_root_of(git, cwd)
    files = []
    for folder in _codex_folders(cwd, home):
        dot = folder / ".codex"
        if checkout and checkout != main and folder.is_relative_to(checkout):
            dot = main / folder.relative_to(checkout) / ".codex"
        files += [dot / "hooks.json", dot / "config.toml"]
    return files


def _codex_folders(cwd: Path, home: Path) -> list[Path]:
    """The folders from the project root down to `cwd` that have a .codex folder, the Codex
    home `home` not counted, the root first."""
    cwd, root, home = cwd.resolve(), _project_root(cwd), home.resolve()
    folders = [f for f in (cwd, *cwd.parents) if f == root or root in f.parents]
    return [
        f for f in reversed(folders) if (f / ".codex").is_dir() and (f / ".codex").resolve() != home
    ]


# The repository's model (Codex CLI 0.162.0, checked by hand): the `model` of the nearest
# .codex/config.toml from the agent's folder up to the project root that names one, in a
# linked worktree the worktree's own file (unlike its hooks); a project's profiles are
# ignored. A file Codex cannot read names none: Codex warns about it itself.
def _repo_model(cwd: Path, home: Path) -> str | None:
    for folder in reversed(_codex_folders(cwd, home)):
        try:
            model = _read_toml(folder / ".codex" / "config.toml").get("model")
        except (OSError, ValueError):
            continue
        if isinstance(model, str) and model:
            return model
    return None


def _hook_handlers(path: Path) -> list[tuple[str, str]]:
    """The trust key and hash of each hook Codex loads from `path`; none from a file it
    cannot read (Codex warns and skips it too)."""
    try:
        if path.suffix == ".json":
            events = json.loads(path.read_text()).get("hooks") or {}
        else:
            events = _read_toml(path).get("hooks") or {}
    except (OSError, ValueError, AttributeError):
        return []
    handlers = []
    for event, groups in events.items() if isinstance(events, dict) else ():
        if event not in LABELS or not isinstance(groups, list):
            continue
        for g, group in enumerate(groups):
            listed = (group.get("hooks") or []) if isinstance(group, dict) else []
            for h, handler in enumerate(listed):
                if isinstance(handler, dict) and handler.get("type") in ("command", "mcp_tool"):
                    key = f"{path}:{LABELS[event]}:{g}:{h}"
                    handlers.append((key, hook_hash(event, group, handler)))
    return handlers


def _unreviewed(cwd: Path, home: Path, git: base.GitFolders | None, trusted: dict) -> list[Path]:
    """The repository's hook files with a hook Codex will ask the human to review."""
    files = []
    for path in _repo_hook_files(cwd, home, git):
        for key, digest in _hook_handlers(path):
            entry = _as_table(trusted.get(key))
            if entry.get("enabled") is not False and entry.get("trusted_hash") != digest:
                files.append(path)
                break
    return files


def _timeout(event: str, handler: dict) -> int:
    """The seconds Codex gives a hook's handler, as it normalizes its `timeout` (read in its
    source with hook_hash's): the one rule for the hash and for CodexProvider.hook_limit."""
    timeout = handler.get("timeout")
    if event in SHORT:
        return min(max(1 if timeout is None else timeout, 1), 3)
    return max(600 if timeout is None else timeout, 1)


def _handler(agent: state.Agent, event: str) -> dict:
    """LADO's hook handler of `event`."""
    handler: dict = {"type": "command", "command": base.hook_command(agent, event, base.LADO)}
    if event in HOOK_TIMEOUTS:
        handler["timeout"] = HOOK_TIMEOUTS[event]
    return handler


def hook_hash(event: str, group: dict, handler: dict) -> str:
    """The hash Codex trusts a hook by (trusted_hash; its hook_hash and version_for_toml,
    read in its source, hooks/src/engine/discovery.rs and config/src/fingerprint.rs, and
    checked against hashes Codex 0.162.0 wrote): SHA-256 of the compact, key-sorted JSON of
    the event's label, the group's matcher and the handler as Codex normalizes it."""
    timeout = _timeout(event, handler)
    if handler.get("type") == "mcp_tool":
        normalized = {
            "type": "mcp_tool",
            "server": handler.get("server"),
            "tool": handler.get("tool"),
            "input": handler.get("input") or {},
            "timeout": timeout,
        }
    else:
        normalized = {
            "type": "command",
            "command": handler.get("command"),
            "timeout": timeout,
            "async": bool(handler.get("async", False)),
        }
        limit = handler.get("additionalContextLimit")
        if event in CONTEXT_EVENTS and limit is not None and limit != DEFAULT_CONTEXT_LIMIT:
            normalized["additionalContextLimit"] = limit
    if handler.get("statusMessage") is not None:
        normalized["statusMessage"] = handler["statusMessage"]
    identity = {"event_name": LABELS[event], "hooks": [normalized]}
    if event not in UNMATCHED and group.get("matcher") is not None:
        identity["matcher"] = group["matcher"]
    text = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def _hooks(agent: state.Agent, home: Path) -> dict:
    """LADO's hooks, trusted: Codex asks the human to review a hook whose trusted_hash is
    not its own, keyed by the real path of the config file that holds it. Their commands
    name LADO's interpreter by base.LADO: _trust_own_hooks hashes them again once it is in."""
    hooks: dict = {"state": {}}
    for event in EVENTS:
        hooks[event] = [{"hooks": [_handler(agent, event)]}]
        hooks["state"][_own_hook_key(home, event)] = {}
    _trust_own_hooks({"hooks": hooks}, home)
    return hooks


def _own_hook_key(home: Path, event: str) -> str:
    """The trust key of LADO's hook of `event` in the agent's `home`."""
    return f"{Path(os.path.realpath(home)) / 'config.toml'}:{LABELS[event]}:0:0"


def _trust_own_hooks(config: dict, home: Path) -> None:
    """Make the trusted_hash of each of LADO's hooks in `config`, the agent's in `home`, the
    hash of its command as written, in place: the TOML keeps its order."""
    hooks = _as_table(config.get("hooks"))
    for event in EVENTS:
        if event in hooks:
            group = hooks[event][0]
            digest = hook_hash(event, group, group["hooks"][0])
            hooks["state"][_own_hook_key(home, event)] = {"trusted_hash": digest}


def _mcp_servers(servers: dict[str, base.McpServer], environ: list[str]) -> dict:
    # Codex starts a stdio server with a few of its variables (HOME, PATH, USER, SHELL,
    # TERM, TMPDIR, ...), the literals of `env` and the variables `env_vars` names (checked
    # by hand). The other CLIs give a server their whole environment, the agent's, so each
    # server names all of the agent's variables (`environ`): a kit's server that reads one
    # itself works here too, and so do `lado mcp` (TMUX_TMPDIR) and lado.mcp_exec. Names
    # only: no value goes into this file.
    config = {}
    for name, server in servers.items():
        names = list(dict.fromkeys([*environ, *server.env_vars]))
        config[name] = {
            "command": server.command[0],
            "args": server.command[1:],
            "env": server.env,
            "env_vars": names,
        }
    if "lado" in config:
        # The first turn waits for a required server, so LADO's tools are there; one that
        # fails makes Codex exit. Each MCP call asks for approval unless the server's tools
        # are approved; a kit's servers ask as Codex's own would.
        config["lado"].update(required=True, default_tools_approval_mode="approve")
        config["lado"]["tool_timeout_sec"] = base.TOOL_TIMEOUT  # each call's bound (0.162, by hand)
    return config


# On Linux, Codex's sandbox (workspace-write, and LADO's profile over `:workspace`) runs
# commands only through bubblewrap, which needs an unprivileged user namespace. Docker's
# default seccomp profile refuses one in a container whatever the kernel allows, and the way
# without bubblewrap (feature `use_legacy_landlock`) refuses in 0.162 ("filesystem-restricted
# execution requires bubblewrap"): every shell command then asks "retry without sandbox?"
# (LAD-151, checked by hand in LADO's container). Codex itself answers whether its sandbox
# starts, so the probe asks it, in the agent's home, folder and environment.
SANDBOX_TIMEOUT = 10
SANDBOX_PROBE = ("sandbox", "--", "true")


def _sandbox_error(home: Path, cwd: Path, environ: Mapping[str, str]) -> str | None:
    """None when `codex sandbox -- true` runs in the agent's home; else why not, in one line:
    the first line of Codex's error (its own `WARNING:` lines skipped)."""
    probe = f"`codex {' '.join(SANDBOX_PROBE)}`"
    try:
        done = subprocess.run(
            ["codex", *SANDBOX_PROBE],
            cwd=cwd,
            env={**environ, "CODEX_HOME": str(home)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=SANDBOX_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return f"{probe} did not end in {SANDBOX_TIMEOUT:g} s"
    except OSError as e:
        return f"cannot run `codex sandbox`: {e.strerror or e}"
    if done.returncode == 0:
        return None
    lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
    errors = [line for line in lines if not line.startswith("WARNING:")]
    return (errors or lines or [f"{probe} exited {done.returncode}"])[0]


# Codex's sandbox (workspace-write) keeps .git under the folder it runs in and a worktree's
# git folder read-only, so a worker cannot commit; writable_roots does not lift it. A
# permission profile can: an explicit rule for the git folders wins (checked by hand: a
# commit in a LADO worktree and in the main checkout). Git's hooks and config stay
# read-only, as git runs them outside the sandbox. Reading is not restricted (checked), so
# AgentSpec.read needs nothing. Hooks run outside the sandbox (Codex's review dialog says
# so) and MCP servers are not sandboxed: both write LADO_HOME.
def _git_profile(git: base.GitFolders | None) -> dict | None:
    if not git or not git.common_dir or not git.git_dir:
        return None
    common_dir, git_dir = Path(git.common_dir).resolve(), Path(git.git_dir).resolve()
    filesystem = {str(common_dir): "write", str(git_dir): "write"}
    filesystem.update({str(common_dir / "hooks"): "read", str(common_dir / "config"): "read"})
    return {"extends": ":workspace", "filesystem": filesystem}


def _keep(value, key: str, dropped: list[str]):
    """`value` without what toml_text cannot write, each such key added to `dropped`;
    None when nothing is left of it."""
    if isinstance(value, dict):
        kept = {}
        for k, v in value.items():
            if (inner := _keep(v, f"{key}.{k}", dropped)) is not None:
                kept[k] = inner
        return kept or None
    try:
        value_text(value, key)
    except Unwritable:
        dropped.append(key)
        return None
    return value
