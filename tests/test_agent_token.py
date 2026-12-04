import base64
import json
import os
import stat

import pytest

from lado import agent_token, state

LAUNCH = ("s", "w1", "i1")
GONE = "unknown key"


def _journal(home):
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _log(home):
    path = home / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def _refused(token):
    with pytest.raises(agent_token.Refused) as caught:
        agent_token.verify(token)
    return str(caught.value)


def _config_folder(home, session, agent):
    folder = home / "agents" / session / agent
    folder.mkdir(parents=True)
    return folder


@pytest.mark.parametrize("launch", [LAUNCH, ("s|x.y", "агент", "i.1|2"), ("сессия", "a.b", "")])
def test_a_token_gives_back_its_launch(lado_home, launch):
    assert agent_token.verify(agent_token.mint(*launch)) == launch


def test_the_same_launch_gets_the_same_token_and_another_launch_another(lado_home):
    token = agent_token.mint(*LAUNCH)
    assert agent_token.mint(*LAUNCH) == token
    assert agent_token.mint("s", "w1", "i2") != token
    assert agent_token.mint("s", "w2", "i1") != token
    assert agent_token.mint("t", "w1", "i1") != token


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _changed(token: str, part: str) -> str:
    version, key_id, payload, mac = token.split(".")
    other = _b64(json.dumps(["s", "w2", "i1"]).encode())
    return {
        "payload": f"{version}.{key_id}.{other}.{mac}",
        "mac": f"{version}.{key_id}.{payload}.{mac[:-2]}{'AA' if mac[-2:] != 'AA' else 'BB'}",
        "key id": f"{version}.{'0' * 16}.{payload}.{mac}",
        "version": f"v2.{key_id}.{payload}.{mac}",
        "extra part": f"{token}.x",
        "empty part": f"{version}.{key_id}..{mac}",
        "missing part": f"{version}.{key_id}.{payload}",
        "short key id": f"{version}.abc.{payload}.{mac}",
        "nothing": "",
    }[part]


@pytest.mark.parametrize(
    ("part", "reason"),
    [
        ("payload", "bad signature"),
        ("mac", "bad signature"),
        ("key id", GONE),
        ("version", "unknown version"),
        ("extra part", "malformed"),
        ("empty part", "malformed"),
        ("missing part", "malformed"),
        ("short key id", "malformed"),
        ("nothing", "malformed"),
    ],
)
def test_a_changed_token_is_refused(lado_home, part, reason):
    token = _changed(agent_token.mint(*LAUNCH), part)
    assert _refused(token) == reason


def _signed(payload: str) -> str:
    """A token of the current key over `payload`, which is no launch."""
    token = agent_token.mint(*LAUNCH)
    key_id = token.split(".")[1]
    key = (agent_token.keys_dir() / key_id).read_text().strip()
    return f"v1.{key_id}.{payload}.{agent_token._mac(key, key_id, payload)}"


@pytest.mark.parametrize(
    "payload",
    [
        "!!!",
        _b64(b"not json"),
        _b64(json.dumps(["s", "w1"]).encode()),
        _b64(json.dumps(["s", "w1", 3]).encode()),
        _b64(json.dumps({"s": 1}).encode()),
        _b64(b"\xff\xfe"),
    ],
)
def test_a_signed_payload_that_is_no_launch_is_malformed(lado_home, payload):
    assert _refused(_signed(payload)) == "malformed"


def test_a_key_id_that_is_a_path_is_refused_before_any_file_is_opened(lado_home, monkeypatch):
    token = agent_token.mint(*LAUNCH)
    _, _, payload, mac = token.split(".")
    opened = []
    real_open = open
    monkeypatch.setattr("builtins.open", lambda *a, **k: opened.append(a[0]) or real_open(*a, **k))
    assert _refused(f"v1.../../lado.db.{payload}.{mac}") == "malformed"
    assert _refused(f"v1.%2e%2e%2flado.db.{payload}.{mac}") == "malformed"
    assert opened == []


def test_a_token_whose_key_is_gone_is_refused_and_no_key_is_made(lado_home):
    token = agent_token.mint(*LAUNCH)
    for key in agent_token.keys_dir().iterdir():
        key.unlink()
    assert _refused(token) == GONE
    assert list(agent_token.keys_dir().iterdir()) == []


def test_the_first_token_makes_a_key_of_mode_600_in_folders_of_700(lado_home):
    old = os.umask(0o022)
    try:
        agent_token.mint(*LAUNCH)
    finally:
        os.umask(old)
    keys = agent_token.keys_dir()
    (key,) = keys.iterdir()
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert stat.S_IMODE(keys.stat().st_mode) == 0o700
    assert stat.S_IMODE(keys.parent.stat().st_mode) == 0o700
    assert keys == lado_home / "agent-api" / "keys"


