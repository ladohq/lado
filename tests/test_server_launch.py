"""Launch and session control in the UI server's API: the folder check, recent folders,
kits, providers, and starting, resuming, stopping and forgetting a session. In process,
with FastAPI's test client."""

import os
import shutil
import subprocess
from pathlib import Path

import agent_helpers
import pytest
from fastapi.testclient import TestClient

from lado import (
    doctor,
    git_workspace,
    gitcache,
    model_lists,
    model_servers,
    model_settings,
    projects,
    providers,
    runs,
    runtime,
    state,
    tmux,
)
from lado.server import app as server_app
from lado.server import auth
from lado.server import launch as server_launch

PORT = 8123
OWN = "http://testserver"  # the test client's Host


@pytest.fixture
def client(lado_home):
    client = TestClient(server_app.create_app(auth.token(), PORT))
    client.cookies.set(auth.cookie_name(PORT), auth.token())
    client.headers["origin"] = OWN
    return client


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    """The provider CLIs the server finds (server_launch._installed), all of them unless set."""
    found = set(providers.names())
    monkeypatch.setattr(server_launch, "_installed", lambda provider: provider.name in found)
    return found


@pytest.fixture(autouse=True)
def no_kept_lists():
    yield
    server_launch.forget_model_lists()  # kept by the process: no later test gets them


def folder(client, path) -> dict:
    answer = client.get("/api/folders", params={"path": str(path)})
    assert answer.status_code == 200, answer.text
    return answer.json()


# The folder check


def test_a_repository_folder_is_ok_with_its_branch_name_and_subfolders(client, repo):
    for sub in ("src", "docs", ".hidden"):
        (repo / sub).mkdir()
    (repo / "README").write_text("x")
    info = folder(client, repo)
    assert info == {
        "path": str(repo),
        "ok": True,
        "problem": None,
        "root": str(repo),
        "branch": "main",
        "problem_kind": None,
        "hint": None,
        "subfolders": ["docs", "src"],
        "default_name": "my-repo",
        "free_name": "my-repo",
        "name_state": "free",
        "provider": None,
        "warning": None,
        "scratch": False,
        "setup": None,
        "project": None,
        "commit_author": {
            "author": {"name": "LADO test", "email": "test@lado.invalid"},
            "source": "git",
        },
    }


def _unsigned(repo):
    """`repo` without an author of its own config."""
    for key in ("user.name", "user.email"):
        subprocess.run(["git", "-C", str(repo), "config", "--unset", key], check=True)
    return repo


NOBODY = {"author": None, "source": "none"}


def test_a_repository_nobody_signs_is_ok_with_no_commit_author(client, git_config, repo):
    git_config.write_text("")
    info = folder(client, _unsigned(repo))
    assert (info["ok"], info["commit_author"]) == (True, NOBODY)
    state.set_commit_author("Ann Lee", "ann@example.com")
    assert folder(client, repo)["commit_author"] == {
        "author": {"name": "Ann Lee", "email": "ann@example.com"},
        "source": "lado",
    }


def test_a_folder_that_will_not_do_has_no_commit_author(client, git_config, tmp_path):
    assert folder(client, tmp_path / "missing")["commit_author"] is None


def test_a_start_in_a_repository_nobody_signs_is_400(client, git_config, repo, fake_tmux):
    git_config.write_text("")
    where = {"kind": "folder", "path": str(_unsigned(repo))}
    answer = client.post("/api/sessions", json={"where": where, "provider": "kilo"})
    assert (answer.status_code, answer.json()["detail"]) == (400, runtime.NO_AUTHOR)
    assert state.list_sessions() == [] and fake_tmux == []


def test_a_resume_of_a_session_nobody_signs_is_400(client, git_config, repo, fake_tmux):
    runtime.start_session(str(_unsigned(repo)), "s", None, provider="kilo")  # git_config signs
    runtime.stop_session("s")
    git_config.write_text("")
    answer = client.post("/api/sessions/s/resume", json={"prompt": "Continue"})
    assert (answer.status_code, answer.json()["detail"]) == (400, runtime.NO_AUTHOR)
    assert state.get_session("s").stopped_at
    assert state.HUMAN not in [m.sender for m in state.list_messages("s")]


def test_in_a_container_a_folder_outside_the_repositories_folder_is_ok_with_a_warning(
    client, repo, tmp_path, monkeypatch
):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "projects"))
    outside = folder(client, repo)
    assert outside["ok"] is True
    assert outside["warning"] == runtime.OUTSIDE_WORKSPACE.format(folder=tmp_path / "projects")
    monkeypatch.setenv("LADO_REPOS", str(tmp_path))
    assert folder(client, repo)["warning"] is None
    monkeypatch.delenv("LADO_CONTAINER")
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "projects"))
    assert folder(client, repo)["warning"] is None


def test_the_folder_check_gives_the_cores_reason(client, tmp_path):
    info = folder(client, tmp_path)
    assert (info["ok"], info["root"], info["problem_kind"]) == (False, None, "not_repo")
    assert info["problem"] == f"{tmp_path} is not inside a git repository"
    assert info["hint"] == {
        "text": "Make it a repository with a first commit, in that folder:",
        "command": "git init && git add -A && git commit -m 'First commit'",
    }
    missing = folder(client, tmp_path / "nope")
    assert missing["problem"] == f"{tmp_path / 'nope'} does not exist"
    assert (missing["problem_kind"], missing["hint"]) == ("missing", None)
    assert missing["subfolders"] == []
    (tmp_path / "file").write_text("x")
    file = folder(client, tmp_path / "file")
    assert (file["problem_kind"], file["hint"]) == ("not_folder", None)


def test_a_repository_without_commits_is_named_so(client, tmp_path):
    empty = tmp_path / "empty"
    subprocess.run(["git", "init", "-q", "-b", "trunk", str(empty)], check=True)
    info = folder(client, empty)
    assert (info["ok"], info["problem_kind"], info["branch"]) == (False, "no_commits", "trunk")
    assert info["problem"] == f"{empty} has no commits yet"
    assert info["hint"] == {
        "text": "Make a first commit, in that folder:",
        "command": "git add -A && git commit -m 'First commit'",
    }


def _git_script(tmp_path, monkeypatch, script: str | None) -> Path:
    bin_dir = tmp_path / "git-bin"
    bin_dir.mkdir()
    if script is not None:
        git = bin_dir / "git"
        git.write_text(f"#!/bin/sh\n{script}\n")
        git.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    return bin_dir


def test_no_git_is_a_folder_problem_not_a_server_error(client, repo, monkeypatch):
    monkeypatch.setattr(git_workspace.platform, "system", lambda: "Linux")
    bin_dir = _git_script(repo.parent, monkeypatch, None)
    answer = client.get("/api/folders", params={"path": str(repo)})
    assert answer.status_code == 200
    info = answer.json()
    assert (info["ok"], info["problem_kind"], info["root"]) == (False, "no_git", None)
    assert info["problem"] == f"git is not installed or not on PATH ({bin_dir})"
    assert info["hint"]["command"] == "sudo apt install git"
    started = launch(client, repo, provider="claude")
    assert (started.status_code, started.json()["detail"]) == (400, info["problem"])


def test_a_git_that_refuses_the_folder_has_no_hint(client, tmp_path, monkeypatch):
    script = (
        'if [ "$1" = --version ]; then echo "git version 2.47.1"; exit 0; fi\n'
        "echo \"fatal: detected dubious ownership in repository at '/x'\" >&2\nexit 128"
    )
    _git_script(tmp_path, monkeypatch, script)
    info = folder(client, tmp_path)
    assert (info["problem_kind"], info["hint"]) == ("git_refused", None)
    broken = folder(client, tmp_path)
    assert broken["problem"].startswith(f"git cannot read {tmp_path}: fatal: detected dubious")


def test_the_folder_check_expands_the_home_folder(client, repo, monkeypatch):
    monkeypatch.setenv("HOME", str(repo.parent))
    assert folder(client, f"~/{repo.name}")["path"] == str(repo)


def test_a_relative_folder_is_refused(client):
    answer = client.get("/api/folders", params={"path": "some/where"})
    assert answer.status_code == 400
    assert "full path" in answer.json()["detail"]


def test_the_subfolders_are_at_most_fifty(client, tmp_path):
    for n in range(60):
        (tmp_path / f"d{n:02}").mkdir()
    assert folder(client, tmp_path)["subfolders"] == [f"d{n:02}" for n in range(50)]


@pytest.mark.parametrize(
    ("status", "name_state"),
    [("running", "running"), ("stopped", "stopped_here"), ("tmux_gone", "stopped_here")],
)
def test_the_default_name_says_whether_a_session_has_it(
    client, repo, fake_tmux, status, name_state
):
    runtime.start_session(str(repo), None, None, provider="claude")  # "my-repo"
    if status == "stopped":
        runtime.stop_session("my-repo")
    elif status == "tmux_gone":
        fake_tmux.append(("kill_session", "my-repo"))
    info = folder(client, repo)
    assert (info["default_name"], info["name_state"]) == ("my-repo", name_state)
    assert info["free_name"] == "my-repo-2"


