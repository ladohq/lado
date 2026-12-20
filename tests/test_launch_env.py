"""lado.launch_env: what a launch set in an agent's environment, the one light place the
agents' processes and the server's starter both read it from."""

import subprocess
import sys

from lado import agent_env, launch_env, state, tmux
from lado.providers import base


def test_without_launch_drops_the_launch_s_names_and_gives_git_its_count_back():
    env = {
        "PATH": "/bin",
        "LADO_SESSION": "s",
        "CLAUDE_CONFIG_DIR": "/c",
        "GIT_CONFIG_COUNT": "3",
        launch_env.GIT_CONFIG_BASE: "1",
        launch_env.LAUNCH_VARS: "LADO_SESSION,CLAUDE_CONFIG_DIR",
    }
    assert launch_env.without_launch(env) == {
        "PATH": "/bin",
        "GIT_CONFIG_COUNT": "1",
        launch_env.GIT_CONFIG_BASE: "1",
    }


def test_agent_env_and_tmux_use_the_light_module():
    assert agent_env.without_launch is launch_env.without_launch
    assert agent_env.LAUNCH_VARS == launch_env.LAUNCH_VARS
    assert tmux.without_agent_vars is launch_env.without_agent_vars


def test_the_kept_settings_are_what_an_agent_s_launch_sets_but_its_identity(monkeypatch):
    """Every LADO variable a launch sets is a setting a server keeps, or the agent's own."""
    monkeypatch.setenv("LADO_AGENT_API", "server")
    monkeypatch.setenv("LADO_REPOS", "/ws")
    monkeypatch.setenv("LADO_ENV_DIR", "/env")
    state.add_session(state.Session("s", "/repo", "default", "claude", ["default"], []))
    agent = state.Agent("s", "w1", "worker", "/repo", None, None, state.IDLE, "claude")
    state.add_agent(agent)
    agent = state.get_agent("s", "w1")
    own = set(base.agent_env(agent)) - set(launch_env.SERVER_SETTINGS)
    assert own == {
        "LADO_SESSION",
        "LADO_AGENT",
        "LADO_AGENT_TOKEN",
        "LADO_AGENT_API_ADDRESS",
        "LADO_AGENT_API_QUEUE",
    }


def test_the_module_loads_no_lado_state():
    code = "import sys, lado.launch_env; print('lado.state' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
