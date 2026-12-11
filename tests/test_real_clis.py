"""tests/real_clis.py's rules for what a real CLI sees: no model, no CLI."""

import os
import types

import leftovers
import pytest
import real_clis

from lado import state, tmux
from lado.providers import base


def test_a_credential_is_known_by_its_name():
    for name in [
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "GH_TOKEN",
        "YOUGILE_API_KEY",
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDECODE",
        "OPENAI_BASE_URL",
        "CODEX_SANDBOX",
        "OPENCODE_CONFIG",
        "KILO_CONFIG",
        "AWS_SECRET_ACCESS_KEY",
        "PGPASSWORD",
        "SSH_AUTH_SOCK",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_KEY_0",
        "GIT_CONFIG_VALUE_12",
    ]:
        assert real_clis.is_credential(name), name
    for name in [
        "PATH",
        "HOME",
        "LANG",
        "TERM",
        "SSL_CERT_FILE",
        "NODE_EXTRA_CA_CERTS",
        "HTTPS_PROXY",
        "XDG_STATE_HOME",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_NOSYSTEM",
        "CODEX_HOME",
        "CLAUDE_CONFIG_DIR",
        # LADO's own names: no CLI reads them, and LADO gives its agents some of them.
        "LADO_HOME",
        "LADO_AGENT_TOKEN",
        "LADO_LIVE_API_KEY",
        "LADO_LIVE_CLAUDE_OAUTH_TOKEN",
    ]:
        assert not real_clis.is_credential(name), name


def test_clearing_leaves_the_test_s_own_homes_and_lado_s_names(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-1")
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", "t")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "credential.helper")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "store")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("LADO_AGENT_TOKEN", "lado-own")
    real_clis.clear_credentials(monkeypatch)
    for name in ["OPENROUTER_API_KEY", "CLAUDE_CODE_MESSAGING_TOKEN", "GIT_CONFIG_COUNT"]:
        assert name not in os.environ, name
    assert not [n for n in os.environ if n.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]
    assert os.environ["CODEX_HOME"] == str(tmp_path / "codex")
    assert os.environ["CLAUDE_CONFIG_DIR"] == str(tmp_path / "claude")
    assert os.environ["LADO_AGENT_TOKEN"] == "lado-own"
    assert os.environ["PATH"]


def test_clearing_takes_nothing_of_what_lado_gives_an_agent(monkeypatch, lado_home):
    """The rule cleans the environment the test inherits, before LADO starts an agent; what
    LADO itself gives the agent is made after it and keeps every name."""
    agent = state.Agent("s", "w1", "worker", str(lado_home), None, None, state.IDLE, "claude")
    before = base.agent_env(agent)
    real_clis.clear_credentials(monkeypatch)
    assert base.agent_env(agent) == before
    assert {"LADO_HOME", "LADO_SESSION", "LADO_AGENT", "LADO_TMUX_SOCKET"} <= set(before)


def test_a_cli_gets_a_home_of_the_test_s_own(tmp_path, monkeypatch):
    home = real_clis.own_home(monkeypatch, tmp_path / "home")
    assert os.environ["HOME"] == str(home)
    for variable, folder in [
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_STATE_HOME", ".local/state"),
    ]:
        assert os.environ[variable] == str(home / folder)
        assert (home / folder).is_dir()


def test_files_holding_names_each_file_with_a_secret(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "settings.json").write_text('{"token": "sk-ant-oat01-xyz"}')
    (tmp_path / "a" / "clean.txt").write_text("nothing")
    (tmp_path / "b.log").write_bytes(b"\x00key sk-or-v1-abc\n")
    (tmp_path / "link").symlink_to(tmp_path / "b.log")
    found = real_clis.files_holding(
        [tmp_path, tmp_path / "missing"], ["sk-ant-oat01-xyz", "sk-or-v1-abc", ""]
    )
    assert sorted(found) == [tmp_path / "a" / "settings.json", tmp_path / "b.log"]


def test_a_secret_left_in_a_test_s_files_fails_naming_them(tmp_path):
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "lado.db").write_bytes(b"...sk-or-v1-abc...")
    (tmp_path / "home" / "env.json").write_text('{"K": "sk-or-v1-abc"}')  # removed once read
    with pytest.raises(pytest.fail.Exception, match="lado.db"):
        real_clis.check_no_secret([tmp_path / "home", None], ["sk-or-v1-abc"])
    (tmp_path / "home" / "lado.db").write_bytes(b"clean")
    real_clis.check_no_secret([tmp_path / "home"], ["sk-or-v1-abc"])


@pytest.fixture
def evidence(tmp_path, lado_home, monkeypatch):
    """real_clis.EVIDENCE in the test's folder, and a LADO home whose hooks.log and server.log
    say who started a leftover server; no tmux server to look at."""
    monkeypatch.setattr(real_clis, "EVIDENCE", tmp_path / "evidence")
    lado_home.mkdir(parents=True, exist_ok=True)
    (lado_home / "hooks.log").write_text("turn_end smoke/supervisor: started lado server\n")
    (lado_home / "server.log").write_text("started by hook:smoke/supervisor\n")

    def no_server(*args, input=None):
        raise tmux.TmuxError("no server running")

    monkeypatch.setattr(tmux, "run", no_server)
    return tmp_path / "evidence"


def test_a_teardown_that_killed_a_process_keeps_the_evidence_and_names_it(evidence):
    left = [leftovers.Process(4242, "python -m lado.cli server --started-by hook:x", "", "\0")]
    module = types.SimpleNamespace(SESSION="smoke")
    with pytest.raises(pytest.fail.Exception) as failed:
        real_clis.fail_if_left(left, module, "test_one[kilo]", ("started",))
    [folder] = evidence.iterdir()
    assert folder.name.endswith("-test_one_kilo_")
    message = str(failed.value)
    assert f"LADO evidence kept in {folder}" in message
    assert "4242 python -m lado.cli server --started-by hook:x" in message
    assert (
        folder / "hooks.log"
    ).read_text() == "turn_end smoke/supervisor: <redacted> lado server\n"
    assert (folder / "server.log").read_text() == "<redacted> by hook:smoke/supervisor\n"


def test_a_clean_teardown_keeps_nothing(evidence):
    real_clis.fail_if_left([], types.SimpleNamespace(SESSION="smoke"), "test_one[kilo]")
    assert not evidence.exists()