def test_the_default_name_taken_by_a_session_of_another_folder(client, repo, tmp_path, fake_tmux):
    runtime.start_session(str(repo), None, None, provider="claude")
    other = agent_helpers.init_repo(tmp_path / "x" / "My Repo")
    info = folder(client, other)
    assert (info["default_name"], info["name_state"]) == ("my-repo", "taken_elsewhere")
    assert info["free_name"] == "my-repo-2"


def test_the_folder_suggests_the_only_installed_provider(client, repo, installed, lado_home):
    installed.intersection_update({"kilo"})
    info = folder(client, repo)
    assert info["provider"] == {"name": "kilo", "reason": "only_installed"}
    assert not (lado_home / "lado.db").exists()  # no history to look at, none made


def test_the_folder_suggests_its_last_sessions_provider(client, repo, installed, fake_tmux):
    runtime.start_session(str(repo), "s", None, "opencode")
    assert folder(client, repo)["provider"] == {"name": "opencode", "reason": "last_session"}
    installed.discard("opencode")  # not installed: the others leave a choice
    assert folder(client, repo)["provider"] is None


def test_a_folder_without_sessions_suggests_your_last_sessions_provider(
    client, repo, tmp_path, installed, fake_tmux
):
    other = agent_helpers.init_repo(tmp_path / "other")
    runtime.start_session(str(other), "s", None, "opencode")
    assert folder(client, repo)["provider"] == {"name": "opencode", "reason": "last_any"}
    fresh = client.get("/api/scratch-target", params={"text": "Coffee"}).json()
    assert fresh["provider"] == {"name": "opencode", "reason": "last_any"}


def test_a_subfolder_takes_its_repositorys_last_session(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, "kilo")
    (repo / "src").mkdir()
    assert folder(client, repo / "src")["provider"]["name"] == "kilo"


def test_a_folder_that_will_not_do_suggests_by_what_is_installed(client, tmp_path, installed):
    installed.intersection_update({"claude"})
    assert folder(client, tmp_path)["provider"] == {"name": "claude", "reason": "only_installed"}


# The workspace


def test_the_workspace(client, home_workspace, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("LADO_REPOS", raising=False)
    ws = str(tmp_path / "workspace")
    assert client.get("/api/repos-folder").json() == {"path": ws, "made": False}
    (tmp_path / "workspace").mkdir()
    assert client.get("/api/repos-folder").json() == {"path": ws, "made": True}
    monkeypatch.setenv("LADO_REPOS", "code")  # relative: ignored
    assert client.get("/api/repos-folder").json() == {"path": ws, "made": True}
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "code"))
    assert client.get("/api/repos-folder").json() == {"path": str(tmp_path / "code"), "made": False}


# Recent folders


def test_recent_folders_are_the_folders_of_past_sessions_latest_start_first(
    client, repo, tmp_path, fake_tmux
):
    other = agent_helpers.init_repo(tmp_path / "other")
    runtime.start_session(str(repo), "a", None, provider="claude")
    runtime.start_session(str(other), "b", "plan", provider="claude")
    runtime.start_session(str(repo), "c", None, kit_names=["default"], provider="claude")
    runtime.stop_session("a")
    runtime.start_session(str(repo), "a", None)  # resumed: the latest start
    recent = client.get("/api/folders/recent").json()
    assert [(r["path"], r["session"]["name"]) for r in recent] == [
        (str(repo), "a"),
        (str(other), "b"),
    ]
    assert recent[1]["session"]["permission_mode"] == "plan"


def test_recent_folders_are_at_most_ten(client, tmp_path, fake_tmux):
    for n in range(12):
        runtime.start_session(
            str(agent_helpers.init_repo(tmp_path / f"r{n}")), None, None, provider="claude"
        )
    recent = client.get("/api/folders/recent").json()
    assert [r["session"]["name"] for r in recent] == [f"r{n}" for n in range(11, 1, -1)]


def test_recent_folders_without_a_database_are_none(client):
    assert client.get("/api/folders/recent").json() == []


# Kits


def _kit(base: Path, name: str, text: str) -> Path:
    kit = base / name
    kit.mkdir(parents=True)
    (kit / "kit.yaml").write_text(text)
    return kit


def test_kits_are_the_installed_and_the_built_in_ones(client, tmp_path):
    team = _kit(tmp_path / "dev", "team", "name: team\nversion: 9.9.9\ndescription: ours\n")
    broken = _kit(tmp_path / "dev", "broken", "name: broken\nnope: 1\n")
    default = _kit(tmp_path / "dev", "default", "name: default\nversion: 2.0.0\n")
    for folder in (team, broken, default):
        state.add_kit(state.InstalledKit(folder.name, folder=str(folder)))
    kits = {k["name"]: k for k in client.get("/api/kits").json()}
    assert sorted(kits) == ["broken", "default", "team"]
    assert kits["team"] == {
        "name": "team",
        "version": "9.9.9",
        "description": "ours",
        "valid": True,
        "problem": None,
    }
    assert kits["default"]["version"] == "2.0.0"  # the installed one shadows the built-in one
    assert not kits["broken"]["valid"]
    assert "nope" in kits["broken"]["problem"]


def test_the_kit_list_ignores_a_folder(client, repo):
    _kit(repo / ".lado" / "kits", "team", "name: team\nversion: 1.0.0\n")
    answer = client.get("/api/kits", params={"where": str(repo)})
    assert answer.status_code == 200
    assert answer.json() == client.get("/api/kits").json()
    assert [k["name"] for k in answer.json()] == ["default"]


def test_kits_never_make_or_migrate_lado_db(client, lado_home):
    """The server never migrates: without lado.db no kit is installed, and the file stays
    unmade; a database of another schema is 503."""
    names = [k["name"] for k in client.get("/api/kits").json()]
    assert names == ["default"]
    assert not (lado_home / "lado.db").exists()
    state.list_sessions()  # creates lado.db
    agent_helpers.previous_schema()
    answer = client.get("/api/kits")
    assert answer.status_code == 503
    assert state.schema_version() == state.SCHEMA_VERSION - 1


def test_kits_are_listed_without_fetching_their_packs(client, tmp_path, monkeypatch):
    kit = _kit(
        tmp_path / "kits",
        "team",
        "name: team\nversion: 1.0.0\ndependencies:\n  skills:\n"
        "    sp: https://example.com/superpowers.git@v1\n",
    )
    agent_helpers.install_kit(kit)

    def no_git(*args, **kwargs):
        raise AssertionError(f"git ran: {args}")

    monkeypatch.setattr(gitcache, "_git", no_git)
    kits = {k["name"]: k for k in client.get("/api/kits").json()}
    assert (kits["team"]["valid"], kits["team"]["problem"]) == (True, None)


# Providers


def test_providers_are_lados_registry_with_their_status(client, monkeypatch):
    statuses = {
        "claude": doctor.ProviderStatus(True, "2.1.287", "2.1.287 (Claude Code)", "2.1.287", ""),
        "codex": doctor.ProviderStatus(True, "0.162.0", "codex-cli 0.162.0", "0.162", ""),
        "kilo": doctor.ProviderStatus(False, "", "`kilo` not found on PATH", "7.2", ""),
        "opencode": doctor.ProviderStatus(True, "1.18.34", "1.18.34", "1.18", ""),
    }
    monkeypatch.setattr(doctor, "provider_status", lambda p, which: statuses[p.name])
    answer = client.get("/api/providers").json()
    assert [p["name"] for p in answer] == providers.names()
    claude, codex, kilo, opencode = answer
    assert (codex["title"], codex["version"], codex["tested_version"]) == (
        "Codex CLI",
        "0.162.0",
        "0.162",
    )
    assert claude == {
        "name": "claude",
        "title": "Claude Code",
        "permission_modes": list(providers.get("claude").permission_modes),
        "mode_words": [
            {
                "value": mode,
                "title": words.title,
                "summary": words.summary,
                "description": words.description,
                "risky": words.risky,
            }
            for mode, words in providers.get("claude").mode_words()
        ],
        "install_hint": providers.get("claude").install_hint,
        "installed": True,
        "version": "2.1.287",
        "detail": "2.1.287 (Claude Code)",
        "tested_version": "2.1.287",
        "warning": "",
        "login_missing": False,
        "starts_on_server": False,
    }
    assert "default" not in kilo
    risky = [w["title"] for w in claude["mode_words"] if w["risky"]]
    assert risky == ["Full access, never ask ⚠"]
    assert (kilo["installed"], kilo["detail"]) == (
        False,
        "`kilo` not found on PATH",
    )
    assert (opencode["title"], opencode["installed"], opencode["version"]) == (
        "OpenCode",
        True,
        "1.18.34",
    )


@pytest.fixture
def clis_run(monkeypatch):
    """Every provider's CLI answers `--version`, whatever this machine has installed: only
    an installed CLI's login is read."""
    found = doctor.ProviderStatus(True, "1.0.0", "1.0.0", "1.0.0", "")
    monkeypatch.setattr(doctor, "provider_status", lambda p, which: found)


def _by_name(answer) -> dict:
    assert answer.status_code == 200, answer.text
    return {p["name"]: p for p in answer.json()}


