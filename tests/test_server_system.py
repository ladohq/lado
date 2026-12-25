"""The system panel's API: /api/system and its report, /api/health's start, the update check
on demand, the update's plan and its start (docs/design/ui.md, System panel). In process,
with FastAPI's test client; the update as a process is in
tests/integration/test_update_process.py."""

import datetime
import fcntl
import json
import os
import re
import shutil

import pytest
from fastapi.testclient import TestClient

from lado import (
    __version__,
    doctor,
    gui_session,
    providers,
    runtime,
    self_update,
    state,
    tmux,
    update,
)
from lado.server import app as server_app
from lado.server import auth
from lado.server import run as server_run

PORT = 8123
OWN = "http://testserver"  # the test client's Host
NEW = "99.0.0"


@pytest.fixture
def client(lado_home):
    client = TestClient(server_app.create_app(auth.token(), PORT))
    client.cookies.set(auth.cookie_name(PORT), auth.token())
    client.headers["origin"] = OWN
    return client


@pytest.fixture
def installed(tmp_path, monkeypatch, published):
    """This LADO as an install the tests' installer updates; PyPI has NEW."""
    published(**{NEW: "2026-10-04", __version__: "2026-10-01"})
    monkeypatch.setenv("LADO_UPDATE_PREFIX", str(tmp_path / "prefix"))
    monkeypatch.setenv("LADO_UPDATE_INSTALLER", "/bin/false")


@pytest.fixture
def spawned(monkeypatch):
    """The detached `lado update` the server would start: its arguments."""
    calls = []
    monkeypatch.setattr(self_update, "start_detached", lambda to, id: calls.append((to, id)))
    return calls


def ok(answer):
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_health_says_when_the_server_started(client):
    said = client.get("/api/health").json()
    started = datetime.datetime.fromisoformat(said["started_at"])
    assert (datetime.datetime.now(datetime.timezone.utc) - started).total_seconds() < 60
    assert client.get("/api/health").json() == said  # the same server: the same start
    later = TestClient(server_app.create_app(auth.token(), PORT)).get("/api/health").json()
    assert later["started_at"] >= said["started_at"]


def test_system_names_the_version_tmux_providers_kits_and_sessions(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.start_session(str(repo), "t", None, provider="claude")
    runtime.stop_session("t")
    info = ok(client.get("/api/system"))
    assert info["version"] == __version__
    assert info["python"] and info["os"] and info["machine"]
    assert info["home"] == str(state.home()) and info["home_set"] is True
    assert info["schema"] == state.SCHEMA_VERSION
    assert info["open_to_network"] is False
    assert info["started_at"] == client.get("/api/health").json()["started_at"]
    assert {p["name"] for p in info["providers"]} >= {"claude", "kilo", "opencode"}
    assert {"name": "default", "version": info["kits"][0]["version"], "origin": "built-in"} in (
        info["kits"]
    )
    assert (info["sessions"]["running"], info["sessions"]["stopped"]) == (1, 1)
    assert info["tmux"]["socket"] == tmux.socket()
    assert re.match(r"\d+\.\d+", info["git"])  # the machine's git, no "git version"
    assert f"- git: {info['git']}\n" in info["report"]
    assert info["report"].startswith("### LADO system info\n")


def test_the_report_has_no_address_home_repo_session_or_token(
    client, repo, fake_tmux, published, monkeypatch
):
    monkeypatch.setattr(server_run, "running", lambda: {"url": "http://10.1.2.3:8123"})
    published(**{NEW: "2026-10-04"})
    runtime.start_session(str(repo), "secret-session", None, provider="claude")
    update.write_result(
        update.Result(
            "partial",
            __version__,
            NEW,
            "2026-10-09T10:00:00+00:00",
            sessions_failed=[{"name": "secret-session", "command": f"lado start {repo}"}],
            reason=f"a reason that names {repo}",
            tail=[f"{repo}"],
        )
    )
    report = ok(client.get("/api/system"))["report"]
    for secret in (
        str(state.home()),
        str(repo),
        "secret-session",
        auth.token(),
        "10.1.2.3",
        "127.0.0.1",
        str(PORT),
    ):
        assert secret not in report
    assert "- Home: LADO_HOME set\n" in report
    assert "loopback only" in report
    assert f"- Update: {NEW} available" in report
    assert f"- Last update: {__version__} → {NEW}, partial" in report


def test_a_server_open_to_the_network_says_so_and_no_more(lado_home):
    app = server_app.create_app(auth.token(), PORT, host="0.0.0.0")
    client = TestClient(app)
    client.cookies.set(auth.cookie_name(PORT), auth.token())
    info = ok(client.get("/api/system"))
    assert info["open_to_network"] is True
    assert "- Server: open to the network," in info["report"]


def test_the_check_now_looks_at_the_index_although_the_daily_one_is_fresh(client, published):
    published(**{"98.0.0": "2026-10-01"})
    assert ok(client.get("/api/update"))["available"] == "98.0.0"
    published(**{"98.0.0": "2026-10-01", NEW: "2026-10-04"})
    assert ok(client.get("/api/update"))["available"] == "98.0.0"  # the day's cache
    checked = ok(client.post("/api/update/check"))
    assert (checked["available"], checked["released"]) == (NEW, "2026-10-04")
    assert ok(client.get("/api/update"))["available"] == NEW


def test_a_failed_check_now_says_why(client, published, tmp_path, monkeypatch):
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(tmp_path / "missing.json"))
    checked = ok(client.post("/api/update/check"))
    assert checked["error"].startswith("cannot look up LADO's latest version:")