def test_verify_makes_no_key(lado_home):
    token = "v1.0123456789abcdef.eyJ9.AAAA"
    assert _refused(token) == GONE
    assert not (lado_home / "agent-api").exists()


def test_two_keys_made_at_once_both_verify(lado_home):
    first = agent_token.mint(*LAUNCH)
    first_id = first.split(".")[1]
    later_id = "f" * 16 if first_id != "f" * 16 else "e" * 16
    earlier_id = "0" * 16 if first_id != "0" * 16 else "1" * 16
    for key_id in (later_id, earlier_id):
        path = agent_token.keys_dir() / key_id
        path.write_text("ab" * 32 + "\n")
        path.chmod(0o600)
    # Every later mint takes the key whose id sorts first; the earlier tokens still verify.
    second = agent_token.mint(*LAUNCH)
    assert second.split(".")[1] == earlier_id
    assert agent_token.verify(first) == LAUNCH
    assert agent_token.verify(second) == LAUNCH


def test_a_key_of_another_form_in_the_folder_is_not_taken(lado_home):
    keys = agent_token.keys_dir()
    keys.mkdir(parents=True)
    (keys / ".0000000000000000.abcd.tmp").write_text("ab" * 32)
    (keys / "README").write_text("x")
    token = agent_token.mint(*LAUNCH)
    assert agent_token.KEY_ID.fullmatch(token.split(".")[1])
    assert token.split(".")[1] != "0" * 16


def test_the_right_token_goes_on_and_logs_nothing(lado_home):
    env = {agent_token.VARIABLE: agent_token.mint(*LAUNCH)}
    assert agent_token.refusal("hook", env, *LAUNCH) is None
    assert _log(lado_home) == []
    assert _journal(lado_home) == []


@pytest.mark.parametrize(
    "launch", [("s", "w1", "i0"), ("s", "w2", "i1"), ("t", "w1", "i1")], ids=str
)
def test_another_launch_s_token_stops_and_logs_without_the_token(lado_home, launch):
    token = agent_token.mint(*launch)
    why = agent_token.refusal("hook", {agent_token.VARIABLE: token}, *LAUNCH)
    assert why == "another launch"
    assert _log(lado_home) == ["hook s/w1: agent token refused: another launch"]
    (line,) = _journal(lado_home)
    assert line["where"] == "hook:token"
    assert (line["session"], line["agent"]) == ("s", "w1")
    for text in ((lado_home / "hooks.log").read_text(), (lado_home / "errors.jsonl").read_text()):
        assert token not in text
        assert token.split(".")[-1] not in text


def test_a_forged_token_stops_with_its_reason(lado_home):
    token = _changed(agent_token.mint(*LAUNCH), "mac")
    assert agent_token.refusal("mcp", {agent_token.VARIABLE: token}, *LAUNCH) == "bad signature"
    assert _log(lado_home) == ["mcp s/w1: agent token refused: bad signature"]
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in (lado_home / "errors.jsonl").read_text()


def test_a_token_whose_key_is_gone_names_the_way_out(lado_home):
    """E.g. LADO_HOME/agent-api removed, or ~/.lado restored from a copy, under running
    agents: every hook of theirs is refused until their session is started anew."""
    env = {agent_token.VARIABLE: agent_token.mint(*LAUNCH)}
    for key in agent_token.keys_dir().iterdir():
        key.unlink()
    why = agent_token.refusal("hook", env, *LAUNCH)
    assert why.startswith(f"{GONE}: ")
    assert "restart the session: lado stop, then lado start" in why
    assert _log(lado_home) == [f"hook s/w1: agent token refused: {why}"]
    assert [line["where"] for line in _journal(lado_home)] == ["hook:token"]
    assert list(agent_token.keys_dir().iterdir()) == []  # the refusal makes no key
    # The way out: a new launch mints with a new key, and its token goes on.
    relaunched = {agent_token.VARIABLE: agent_token.mint("s", "w1", "i2")}
    assert agent_token.refusal("hook", relaunched, "s", "w1", "i2") is None


def _unreadable(key, how):
    if how == "a folder":
        key.unlink()
        key.mkdir()
    elif how == "not UTF-8":
        key.write_bytes(b"\xff\xfe\x00")
    elif how == "empty":
        key.write_text(" \n")
    else:
        key.chmod(0)