def test_providers_say_which_cli_lacks_the_login_it_needs(client, cli_logins, clis_run):
    """openspec change refuse-start-without-login: the window greys such a CLI out."""
    assert {n: p["login_missing"] for n, p in _by_name(client.get("/api/providers")).items()} == {
        n: False for n in providers.names()
    }
    cli_logins.logged_out()
    found = _by_name(client.get("/api/providers"))
    assert found["claude"]["login_missing"] is True
    assert [n for n, p in found.items() if p["login_missing"]] == ["claude"]
    cli_logins.answer("claude", "`claude auth status --json` timed out after 10 s")
    assert _by_name(client.get("/api/providers"))["claude"]["login_missing"] is False


def test_a_cli_not_installed_lacks_no_login(client, installed, cli_logins, monkeypatch):
    monkeypatch.setattr(
        doctor,
        "provider_status",
        lambda p, which: doctor.ProviderStatus(False, "", "not found", "", ""),
    )
    cli_logins.logged_out()
    assert _by_name(client.get("/api/providers"))["claude"]["login_missing"] is False


def test_providers_for_a_project_read_its_login(
    client, cli_logins, clis_run, tmp_path, monkeypatch, git_config
):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    assert client.get("/api/providers", params={"project": "shop"}).status_code == 404  # no db
    projects.create("shop", "Shop")
    projects.set_secret("shop", "CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat-test")
    cli_logins.logged_in_with("CLAUDE_CODE_OAUTH_TOKEN")
    assert _by_name(client.get("/api/providers"))["claude"]["login_missing"] is True
    shop = _by_name(client.get("/api/providers", params={"project": "shop"}))
    assert shop["claude"]["login_missing"] is False
    answer = client.get("/api/providers", params={"project": "nope"})
    assert (answer.status_code, answer.json()["detail"]) == (404, 'unknown project "nope"')


def test_an_environment_that_cannot_be_had_lacks_no_login(
    client, cli_logins, clis_run, monkeypatch
):
    def broken(project):
        raise runtime.LadoError("the login shell failed")

    monkeypatch.setattr(runtime, "agent_layers", broken)
    cli_logins.logged_out()
    assert _by_name(client.get("/api/providers"))["claude"]["login_missing"] is False


@pytest.mark.parametrize(
    "path", ["/api/folders?path=/", "/api/folders/recent", "/api/kits", "/api/providers"]
)
def test_the_launch_lookups_need_the_token(client, path):
    client.cookies.clear()
    assert client.get(path).status_code == 401


# Starting, resuming, stopping and forgetting


def launch(client, path, **given):
    return client.post(
        "/api/sessions", json={"where": {"kind": "folder", "path": str(path)}, **given}
    )


def test_a_session_starts_from_the_api(client, repo, fake_tmux):
    answer = launch(
        client, repo, name="s", kits=["default"], provider="kilo", without=["agent:worker"]
    )
    assert answer.status_code == 200, answer.text
    started = answer.json()
    assert (started["resumed"], started["changes"], started["problems"]) == (False, [], [])
    sess = started["session"]
    assert (sess["name"], sess["repo"], sess["agents"]) == ("s", str(repo), 1)
    assert (sess["kits"], sess["provider"], sess["permission_mode"], sess["without"]) == (
        ["default"],
        "kilo",
        None,
        ["agent:worker"],
    )
    assert state.get_agent("s", "supervisor").provider == "kilo"
    assert fake_tmux[0][0] == "new_session"


def test_a_start_says_who_leads_and_what_holds_the_supervisor(
    client, repo, fake_tmux, claude_config
):
    claude_config.refuse()  # Claude Code trusts no folder, and LADO cannot record it
    answer = launch(client, repo, name="s", provider="claude")
    assert answer.status_code == 200, answer.text
    started = answer.json()
    assert started["lead"] == "lead: supervisor of kit default"
    assert started["warnings"] == [claude_config.reason(repo)]


def test_a_start_does_not_warn_that_lado_recorded_claude_codes_trust(
    client, repo, fake_tmux, claude_config
):
    claude_config.trust()  # Claude Code trusts no folder
    answer = launch(client, repo, name="s", provider="claude")
    assert answer.status_code == 200, answer.text
    assert answer.json()["warnings"] == []


def test_the_first_start_makes_the_database(client, repo, fake_tmux, lado_home):
    assert not (lado_home / "lado.db").exists()
    assert client.get("/api/sessions").json() == []
    assert launch(client, repo, provider="kilo").status_code == 200
    assert [s["name"] for s in client.get("/api/sessions").json()] == ["my-repo"]


@pytest.mark.parametrize("status", ["running", "stopped"])
def test_a_start_under_a_taken_name_is_409_with_that_sessions_status_and_folder(
    client, repo, fake_tmux, status, monkeypatch
):
    from lado.server import run as server_run

    monkeypatch.setattr(server_run, "STARTED", None)  # no server runs, none takes the session
    runtime.start_session(str(repo), "s", None, provider="claude")
    if status == "stopped":
        runtime.stop_session("s")
    answer = launch(client, repo, name="s")
    assert answer.status_code == 409
    detail = answer.json()["detail"]
    shown = "loop_down" if status == "running" else status
    assert detail["status"] == shown and detail["repo"] == str(repo)
    assert f'session "s" exists already ({shown}, in {repo})' in detail["message"]


def test_a_start_the_core_refuses_is_400_with_its_reason(client, tmp_path, repo, fake_tmux):
    answer = launch(client, tmp_path)
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        f"{tmp_path} is not inside a git repository",
    )
    answer = launch(client, repo, provider="kilo", permission_mode="dontAsk")
    assert answer.status_code == 400
    assert 'permission mode "dontAsk" is not supported by Kilo CLI' in answer.json()["detail"]


def test_a_start_without_provider_goes_by_the_cores_rule(client, repo, fake_tmux):
    answer = launch(client, repo, name="a")  # the agents' PATH has every CLI, no history
    assert answer.status_code == 400
    assert "give one with --provider NAME" in answer.json()["detail"]
    assert state.get_session("a") is None
    runtime.start_session(str(repo), "b", None, "opencode")
    answer = launch(client, repo, name="c")
    assert answer.status_code == 200, answer.text
    assert answer.json()["session"]["provider"] == "opencode"


def test_a_name_in_two_kits_is_refused_with_the_ways_to_switch_one_off(client, repo, fake_tmux):
    for name in ("a", "b"):
        kit = repo.parent / "kits" / name
        (kit / "agents").mkdir(parents=True)
        (kit / "kit.yaml").write_text(f"name: {name}\nversion: 1.0.0\n")
        (kit / "agents" / "rev.md").write_text("---\nname: rev\ndescription: d\n---\n")
        agent_helpers.install_kit(kit)
    answer = launch(client, repo, kits=["a", "b"], provider="claude")
    assert answer.status_code == 400
    detail = answer.json()["detail"]
    assert detail["switch_off"] == ["agent:rev@a", "agent:rev@b"]
    assert detail["message"].startswith('agent "rev" is defined by two kits: a (')
    assert client.get("/api/sessions").json() == []
    assert (
        launch(
            client, repo, kits=["a", "b"], without=["agent:rev@b"], provider="claude"
        ).status_code
        == 200
    )
    runtime.stop_session("my-repo")
    answer = client.post("/api/sessions/my-repo/resume", json={"without": []})
    assert answer.status_code == 400
    assert answer.json()["detail"]["switch_off"] == ["agent:rev@a", "agent:rev@b"]
    schema = client.get("/openapi.json").json()
    for path in ("/api/sessions", "/api/sessions/{name}/resume"):
        refused = schema["paths"][path]["post"]["responses"]["400"]
        assert refused["content"]["application/json"]["schema"]["$ref"].endswith("/Refused")


def test_a_kit_not_found_says_how_to_move_from_sources_yaml(client, repo, fake_tmux, lado_home):
    lado_home.mkdir(exist_ok=True)
    (lado_home / "sources.yaml").write_text(
        "sources:\n- {name: dev, kind: path, location: /nowhere/dev}\n"
    )
    answer = launch(client, repo, kits=["mine"], provider="claude")
    assert answer.status_code == 400
    refused = answer.json()["detail"]
    assert refused["switch_off"] == []
    detail = refused["message"]
    assert detail.startswith('kit "mine" not found; looked in ')
    assert f"{lado_home / 'sources.yaml'} is no longer read" in detail
    assert client.get("/api/sessions").json() == []


def test_only_a_folder_and_a_full_path_are_taken(client, repo, fake_tmux):
    answer = client.post("/api/sessions", json={"where": {"kind": "remote", "path": "x"}})
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        'where of kind "remote" is not supported yet',
    )
    answer = launch(client, "some/where")
    assert answer.status_code == 400 and "full path" in answer.json()["detail"]
    assert client.get("/api/sessions").json() == []