@pytest.mark.parametrize(
    "current, releases, available, prerelease, available_prerelease",
    [
        ("0.36.0", ["0.36.0", "0.37.0rc1"], None, False, False),
        ("0.37.0rc1", ["0.37.0rc1", "0.37.0rc2"], "0.37.0rc2", True, True),
        ("0.37.0rc2", ["0.37.0rc2", "0.37.0"], "0.37.0", True, False),
    ],
)
def test_update_says_which_versions_are_pre_releases(
    client, published, monkeypatch, current, releases, available, prerelease, available_prerelease
):
    import lado

    monkeypatch.setattr(lado, "__version__", current, raising=False)
    published(**{version: "2026-10-01" for version in releases})
    info = ok(client.get("/api/update"))
    assert (info["available"], info["prerelease"], info["available_prerelease"]) == (
        available,
        prerelease,
        available_prerelease,
    )


def test_update_says_whether_this_lado_can_update_itself(client, installed, monkeypatch):
    info = ok(client.get("/api/update"))
    assert (info["can_update"], info["why_not"], info["running"]) == (True, None, False)
    assert info["last"] is None
    monkeypatch.delenv("LADO_UPDATE_INSTALLER")
    info = ok(client.get("/api/update"))
    assert info["can_update"] is False
    assert "not a uv tool or pipx install" in info["why_not"]
    assert info["by_hand"][-1] == (
        f"# install lado=={NEW} with the installer of {update.prefix()}: LADO does not know it"
    )


def test_update_in_a_container_says_why_and_names_no_command(client, installed, monkeypatch):
    assert ok(client.get("/api/update"))["container"] is False
    monkeypatch.setenv("LADO_CONTAINER", "1")
    info = ok(client.get("/api/update"))
    assert (info["container"], info["can_update"], info["available"]) == (True, False, NEW)
    assert info["why_not"] == "LADO runs in a container: a new image updates it, not lado update"
    assert info["by_hand"] == []  # LADO names no update command in a container


def test_the_update_is_refused_in_a_container_before_pypi(
    client, installed, spawned, monkeypatch, tmp_path
):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(tmp_path / "missing.json"))
    answer = client.post("/api/update", json={"to": NEW})
    assert answer.status_code == 409
    assert answer.json()["detail"] == (
        "LADO runs in a container: a new image updates it, not lado update"
    )
    assert spawned == []


