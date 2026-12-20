"""What the core refuses, as the UI meets it: a real `lado server` that finds no tmux on its
PATH answers a start with the reason, not a 500, and journals nothing (runtime.REFUSALS)."""

import shutil

import httpx
import pytest

from lado import state
from lado.server import auth

pytestmark = [pytest.mark.integration, pytest.mark.own_server]


def test_a_start_from_the_ui_with_no_tmux_names_it_and_journals_nothing(
    repo, tmp_path, server_on_path
):
    # The server's PATH has git and tmux, which goes once it is up: it needs tmux to start.
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "git").symlink_to(shutil.which("git"))
    (tools / "tmux").symlink_to(shutil.which("tmux"))
    server = server_on_path(str(tools))
    (tools / "tmux").unlink()
    with httpx.Client(
        base_url=server["url"], headers={"Authorization": f"Bearer {auth.token()}"}, timeout=30
    ) as api:
        where = {"kind": "folder", "path": str(repo)}
        answer = api.post("/api/sessions", json={"where": where, "provider": "fake"})
    assert answer.status_code == 400, answer.text
    assert answer.json()["detail"].startswith(f"tmux is not installed or not on PATH ({tools})")
    assert not (state.home() / "errors.jsonl").exists()