def test_a_resume_replaces_settings_and_says_what_changed_and_what_cannot_go_on(
    client, repo, fake_tmux
):
    kit = repo.parent / "kits" / "team"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: team\nversion: 1.0.0\n")
    (kit / "agents" / "rev.md").write_text("---\nname: rev\ndescription: d\n---\nYou review.\n")
    (kit / "flows").mkdir()
    (kit / "flows" / "ship.yaml").write_text(
        "name: ship\ndescription: d\nstart: build\nstates:\n"
        "  build:\n    agent: rev\n    do: Build.\n    outcomes: {done: end}\n"
        "  end:\n    end: true\n"
    )
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, kit_names=["default", "team"], provider="claude")
    runs.start("s", "ship", "Add x", name="x")
    runtime.stop_session("s")
    answer = client.post(
        "/api/sessions/s/resume", json={"kits": ["default"], "permission_mode": "plan"}
    )
    assert answer.status_code == 200, answer.text
    started = answer.json()
    assert started["resumed"]
    assert started["changes"] == ["permission mode: none -> plan", "kits: default, team -> default"]
    assert [p for p in started["problems"] if "ship/x" in p]
    assert started["session"]["status"] != "stopped"


def test_an_empty_list_of_kits_is_refused_not_replaced(client, repo, fake_tmux):
    answer = launch(client, repo, kits=[])
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "a session needs at least one kit",
    )
    assert client.get("/api/sessions").json() == []
    runtime.start_session(str(repo), "s", None, kit_names=["default"], provider="claude")
    runtime.stop_session("s")
    answer = client.post("/api/sessions/s/resume", json={"kits": []})
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "a session needs at least one kit",
    )
    assert state.get_session("s").stopped_at


def test_a_resume_of_an_unknown_session_is_404(client, repo, fake_tmux):
    runtime.start_session(str(repo), "other", None, provider="claude")
    assert client.post("/api/sessions/s/resume", json={}).status_code == 404