def test_update_says_an_update_runs_and_the_last_result(client, installed):
    update.write_result(update.Result("running", __version__, NEW, "2026-10-09T10:00:00+00:00"))
    with open(state.home() / "update.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.write("4242")
        held.flush()
        info = ok(client.get("/api/update"))
    assert (info["running"], info["can_update"]) == (True, False)
    assert info["why_not"] == "an update is running, pid 4242"
    assert info["last"]["outcome"] == "running"
    assert info["last"]["from"] == __version__


def test_a_result_of_a_newer_lado_is_named(client, installed):
    update.result_path().write_text(json.dumps({"format": 2}))
    assert ok(client.get("/api/update"))["last"]["problem"] == "written by a newer LADO (format 2)"


def test_the_plan_is_the_one_lado_update_prints(client, installed, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    plan = ok(client.get("/api/update/plan"))
    assert (plan["from"], plan["to"], plan["released"]) == (__version__, NEW, "2026-10-04")
    assert plan["installer"] == "test installer"
    assert plan["command"] == f"/bin/false {NEW}"
    (sess,) = plan["sessions"]
    assert (sess["name"], sess["repo"], sess["open_runs"]) == ("s", str(repo), 0)
    assert sess["agents"] == [{"name": "supervisor", "status": "starting"}]
    assert (plan["server"], plan["gone"], plan["socket"]) == (None, [], tmux.socket())


def test_the_plan_names_the_socket_in_a_gone_session_s_resume_command(
    client, installed, repo, fake_tmux, monkeypatch
):
    """As `lado update` prints it: the session's socket first when it is not the server's."""
    shell = os.environ["LADO_TMUX_SOCKET"]
    monkeypatch.setenv("LADO_TMUX_SOCKET", "lado-a")
    runtime.start_session(str(repo), "s", None, provider="claude")
    tmux.kill_session("s")
    monkeypatch.setenv("LADO_TMUX_SOCKET", shell)
    plan = ok(client.get("/api/update/plan"))
    assert plan["gone"] == [
        {"name": "s", "command": f"LADO_TMUX_SOCKET=lado-a lado start {repo} --name s"}
    ]


def test_no_plan_without_a_newer_version(client, published):
    published(**{__version__: "2026-10-01"})
    assert client.get("/api/update/plan").status_code == 409


def test_the_update_starts_lado_update_detached_and_answers_202(client, installed, spawned):
    answer = client.post("/api/update", json={"to": NEW})
    assert answer.status_code == 202, answer.text
    started = answer.json()
    assert spawned == [(NEW, started["id"])]
    assert started["requested_at"]
    assert started["log"] == str(state.home() / "update.log")


def test_the_update_refuses_another_version_than_the_plans(client, installed, spawned):
    answer = client.post("/api/update", json={"to": "98.0.0"})
    assert answer.status_code == 409
    assert spawned == []


def test_a_second_update_is_refused_while_one_runs(client, installed, spawned):
    with open(state.home() / "update.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        answer = client.post("/api/update", json={"to": NEW})
    assert answer.status_code == 409
    assert answer.json()["detail"].startswith("an update is running")
    assert spawned == []


def test_the_update_is_refused_without_an_installer(client, installed, spawned, monkeypatch):
    monkeypatch.delenv("LADO_UPDATE_INSTALLER")
    assert client.post("/api/update", json={"to": NEW}).status_code == 409
    assert spawned == []


def test_the_detached_update_is_lado_update_with_its_id(monkeypatch):
    started = {}

    class Popen:
        def __init__(self, argv, **kwargs):
            started.update(argv=argv, **kwargs)

    monkeypatch.setattr(self_update.subprocess, "Popen", Popen)
    self_update.start_detached(NEW, "u-1")
    assert started["argv"][-5:] == ["update", "--yes", NEW, "--id", "u-1"]
    assert started["start_new_session"] is True


@pytest.mark.parametrize(
    ("path", "body"), [("/api/update/check", None), ("/api/update", {"to": NEW})]
)
def test_an_update_needs_the_token_and_the_servers_own_origin(client, path, body, spawned):
    kwargs = {} if body is None else {"json": body}
    del client.headers["origin"]
    assert client.post(path, **kwargs).status_code == 403
    client.headers["origin"] = OWN
    client.cookies.clear()
    assert client.post(path, **kwargs).status_code == 401


@pytest.mark.parametrize("path", ["/api/system", "/api/update/plan"])
def test_the_system_and_the_plan_need_the_token(client, path):
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_a_cli_whose_version_cannot_be_read_puts_no_path_in_the_report(tmp_path):
    """`--version` that prints nothing, or does not run, leaves its path in the check's
    detail: the report says only that the version is unknown."""
    bin = tmp_path / "bin"
    bin.mkdir()
    for name in ("tmux", "claude", "kilo"):
        (bin / name).write_text("#!/bin/sh\nexit 0\n")  # prints no version
        (bin / name).chmod(0o755)
    (bin / "codex").write_text("not runnable")  # `--version` fails
    found = doctor.system_info(
        lambda command: str(bin / command) if (bin / command).exists() else None
    )
    report = doctor.report(found, doctor.ServerState(False, 60))
    assert str(tmp_path) not in report
    assert "- tmux: version unknown, socket" in report
    assert "  - claude: installed, version unknown\n" in report
    assert "  - codex: installed, version unknown\n" in report


@pytest.mark.parametrize(
    ("platform", "place", "note"),
    [
        ("darwin", "remote", gui_session.PLAN_REMOTE),
        ("darwin", "no-gui", "NO_GUI"),
        ("darwin", "gui", None),
        ("linux", "remote", None),
    ],
)
def test_the_plan_says_where_agents_resume_on_a_mac(
    client, installed, monkeypatch, platform, place, note
):
    from lado.providers import claude

    monkeypatch.setattr(gui_session.sys, "platform", platform)
    monkeypatch.setattr(claude.sys, "platform", platform)
    monkeypatch.setenv("LADO_MACOS_PLACE", place)
    if note == "NO_GUI":
        note = gui_session.fill(
            gui_session.NO_GUI, providers.keychain_users(dict(os.environ), shutil.which)
        )
    plan = ok(client.get("/api/update/plan"))
    assert plan["agents_note"] == note
    printed = []
    self_update.print_plan(self_update.latest_plan(), say=lambda line, **_: printed.append(line))
    assert (note in printed) if note else not any("graphical" in line for line in printed)


def test_the_system_says_where_on_a_mac_and_nothing_elsewhere(client, monkeypatch):
    monkeypatch.setattr(gui_session.sys, "platform", "darwin")
    monkeypatch.setenv("LADO_MACOS_PLACE", "remote")
    monkeypatch.setattr(gui_session, "server_place", lambda socket: gui_session.Place.GUI)
    info = ok(client.get("/api/system"))
    assert info["gui_session"] == {"process": "remote", "server": "gui"}
    assert "- Graphical session: process remote, server gui\n" in info["report"]
    monkeypatch.setattr(gui_session, "server_place", lambda socket: None)
    assert ok(client.get("/api/system"))["gui_session"] == {"process": "remote", "server": None}
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    info = ok(client.get("/api/system"))
    assert info["gui_session"] is None and "Graphical session" not in info["report"]


# Statistics (lado.telemetry).


def _raise(exc):
    try:
        raise exc
    except type(exc) as caught:
        return caught


def test_get_telemetry_states(client, telemetry_on, monkeypatch):
    from lado import telemetry

    (state.home() / "telemetry" / "consent.json").unlink()
    said = ok(client.get("/api/telemetry"))
    assert said == {
        "choice": None,
        "on": False,
        "ask": True,
        "off_by": None,
        "endpoint": True,
        "last_sent": None,
        "last_error": None,
        "waiting": 0,
        "new_fields": [],
    }
    telemetry.choose("on")
    telemetry.record("loop", _raise(KeyError("x")))
    said = ok(client.get("/api/telemetry"))
    assert (said["choice"], said["on"], said["ask"], said["waiting"]) == ("on", True, False, 1)
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    said = ok(client.get("/api/telemetry"))
    assert (said["choice"], said["on"], said["off_by"]) == ("on", False, "DO_NOT_TRACK=1")


def test_post_telemetry_on_off(client, telemetry_on):
    from lado import telemetry

    (state.home() / "telemetry" / "consent.json").unlink()
    assert ok(client.post("/api/telemetry", json={"choice": "on"}))["on"] is True
    telemetry.record("loop", _raise(KeyError("x")))
    said = ok(client.post("/api/telemetry", json={"choice": "off"}))
    assert (said["choice"], said["on"], said["waiting"]) == ("off", False, 0)
    assert telemetry.queued() == []
    assert client.post("/api/telemetry", json={"choice": "maybe"}).status_code == 422


def test_post_refused_when_env_off(client, telemetry_on, monkeypatch):
    from lado import telemetry

    telemetry.choose("off")
    monkeypatch.setenv("LADO_TELEMETRY", "0")
    answer = client.post("/api/telemetry", json={"choice": "on"})
    assert answer.status_code == 409
    assert "LADO_TELEMETRY=0" in answer.json()["detail"]
    assert telemetry.state().choice == "off"


def test_the_choice_needs_the_token_and_the_servers_own_origin(client, telemetry_on):
    from lado import telemetry

    telemetry.choose("off")
    foreign = {"origin": "http://evil.example"}
    assert client.post("/api/telemetry", json={"choice": "on"}, headers=foreign).status_code == 403
    client.cookies.clear()
    assert client.post("/api/telemetry", json={"choice": "on"}).status_code == 401
    assert client.get("/api/telemetry").status_code == 401
    assert telemetry.state().choice == "off"


def test_telemetry_preview_is_the_next_send(client, telemetry_on, monkeypatch):
    from lado import telemetry

    monkeypatch.setattr(telemetry, "_providers", dict)
    monkeypatch.setattr(telemetry, "now", lambda: telemetry.parse_time("2026-10-13T09:00:00Z"))
    telemetry.record("loop", _raise(KeyError("x")))
    said = ok(client.get("/api/telemetry/preview"))
    assert said == telemetry.preview()
    assert said["report"]["event"] == "lado_daily" and len(said["errors"]) == 1


def test_system_info_has_telemetry(client, telemetry_on):
    said = ok(client.get("/api/system"))
    assert said["telemetry"]["choice"] == "on"
    assert "- Statistics: on" in said["report"].splitlines()
