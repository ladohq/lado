"""The integration tests' Agent API mode (`--agent-api`, tests/agent_api_mode.py): in
`server` mode the `isolated` fixture gives each test a `lado server` of its own, which a fake
agent's hooks reach; in the default mode no server runs and the hooks stay in their own
process. That the server has ended by the test's end is the fixture's leftover check: a
server still running there fails the test."""

import os
from pathlib import Path

import agent_helpers
import leftovers
import pytest

from lado import agent_client, projects, runtime, state
from lado.server import agent_socket
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"


def hook_rows(session: str) -> list[tuple[str, str]]:
    """The (agent, kind) of the hook events the server kept for `session`."""
    with state.connect() as db:
        rows = db.execute(
            "SELECT agent, kind FROM agent_requests WHERE session = ? AND kind = ?",
            (session, state.HOOK_REQUEST),
        ).fetchall()
    return [(row["agent"], row["kind"]) for row in rows]


def test_a_fake_agent_s_hooks_reach_the_test_s_server_only_in_server_mode(request, repo):
    mode = request.config.getoption("agent_api")
    user_workspace = Path.home() / "workspace"
    there = user_workspace.exists() and sorted(user_workspace.iterdir())
    runtime.start_session(str(repo), SESSION, None, "fake")
    agent_helpers.wait_for(
        lambda: state.get_agent(SESSION, "supervisor").status == state.IDLE,
        "the supervisor idle",
        SESSION,
    )
    info = server_run.running()
    if mode == agent_client.SERVER:
        assert os.environ[agent_client.MODE_VARIABLE] == agent_client.SERVER
        address = str(agent_socket.socket_path(state.home(), os.getuid()))
        assert info is not None and info["agent_api"] == address
        assert os.environ[agent_client.ADDRESS_VARIABLE] == address
        assert ("supervisor", state.HOOK_REQUEST) in hook_rows(SESSION)
        # Its workspace is the test's, never the user's ~/workspace (tests/conftest.py,
        # _test_workspace), also for a test that sets LADO_REPOS after the server started.
        workspace = leftovers.marked("LADO_REPOS", str(projects.DEFAULT_WORKSPACE))
        assert info["pid"] in [p.pid for p in workspace]
    else:
        assert agent_client.MODE_VARIABLE not in os.environ
        assert info is None and not server_run.info_path().exists()
        assert hook_rows(SESSION) == []
    runtime.stop_session(SESSION)
    assert (user_workspace.exists() and sorted(user_workspace.iterdir())) == there