@pytest.mark.parametrize("how", ["a folder", "mode 000", "not UTF-8", "empty"])
def test_a_token_whose_key_cannot_be_read_is_refused_with_the_way_out(lado_home, how):
    """A key folder LADO did not write itself: the same refusal as a key that is gone, no
    traceback in lado mcp or the login wait."""
    if how == "mode 000" and os.geteuid() == 0:
        pytest.skip("root reads a file of mode 000")
    env = {agent_token.VARIABLE: agent_token.mint(*LAUNCH)}
    [key] = agent_token.keys_dir().iterdir()
    _unreadable(key, how)
    assert _refused(env[agent_token.VARIABLE]) == GONE
    why = agent_token.refusal("mcp", env, *LAUNCH)
    assert why.startswith(f"{GONE}: ")
    assert "restart the session: lado stop, then lado start" in why
    assert _log(lado_home) == [f"mcp s/w1: agent token refused: {why}"]
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    # The way out holds: a new launch mints with a key it can read.
    relaunched = {agent_token.VARIABLE: agent_token.mint("s", "w1", "i2")}
    assert agent_token.refusal("mcp", relaunched, "s", "w1", "i2") is None


def test_no_token_goes_on_and_logs_once_per_launch(lado_home):
    folder = _config_folder(lado_home, "s", "w1")
    for where in ("hook", "hook", "mcp"):
        assert agent_token.refusal(where, {}, *LAUNCH) is None
    assert agent_token.refusal("hook", {agent_token.VARIABLE: ""}, *LAUNCH) is None
    assert _log(lado_home) == [
        "hook s/w1: no agent token: launched by an earlier LADO, accepted until its next launch"
    ]
    assert _journal(lado_home) == []
    # The next launch writes the agent's config folder anew.
    for path in folder.iterdir():
        path.unlink()
    assert agent_token.refusal("mcp", {}, *LAUNCH) is None
    assert len(_log(lado_home)) == 2
    assert _log(lado_home)[1].startswith("mcp s/w1: no agent token")


def test_the_marker_is_in_the_agent_s_config_folder(lado_home):
    from lado.providers import base

    agent = state.Agent("s", "w1", "worker", "/", None, None, state.IDLE, "claude", "i1")
    assert agent_token._config_path("s", "w1") == base.config_path(agent)


def test_no_token_and_no_config_folder_still_goes_on(lado_home):
    for _ in range(2):
        assert agent_token.refusal("hook", {}, *LAUNCH) is None
    assert len(_log(lado_home)) == 2  # it may repeat, never lost
    assert not (lado_home / "agents").exists()


def _record(lado_home, token, launch=LAUNCH):
    folder = lado_home / "agents" / launch[0] / launch[1]
    folder.mkdir(parents=True, exist_ok=True)
    agent_token.record_key(folder, token)
    return folder / agent_token.KEY_RECORD


def test_the_launch_records_its_token_s_key_id_for_its_owner_only(lado_home):
    token = agent_token.mint(*LAUNCH)
    record = _record(lado_home, token)
    assert record.read_text() == token.split(".")[1]
    assert stat.S_IMODE(record.stat().st_mode) == 0o600
    assert token not in record.read_text()


def _remove_keys():
    for key in agent_token.keys_dir().iterdir():
        key.unlink()


def test_a_key_gone_is_the_recorded_key_id_s_unknown_key(lado_home):
    token = agent_token.mint(*LAUNCH)
    _record(lado_home, token)
    _remove_keys()
    assert agent_token.key_gone(GONE, token, "s", "w1")


def test_an_invented_key_id_is_no_key_gone(lado_home):
    token = agent_token.mint(*LAUNCH)
    _record(lado_home, token)
    forged = _changed(token, "key id")
    assert _refused(forged) == GONE
    assert not agent_token.key_gone(GONE, forged, "s", "w1")


def test_no_record_another_reason_or_another_agent_is_no_key_gone(lado_home):
    token = agent_token.mint(*LAUNCH)
    _remove_keys()
    assert not agent_token.key_gone(GONE, token, "s", "w1")  # a launch from before the record
    _record(lado_home, token)
    assert not agent_token.key_gone("bad signature", token, "s", "w1")
    assert not agent_token.key_gone(GONE, token, "s", "w2")
    assert not agent_token.key_gone(GONE, "not a token", "s", "w1")
    assert not agent_token.key_gone(GONE, None, "s", "w1")


def test_the_login_wait_checks_session_and_agent_only(lado_home):
    env = {agent_token.VARIABLE: agent_token.mint(*LAUNCH)}
    assert agent_token.refusal("login-wait", env, "s", "w1", None) is None
    assert agent_token.refusal("login-wait", env, "s", "w2", None) == "another launch"
    assert _log(lado_home) == ["login-wait s/w2: agent token refused: another launch"]
