"""What an agent's launch set in its environment, for the processes that must not hand it
on: an agent a supervisor starts (lado.agent_env), the git LADO runs, and a `lado server`
an agent's hook starts (lado.server_start). The standard library only: an agent's hook
imports it.

A launch names what it set on top of its layers in LAUNCH_VARS (lado.runtime._launch_env);
`without_launch` removes those. The agent CLI's own variables in its children, and LADO's
identity of the calling agent and the label of `lado update`'s commands (STARTED_BY), are
`without_agent_vars`'s. Of what a launch set, LADO's
settings (SERVER_SETTINGS) are no agent's own: a server started from an agent's process
keeps them.
"""

from collections.abc import Mapping

LAUNCH_VARS = "LADO_LAUNCH_VARS"  # the names a launch set on top of the layers, comma-separated
# The layers' own GIT_CONFIG_COUNT under LADO's git entries ("" for none): without_launch
# gives it back.
GIT_CONFIG_BASE = "LADO_GIT_CONFIG_BASE"

# LADO's settings an agent's launch sets (lado.providers.base.agent_env), which say which
# LADO it is: its home, its tmux server, the Agent API's mode, its workspace and its outside
# folder. The rest it sets is the agent's own: its session, name, token, the Agent API's
# address and its queue.
SERVER_SETTINGS = ("LADO_HOME", "LADO_TMUX_SOCKET", "LADO_AGENT_API", "LADO_REPOS", "LADO_ENV_DIR")

# Who started the LADO command a server starts for (lado.server_start.started_by): `lado
# update` sets it for its own commands. Theirs only: no process they start takes it.
STARTED_BY = "LADO_STARTED_BY"

# Set by Claude Code in its child processes. A `claude` started with them believes it is
# nested inside another Claude Code session, so the LADO tmux server must not inherit them.
# LADO's own identity of the calling agent goes too: a session the supervisor's `lado mcp`
# starts (runtime.start_approved_session) must not run as that agent; and the label of
# `lado update`'s commands (STARTED_BY), which nothing they start may take as its own.
AGENT_VARS = (
    "CLAUDECODE",
    "CLAUDE_PID",
    "CLAUDE_EFFORT",
    "AI_AGENT",
    "LADO_SESSION",
    "LADO_AGENT",
    "LADO_INSTANCE",
    "LADO_AGENT_TOKEN",  # lado.agent_token.VARIABLE
    STARTED_BY,
)
AGENT_PREFIXES = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_MESSAGING_",
    "CLAUDE_CODE_SESSION_",
    "CLAUDE_CODE_CHILD_SESSION",
)


def without_launch(env: Mapping[str, str]) -> dict[str, str]:
    """`env` without what LADO and the provider set for the launch of the agent it is the
    environment of (LAUNCH_VARS): a process an agent started hands on neither that agent's
    config nor its keys to the agent it starts. `GIT_CONFIG_COUNT`, which LADO's git
    entries raised past the layers' own (lado.git_servers.variables), goes back to the
    layers' count, GIT_CONFIG_BASE ("" for none)."""
    names = {*env.get(LAUNCH_VARS, "").split(","), LAUNCH_VARS}
    found = {k: v for k, v in env.items() if k not in names}
    if GIT_CONFIG_BASE in env:
        found.pop("GIT_CONFIG_COUNT", None)
        if env[GIT_CONFIG_BASE]:
            found["GIT_CONFIG_COUNT"] = env[GIT_CONFIG_BASE]
    return found


def without_agent_vars(env: Mapping[str, str]) -> dict[str, str]:
    """`env` without the variables of the agent LADO may run in."""
    return {
        k: v for k, v in env.items() if k not in AGENT_VARS and not k.startswith(AGENT_PREFIXES)
    }