def test_a_resume_of_a_running_session_is_400(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    answer = client.post("/api/sessions/s/resume", json={})
    assert answer.status_code == 400 and "already running" in answer.json()["detail"]


def _humans(session: str) -> list[str]:
    return [m.body for m in state.list_messages(session) if m.sender == state.HUMAN]


def test_a_start_with_a_prompt_queues_the_humans_first_message(client, repo, fake_tmux):
    answer = launch(client, repo, name="s", provider="kilo", prompt=" Take LAD-19\n")
    assert answer.status_code == 200, answer.text
    assert _humans("s") == ["Take LAD-19"]


def test_a_resume_with_a_prompt(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.stop_session("s")
    answer = client.post("/api/sessions/s/resume", json={"prompt": "Continue"})
    assert answer.status_code == 200, answer.text
    last = state.list_messages("s")[-1]
    assert (last.sender, last.body) == ("human", "Continue")


def test_an_empty_prompt_is_400_with_the_cores_text(client, repo, fake_tmux):
    answer = launch(client, repo, name="s", provider="kilo", prompt="  ")
    assert answer.status_code == 400
    assert answer.json()["detail"] == "the first message is empty"
    assert state.get_session("s") is None
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.stop_session("s")
    answer = client.post("/api/sessions/s/resume", json={"prompt": ""})
    assert answer.status_code == 400
    assert answer.json()["detail"] == "the first message is empty"
    assert state.get_session("s").stopped_at


def test_stop_shows_what_it_does_then_does_it(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    worker = runtime.spawn_worker("s", "task", name="w1")
    runtime.send_message("s", "supervisor", "w1", "hi")
    runtime.ask_human("s", "supervisor", "Which port?")
    preview = client.get("/api/sessions/s/stop-preview").json()
    assert preview == {
        "agents": ["supervisor", "w1"],
        "dropped": 2,  # and w1's task
        "questions": 1,
        "open_runs": [],
        "worktrees": [{"path": worker.cwd, "branch": worker.branch}],
    }
    assert client.post("/api/sessions/s/stop").json() == {"dropped": 2}
    assert state.get_session("s").stopped_at
    answer = client.post("/api/sessions/s/stop")
    assert answer.status_code == 400 and "stopped already" in answer.json()["detail"]
    assert client.get("/api/sessions/nope/stop-preview").status_code == 404


def test_forget_shows_what_it_drops_and_needs_force_for_open_runs(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    run = state.Run("s", "feature/x", "feature", "{}", {}, "do x", "design", "/w", "b")
    state.add_run(run, [("lado", state.FLOW_START, "at design")], None)
    answer = client.delete("/api/sessions/s")
    assert answer.status_code == 400 and "is not stopped" in answer.json()["detail"]
    runtime.stop_session("s")
    assert client.get("/api/sessions/s/forget-preview").json() == {
        "open_runs": ["feature/x"],
        "worktrees": [],
    }
    answer = client.delete("/api/sessions/s")
    assert answer.status_code == 400 and "has open runs: feature/x" in answer.json()["detail"]
    answer = client.delete("/api/sessions/s", params={"force": True})
    assert answer.json() == {"open_runs": ["feature/x"], "worktrees": []}
    assert state.get_session("s") is None
    assert client.delete("/api/sessions/s").status_code == 404


CHANGES = [
    ("post", "/api/sessions"),
    ("post", "/api/sessions/s/resume"),
    ("post", "/api/sessions/s/stop"),
    ("delete", "/api/sessions/s"),
]


@pytest.mark.parametrize(("method", "path"), CHANGES)
def test_a_launch_change_needs_the_token_and_the_servers_own_origin(
    client, repo, fake_tmux, method, path
):
    runtime.start_session(str(repo), "s", None, provider="claude")
    payload = {"where": {"kind": "folder", "path": str(repo)}} if path == "/api/sessions" else {}
    send = getattr(client, method)
    kwargs = {"json": payload} if method == "post" else {}
    del client.headers["origin"]
    assert send(path, **kwargs).status_code == 403
    client.headers["origin"] = "http://evil.example"
    assert send(path, **kwargs).status_code == 403
    client.headers["origin"] = OWN
    client.cookies.clear()
    assert send(path, **kwargs).status_code == 401
    assert state.get_session("s").stopped_at is None


@pytest.mark.parametrize("path", ["/api/sessions/s/stop-preview", "/api/sessions/s/forget-preview"])
def test_the_previews_need_the_token(client, path):
    client.cookies.clear()
    assert client.get(path).status_code == 401


# From scratch (openspec change start-from-scratch)


def scratch_target(client, text, path=None) -> dict:
    params = {"text": text, **({"path": str(path)} if path is not None else {})}
    answer = client.get("/api/scratch-target", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_a_name_checked(home_workspace, client, git_config, tmp_path, monkeypatch, installed):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    installed.intersection_update({"kilo"})
    assert scratch_target(client, "Сайт кофейни") == {
        "path": str(tmp_path / "home" / "workspace" / "sait-kofeini"),
        "name": "sait-kofeini",
        "title": "Сайт кофейни",
        "problem": None,
        "state": "new",
        "text": "a new folder",
        "author": None,
        "name_state": "free",
        "provider": {"name": "kilo", "reason": "only_installed"},
        "warning": None,
        "hint": None,
        "project": None,
    }


def test_the_default_folder_is_in_the_workspace(client, git_config, tmp_path, monkeypatch):
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "projects"))
    info = scratch_target(client, "coffee-site")
    assert (info["path"], info["title"]) == (str(tmp_path / "projects" / "coffee-site"), None)


def test_a_folder_given_is_checked(client, git_config, tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("x")
    info = scratch_target(client, "Notes", tmp_path / "notes")
    assert (info["path"], info["state"], info["name"]) == (
        str(tmp_path / "notes"),
        "not_empty",
        "notes",
    )
    assert info["text"] == f"{tmp_path / 'notes'} is not empty: choose a new or empty folder"
    (tmp_path / "empty").mkdir()
    assert scratch_target(client, "x", tmp_path / "empty")["state"] == "empty"
    inside = scratch_target(client, "x", agent_helpers.init_repo(tmp_path / "app") / "site")
    assert inside["state"] == "inside_repo"


def test_a_refused_name_without_a_folder_has_none(client, git_config):
    info = scratch_target(client, "東京")
    assert info["problem"] == "the name needs a Latin letter or digit for its folder: type one"
    assert (info["path"], info["name"], info["state"], info["name_state"]) == (
        None,
        None,
        None,
        None,
    )


def test_a_refused_name_with_a_folder_checks_the_folder(client, git_config, tmp_path):
    info = scratch_target(client, "", tmp_path / "shop")
    assert (info["problem"], info["path"], info["state"]) == (
        "type a name",
        str(tmp_path / "shop"),
        "new",
    )


NO_AUTHOR = {
    "text": "nobody signs the agents' commits: LADO has no commit author and git has no "
    "user.name or user.email",
    "hint": {
        "text": "Set the commit author in Settings → Git servers, or run:",
        "command": 'lado git-server author --name "Your Name" --email you@example.com',
    },
}


@pytest.mark.parametrize("container", [None, "1"])
def test_no_author_in_the_target(client, git_config, tmp_path, monkeypatch, container):
    if container:
        monkeypatch.setenv("LADO_CONTAINER", container)
    git_config.write_text("")
    assert scratch_target(client, "shop", tmp_path / "shop")["author"] == NO_AUTHOR


def test_ladOs_author_in_the_target(client, git_config, tmp_path):
    git_config.write_text("")
    state.set_commit_author("Ann Lee", "ann@example.com")
    assert scratch_target(client, "shop", tmp_path / "shop")["author"] is None


def test_the_name_taken_by_a_session_of_another_folder(
    client, git_config, repo, tmp_path, fake_tmux
):
    runtime.start_session(str(repo), "shop", None, provider="claude")
    assert scratch_target(client, "Shop", tmp_path / "shop")["name_state"] == "taken_elsewhere"


def test_in_a_container_a_fresh_start_outside_the_repositories_folder_warns(
    client, git_config, tmp_path, monkeypatch
):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "projects"))
    assert scratch_target(client, "shop")["warning"] is None
    outside = scratch_target(client, "shop", tmp_path / "shop")["warning"]
    assert outside == runtime.OUTSIDE_WORKSPACE.format(folder=tmp_path / "projects")


def test_no_git_in_the_target_is_the_author_with_its_hint(
    client, git_config, tmp_path, monkeypatch
):
    monkeypatch.setattr(git_workspace.platform, "system", lambda: "Linux")
    bin_dir = _git_script(tmp_path, monkeypatch, None)
    info = scratch_target(client, "shop", tmp_path / "shop")
    assert (info["name"], info["state"], info["text"]) == ("shop", None, None)
    assert info["author"] == {
        "text": f"git is not installed or not on PATH ({bin_dir})",
        "hint": {
            "text": "Install git (or with your distribution's package manager):",
            "command": "sudo apt install git",
        },
    }


def test_a_git_config_git_cannot_read_is_the_author(client, git_config, tmp_path):
    git_config.write_text("[user\n")
    info = scratch_target(client, "shop", tmp_path / "shop")
    assert info["author"]["text"].startswith("git cannot read its config: ")
    assert info["author"]["hint"] is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
def test_a_folder_lado_may_not_read_is_its_text(client, git_config, tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        info = scratch_target(client, "shop", locked)
    finally:
        locked.chmod(0o700)
    assert info["state"] is None
    assert info["text"].startswith(f"cannot look at {locked}: ")


def test_a_relative_folder_for_a_fresh_start_is_400(client, git_config):
    answer = client.get("/api/scratch-target", params={"text": "x", "path": "some/where"})
    assert answer.status_code == 400 and "full path" in answer.json()["detail"]


def start_scratch(client, path, **given):
    return client.post(
        "/api/sessions", json={"where": {"kind": "scratch", "path": str(path)}, **given}
    )


def test_a_fresh_start_from_the_api(client, git_config, tmp_path, fake_tmux):
    path = tmp_path / "lado" / "sait-kofeini"
    answer = start_scratch(client, path, name="sait-kofeini", title="Сайт кофейни", provider="kilo")
    assert answer.status_code == 200, answer.text
    sess = answer.json()["session"]
    assert (sess["name"], sess["repo"], sess["title"]) == (
        "sait-kofeini",
        os.path.realpath(path),
        "Сайт кофейни",
    )
    assert runtime.check_repo(str(path)) == os.path.realpath(path)


def test_a_fresh_start_refused_before_the_repository_is_400_and_makes_nothing(
    client, git_config, tmp_path, repo, fake_tmux
):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("x")
    answer = start_scratch(client, tmp_path / "notes", name="notes", provider="kilo")
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        f"{tmp_path / 'notes'} is not empty: choose a new or empty folder",
    )
    assert not (tmp_path / "notes" / ".git").exists()
    runtime.start_session(str(repo), "shop", None, provider="claude")
    answer = start_scratch(client, tmp_path / "shop", name="shop", provider="kilo")
    assert answer.status_code == 400 and 'session "shop" was started in' in answer.json()["detail"]
    git_config.write_text("")
    answer = start_scratch(client, tmp_path / "cafe", name="cafe", provider="kilo")
    assert answer.status_code == 400 and "user.name or user.email" in answer.json()["detail"]
    assert not (tmp_path / "shop").exists() and not (tmp_path / "cafe").exists()


def test_a_fresh_start_without_the_login_is_400_and_makes_no_folder(
    client, git_config, tmp_path, fake_tmux, cli_logins
):
    cli_logins.logged_out()
    answer = start_scratch(client, tmp_path / "shop", name="shop", provider="claude")
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "Claude Code is not logged in, so the session was not started: log in in LADO's UI "
        "(Settings → Agent CLIs, `lado ui`), or set CLAUDE_CODE_OAUTH_TOKEN as "
        "LADO's secret or a project secret",
    )
    assert not (tmp_path / "shop").exists()
    assert state.get_session("shop") is None


def _lacking_kit(tmp_path) -> None:
    """Kit sdlc, installed, whose role analyst uses skill tracker, which it expects and no
    kit provides."""
    kit = _kit(
        tmp_path / "kits", "sdlc", "name: sdlc\nversion: 1.0.0\nexpects:\n  skills: [tracker]\n"
    )
    (kit / "agents").mkdir()
    (kit / "agents" / "analyst.md").write_text(
        "---\nname: analyst\ndescription: a\nskills: [tracker]\n---\nA.\n"
    )
    agent_helpers.install_kit(kit)


LACKING = 'kit "sdlc" expects skill "tracker", which no kit of the session provides'


def test_a_fresh_start_a_kit_refuses_is_400_and_makes_no_folder(
    client, git_config, tmp_path, fake_tmux
):
    _lacking_kit(tmp_path)
    path = tmp_path / "lado" / "rc-check"
    answer = start_scratch(client, path, name="rc-check", kits=["sdlc"], provider="kilo")
    assert answer.status_code == 400
    assert answer.json()["detail"]["message"].startswith(LACKING)
    assert not (tmp_path / "lado").exists()
    assert state.list_sessions() == []


def test_a_setup_a_kit_refuses_is_400_and_leaves_the_folder(
    client, git_config, tmp_path, fake_tmux
):
    _lacking_kit(tmp_path)
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    answer = start_setup(client, notes, kits=["sdlc"], provider="kilo")
    assert answer.status_code == 400
    assert answer.json()["detail"]["message"].startswith(LACKING)
    assert os.listdir(notes) == ["a.txt"]


def test_a_new_session_or_a_resume_without_the_login_is_400(client, repo, fake_tmux, cli_logins):
    cli_logins.logged_out()
    answer = launch(client, repo, name="s", kits=["default"], provider="claude")
    assert answer.status_code == 400
    assert "so the session was not started" in answer.json()["detail"]
    assert state.get_session("s") is None
    cli_logins.logged_in()
    assert launch(client, repo, name="s", kits=["default"], provider="claude").status_code == 200
    runtime.stop_session("s")
    cli_logins.logged_out()
    answer = client.post("/api/sessions/s/resume", json={})
    assert answer.status_code == 400
    assert "so the session was not resumed" in answer.json()["detail"]
    assert state.get_session("s").stopped_at
    # Another CLI resumes it.
    answer = client.post("/api/sessions/s/resume", json={"provider": "kilo"})
    assert answer.status_code == 200, answer.text


def window_fails(monkeypatch, before=None):
    """The supervisor's window does not open: a start refused once its folder is there;
    `before` runs first."""

    def fails(*args, **kwargs):
        if before is not None:
            before()
        raise runtime.LadoError("tmux could not open the window")

    monkeypatch.setattr(tmux, "new_session", fails)


def test_a_fresh_start_refused_after_the_repository_removes_it_unused(
    client, git_config, tmp_path, fake_tmux, monkeypatch
):
    window_fails(monkeypatch)
    answer = start_scratch(client, tmp_path / "lado" / "shop", name="shop", provider="kilo")
    assert (answer.status_code, answer.json()["detail"]) == (400, "tmux could not open the window")
    assert not (tmp_path / "lado").exists()


def test_a_fresh_start_refused_after_the_repository_keeps_it_changed(
    client, git_config, tmp_path, fake_tmux, monkeypatch
):
    window_fails(monkeypatch, lambda: (tmp_path / "shop" / "notes.md").write_text("x"))
    answer = start_scratch(client, tmp_path / "shop", name="shop", provider="kilo")
    assert answer.status_code == 400
    assert runtime.check_repo(str(tmp_path / "shop")) == os.path.realpath(tmp_path / "shop")


def test_an_empty_folder_in_the_folder_check(client, git_config, tmp_path):
    (tmp_path / "empty").mkdir()
    info = folder(client, tmp_path / "empty")
    assert (info["ok"], info["problem_kind"], info["scratch"]) == (False, "not_repo", True)
    assert folder(client, tmp_path / "new")["scratch"] is True  # missing


def test_a_folder_that_cannot_start_from_scratch(client, git_config, tmp_path, repo):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("x")
    assert folder(client, tmp_path / "notes")["scratch"] is False
    assert folder(client, repo / "nope")["scratch"] is False  # missing, inside a repository
    assert folder(client, repo)["scratch"] is False


# The set-up of a plain folder (capability folder-setup)


def test_a_folder_of_files_has_its_setup(client, git_config, tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("hello")
    (tmp_path / "notes" / ".env").write_text("KEY=1")
    info = folder(client, tmp_path / "notes")
    assert (info["problem_kind"], info["scratch"]) == ("not_repo", False)
    assert (info["default_name"], info["free_name"], info["name_state"]) == (
        "notes",
        "notes",
        "free",
    )
    assert info["setup"] == {
        "files": 1,
        "bytes": 5,
        "left_out": [{"path": ".env", "reason": "secret", "size": 5, "line": "/.env"}],
        "refusal": None,
        "author": None,
        "make": "git init && git add -A && git commit -m 'First commit'",
        "max_files": 20_000,
    }
    assert not (tmp_path / "notes" / ".git").exists()


def test_a_name_text_cannot_carry_is_a_refusal_not_a_server_error(client, git_config, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    agent_helpers.bytes_name(notes, b".env\xff")
    setup = folder(client, notes)["setup"]
    assert (setup["refusal"]["kind"], setup["refusal"]["line"]) == ("odd_name", ".env\\udcff")
    assert setup["left_out"] == []


def test_a_start_refused_after_the_setup_keeps_the_repository(
    client, git_config, tmp_path, fake_tmux, monkeypatch
):
    window_fails(monkeypatch)
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    answer = start_setup(client, notes, provider="kilo")
    assert answer.status_code == 400, answer.text
    assert runtime.check_repo(str(notes)) == os.path.realpath(notes)


def test_a_name_of_another_folders_session_is_refused_before_the_setup(
    client, git_config, tmp_path, repo, fake_tmux
):
    runtime.start_session(str(repo), "notes", None, provider="kilo")
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    answer = start_setup(client, notes, provider="kilo")
    assert answer.status_code == 400
    assert 'session "notes" was started in' in answer.json()["detail"]
    assert sorted(os.listdir(notes)) == ["a.txt"]


def test_the_setup_says_when_git_has_no_author(client, git_config, tmp_path):
    git_config.write_text("")
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("hello")
    assert folder(client, tmp_path / "notes")["setup"]["author"] == NO_AUTHOR
    state.set_commit_author("Ann Lee", "ann@example.com")
    assert folder(client, tmp_path / "notes")["setup"]["author"] is None


def test_an_empty_folder_and_a_repository_have_no_setup(client, git_config, tmp_path, repo):
    (tmp_path / "empty").mkdir()
    assert folder(client, tmp_path / "empty")["setup"] is None
    assert folder(client, repo)["setup"] is None
    assert folder(client, tmp_path / "missing")["setup"] is None


def start_setup(client, path, **given):
    where = {"kind": "setup", "path": str(path), "include": given.pop("include", [])}
    return client.post("/api/sessions", json={"where": where, **given})


def test_a_setup_and_start_from_the_api(client, git_config, tmp_path, fake_tmux):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    (notes / ".env").write_text("KEY=1")
    answer = start_setup(client, notes, provider="kilo")
    assert answer.status_code == 200, answer.text
    assert answer.json()["session"]["name"] == "notes"
    assert runtime.check_repo(str(notes)) == os.path.realpath(notes)
    assert (notes / ".gitignore").read_text() == "/.env\n"


def test_a_setup_refused_is_400_and_leaves_the_folder(client, git_config, tmp_path, fake_tmux):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    (notes / "old").mkdir()
    subprocess.run(["git", "-C", str(notes / "old"), "init", "-q"], check=True)
    answer = start_setup(client, notes, provider="kilo", include=["old/"])
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        "old/ is not a file the set-up can take in",
    )
    assert sorted(os.listdir(notes)) == ["a.txt", "old"]
    wrong = client.post(
        "/api/sessions", json={"where": {"kind": "folder", "path": str(notes), "include": []}}
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"] == 'where of kind "folder" takes no include'


# Projects (openspec change sessions-in-projects)


@pytest.fixture
def shop(tmp_path, monkeypatch, git_config):
    """The workspace <tmp>/ws holding app, and the project shop titled Shop with its
    repository frontend; the project's folder."""
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    agent_helpers.init_repo(tmp_path / "ws" / "app")
    projects.create("shop", "Shop")
    agent_helpers.init_repo(projects.folder("shop") / "frontend")
    return projects.folder("shop")


IN_SHOP = "{} belongs to the project Shop: start a session in the project"


def test_a_setup_in_a_project_is_refused_before_its_repository(client, shop, fake_tmux):
    notes = shop / "notes"
    notes.mkdir()
    (notes / "a.txt").write_text("hello")
    answer = start_setup(client, notes, provider="kilo")
    assert (answer.status_code, answer.json()["detail"]) == (400, IN_SHOP.format(notes))
    assert os.listdir(notes) == ["a.txt"]


def test_a_folder_in_a_project_is_refused_before_git(client, shop):
    (shop / "frontend" / "src").mkdir()
    path = shop / "frontend"
    assert folder(client, path) == {
        "path": str(path),
        "ok": False,
        "problem": IN_SHOP.format(path),
        "root": None,
        "branch": None,
        "problem_kind": "in_project",
        "hint": {
            "text": "Start a session in the project:",
            "command": "lado start --project shop --repo frontend",
        },
        "subfolders": [],
        "default_name": None,
        "free_name": None,
        "name_state": None,
        "provider": None,
        "warning": None,
        "scratch": False,
        "setup": None,
        "project": {"id": "shop", "title": "Shop", "repo": "frontend"},
        "commit_author": None,
    }
    notes = folder(client, shop / "notes")  # missing: no fresh start there either
    assert (notes["problem_kind"], notes["scratch"]) == ("in_project", False)
    assert notes["hint"] == {
        "text": "Add a repository to the project:",
        "command": "lado project repo add shop --new notes",
    }


def test_the_workspace_hints_no_projects_folder_of_lados(client, shop, tmp_path):
    assert folder(client, tmp_path / "ws")["subfolders"] == ["app"]


def test_the_humans_own_projects_folder_is_hinted(client, tmp_path, monkeypatch, git_config):
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    agent_helpers.init_repo(tmp_path / "ws" / "projects" / "notes")
    assert folder(client, tmp_path / "ws")["subfolders"] == ["projects"]
    assert folder(client, tmp_path / "ws" / "projects" / "notes")["ok"] is True


def test_recent_folders_list_a_projects_repository_as_the_project(
    client, shop, tmp_path, fake_tmux
):
    runtime.start_session(None, None, None, provider="claude", project="shop", repo_name="frontend")
    runtime.start_session(str(tmp_path / "ws" / "app"), None, None, provider="claude")
    recent = client.get("/api/folders/recent").json()
    assert [(r["path"], r["project"]) for r in recent] == [
        (str(tmp_path / "ws" / "app"), None),
        (str(shop / "frontend"), {"id": "shop", "title": "Shop", "repo": "frontend"}),
    ]


def test_recent_folders_leave_out_a_projects_folder_that_is_no_repository_of_it(
    client, shop, fake_tmux
):
    runtime.start_session(None, None, None, provider="claude", project="shop", repo_name="frontend")
    # The repository's git is gone: the folder is no repository of the project any more.
    shutil.rmtree(shop / "frontend" / ".git")
    assert client.get("/api/folders/recent").json() == []


def test_recent_folders_leave_out_a_folder_that_is_gone(client, tmp_path, fake_tmux):
    gone = agent_helpers.init_repo(tmp_path / "gone")
    runtime.start_session(str(gone), None, None, provider="claude")
    shutil.rmtree(gone)
    assert client.get("/api/folders/recent").json() == []


def test_a_start_in_a_project_without_it_is_400_and_starts_nothing(client, shop, fake_tmux):
    answer = launch(client, shop / "frontend", provider="kilo")
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        IN_SHOP.format(shop / "frontend"),
    )
    answer = start_scratch(client, shop / "site", name="site", provider="kilo")
    assert (answer.status_code, answer.json()["detail"]) == (400, IN_SHOP.format(shop / "site"))
    assert state.list_sessions() == [] and not (shop / "site").exists()


def test_the_scratch_target_in_a_project(client, shop):
    target = client.get(
        "/api/scratch-target", params={"text": "Site", "path": str(shop / "site")}
    ).json()
    assert (target["state"], target["text"]) == ("in_project", IN_SHOP.format(shop / "site"))
    assert target["hint"] == {
        "text": "Add a repository to the project:",
        "command": "lado project repo add shop --new site",
    }
    assert target["project"] == {"id": "shop", "title": "Shop", "repo": None}
    other = client.get("/api/scratch-target", params={"text": "Site"}).json()
    assert (other["state"], other["hint"], other["project"]) == ("new", None, None)


def test_a_project_with_its_repositories(client, shop):
    subprocess.run(
        ["git", "-C", str(shop / "frontend"), "remote", "add", "origin", "https://t@h.example/f"],
        check=True,
    )
    (shop / "notes").mkdir()
    answer = client.get("/api/projects/shop")
    assert answer.status_code == 200, answer.text
    test_author = {"name": "LADO test", "email": "test@lado.invalid"}
    assert answer.json() == {
        "id": "shop",
        "title": "Shop",
        "folder": str(shop),
        "found": True,
        "repos": [
            {
                "name": "frontend",
                "path": str(shop / "frontend"),
                "remote": "https://h.example/f",
                "branch": "main",
                "commit_author": {"author": test_author, "source": "git"},
            }
        ],
        "variables": [],
        "secrets": [],
        "running": [],
        "overrides": [],
        "unused": [],
        "author": None,
        "author_variables": [],
        "commit_author": {"author": test_author, "source": "git"},
    }
    assert client.get("/api/projects/nope").status_code == 404


def test_no_project_without_a_database(client, lado_home):
    assert client.get("/api/projects/shop").status_code == 404
    assert not (lado_home / "lado.db").exists()


def _models(monkeypatch, name, *models):
    """`name`'s CLI lists `models` from now on, a list kept before forgotten (as after the
    CLI's update or the kept time, lado.model_lists); how often it was asked, in the list
    returned."""
    asked = []

    def model_list(self, env):
        asked.append(env)
        return providers.base.ModelList(models=models, command=f"{name} models")

    monkeypatch.setattr(type(providers.get(name)), "model_list", model_list)
    model_lists.forget()
    return asked


def test_a_session_starts_with_a_model(client, repo, fake_tmux, monkeypatch):
    _models(monkeypatch, "kilo", "kilo/a")
    answer = launch(client, repo, name="s", provider="kilo", model="kilo/a")
    assert answer.status_code == 200, answer.text
    assert answer.json()["session"]["model"] == "kilo/a"
    assert state.get_session("s").power == state.PowerTable.single("kilo", "kilo/a")
    answer = launch(client, repo, name="t", provider="kilo", model="kilo/z")
    assert answer.status_code == 409
    assert answer.json()["detail"] == {
        "message": "kilo/z is not in Kilo CLI's list of models; kilo models prints the list",
        "field": "model",
        "text": "kilo/z is not in Kilo CLI's list of models",
        "short": "kilo/z is not in Kilo CLI's list of models",
        "peek": "not in its list",
        "retry": True,
    }
    assert state.get_session("t") is None


def test_an_empty_model_of_a_new_session_is_the_cli_s_settings(
    client, repo, fake_tmux, monkeypatch
):
    answer = launch(client, repo, name="s", provider="kilo", model="")
    assert answer.status_code == 200, answer.text
    assert answer.json()["session"]["model"] == ""
    assert state.get_session("s").power == state.PowerTable.single("kilo", "")


def test_a_kept_model_refused_at_a_resume_is_the_field_s(client, repo, fake_tmux, monkeypatch):
    _models(monkeypatch, "kilo", "kilo/a")
    runtime.start_session(str(repo), "s", None, provider="kilo", model="kilo/a")
    runtime.stop_session("s")
    _models(monkeypatch, "kilo", "kilo/b")
    answer = client.post("/api/sessions/s/resume", json={})
    assert answer.status_code == 409
    assert answer.json()["detail"]["field"] == "model"
    assert answer.json()["detail"]["message"].endswith("or --model <model> for another")


def _saved(name="Локальная Qwen", cli="opencode", model="qwen3-8b", address="http://localhost:1"):
    server = state.add_model_server(
        "lm", "LM Studio дома", address, "LM Studio", [providers.base.CHAT_COMPLETIONS]
    )
    return state.add_model(name, cli, model, server.id)


def _server_answers(monkeypatch, *models, limits=None):
    chat = frozenset([providers.base.CHAT_COMPLETIONS])
    monkeypatch.setattr(
        model_settings,
        "probe_saved",
        lambda server: model_servers.Probe(server.address, False, "LM Studio", chat, models),
    )
    monkeypatch.setattr(model_servers, "context_limits", lambda root, key: limits or {})


def _server_silent(monkeypatch):
    def probe(server):
        raise model_servers.ProbeError(
            f"{server.address} does not answer (refused)", silent="refused"
        )

    monkeypatch.setattr(model_settings, "probe_saved", probe)


CHECK = "/api/session-model/check"


def test_the_typed_check_of_a_name_the_kept_list_lacks_reads_nothing_again(
    client, monkeypatch, fake_clis
):
    asked = _models(monkeypatch, "kilo", "kilo/a")
    for typed in ("kilo/a", "kilo/ne", "kilo/new"):
        client.post(CHECK, json={"cli": "kilo", "model": typed})
    assert len(asked) == 1


def test_the_check_of_the_cli_s_settings_asks_nothing(client, monkeypatch):
    _server_silent(monkeypatch)
    found = client.post(CHECK, json={"cli": "opencode", "model": ""}).json()
    assert found["kind"] == "default"


def test_the_check_of_a_model_on_a_server_says_it_answers(client, monkeypatch, fake_clis):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    _saved()
    _server_answers(monkeypatch, "qwen3-8b")
    found = client.post(CHECK, json={"cli": "opencode", "model": "Локальная Qwen"}).json()
    assert (found["kind"], found["server"]) == ("ok", "LM Studio дома")
    assert found["text"] == "LM Studio дома lists qwen3-8b among its models."
    assert found["warnings"] == []


def test_the_check_of_a_silent_server_says_what_the_window_shows(client, monkeypatch, fake_clis):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    _saved()
    _server_silent(monkeypatch)
    found = client.post(CHECK, json={"cli": "opencode", "model": "Локальная Qwen"}).json()
    assert found["kind"] == "refused"
    assert found["text"] == (
        "LM Studio дома does not answer (refused); qwen3-8b is on it. Start the server or pick "
        "another model."
    )
    assert found["short"] == "LM Studio дома does not answer"
    assert (found["peek"], found["retry"]) == ("not answering", True)
    assert found["server"] == "LM Studio дома"


def test_the_check_warns_of_a_key_over_http_of_the_chosen_model_only(
    client, monkeypatch, fake_clis
):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    saved = _saved(address="http://llm.example.com")
    model_settings._write_key(saved.server, "KEY-CANARY")
    _server_answers(monkeypatch, "qwen3-8b", limits={"qwen3-8b": providers.base.Limit(65536)})
    asked = {"cli": "opencode", "model": "Локальная Qwen"}
    answer = client.post(CHECK, json=asked)
    assert answer.json()["warnings"] == [
        "The key of LM Studio дома goes unencrypted (http) to an address outside your machine "
        "and network."
    ]
    assert answer.json()["peek"] == "key over http"
    assert "KEY-CANARY" not in answer.text
    asked["model"] = "opencode/big-pickle"
    assert client.post(CHECK, json=asked).json()["warnings"] == []


def test_the_check_warns_of_a_context_too_small_and_lets_the_start_go(
    client, monkeypatch, fake_clis
):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    _saved()
    limits = {"qwen3-8b": providers.base.Limit(16000)}
    _server_answers(monkeypatch, "qwen3-8b", limits=limits)
    found = client.post(CHECK, json={"cli": "opencode", "model": "Локальная Qwen"}).json()
    assert found["kind"] == "ok"
    assert found["warnings"] == [
        "Локальная Qwen on LM Studio дома has a context of 16,000 tokens; OpenCode needs about "
        "32,768 for its instructions and tools: load the model with a larger context (lms load "
        '--context-length); see "What to expect of a small model" in docs/install.md'
    ]
    assert found["peek"] == "context too small"


def test_two_warnings_are_both_named_for_the_folded_advanced(client, monkeypatch, fake_clis):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    saved = _saved(address="http://llm.example.com")
    model_settings._write_key(saved.server, "KEY-CANARY")
    limits = {"qwen3-8b": providers.base.Limit(16000)}
    _server_answers(monkeypatch, "qwen3-8b", limits=limits)
    found = client.post(CHECK, json={"cli": "opencode", "model": "Локальная Qwen"}).json()
    assert len(found["warnings"]) == 2
    assert found["peek"] == "key over http, context too small"


def test_the_check_of_a_public_server_s_unknown_context_warns_in_the_folded_advanced(
    client, monkeypatch, fake_clis
):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    _saved(address="https://llm.example.com")
    _server_answers(monkeypatch, "qwen3-8b", limits={})
    found = client.post(CHECK, json={"cli": "opencode", "model": "Локальная Qwen"}).json()
    assert found["kind"] == "ok"
    assert found["warnings"] == [
        "Локальная Qwen on LM Studio дома: the server reports no context for it, so the agent "
        'compacts late and its answers have no limit; see "A cloud provider" in docs/install.md'
    ]
    assert found["peek"] == "context unknown"


def test_the_check_of_a_model_of_enough_or_unknown_context_does_not_warn(
    client, monkeypatch, fake_clis
):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    server_launch.forget_model_lists()
    _saved()
    asked = {"cli": "opencode", "model": "Локальная Qwen"}
    _server_answers(monkeypatch, "qwen3-8b", limits={"qwen3-8b": providers.base.Limit(32768)})
    assert client.post(CHECK, json=asked).json()["warnings"] == []
    _server_answers(monkeypatch, "qwen3-8b")
    assert client.post(CHECK, json=asked).json()["warnings"] == []


def _logins(client) -> dict[str, tuple[bool, bool]]:
    """Each provider's (login_missing, starts_on_server)."""
    found = _by_name(client.get("/api/providers"))
    return {n: (p["login_missing"], p["starts_on_server"]) for n, p in found.items()}


def test_claude_code_with_a_saved_model_of_a_server_starts_on_it_without_its_login(
    client, cli_logins, fake_clis
):
    """openspec change window-server-model-without-login: a saved model, the default or not."""
    cli_logins.logged_out()
    assert _logins(client)["claude"] == (True, False)
    saved = _saved("CloudClaude", "claude", "gw-opus")
    assert _logins(client)["claude"] == (True, True)
    state.set_cli_default(state.ModelRef("claude", saved.id, None))
    assert _logins(client)["claude"] == (True, True)
    cli_logins.logged_in()
    assert _logins(client)["claude"] == (False, False)


def test_codex_with_a_saved_model_of_a_server_starts_on_it_without_its_login(
    client, cli_logins, fake_clis, codex_home
):
    cli_logins.answer("codex", 1, "", "Not logged in\n")
    assert _logins(client)["codex"] == (True, False)
    _saved("CloudCodex", "codex", "gw-codex")
    assert _logins(client)["codex"] == (True, True)


def test_a_cli_that_needs_no_login_on_a_server_never_starts_on_it_without_one(
    client, cli_logins, fake_clis
):
    cli_logins.answer("kilo", 1, "", "")
    cli_logins.answer("opencode", 1, "", "")
    _saved("Локальная Qwen", "opencode", "qwen3-8b")
    state.add_model("Kilo Qwen", "kilo", "qwen3-8b", "lm")
    found = _logins(client)
    assert (found["opencode"], found["kilo"]) == ((False, False), (False, False))


def test_the_check_of_a_server_s_type_the_cli_refuses_has_no_way_to_try_again(
    client, monkeypatch, fake_clis
):
    _models(monkeypatch, "codex", "gpt-5")
    server_launch.forget_model_lists()
    _saved("Шлюз GPT", "codex", "gw-gpt")
    found = client.post(CHECK, json={"cli": "codex", "model": "Шлюз GPT"}).json()
    assert found["kind"] == "refused" and not found["retry"]
    assert found["text"].startswith(
        "Шлюз GPT is on the model server LM Studio дома; LM Studio дома does not suit Codex CLI"
    )


def _cloud_claude(monkeypatch):
    """CloudClaude, Claude Code's saved model on a gateway that speaks Anthropic's API."""
    apis = [providers.base.ANTHROPIC_MESSAGES]
    server = state.add_model_server("gw", "OpenRouter", "http://localhost:1", "", apis)
    monkeypatch.setattr(
        model_settings,
        "probe_saved",
        lambda s: model_servers.Probe(s.address, False, "", frozenset(apis), ("gw-opus",)),
    )
    monkeypatch.setattr(model_servers, "context_limits", lambda root, key: {})
    return state.add_model("CloudClaude", "claude", "gw-opus", server.id)


def test_the_check_of_a_built_in_model_without_the_login_is_refused(
    client, cli_logins, monkeypatch, fake_clis
):
    """openspec change window-server-model-without-login: the login a start would check."""
    _models(monkeypatch, "claude", "opus", "sonnet")
    server_launch.forget_model_lists()
    _cloud_claude(monkeypatch)
    cli_logins.logged_out()
    found = client.post(CHECK, json={"cli": "claude", "model": "opus"}).json()
    assert (found["kind"], found["login"], found["retry"]) == ("refused", True, False)
    assert found["text"] == (
        "Claude Code is not logged in, so it cannot run opus: pick a model of your server, "
        "or log in first."
    )
    assert (found["short"], found["peek"]) == ("Claude Code is not logged in", "needs login")
    cli_logins.calls.clear()
    found = client.post(CHECK, json={"cli": "claude", "model": "CloudClaude"}).json()
    assert (found["kind"], found["login"]) == ("ok", False)
    assert [argv for argv, _ in cli_logins.calls if argv[1:3] == ["auth", "status"]] == []
    cli_logins.logged_in()
    found = client.post(CHECK, json={"cli": "claude", "model": "opus"}).json()
    assert (found["kind"], found["login"]) == ("ok", False)


def test_the_check_of_an_unknown_cli_is_a_refusal(client):
    found = client.post(CHECK, json={"cli": "nope", "model": "x"}).json()
    assert found["kind"] == "refused"


def test_a_session_says_its_model_by_its_entry_live(client, repo, fake_tmux, monkeypatch):
    _models(monkeypatch, "opencode", "opencode/big-pickle")
    saved = _saved()
    _server_answers(monkeypatch, "qwen3-8b")
    runtime.start_session(str(repo), "s", None, provider="opencode", model="Локальная Qwen")
    state.rename_model(saved.name, "Qwen дома")
    found = client.get("/api/sessions").json()[0]
    assert (found["model"], found["model_missing"]) == ("Qwen дома", False)
    state.remove_model("Qwen дома")
    found = client.get("/api/sessions").json()[0]
    assert (found["model"], found["model_missing"]) == ("Локальная Qwen", True)


def test_a_session_whose_table_cannot_be_read_is_listed(client, repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    with state.connect() as db:
        db.execute("UPDATE sessions SET power = 'not json' WHERE name = 's'")
    found = client.get("/api/sessions").json()[0]
    assert (found["name"], found["model"], found["model_missing"]) == ("s", None, False)


def test_a_resume_keeps_changes_or_drops_the_model(client, repo, fake_tmux, monkeypatch):
    _models(monkeypatch, "kilo", "kilo/a", "kilo/b")
    runtime.start_session(str(repo), "s", None, provider="kilo", model="kilo/a")
    runtime.stop_session("s")
    assert client.get("/api/sessions").json()[0]["model"] == "kilo/a"
    answer = client.post("/api/sessions/s/resume", json={})
    assert (answer.json()["changes"], answer.json()["session"]["model"]) == ([], "kilo/a")
    runtime.stop_session("s")
    answer = client.post("/api/sessions/s/resume", json={"model": "kilo/b"})
    assert answer.json()["changes"] == ["model: kilo kilo/a -> kilo kilo/b"]
    runtime.stop_session("s")
    answer = client.post("/api/sessions/s/resume", json={"model": ""})
    assert answer.json()["changes"] == ["model: kilo kilo/b -> Kilo CLI's settings"]
    assert answer.json()["session"]["model"] == ""


CHOICES = "/api/providers/{}/model-choices"


@pytest.mark.parametrize(
    ("model", "kind", "text"),
    [
        ("", "default", "empty: Kilo CLI's default model; type or pick one of its models"),
        ("kilo/a", "ok", "in Kilo CLI's list of models"),
        ("kilo/z", "refused", "kilo/z is not in Kilo CLI's list of models"),
    ],
)
def test_a_provider_s_models_and_the_check_of_one(client, monkeypatch, model, kind, text):
    _models(monkeypatch, "kilo", "kilo/a", "kilo/b")
    answer = client.get(CHOICES.format("kilo"), params={"model": model})
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert (found["aliases"], found["models"], found["why"]) == ([], ["kilo/a", "kilo/b"], "")
    assert found["check"] == {"kind": kind, "text": text, "field": "", "name": ""}


def test_a_provider_s_aliases_and_no_list(client):
    found = client.get(CHOICES.format("claude"), params={"model": "x-1"}).json()
    assert "opus" in found["aliases"]
    assert (found["models"], found["check"]["kind"]) == (None, "warn")
    assert found["why"] == "Claude Code gives no list of models beyond its aliases"


def test_the_server_keeps_a_provider_s_list_a_while(client, monkeypatch):
    asked = _models(monkeypatch, "kilo", "kilo/a")
    clock = [1000.0]
    monkeypatch.setattr(model_lists, "clock", lambda: clock[0])
    server_launch.forget_model_lists()
    client.get(CHOICES.format("kilo"), params={"model": "kilo/a"})
    client.get(CHOICES.format("kilo"), params={"model": "kilo/b"})
    assert len(asked) == 1
    clock[0] += model_lists.KEPT + 1
    client.get(CHOICES.format("kilo"), params={"model": "kilo/a"})
    assert len(asked) == 2


def test_read_again_in_the_launch_window_feeds_list_models(client, repo, fake_tmux, monkeypatch):
    runtime.start_session(str(repo), "s", None, provider="kilo")
    asked = _models(monkeypatch, "kilo", "kilo/a")
    client.get(CHOICES.format("kilo"), params={"fresh": True})
    assert len(asked) == 1
    [kilo] = runtime.list_models("s", "kilo")["clis"]
    assert (kilo["builtin"], len(asked)) == (["kilo/a"], 1)


def test_the_server_reads_again_a_list_it_could_not_read(client, monkeypatch):
    answers = [
        providers.base.ModelList(why="kilo models failed"),
        providers.base.ModelList(models=("kilo/a",), command="kilo models"),
    ]
    monkeypatch.setattr(type(providers.get("kilo")), "model_list", lambda self, env: answers[0])
    server_launch.forget_model_lists()
    found = client.get(CHOICES.format("kilo"), params={"model": "kilo/a"}).json()
    assert found["check"]["kind"] == "warn"
    answers.pop(0)
    found = client.get(CHOICES.format("kilo"), params={"model": "kilo/a"}).json()
    assert (found["models"], found["check"]["kind"]) == (["kilo/a"], "ok")


def test_an_unknown_provider_s_models_are_404(client):
    assert client.get(CHOICES.format("nope")).status_code == 404
