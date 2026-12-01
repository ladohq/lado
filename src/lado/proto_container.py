"""PROTOTYPE (LAD-339, never merged): an agent's CLI in a plain Docker container.

On when LADO_HOME/proto-container.json exists (prototype/run.sh writes it):

    {"image": "..." | null, "api": "unix" | "tcp:<host>:<port>", "agents": "all" | [names],
     "mounts": [host folders mounted at the same path], "docker": "docker",
     "agent_home": "<folder>"}

With "image" null the agent runs on the host as before, but its hooks and `lado mcp` reach
LADO through the Agent API's socket, without LADO_HOME and with HOME `agent_home`, an empty
folder of its own (what the client half writes there is what it would lose in a container).

The agent's window then runs `docker run` instead of its CLI, with:
- the Agent API's socket at /run/lado/agent-api.sock (or a TCP address), LADO_AGENT_API;
- the session's repository, the agent's folder and config folder, and `mounts`, each at the
  same path as on the host (the CLI's config names host paths);
- the agent's identity and token, its git variables and FAKE_AGENT_*, by name (`-e NAME`
  takes the value from docker's own environment, the agent's: no token on a command line);
- no LADO_HOME, no LADO_TMUX_SOCKET, no host PATH, HOME or TMPDIR;
- LADO_PROTO_HOST_PYTHON: the host's interpreter path, which the image's entry links to its
  own Python (the fake agent's config names host interpreter paths), and the host's uid and
  gid, which the entry drops to.
"""

import json
import os
import re
import sys

from lado import state

CONFIG = "proto-container.json"
SOCKET_IN_CONTAINER = "/run/lado/agent-api.sock"
LABEL = "lado-proto=lad-339"
# What the agent's container gets of its environment, by name or prefix.
PASSED = ("LADO_SESSION", "LADO_AGENT", "LADO_INSTANCE", "LADO_AGENT_TOKEN", "TERM", "LANG")
PASSED_PREFIXES = ("FAKE_AGENT_", "GIT_CONFIG_", "GIT_AUTHOR_", "GIT_COMMITTER_", "LC_")
# What a container agent's `lado mcp` must not get from its CLI's config.
DROPPED = ("LADO_HOME", "LADO_TMUX_SOCKET")


def config() -> dict | None:
    try:
        return json.loads((state.home() / CONFIG).read_text())
    except (OSError, ValueError):
        return None


def applies(agent: state.Agent) -> bool:
    found = config()
    if found is None:
        return False
    agents = found.get("agents", "all")
    return agents == "all" or agent.name in agents


def api_address(found: dict) -> str:
    api = found.get("api", "unix")
    return f"unix:{SOCKET_IN_CONTAINER}" if api == "unix" else api


def container_name(agent: state.Agent) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", f"lado-proto-{agent.session}-{agent.name}")


def launch(
    agent: state.Agent, env: dict[str, str], argv: list[str]
) -> tuple[dict[str, str], list[str]]:
    """The environment and argv of the agent's window: on the host through the socket, or
    `docker run`."""
    from lado import agent_api_server

    found = config()
    assert found is not None
    if found.get("image"):
        return env, wrap(agent, env, argv)
    env = {k: v for k, v in env.items() if k not in DROPPED}
    env["HOME"] = found["agent_home"]  # no LADO_HOME: the default one is ~/.lado of this HOME
    # Never the default socket: a tmux call of the client half would reach the human's LADO.
    env["LADO_TMUX_SOCKET"] = "lado-proto-no-tmux"
    env["LADO_AGENT_API"] = f"unix:{agent_api_server.socket_path()}"
    return env, argv


def wrap(agent: state.Agent, env: dict[str, str], argv: list[str]) -> list[str]:
    """`argv` of the agent's CLI as a `docker run` in the agent's window."""
    from lado import agent_api_server, providers

    found = config()
    assert found is not None
    session = state.get_session(agent.session)
    folders = {agent.cwd, session.repo, str(providers.base.config_dir(agent))}
    folders.update(found.get("mounts", []))
    # One mount per folder that is not inside another one mounted.
    kept = sorted(f for f in folders if not any(f != o and f.startswith(o + "/") for o in folders))
    docker = [found.get("docker", "docker"), "run", "--rm", "-i", "-t", "--init"]
    docker += ["--name", container_name(agent), "--label", LABEL]
    docker += ["--add-host", "host.docker.internal:host-gateway"]
    if found.get("api", "unix") == "unix":
        docker += ["-v", f"{agent_api_server.socket_path()}:{SOCKET_IN_CONTAINER}"]
    for folder in kept:
        docker += ["-v", f"{folder}:{folder}"]
    docker += ["-w", agent.cwd]
    names = sorted(n for n in env if n in PASSED or n.startswith(PASSED_PREFIXES))
    for name in names:
        docker += ["-e", name]
    docker += ["-e", f"LADO_AGENT_API={api_address(found)}"]
    docker += ["-e", f"LADO_PROTO_HOST_PYTHON={sys.executable}"]
    docker += ["-e", f"LADO_PROTO_UID={os.getuid()}", "-e", f"LADO_PROTO_GID={os.getgid()}"]
    return [*docker, found["image"], *argv]
