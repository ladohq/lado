import dataclasses
import os
import pwd
import re
import shlex
import socket
import sqlite3
import time
from types import SimpleNamespace

import agent_helpers
import certificates
import fake_git_api
import fake_model_server
import pytest

from lado import (
    __version__,
    agent_env,
    artifacts,
    artifacts_local,
    doctor,
    git_kinds,
    git_servers,
    gui_session,
    logins,
    model_servers,
    model_settings,
    project_secrets,
    projects,
    providers,
    runtime,
    state,
    update,
)
from lado.gui_session import Place
from lado.providers import claude, codex, kilo, opencode


def _versions(
    monkeypatch,
    kilo_version=f"{kilo.TESTED_VERSION}.1",
    claude_version=f"{claude.TESTED_VERSION} (Claude Code)",
    tmux_version="tmux 3.7c",
    opencode_version=f"{opencode.TESTED_VERSION}.34",
    codex_version=f"codex-cli {codex.TESTED_VERSION}.0",
):
    versions = {
        "kilo": kilo_version,
        "claude": claude_version,
        "codex": codex_version,
        "tmux": tmux_version,
        "opencode": opencode_version,
    }
    monkeypatch.setattr(
        doctor, "_tool_version", lambda path, flag, timeout=None: versions.get(path, "v1")
    )


@pytest.fixture(autouse=True)
def _own_git_config(git_config):
    """The `git author` check reads the test's git config, never the user's."""
    return git_config


def test_all_checks_pass_when_tools_are_on_path(tmp_path, monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setenv("LADO_REPOS", str(tmp_path))  # a workspace made
    monkeypatch.setattr(gui_session.sys, "platform", "linux")  # its check: below
    checks = doctor.run_checks(which=lambda cmd: cmd)
    names = [
        "LADO",
        "LADO's folder",
        "Python",
        "tmux",
        "git",
        "git author",
        "GitHub login",  # the takeover not run yet: an info line
        "Workspace",
        "Agent environment",
        "Agent config folders",
        "Artifacts",
        "Claude Code",
        "Claude Code login",
        "Codex CLI",
        "Codex CLI login",
        "Kilo CLI",
        "Kilo CLI login",
        "OpenCode",
        "OpenCode login",
    ]
    assert [c.name for c in checks] == names
    # The logins are their own tests' (test_a_login_line_per_installed_cli).
    assert all(c.level == doctor.OK for c in checks if not c.name.endswith(" login"))


def test_outside_lists_names_and_files_not_used(tmp_path, monkeypatch):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "YOUGILE_API_KEY").write_text("canary-1")
    (folder / "GH_TOKEN").write_text("canary-2")
    (folder / "a-b").write_text("canary-3")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    check = doctor.check_outside()
    assert check == doctor.Check(
        "Variables from outside",
        doctor.WARN,
        f"{folder}: GH_TOKEN, YOUGILE_API_KEY; a-b not used: not a variable name",
    )
    assert "Variables from outside" in [c.name for c in doctor.run_checks(which=lambda c: c)]


def test_outside_ok_none_and_no_folder(tmp_path, monkeypatch):
    name = "Variables from outside"
    monkeypatch.setenv("LADO_ENV_DIR", str(tmp_path))
    assert doctor.check_outside() == doctor.Check(name, doctor.OK, f"{tmp_path}: none")
    (tmp_path / "KEY").write_text("v")
    assert doctor.check_outside() == doctor.Check(name, doctor.OK, f"{tmp_path}: KEY")
    monkeypatch.setenv("LADO_ENV_DIR", str(tmp_path / "x"))
    assert doctor.check_outside() == doctor.Check(name, doctor.INFO, f"{tmp_path / 'x'}: no folder")
    monkeypatch.setenv("LADO_ENV_DIR", str(tmp_path))
    if os.geteuid() != 0:  # root lists any folder
        tmp_path.chmod(0)
        try:
            check = doctor.check_outside()
        finally:
            tmp_path.chmod(0o700)
        assert (check.level, check.detail.split(": cannot")[0]) == (
            doctor.WARN,
            f"variable folder {tmp_path} (LADO_ENV_DIR) not used",
        )
    monkeypatch.setenv("LADO_ENV_DIR", "rel")
    assert doctor.check_outside() == doctor.Check(
        name, doctor.WARN, "variable folder rel (LADO_ENV_DIR) not used: not an absolute path"
    )
    monkeypatch.setenv("LADO_ENV_DIR", "")
    assert doctor.check_outside() is None
    monkeypatch.delenv("LADO_ENV_DIR")
    assert doctor.check_outside() is None
    assert "Variables from outside" not in [c.name for c in doctor.run_checks(which=lambda c: c)]


SECRETS_HINT = (
    "to give the agents variables: LADO_SECRETS=./secrets in compose's .env and "
    "mkdir -m 700 secrets (docker run: -v <folder>:/run/secrets:ro); "
    "docs/install.md#the-agents-variables"
)


def test_no_secrets_in_a_container_says_how_to_give_them(tmp_path, monkeypatch, capsys):
    name = "Variables from outside"
    monkeypatch.setenv("LADO_CONTAINER", "1")
    for folder in (os.devnull, str(tmp_path / "x")):  # compose's default, docker run's none
        monkeypatch.setenv("LADO_ENV_DIR", folder)
        assert doctor.check_outside() == doctor.Check(
            name, doctor.INFO, f"{folder}: none", SECRETS_HINT
        )
    monkeypatch.setattr(doctor, "run_checks", lambda: [doctor.check_outside()])
    assert doctor.main() == 0
    assert (
        f"[info] {name}: {tmp_path / 'x'}: none\n       {SECRETS_HINT}" in capsys.readouterr().out
    )


def test_the_null_device_outside_a_container_is_no_folder(monkeypatch):
    monkeypatch.delenv("LADO_CONTAINER", raising=False)
    monkeypatch.setenv("LADO_ENV_DIR", os.devnull)
    assert doctor.check_outside() == doctor.Check(
        "Variables from outside", doctor.INFO, f"{os.devnull}: no folder"
    )


@pytest.mark.parametrize("container", ["1", ""])
def test_a_file_in_place_of_the_folder_warns_in_a_container_or_out(
    tmp_path, monkeypatch, container
):
    (tmp_path / "f").write_text("x")
    monkeypatch.setenv("LADO_CONTAINER", container)
    monkeypatch.setenv("LADO_ENV_DIR", str(tmp_path / "f"))
    assert doctor.check_outside() == doctor.Check(
        "Variables from outside",
        doctor.WARN,
        f"variable folder {tmp_path / 'f'} (LADO_ENV_DIR) not used: not a folder",
    )


def test_the_report_has_no_variable_name_or_value(tmp_path, monkeypatch):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "SECRET_NAME_X").write_text("canary-3")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    text = doctor.report(doctor.system_info(which=lambda cmd: cmd), doctor.ServerState(False, 0))
    assert "SECRET_NAME_X" not in text and "canary-3" not in text


@pytest.fixture
def overlap(tmp_path, monkeypatch, lado_home):
    """The outside folder gives BOARD_URL, MODEL_URL and GH_TOKEN; project shop sets
    BOARD_URL and MODEL_URL, acme BOARD_URL, empty none."""
    folder = tmp_path / "s"
    folder.mkdir()
    for name in ("BOARD_URL", "MODEL_URL", "GH_TOKEN"):
        (folder / name).write_text(f"out-{name}")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    for id in ("shop", "acme", "empty"):
        projects.create(id, None)
    projects.set_variable("shop", "MODEL_URL", "canary-m")
    projects.set_variable("shop", "BOARD_URL", "canary-b")
    projects.set_variable("acme", "BOARD_URL", "canary-a")
    projects.set_variable("empty", "OTHER", "canary-o")
    return folder


def test_lados_secrets_over_the_outside_folder_are_named(tmp_path, monkeypatch):
    from lado import project_secrets

    assert doctor.check_lado_secrets() is None  # no folder, no line
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "CLAUDE_CODE_OAUTH_TOKEN").write_text("out")
    (folder / "ANTHROPIC_API_KEY").write_text("out")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    project_secrets.write_lado("CLAUDE_CODE_OAUTH_TOKEN", "canary-lado")
    project_secrets.write_lado("OTHER", "x")
    check = doctor.check_lado_secrets()
    assert check == doctor.Check(
        "LADO secrets", doctor.INFO, "CLAUDE_CODE_OAUTH_TOKEN overrides LADO_ENV_DIR"
    )
    names = [c.name for c in doctor.run_checks(which=lambda c: c)]
    assert names[names.index("Variables from outside") + 1] == "LADO secrets"
    monkeypatch.delenv("LADO_ENV_DIR")
    assert doctor.check_lado_secrets() is None


def test_lados_secrets_not_used_are_named_without_a_value(lado_home):
    folder = lado_home / "secrets"
    folder.mkdir(parents=True, mode=0o700)
    (folder / "ANTHROPIC_API_KEY").write_text("canary-1")
    (folder / "ANTHROPIC_API_KEY").chmod(0o644)
    check = doctor.check_lado_secrets()
    assert check == doctor.Check(
        "LADO secrets",
        doctor.WARN,
        f"ANTHROPIC_API_KEY not used: readable or writable by others: chmod 600 it ({folder})",
    )
    assert "canary" not in repr(check)


# One login line per installed agent CLI (lado.logins), by its own status command
# (tests/conftest.py's cli_logins answers it).


def _only(*names):
    return lambda command: command if command in names else None


def test_a_login_line_per_installed_cli(cli_logins, monkeypatch, codex_home):
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "canary-tok")
    cli_logins.answer("codex", 1, "", "Not logged in\n")
    cli_logins.answer("kilo", "`kilo auth list` timed out after 10 s")
    checks = doctor.check_logins(_only("claude", "codex", "kilo"))
    assert checks == [
        doctor.Check(
            "Claude Code login",
            doctor.OK,
            "Subscription (token) · the process that starts LADO",
        ),
        # No config: OpenAI's model, which needs a login.
        doctor.Check(
            "Codex CLI login",
            doctor.WARN,
            "not logged in: only its agents on your model server's models start; log in in "
            "Settings → Agent CLIs for its own models",
        ),
        doctor.Check(
            "Kilo CLI login", doctor.WARN, "unknown: `kilo auth list` timed out after 10 s"
        ),
    ]
    assert "canary" not in repr(checks)
    # A local model needs none.
    codex_home.mkdir()
    (codex_home / "config.toml").write_text('model_provider = "ollama"\n')
    [_, line, _] = doctor.check_logins(_only("claude", "codex", "kilo"))
    assert line == doctor.Check("Codex CLI login", doctor.INFO, "none")


def test_claude_not_logged_in_warns_where_to_log_in(cli_logins, capsys, monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    cli_logins.logged_out()
    [check] = doctor.check_logins(_only("claude"))
    assert check == doctor.Check(
        "Claude Code login",
        doctor.WARN,
        "not logged in: only its agents on your model server's models start; log in in "
        "Settings → Agent CLIs for its own models",
    )
    monkeypatch.setattr(doctor, "run_checks", lambda: [check])
    assert doctor.main() == 0  # a warning: the exit code stays
    assert (
        "[warn] Claude Code login: not logged in: only its agents on your model server's models "
        "start; log in in Settings → Agent CLIs for its own models" in capsys.readouterr().out
    )


def test_no_login_where_the_agents_need_none_is_no_warning():
    """Login.needs_login, read in the agents' environment, decides (Codex's model)."""
    status = providers.base.LoginStatus(providers.base.NO)
    claude = providers.get("claude")
    found = logins.Login(claude, status, "", needs_login=False)
    assert doctor.login_check(found) == doctor.Check("Claude Code login", doctor.INFO, "none")
    found.needs_login = True
    assert doctor.login_check(found).level == doctor.WARN


def test_a_login_in_the_keyring_warns_with_the_providers_note(cli_logins, monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    found = logins.Login(codex.CodexProvider(), providers.base.LoginStatus("no", keyring=True), "")
    assert doctor.login_check(found) == doctor.Check(
        "Codex CLI login", doctor.WARN, f"not logged in: {codex.CodexProvider.keyring_note}"
    )


def test_a_login_from_a_file_names_the_file(cli_logins, monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    cli_logins.answer(
        "opencode", 0, "┌  Credentials ~/.local/share/opencode/auth.json\n●  Anthropic api\n"
    )
    [check] = doctor.check_logins(_only("opencode"))
    assert check == doctor.Check(
        "OpenCode login", doctor.OK, "1 credential · ~/.local/share/opencode/auth.json"
    )


def test_a_login_of_lados_secrets_is_named_with_its_layer(cli_logins, capsys, monkeypatch):
    from lado import project_secrets

    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "canary-key")  # below the secret: not the login
    project_secrets.write_lado("CLAUDE_CODE_OAUTH_TOKEN", "canary-tok")
    cli_logins.logged_in()
    [check] = doctor.check_logins(_only("claude"))
    monkeypatch.setattr(doctor, "run_checks", lambda: [check])
    doctor.main()
    out = capsys.readouterr().out
    assert "[ok  ] Claude Code login: Subscription (token) · LADO's secret" in out
    [(_, given)] = [c for c in cli_logins.calls if c[0][0] == "claude"]
    assert "ANTHROPIC_API_KEY" not in given
    assert "canary" not in out


def test_no_agent_environment_makes_every_login_unknown(monkeypatch):
    def fail(project=None):
        raise agent_env.AgentEnvError("your shell failed")

    monkeypatch.setattr(agent_env, "layers", fail)
    [check] = doctor.check_logins(_only("claude"))
    assert check == doctor.Check("Claude Code login", doctor.WARN, "unknown: your shell failed")


def test_the_login_lines_follow_the_providers(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    names = [c.name for c in doctor.run_checks(which=_only("claude", "tmux", "git"))]
    assert names[names.index("Claude Code") + 1] == "Claude Code login"
    assert "Codex CLI login" not in names


def test_project_variables_over_the_outside_folder_are_named(overlap):
    check = doctor.check_project_variables()
    assert check == doctor.Check(
        "Project variables",
        doctor.INFO,
        "acme overrides BOARD_URL of LADO_ENV_DIR; shop overrides BOARD_URL, MODEL_URL of "
        "LADO_ENV_DIR",
    )
    names = [c.name for c in doctor.run_checks(which=lambda c: c)]
    assert names[names.index("Variables from outside") + 1] == "Project variables"


def test_no_project_variables_line_without_an_overlap(overlap, monkeypatch):
    projects.unset_variable("shop", "BOARD_URL")
    projects.unset_variable("shop", "MODEL_URL")
    projects.unset_variable("acme", "BOARD_URL")
    assert doctor.check_project_variables() is None
    projects.set_variable("shop", "BOARD_URL", "x")
    monkeypatch.delenv("LADO_ENV_DIR")
    assert doctor.check_project_variables() is None
    names = [c.name for c in doctor.run_checks(which=lambda c: c)]
    assert "Project variables" not in names


def test_no_project_variables_line_without_a_database(tmp_path, monkeypatch, lado_home):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "BOARD_URL").write_text("v")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    assert doctor.check_project_variables() is None
    assert not (lado_home / "lado.db").exists()


def test_no_project_variables_line_from_an_older_schema(overlap):
    agent_helpers.previous_schema()
    assert doctor.check_project_variables() is None
    assert state.schema_version() == state.SCHEMA_VERSION - 1  # nothing migrated


def test_doctor_and_the_report_hold_no_project_variable_s_value(overlap, capsys):
    doctor.main()
    out = capsys.readouterr().out
    assert "[info] Project variables: acme overrides BOARD_URL" in out
    assert "canary-" not in out
    text = doctor.report(doctor.system_info(which=lambda cmd: cmd), doctor.ServerState(False, 0))
    assert "canary-" not in text and "MODEL_URL" not in text and "OTHER" not in text


def test_a_project_secret_over_the_outside_folder_is_named(overlap):
    projects.set_secret("empty", "GH_TOKEN", "canary-g")
    check = doctor.check_project_variables()
    assert check is not None
    assert "empty overrides GH_TOKEN of LADO_ENV_DIR" in check.detail
    assert "canary-" not in check.detail


@pytest.fixture
def secrets(tmp_path, monkeypatch, lado_home):
    """Projects shop and acme, each with a usable secret."""
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    monkeypatch.delenv("LADO_ENV_DIR", raising=False)
    for id in ("shop", "acme"):
        projects.create(id, None)
        projects.set_secret(id, "GH_TOKEN", f"canary-{id}")


def test_no_project_secrets_line_when_every_file_is_usable(secrets):
    assert doctor.check_project_secrets() is None
    names = [c.name for c in doctor.run_checks(which=lambda c: c)]
    assert "Project secrets" not in names


def test_project_secret_files_not_used_are_named_without_their_value(
    secrets, tmp_path, capsys, monkeypatch
):
    folder = project_secrets.folder("shop")
    (folder / "GH_TOKEN").chmod(0o644)
    (tmp_path / "t").write_text("canary-link")
    (folder / "X").symlink_to(tmp_path / "t")
    (folder / "BIG").write_bytes(b"canary-big" * 7000)
    (folder / "BIG").chmod(0o600)
    project_secrets.folder("acme").chmod(0o755)
    check = doctor.check_project_secrets()
    assert check == doctor.Check(
        "Project secrets",
        doctor.WARN,
        "acme: secrets folder not used: readable or writable by others: chmod 700 it; "
        "shop: BIG not used: larger than 64 KiB; "
        "shop: GH_TOKEN not used: readable or writable by others: chmod 600 it; "
        "shop: X not used: a symbolic link",
    )
    assert "canary-" not in "\n".join(c.detail for c in doctor.run_checks(which=lambda c: c))
    # The exit code with this check alone: a machine without agent CLIs fails others.
    monkeypatch.setattr(doctor, "run_checks", lambda: [doctor.check_project_secrets()])
    assert doctor.main() == 0
    out = capsys.readouterr().out
    assert "[warn] Project secrets: acme: secrets folder not used" in out
    assert "canary-" not in out


def test_no_project_secrets_line_without_a_database(lado_home):
    assert doctor.check_project_secrets() is None
    assert not (lado_home / "lado.db").exists()


def test_the_report_holds_no_project_secret(secrets):
    project_secrets.folder("shop").chmod(0o755)
    text = doctor.report(doctor.system_info(which=lambda cmd: cmd), doctor.ServerState(False, 0))
    assert "canary-" not in text and "GH_TOKEN" not in text


@pytest.fixture
def default_home(home_workspace, tmp_path, monkeypatch):
    """No LADO_REPOS, HOME in tmp_path: the workspace is <tmp>/workspace."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("LADO_REPOS", raising=False)
    return tmp_path / "workspace"


def test_the_default_workspace_line(default_home):
    name = "Workspace"
    assert doctor.check_workspace() == doctor.Check(
        name,
        doctor.INFO,
        f"{default_home} (default), not made yet: the first clone or project makes it",
    )
    default_home.mkdir()
    assert doctor.check_workspace() == doctor.Check(name, doctor.OK, f"{default_home} (default)")
    default_home.rmdir()
    default_home.write_text("")
    assert doctor.check_workspace() == doctor.Check(
        name, doctor.WARN, f"the workspace is not a folder: {default_home}"
    )


def test_the_workspace_line_of_lado_repos(tmp_path, monkeypatch):
    name = "Workspace"
    monkeypatch.setenv("LADO_REPOS", str(tmp_path))
    assert doctor.check_workspace() == doctor.Check(name, doctor.OK, f"{tmp_path} (LADO_REPOS)")
    missing = tmp_path / "repos"
    monkeypatch.setenv("LADO_REPOS", str(missing))
    assert doctor.check_workspace() == doctor.Check(
        name,
        doctor.INFO,
        f"{missing} (LADO_REPOS), not made yet: the first clone or project makes it",
    )
    afile = tmp_path / "file"
    afile.write_text("")
    monkeypatch.setenv("LADO_REPOS", str(afile))
    assert doctor.check_workspace() == doctor.Check(
        name, doctor.WARN, f"LADO_REPOS is not a folder: {afile}"
    )


def test_a_relative_lado_repos_is_ignored_for_the_default(default_home, monkeypatch):
    monkeypatch.setenv("LADO_REPOS", "code")
    assert doctor.check_workspace() == doctor.Check(
        "Workspace",
        doctor.WARN,
        f"LADO_REPOS is not an absolute path: code; LADO uses {default_home}",
        "set it to a full path, e.g. ~/repos or /Users/me/repos",
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
def test_a_repositories_folder_lado_may_not_look_at_warns_with_the_reason(tmp_path, monkeypatch):
    closed = tmp_path / "closed"
    closed.mkdir(mode=0)
    folder = closed / "repos"
    monkeypatch.setenv("LADO_REPOS", str(folder))
    try:
        check = doctor.check_workspace()
    finally:
        closed.chmod(0o700)
    assert (check.name, check.level) == ("Workspace", doctor.WARN)
    assert check.detail.startswith(f"cannot look at LADO_REPOS {folder}: ")
    assert "Permission denied" in check.detail


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes in any folder")
def test_a_repositories_folder_lado_may_not_write_in_warns(tmp_path, monkeypatch):
    folder = tmp_path / "repos"
    folder.mkdir(mode=0o555)
    monkeypatch.setenv("LADO_REPOS", str(folder))
    try:
        check = doctor.check_workspace()
    finally:
        folder.chmod(0o755)
    assert (check.name, check.level) == ("Workspace", doctor.WARN)
    assert check.detail.startswith(f"LADO may not write in LADO_REPOS {folder}: ")
    assert "Permission denied" in check.detail
    assert check.hint.startswith("give your user write access to it")
    assert list(folder.iterdir()) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes in any folder")
def test_a_default_workspace_lado_may_not_write_in_warns(default_home):
    default_home.mkdir(mode=0o555)
    try:
        check = doctor.check_workspace()
    finally:
        default_home.chmod(0o755)
    assert check.level == doctor.WARN
    assert check.detail.startswith(f"LADO may not write in the workspace {default_home}: ")


def test_the_write_check_leaves_no_file(tmp_path, monkeypatch):
    monkeypatch.setenv("LADO_REPOS", str(tmp_path))
    assert doctor.check_workspace().level == doctor.OK
    assert list(tmp_path.iterdir()) == []


def test_the_checks_always_hold_the_workspace(tmp_path, monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")

    def names():
        return [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]

    found = names()
    assert found[found.index("GitHub login") + 1] == "Workspace"
    monkeypatch.setenv("LADO_REPOS", str(tmp_path))
    found = names()
    assert found[found.index("GitHub login") + 1] == "Workspace"


@pytest.mark.parametrize(
    ("version", "hint"),
    [
        ("tmux 3.2a", "gate popups have no coloured border before tmux 3.3"),
        ("tmux 3.1c", "no gate popups before tmux 3.2: gates show only in `lado ls`"),
        ("tmux 3.1c", "no agent terminals in the web UI before tmux 3.2"),
    ],
)
def test_old_tmux_warns_about_gate_popups_and_terminals(monkeypatch, version, hint):
    _versions(monkeypatch, tmux_version=version)
    tmux = next(c for c in doctor.run_checks(which=lambda cmd: cmd) if c.name == "tmux")
    assert tmux.level == doctor.WARN
    assert hint in tmux.hint


@pytest.mark.parametrize("installed", ["claude", "codex", "kilo", "opencode"])
def test_a_missing_provider_is_info_when_another_is_installed(monkeypatch, capsys, installed):
    _versions(monkeypatch)
    checks = doctor.run_checks(which=lambda cmd: cmd if cmd in (installed, "tmux") else None)
    by_name = {c.name: c for c in checks if not c.name.endswith(" login")}
    for name in ("claude", "codex", "kilo", "opencode"):
        provider = providers.get(name)
        check = by_name[provider.title]
        if name == installed:
            assert check.level == doctor.OK
        else:
            assert (check.level, check.hint) == (doctor.INFO, provider.install_hint)
    monkeypatch.setattr(doctor, "run_checks", lambda: checks)
    assert doctor.main() == 0
    out = capsys.readouterr().out
    missing = next(providers.get(n) for n in providers.names() if n != installed)
    assert f"[info] {missing.title}: `{missing.command}` not found on PATH" in out
    assert "All checks passed." in out


def test_no_provider_installed_fails_once_with_every_install_hint(monkeypatch, capsys):
    _versions(monkeypatch)
    checks = doctor.run_checks(which=lambda cmd: cmd if cmd == "tmux" else None)
    assert [c.name for c in checks][-1] == "Agent CLI"
    agent_cli = checks[-1]
    assert agent_cli.level == doctor.FAIL
    assert agent_cli.detail == "no agent CLI installed"
    for name in providers.names():
        assert providers.get(name).install_hint in agent_cli.hint
    assert not any(c.name == "Claude Code" for c in checks)
    monkeypatch.setattr(doctor, "run_checks", lambda: checks)
    assert doctor.main() == 1
    assert "[FAIL] Agent CLI: no agent CLI installed" in capsys.readouterr().out


def test_untested_kilo_version_warns_but_passes(monkeypatch, capsys):
    _versions(monkeypatch, kilo_version="9.0.0")
    checks = doctor.run_checks(which=lambda cmd: cmd)
    monkeypatch.setattr(doctor, "run_checks", lambda: checks)
    assert doctor.main() == 0
    out = capsys.readouterr().out
    assert "[warn] Kilo CLI: 9.0.0" in out
    assert f"{kilo.TESTED_VERSION}.x" in out


def test_untested_opencode_version_warns_but_passes(monkeypatch, capsys):
    _versions(monkeypatch, opencode_version="2.0.1")
    checks = doctor.run_checks(which=lambda cmd: cmd)
    monkeypatch.setattr(doctor, "run_checks", lambda: checks)
    assert doctor.main() == 0
    out = capsys.readouterr().out
    assert "[warn] OpenCode: 2.0.1" in out
    assert "LADO is tested with OpenCode 1.18.x" in out


def test_claude_code_2_1_295_is_the_tested_version(monkeypatch):
    """Its Stop's background_tasks checked by hand on 2.1.295 (2026-10-09)."""
    _versions(monkeypatch, claude_version="2.1.295 (Claude Code)")
    check = next(c for c in doctor.run_checks(which=lambda cmd: cmd) if c.name == "Claude Code")
    assert check.level == doctor.OK


@pytest.mark.parametrize("version", ["2.1.289", "2.1.296", "2.2.0", "2.1.2950"])
def test_claude_code_other_than_the_tested_version_warns(monkeypatch, version):
    """Whether LADO's tools load up front was checked on one Claude Code version only."""
    _versions(monkeypatch, claude_version=f"{version} (Claude Code)")
    check = next(c for c in doctor.run_checks(which=lambda cmd: cmd) if c.name == "Claude Code")
    assert check.level == doctor.WARN
    assert f"LADO is tested with Claude Code {claude.TESTED_VERSION};" in check.hint


def test_missing_tool_fails_with_hint():
    checks = doctor.run_checks(which=lambda cmd: None if cmd == "tmux" else f"/bin/{cmd}")
    tmux = next(c for c in checks if c.name == "tmux")
    assert tmux.level == doctor.FAIL
    assert "not found" in tmux.detail
    assert tmux.hint


def test_main_returns_nonzero_on_failure(monkeypatch, capsys):
    monkeypatch.setattr(
        doctor, "run_checks", lambda: [doctor.Check("tmux", doctor.FAIL, "missing", "install it")]
    )
    assert doctor.main() == 1
    assert "[FAIL] tmux" in capsys.readouterr().out


def test_lado_check_says_a_newer_version_is_available(published):
    published(**{"99.0.0": "2026-10-04"})
    check = doctor.check_lado()
    assert check.level == doctor.WARN
    assert check.detail == update.shown(__version__)
    assert check.hint == "LADO 99.0.0 is available: lado update"


def test_lado_check_says_why_the_update_check_failed(published, tmp_path, monkeypatch):
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(tmp_path / "missing.json"))
    check = doctor.check_lado()
    assert check.level == doctor.WARN
    assert check.hint.startswith("cannot look up LADO's latest version: ")


def test_lado_check_of_the_latest_version_and_with_the_check_off(published, monkeypatch):
    published(**{__version__: "2026-10-04"})
    shown = update.shown(__version__)  # a release candidate says so
    assert doctor.check_lado() == doctor.Check("LADO", doctor.OK, f"{shown}, the latest version")
    monkeypatch.setenv("LADO_NO_UPDATE_CHECK", "1")
    assert doctor.check_lado() == doctor.Check(
        "LADO", doctor.OK, f"{shown} (no update check: LADO_NO_UPDATE_CHECK=1)"
    )


def test_lado_check_says_this_lado_is_a_pre_release(published, monkeypatch):
    import lado

    monkeypatch.setattr(lado, "__version__", "0.37.0rc2", raising=False)
    published(**{"0.37.0rc2": "2026-10-04"})
    assert doctor.check_lado() == doctor.Check(
        "LADO", doctor.OK, "0.37.0rc2 (pre-release), the latest version"
    )
    published(**{"0.37.0rc2": "2026-10-04", "0.37.0": "2026-10-06"})
    update.cache_path().unlink()  # the next look reads the new index
    assert doctor.check_lado() == doctor.Check(
        "LADO", doctor.WARN, "0.37.0rc2 (pre-release)", "LADO 0.37.0 is available: lado update"
    )
    monkeypatch.setenv("LADO_NO_UPDATE_CHECK", "1")
    assert doctor.check_lado() == doctor.Check(
        "LADO", doctor.OK, "0.37.0rc2 (pre-release) (no update check: LADO_NO_UPDATE_CHECK=1)"
    )


def test_lado_check_says_lado_runs_in_a_container(published, monkeypatch):
    import lado

    monkeypatch.setattr(lado, "__version__", "0.38.0", raising=False)
    monkeypatch.setenv("LADO_CONTAINER", "1")
    published(**{"0.38.0": "2026-10-04"})
    assert doctor.check_lado() == doctor.Check(
        "LADO", doctor.OK, "0.38.0, the latest version, in a container"
    )
    published(**{"0.38.0": "2026-10-04", "0.39.0": "2026-10-06"})
    update.cache_path().unlink()  # the next look reads the new index
    assert doctor.check_lado() == doctor.Check(
        "LADO",
        doctor.WARN,
        "0.38.0, in a container",
        "LADO 0.39.0 is available: a new image updates LADO in a container "
        "(ghcr.io/ladohq/lado:0.39.0)",
    )
    monkeypatch.setenv("LADO_NO_UPDATE_CHECK", "1")
    assert doctor.check_lado() == doctor.Check(
        "LADO", doctor.OK, "0.38.0 (no update check: LADO_NO_UPDATE_CHECK=1), in a container"
    )


def test_system_info_and_the_report_say_lado_runs_in_a_container(monkeypatch):
    import lado

    monkeypatch.setattr(lado, "__version__", "0.38.0", raising=False)
    server = doctor.ServerState(False, 0)
    outside = doctor.system_info(which=lambda cmd: cmd)
    assert outside.container is False
    assert "in a container" not in doctor.report(outside, server)
    monkeypatch.setenv("LADO_CONTAINER", "1")
    inside = doctor.system_info(which=lambda cmd: cmd)
    assert inside.container is True
    uv_tool = dataclasses.replace(inside, installer="uv tool")
    assert "- LADO 0.38.0 (uv tool, in a container), Python " in doctor.report(uv_tool, server)
    none = dataclasses.replace(inside, installer=None)
    assert "- LADO 0.38.0 (no uv tool or pipx install, in a container), Python " in (
        doctor.report(none, server)
    )


def test_the_report_says_this_lado_is_a_pre_release(monkeypatch):
    import lado

    monkeypatch.setattr(lado, "__version__", "0.37.0rc1", raising=False)
    report = doctor.report(doctor.system_info(which=lambda cmd: cmd), doctor.ServerState(False, 0))
    assert "- LADO 0.37.0rc1 (pre-release) (" in report
    monkeypatch.setattr(lado, "__version__", "0.36.0", raising=False)
    report = doctor.report(doctor.system_info(which=lambda cmd: cmd), doctor.ServerState(False, 0))
    assert "- LADO 0.36.0 (" in report


def test_agent_environment_inherited():
    (check,) = doctor.check_agent_env()  # the tests run with LADO_AGENT_ENV=inherit
    assert check.level == doctor.OK
    assert "LADO_AGENT_ENV=inherit" in check.detail


@pytest.fixture
def login_shell(tmp_path, monkeypatch):
    shell = tmp_path / "login-shell"
    shell.write_text('#!/bin/sh\nexec /bin/sh -c "$2"\n')
    shell.chmod(0o755)
    monkeypatch.setenv("SHELL", str(shell))
    monkeypatch.delenv(agent_env.SOURCE_VAR)
    return shell


def _base(monkeypatch, *, source="path_helper", reason="", wsl=False):
    base = agent_env.BasePath("/usr/bin:/bin", source, reason, wsl)
    monkeypatch.setattr(agent_env, "base_path", lambda: base)


def test_agent_environment_from_the_login_shell(login_shell, monkeypatch):
    _base(monkeypatch, source="/etc/environment")
    (check,) = doctor.check_agent_env()
    assert check.level == doctor.OK
    assert re.fullmatch(
        rf"from your login shell {login_shell}, resolved in \d+\.\d s; "
        r"starting PATH from /etc/environment",
        check.detail,
    )


def test_agent_environment_names_why_the_path_starts_from_the_default(login_shell, monkeypatch):
    _base(monkeypatch, source="default", reason="no PATH in /etc/environment")
    (check,) = doctor.check_agent_env()
    assert check.level == doctor.OK
    assert check.detail.endswith("; starting PATH from the default (no PATH in /etc/environment)")


def test_on_wsl_doctor_says_the_windows_path_is_not_passed(login_shell, monkeypatch):
    _base(monkeypatch, source="/etc/environment", wsl=True)
    check, windows = doctor.check_agent_env()
    assert check.level == doctor.OK
    assert windows == doctor.Check(
        "Windows PATH",
        doctor.INFO,
        "not passed to agents",
        "add a Windows folder to PATH in ~/.profile to give it to them",
    )


def test_an_inherited_environment_on_wsl_says_nothing_of_the_windows_path(monkeypatch):
    _base(monkeypatch, wsl=True)
    (check,) = doctor.check_agent_env()
    assert "LADO_AGENT_ENV=inherit" in check.detail


def test_a_slow_login_shell_warns(login_shell, monkeypatch):
    _base(monkeypatch)
    monkeypatch.setattr(agent_env, "SLOW", 0)
    (check,) = doctor.check_agent_env()
    assert check.level == doctor.WARN
    assert "each agent's start waits for your shell" in check.hint


def test_a_failing_login_shell_fails(login_shell):
    login_shell.write_text("#!/bin/sh\necho 'rc is broken' >&2\nexit 2\n")
    (check,) = doctor.check_agent_env()
    assert check.level == doctor.FAIL
    assert "exit status 2" in check.detail and "rc is broken" in check.detail


def test_provider_status_of_an_installed_tested_cli(monkeypatch):
    _versions(monkeypatch)
    status = doctor.provider_status(claude.ClaudeProvider(), which=lambda cmd: cmd)
    assert status == doctor.ProviderStatus(
        installed=True,
        version=claude.TESTED_VERSION,
        detail=f"{claude.TESTED_VERSION} (Claude Code)",
        tested_version=claude.TESTED_VERSION,
        warning="",
    )


def test_provider_status_of_a_missing_cli(monkeypatch):
    _versions(monkeypatch)
    status = doctor.provider_status(kilo.KiloProvider(), which=lambda cmd: None)
    assert (status.installed, status.version, status.warning) == (False, "", "")
    assert status.detail == "`kilo` not found on PATH"


def test_provider_status_of_an_untested_version_warns(monkeypatch):
    _versions(monkeypatch, kilo_version="9.0.0")
    status = doctor.provider_status(kilo.KiloProvider(), which=lambda cmd: cmd)
    assert (status.installed, status.version) == (True, "9.0.0")
    assert status.warning.startswith(f"LADO is tested with Kilo CLI {kilo.TESTED_VERSION}.x;")


def test_config_folders_of_agents_that_do_not_run_warn(repo, fake_tmux, lado_home):
    assert doctor.check_config_folders().level == doctor.OK  # no lado.db yet
    assert not (lado_home / "lado.db").exists()
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    assert doctor.check_config_folders() == doctor.Check(
        "Agent config folders", doctor.OK, "only those of running agents"
    )
    left = [lado_home / "agents" / "s" / "gone", lado_home / "agents" / "old"]
    for folder in left:
        (folder / "x").mkdir(parents=True)
    check = doctor.check_config_folders()
    assert check.level == doctor.WARN
    assert (
        check.detail
        == f"left by agents that do not run (they may hold secrets): {left[1]}, {left[0]}"
    )
    assert check.hint == f"remove them: rm -rf {left[1]} {left[0]}"


def test_files_and_hidden_names_are_no_agent_config_folders(repo, fake_tmux, lado_home):
    # macOS's Finder leaves .DS_Store in every folder it shows (LAD-153).
    runtime.start_session(str(repo), "s", None, provider="claude")
    agents = lado_home / "agents"
    for file in (agents / ".DS_Store", agents / "s" / ".DS_Store", agents / "notes"):
        file.write_text("x")
    (agents / ".hidden" / "x").mkdir(parents=True)
    (agents / "s" / ".hidden").mkdir()
    assert doctor.check_config_folders() == doctor.Check(
        "Agent config folders", doctor.OK, "only those of running agents"
    )
    (agents / "old" / "x").mkdir(parents=True)
    check = doctor.check_config_folders()
    assert check.level == doctor.WARN
    assert check.detail == (
        f"left by agents that do not run (they may hold secrets): {agents / 'old'}"
    )
    assert check.hint == f"remove them: rm -rf {agents / 'old'}"


def test_artifacts_show_the_stores_size_and_warn_only_of_old_orphans(lado_home):
    assert doctor.check_artifacts() == doctor.Check("Artifacts", doctor.OK, "none")
    assert not (lado_home / "lado.db").exists()  # not made by the check
    state.add_session(state.Session("s", "/r", None, provider="claude"))
    state.add_agent(state.Agent("s", "supervisor", "x", "/r", None, None, "idle", "claude"))
    artifacts.write("s", "supervisor", "big", content="x" * 3 * 1024 * 1024)
    artifacts.write("s", "supervisor", "big", content="y")
    assert doctor.check_artifacts() == doctor.Check(
        "Artifacts", doctor.OK, "1 artifact, 2 records, 3.0 MB"
    )
    young = lado_home / "artifacts" / "ab" / ("ab" + "0" * 62)
    young.parent.mkdir()
    young.write_bytes(b"1" * 1024 * 1024)  # a write in progress, maybe
    assert doctor.check_artifacts().level == doctor.OK
    old = time.time() - 2 * artifacts_local.ORPHAN_AGE
    os.utime(young, (old, old))
    assert doctor.check_artifacts() == doctor.Check(
        "Artifacts",
        doctor.WARN,
        "1 artifact, 2 records, 4.0 MB; 1 file no record refers to (1.0 MB)",
        "removed by the next lado forget",
    )


def test_artifacts_are_not_checked_on_another_schema(lado_home):
    state.add_session(state.Session("s", "/r", None, provider="claude"))
    agent_helpers.previous_schema()
    check = doctor.check_artifacts()
    assert check == doctor.Check("Artifacts", doctor.INFO, doctor.NOT_AT_SCHEMA)


OLDER = state.SCHEMA_VERSION - 1


def _unchanged(lado_home, version: int) -> None:
    """lado doctor read lado.db as it is: its schema `version`, no backup made."""
    assert state.schema_version() == version
    backups = lado_home / "backups"
    assert not backups.exists() or not any(backups.iterdir())


def _doctor_on_linux(monkeypatch, capsys) -> tuple[int, str]:
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    return _doctor_output(monkeypatch, capsys)


def test_the_first_doctor_after_an_upgrade_says_what_upgrades_lado_db(
    repo, fake_tmux, lado_home, monkeypatch, capsys
):
    runtime.start_session(str(repo), "old", None, provider="claude")
    runtime.stop_session("old")
    status_before, _ = _doctor_on_linux(monkeypatch, capsys)
    agent_helpers.previous_schema()
    status = doctor.main()
    out = capsys.readouterr().out
    lines = out.splitlines()
    lado_line = next(i for i, line in enumerate(lines) if line.startswith("[ok  ] LADO: "))
    assert lines[lado_line + 1] == (
        f"[info] lado.db: schema {OLDER}, this LADO knows {state.SCHEMA_VERSION}: lado ls or "
        "lado start upgrades it (its backup goes to backups/)"
    )
    assert f"[info] Artifacts: {doctor.NOT_AT_SCHEMA}" in lines
    assert f"[info] Agent config folders: {doctor.NOT_AT_SCHEMA}" in lines
    assert "upgraded under a running session" not in out
    assert status == status_before
    _unchanged(lado_home, OLDER)


def test_lado_db_names_the_running_sessions_that_keep_it_older(repo, fake_tmux, lado_home):
    from lado import tmux

    for name in ("a", "b", "c"):
        runtime.start_session(str(repo), name, None, provider="claude")
    tmux.kill_session("c")  # not stopped, but gone from tmux
    agent_helpers.previous_schema()
    assert doctor.check_database() == doctor.Check(
        "lado.db",
        doctor.WARN,
        f'schema {OLDER}, this LADO knows {state.SCHEMA_VERSION}, and the sessions "a", "b" '
        "run on it",
        "stop them with lado stop --all (it upgrades lado.db), then lado start",
    )
    _unchanged(lado_home, OLDER)


def test_without_tmux_the_doctor_still_reports_an_older_lado_db(lado_home, monkeypatch, capsys):
    from lado import tmux

    state.add_session(state.Session("s", "/r", None, provider="claude"))  # not stopped
    agent_helpers.previous_schema()

    def missing(session):
        raise tmux.TmuxMissing("tmux is not installed or not on PATH (/nowhere)")

    monkeypatch.setattr(tmux, "has_session", missing)
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    checks = doctor.run_checks
    no_tmux = lambda cmd: None if cmd == "tmux" else cmd  # noqa: E731
    monkeypatch.setattr(doctor, "run_checks", lambda: checks(which=no_tmux))
    assert doctor.main() == 1
    lines = capsys.readouterr().out.splitlines()
    assert (
        f"[warn] lado.db: schema {OLDER}, this LADO knows {state.SCHEMA_VERSION}; the "
        "sessions running on it not checked: tmux is not installed or not on PATH (/nowhere)"
    ) in lines
    assert "[FAIL] tmux: `tmux` not found on PATH" in lines
    _unchanged(lado_home, OLDER)


def test_lado_db_of_a_newer_lado(lado_home):
    lado_home.mkdir()
    sqlite3.connect(lado_home / "lado.db").execute(
        f"PRAGMA user_version = {state.SCHEMA_VERSION + 1}"
    )
    check = doctor.check_database()
    assert (check.name, check.level) == ("lado.db", doctor.WARN)
    assert "newer LADO" in check.detail and "upgrade LADO" in check.detail
    _unchanged(lado_home, state.SCHEMA_VERSION + 1)


def test_an_incompatible_lado_db_fails_the_doctor(lado_home, monkeypatch, capsys):
    lado_home.mkdir()
    sqlite3.connect(lado_home / "lado.db").execute("CREATE TABLE sessions (name TEXT)")
    status, out = _doctor_on_linux(monkeypatch, capsys)
    assert status == 1
    assert "[FAIL] lado.db: " in out and "incompatible schema" in out
    _unchanged(lado_home, 0)


def test_no_lado_db_line_at_this_schema_or_with_no_lado_db(lado_home):
    assert doctor.check_database() is None
    assert not (lado_home / "lado.db").exists()
    state.list_sessions()
    assert doctor.check_database() is None
    _unchanged(lado_home, state.SCHEMA_VERSION)


@pytest.fixture
def mac(monkeypatch):
    """A Mac (gui_session): mac(process, server) sets where this process and LADO's tmux
    server run; Claude Code needs the keychain (no other login)."""
    monkeypatch.setattr(gui_session.sys, "platform", "darwin")
    monkeypatch.setattr(claude.sys, "platform", "darwin")
    for name in claude.LOGINS:
        monkeypatch.delenv(name, raising=False)

    def place(process, server):
        monkeypatch.setattr(gui_session, "place", lambda: Place(process))
        monkeypatch.setattr(gui_session, "server_place", lambda socket: server and Place(server))

    return place


def _graphical(which=lambda cmd: cmd):
    return next(c for c in doctor.run_checks(which=which) if c.name == "Graphical session")


def test_no_graphical_session_check_but_on_a_mac(monkeypatch):
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    names = [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]
    assert "Graphical session" not in names
    assert doctor.system_info(which=lambda cmd: cmd).gui_session is None


@pytest.mark.parametrize(
    ("process", "server"),
    [("gui", "gui"), ("remote", "gui"), ("gui", None), ("remote", None), ("no-gui", "gui")],
)
def test_agents_in_the_graphical_session_are_ok(mac, process, server):
    mac(process, server)
    check = _graphical()
    assert check.level == doctor.OK
    assert check.detail == f"process: {process}, server: {server or 'none'}"


def _hint():
    return providers.get("claude").keychain_login({})


@pytest.mark.parametrize(
    ("process", "server", "text"),
    [
        ("gui", "remote", gui_session.OUTSIDE_GUI),
        ("remote", "no-gui", gui_session.OUTSIDE_GUI),
        ("no-gui", None, gui_session.NO_GUI),
        ("no-gui", "no-gui", gui_session.OUTSIDE_GUI),
    ],
)
def test_agents_that_cannot_read_the_keychain_are_a_warning(mac, process, server, text):
    mac(process, server)
    check = _graphical()
    assert check.level == doctor.WARN
    assert check.detail == f"process: {process}, server: {server or 'none'}"
    assert check.hint == gui_session.fill(text, [("Claude Code", _hint())])
    # With no provider installed that needs the keychain: the same fact, for information.
    check = _graphical(which=lambda cmd: None if cmd == "claude" else cmd)
    assert check.level == doctor.INFO
    assert check.hint == gui_session.fill(text, [])


@pytest.mark.parametrize(("process", "server"), [("unknown", None), ("gui", "unknown")])
def test_a_place_that_cannot_be_read_is_not_checked(mac, process, server):
    mac(process, server)
    check = _graphical()
    assert check.level == doctor.INFO
    assert check.detail.startswith("not checked: ")


def _git_on_path(tmp_path, monkeypatch, script: str | None) -> str:
    """PATH of one folder, with a `git` running `script` (sh) in it, or none."""
    bin_dir = tmp_path / "git-bin"
    bin_dir.mkdir()
    if script is not None:
        git = bin_dir / "git"
        git.write_text(f"#!/bin/sh\n{script}\n")
        git.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    return str(bin_dir)


def _git_check(which=lambda cmd: cmd) -> doctor.Check:
    return next(c for c in doctor.run_checks(which=which) if c.name == "git")


def test_git_missing_fails_with_the_install_hint(tmp_path, monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setattr(runtime.platform, "system", lambda: "Linux")
    path = _git_on_path(tmp_path, monkeypatch, None)
    check = _git_check()
    assert (check.level, check.detail) == (
        doctor.FAIL,
        f"git is not installed or not on PATH ({path})",
    )
    assert "sudo apt install git" in check.hint
    names = [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]
    assert names.index("git") == names.index("tmux") + 1


def test_doctor_exits_1_without_git(tmp_path, monkeypatch, capsys):
    _versions(monkeypatch)
    _git_on_path(tmp_path, monkeypatch, None)
    checks = doctor.run_checks
    monkeypatch.setattr(doctor, "run_checks", lambda: checks(which=lambda cmd: cmd))
    assert doctor.main() == 1
    assert "[FAIL] git" in capsys.readouterr().out


def test_the_macos_stub_fails_with_xcode_tools(tmp_path, monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setattr(runtime.platform, "system", lambda: "Darwin")
    _git_on_path(
        tmp_path, monkeypatch, "echo 'xcrun: error: invalid active developer path' >&2\nexit 1"
    )
    check = _git_check()
    assert (check.level, check.detail) == (
        doctor.FAIL,
        "git does not run: xcrun: error: invalid active developer path",
    )
    assert "xcode-select --install" in check.hint


def test_an_old_git_warns_and_keeps_the_exit_status(tmp_path, monkeypatch, capsys):
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    _git_on_path(tmp_path, monkeypatch, "echo 'git version 2.30.2'")
    check = _git_check()
    assert (check.level, check.detail) == (doctor.WARN, "git version 2.30.2")
    assert "2.31" in check.hint
    assert "--path-format=absolute" in check.hint
    assert "git servers (`lado git-server`)" in check.hint
    checks = doctor.run_checks
    monkeypatch.setattr(doctor, "run_checks", lambda: checks(which=lambda cmd: cmd))
    assert doctor.main() == 0


@pytest.mark.parametrize("version", ["git version 2.47.1", "git version 2.39.5 (Apple Git-154)"])
def test_a_current_git_is_ok_with_its_version(tmp_path, monkeypatch, version):
    _versions(monkeypatch)
    _git_on_path(tmp_path, monkeypatch, f"echo '{version}'")
    check = _git_check()
    assert (check.level, check.detail, check.hint) == (doctor.OK, version, "")


def _doctor_output(monkeypatch, capsys) -> tuple[int, str]:
    checks = doctor.run_checks
    monkeypatch.setattr(doctor, "run_checks", lambda: checks(which=lambda cmd: cmd))
    status = doctor.main()
    return status, capsys.readouterr().out


def test_a_machine_whose_git_knows_the_author(monkeypatch, capsys):
    _versions(monkeypatch)
    status, out = _doctor_output(monkeypatch, capsys)
    assert "[ok  ] git author: user.name and user.email set\n" in out
    assert "LADO test" not in out and "test@lado.invalid" not in out


def test_a_fresh_machine(git_config, monkeypatch, capsys):
    _versions(monkeypatch)
    status_before, _ = _doctor_output(monkeypatch, capsys)  # git knows the author
    git_config.write_text("[user]\n\tname = Ann Example\n")
    status = doctor.main()
    out = capsys.readouterr().out
    assert (
        "[warn] git author: no LADO commit author and no user.name or user.email: agents "
        "cannot commit\n"
        "       Set the commit author in Settings → Git servers, or run: lado git-server "
        'author --name "Your Name" --email you@example.com\n'
    ) in out
    assert "Ann Example" not in out
    assert status == status_before


def test_ladOs_author_is_enough(git_config, monkeypatch, capsys):
    _versions(monkeypatch)
    git_config.write_text("")
    state.set_commit_author("Ann Lee", "ann@example.com")
    _, out = _doctor_output(monkeypatch, capsys)
    assert "[ok  ] git author: LADO's commit author set\n" in out
    assert "Ann Lee" not in out and "ann@example.com" not in out


def test_the_containers_git_author_hint_is_the_same(git_config, monkeypatch):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    git_config.write_text("")
    check = doctor.check_git_author()
    assert (check.name, check.level) == ("git author", doctor.WARN)
    assert check.hint == (
        "Set the commit author in Settings → Git servers, or run: lado git-server author "
        '--name "Your Name" --email you@example.com'
    )


def test_the_git_author_check_makes_no_lado_db(lado_home, monkeypatch):
    doctor.check_git_author()
    assert not (lado_home / "lado.db").exists()


def test_no_git_author_line_without_git(tmp_path, monkeypatch):
    _versions(monkeypatch)
    _git_on_path(tmp_path, monkeypatch, None)
    assert doctor.check_git_author() is None
    names = [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]
    assert "git" in names and "git author" not in names


@pytest.mark.parametrize(
    ("script", "shown"),
    [
        ("echo 'git version 2.47.1'", "2.47.1"),
        ("echo 'git version 2.39.5 (Apple Git-154)'", "2.39.5 (Apple Git-154)"),
        (None, "not installed"),
        ("echo 'xcrun: error' >&2\nexit 1", "does not run"),
    ],
)
def test_system_info_and_report_give_gits_version_never_its_path(
    tmp_path, monkeypatch, script, shown
):
    path = _git_on_path(tmp_path, monkeypatch, script)
    system = doctor.system_info(which=lambda cmd: cmd)
    assert system.git == shown
    report = doctor.report(system, doctor.ServerState(False, 0))
    assert f"- git: {shown}\n" in report
    assert path not in report


def test_system_info_and_report_give_only_the_kind_of_place(mac):
    mac("remote", "gui")
    system = doctor.system_info(which=lambda cmd: cmd)
    assert system.gui_session == (Place.REMOTE, Place.GUI)
    report = doctor.report(system, doctor.ServerState(False, 0))
    assert "- Graphical session: process remote, server gui\n" in report
    mac("no-gui", None)
    report = doctor.report(doctor.system_info(which=lambda cmd: cmd), doctor.ServerState(False, 0))
    assert "- Graphical session: process no-gui, no tmux server\n" in report


@pytest.mark.parametrize(
    ("consent", "env", "line"),
    [
        ("on", {}, "- Statistics: on"),
        ("off", {}, "- Statistics: off"),
        (None, {}, "- Statistics: not chosen"),
        ("on", {"DO_NOT_TRACK": "1"}, "- Statistics: off by DO_NOT_TRACK=1"),
    ],
)
def test_report_has_statistics_line(telemetry_on, monkeypatch, consent, env, line):
    from lado import telemetry

    if consent:
        telemetry.choose(consent)
    else:
        (state.home() / "telemetry" / "consent.json").unlink()
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    report = doctor.report(doctor.system_info(which=lambda cmd: None), doctor.ServerState(False, 0))
    assert line in report.splitlines()


def test_report_statistics_without_an_endpoint(monkeypatch):
    from lado import telemetry

    monkeypatch.delenv("LADO_TELEMETRY")
    monkeypatch.setattr(telemetry, "PROJECT_TOKEN", "")
    report = doctor.report(doctor.system_info(which=lambda cmd: None), doctor.ServerState(False, 0))
    assert "- Statistics: off: no endpoint" in report.splitlines()


@pytest.mark.parametrize(
    ("server", "line"),
    [
        (doctor.ServerState(False, 8040), "- Server: loopback only, up 2 h 14 min, schema "),
        (doctor.ServerState(True, 60), "- Server: open to the network, up 1 min, schema "),
        (doctor.ServerState(False, None), "- Server: running, loopback only, schema "),
        (doctor.ServerState(True, None), "- Server: running, open to the network, schema "),
        (None, "- Server: not running, schema "),
    ],
)
def test_report_server_line(server, line):
    report = doctor.report(doctor.system_info(which=lambda cmd: None), server)
    [found] = [text for text in report.splitlines() if text.startswith("- Server: ")]
    assert found.startswith(line)


@pytest.mark.parametrize(
    ("server", "line"),
    [
        (doctor.ServerState(True, 60), "- Server: in a container, up 1 min, schema "),
        (doctor.ServerState(True, None), "- Server: running, in a container, schema "),
        (doctor.ServerState(False, None), "- Server: running, in a container, schema "),
        (None, "- Server: not running, schema "),
    ],
)
def test_report_server_line_in_a_container(server, line):
    system = dataclasses.replace(doctor.system_info(which=lambda cmd: None), container=True)
    report = doctor.report(system, server)
    [found] = [text for text in report.splitlines() if text.startswith("- Server: ")]
    assert found.startswith(line)


# Projects (openspec change projects-in-core)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    return tmp_path / "ws"


def test_no_projects_line_before_any_project(ws):
    assert doctor.check_projects() is None
    ws.mkdir()
    assert doctor.check_projects() is None


def test_projects_all_well(ws):
    projects.create("shop", None)
    projects.create("acme", None)
    assert doctor.check_projects() == doctor.Check("Projects", doctor.OK, f"2 in {ws / 'projects'}")


def test_a_project_without_its_folder_and_a_foreign_folder(ws):
    projects.create("shop", None)
    projects.create("acme", None)
    (ws / "projects" / "acme").rmdir()
    (ws / "projects" / "old").mkdir()
    assert doctor.check_projects() == doctor.Check(
        "Projects",
        doctor.WARN,
        f"acme: folder not found {ws / 'projects' / 'acme'}; foreign folder in projects/: old",
    )


def test_projects_that_is_the_humans_own_folder(ws):
    (ws / "projects" / "notes").mkdir(parents=True)
    assert doctor.check_projects() == doctor.Check(
        "Projects",
        doctor.WARN,
        f"{ws / 'projects'} is your own folder (it holds notes): LADO cannot make projects there",
    )


def test_projects_that_is_a_file(ws):
    ws.mkdir()
    (ws / "projects").write_text("")
    assert doctor.check_projects() == doctor.Check(
        "Projects", doctor.WARN, f"{ws / 'projects'} is not a folder"
    )


def test_the_projects_line_follows_the_workspace(ws, monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    projects.create("shop", None)
    found = [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]
    assert found[found.index("Workspace") + 1] == "Projects"


def test_the_projects_check_makes_no_lado_db(ws, lado_home):
    (ws / "projects" / "notes").mkdir(parents=True)
    assert doctor.check_projects().level == doctor.WARN
    assert not (lado_home / "lado.db").exists()


def test_the_projects_check_on_an_older_lado_db(ws, lado_home):
    projects.create("shop", None)
    agent_helpers.previous_schema()
    assert doctor.check_projects() == doctor.Check("Projects", doctor.INFO, doctor.NOT_AT_SCHEMA)
    assert state.schema_version() == state.SCHEMA_VERSION - 1  # nothing migrated


# The saved model servers.


@pytest.fixture
def serve():
    servers = []

    def start(profile, **kwargs):
        server = fake_model_server.Server(profile, **kwargs)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


def _saved(name, server, key=None):
    model_settings.add_server(name, server.url, key, warn=lambda _: None, note=lambda _: None)


def test_no_server_saved_no_line(lado_home):
    assert doctor.check_model_servers() is None
    assert not (lado_home / "lado.db").exists()
    state.add_session(state.Session("s", "/r", None, provider="claude"))
    assert doctor.check_model_servers() is None


def test_the_servers_that_answer(serve, monkeypatch):
    _saved("LM Studio дома", serve("lmstudio"))
    _saved("work", serve("openai", key="k"), key="k")
    assert doctor.check_model_servers() == doctor.Check(
        "Model servers", doctor.OK, "LM Studio дома lists its models (LM Studio); work lists its "
        "models (OpenAI-compatible)"
    )  # fmt: skip


def test_a_server_that_does_not_answer_warns_and_keeps_the_exit(serve, monkeypatch, capsys):
    lm = serve("lmstudio")
    _saved("LM Studio дома", lm)
    work = serve("openai")
    _saved("work", work)
    work.close()
    found = doctor.check_model_servers()
    assert found == doctor.Check(
        "Model servers",
        doctor.WARN,
        "LM Studio дома lists its models (LM Studio); work does not answer (connection refused)",
    )
    monkeypatch.setattr(doctor, "run_checks", lambda: [doctor.Check("x", doctor.OK, ""), found])
    assert doctor.main() == 0


def test_a_model_its_server_no_longer_lists_warns(serve, monkeypatch):
    _saved("LM Studio дома", serve("lmstudio"))
    id = state.model_server("LM Studio дома").id
    state.add_model("Локальная Qwen", "opencode", "qwen3-8b", id)
    state.add_model("Gone", "kilo", "gemma-3-12b", id)
    found = doctor.check_model_servers()
    assert found == doctor.Check(
        "Model servers",
        doctor.WARN,
        'LM Studio дома lists its models (LM Studio); model "Gone" (gemma-3-12b) is not in LM '
        "Studio дома's list of models",
    )
    monkeypatch.setattr(doctor, "run_checks", lambda: [doctor.Check("x", doctor.OK, ""), found])
    assert doctor.main() == 0


def test_a_server_without_a_list_or_answer_names_no_model(serve):
    _saved("resp", serve("responses-only"))
    state.add_model("C", "codex", "gpt-x", state.model_server("resp").id)
    assert doctor.check_model_servers().level == doctor.OK
    lm = serve("lmstudio")
    _saved("lms", lm)
    state.add_model("Gone", "opencode", "gemma-3-12b", state.model_server("lms").id)
    lm.close()
    assert "is not in" not in doctor.check_model_servers().detail


def test_a_server_that_refuses_its_key_warns(serve):
    server = serve("openai", key="k")
    _saved("work", server, key="k")
    key = model_settings.key_folder(state.model_server("work").id) / model_settings.KEY
    key.write_text("other")
    assert doctor.check_model_servers().detail == "work refused the key (401)"


def test_a_key_file_with_a_loose_mode_warns(serve):
    server = serve("openai", key="k")
    _saved("work", server, key="k")
    key = model_settings.key_folder(state.model_server("work").id) / model_settings.KEY
    key.chmod(0o644)
    found = doctor.check_model_servers()
    assert found.level == doctor.WARN
    assert (
        found.detail
        == "work lists its models (OpenAI-compatible); the key file of work has mode 644, not 600"
    )


def test_a_key_folder_that_cannot_be_read_warns_and_keeps_the_report(serve):
    server = serve("openai", key="k")
    _saved("work", server, key="k")
    folder = model_settings.key_folder(state.model_server("work").id)
    folder.chmod(0)
    try:
        found = doctor.check_model_servers()
    finally:
        folder.chmod(0o700)
    assert found == doctor.Check(
        "Model servers",
        doctor.WARN,
        f"work: {folder / 'key'} cannot be read (Permission denied); the key file of work "
        "cannot be read (Permission denied)",
    )


def test_a_key_file_that_is_a_link_warns(serve, tmp_path):
    server = serve("openai")
    _saved("work", server)
    folder = model_settings.key_folder(state.model_server("work").id)
    folder.mkdir(parents=True)
    (tmp_path / "elsewhere").write_text("k")
    (folder / model_settings.KEY).symlink_to(tmp_path / "elsewhere")
    found = doctor.check_model_servers()
    assert found.level == doctor.WARN
    assert "the key file of work is not a regular file" in found.detail


def test_a_folder_of_no_server_is_left_over(lado_home):
    (lado_home / model_settings.KEYS / "0123abcd").mkdir(parents=True)
    found = doctor.check_model_servers()
    assert found == doctor.Check(
        "Model servers",
        doctor.WARN,
        f"left over: {lado_home / model_settings.KEYS / '0123abcd'} (no saved server's)",
    )


def test_the_servers_on_an_older_lado_db_are_not_checked(lado_home):
    state.add_session(state.Session("s", "/r", None, provider="claude"))
    agent_helpers.previous_schema()
    assert doctor.check_model_servers() == doctor.Check(
        "Model servers", doctor.INFO, doctor.NOT_AT_SCHEMA
    )
    assert state.schema_version() == state.SCHEMA_VERSION - 1  # nothing migrated


def test_the_servers_are_probed_at_once(serve, monkeypatch):
    monkeypatch.setattr(model_servers, "TIMEOUT", 1)
    for name in ("a", "b", "c"):
        _saved(name, serve("openai"))
    hangs = [serve("hang") for _ in range(3)]
    for saved, hang in zip(state.model_servers(), hangs, strict=True):
        state.replace_model_server(saved.id, hang.url, saved.kind, saved.apis)
    started = time.monotonic()
    found = doctor.check_model_servers()
    assert time.monotonic() - started < 2.5  # one probe's time, not three
    assert found.detail.count("does not answer (no answer in 1 s)") == 3


def test_the_line_follows_the_project_secrets(serve, monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    _saved("lab", serve("openai"))
    found = [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]
    assert "Model servers" in found
    assert "Default models" not in found  # no default set


def _default_on_server(name, cli, model):
    server = state.model_server(name)
    saved = state.add_model(f"{model} saved", cli, model, server.id)
    state.set_cli_default(state.ModelRef(cli, saved.id, None))


def _listing(monkeypatch, *models):
    listed = providers.base.ModelList(models=models, command="codex debug models")
    monkeypatch.setattr(type(providers.get("codex")), "model_list", lambda self, env: listed)


def test_no_default_no_line(serve):
    _saved("lab", serve("openai"))
    assert doctor.check_default_models({}) is None


def test_a_default_on_a_server_that_has_it(serve):
    server = serve("openai")
    _saved("lab", server)
    known = fake_model_server.PROFILES["openai"][("GET", fake_model_server.MODELS)].body
    _default_on_server("lab", "opencode", known["data"][0]["id"])
    probes = {}
    doctor.check_model_servers(probes)
    found = doctor.check_default_models(probes)
    assert found.level == doctor.OK and "OpenCode" in found.detail


def test_a_default_on_a_silent_server_is_named(serve):
    server = serve("openai")
    _saved("lab", server)
    _default_on_server("lab", "opencode", "qwen3-8b")
    server.close()
    probes = {}
    doctor.check_model_servers(probes)
    found = doctor.check_default_models(probes)
    assert found.name == "Default models" and found.level == doctor.WARN
    assert "OpenCode's default qwen3-8b saved" in found.detail
    assert "lab does not answer" in found.detail


def test_a_default_its_server_lacks_is_named(serve):
    _saved("lab", serve("openai"))
    _default_on_server("lab", "opencode", "no-such-model")
    probes = {}
    doctor.check_model_servers(probes)
    found = doctor.check_default_models(probes)
    assert found.level == doctor.WARN
    assert "no-such-model is not in lab's list of models" in found.detail


def test_the_defaults_ask_each_server_no_more_than_the_servers_line(serve, monkeypatch):
    _saved("lab", serve("openai"))
    _default_on_server("lab", "opencode", "qwen3-8b")
    asked = []
    real = model_settings.probe_saved
    monkeypatch.setattr(
        model_settings, "probe_saved", lambda server: asked.append(server.name) or real(server)
    )
    probes = {}
    doctor.check_model_servers(probes)
    doctor.check_default_models(probes)
    assert asked == ["lab"]


def test_a_built_in_default_the_list_lost_is_named(monkeypatch):
    state.set_cli_default(state.ModelRef("codex", None, "gpt-5.4-old"))
    _listing(monkeypatch, "gpt-5.6-sol")
    found = doctor.check_default_models({})
    assert found.level == doctor.WARN
    assert found.detail == "Codex CLI's default gpt-5.4-old: its list no longer has it"


def test_a_default_on_a_server_that_refuses_its_key_says_so(serve):
    server = serve("openai", key="k")
    _saved("lab", server, key="k")
    _default_on_server("lab", "opencode", "qwen3-8b")
    (model_settings.key_folder(state.model_server("lab").id) / model_settings.KEY).write_text("x")
    probes = {}
    doctor.check_model_servers(probes)
    found = doctor.check_default_models(probes)
    assert found.level == doctor.WARN
    assert "lab refused the key (401)" in found.detail
    assert "does not answer" not in found.detail


def test_defaults_whose_environment_cannot_be_read_are_said_and_read_once(monkeypatch):
    state.set_cli_default(state.ModelRef("codex", None, "gpt-5.6-sol"))
    state.set_cli_default(state.ModelRef("claude", None, "opus"))
    asked = []

    def layers():
        asked.append(1)
        raise agent_env.AgentEnvError("your shell failed")

    monkeypatch.setattr(doctor.agent_env, "layers", layers)
    found = doctor.check_default_models({})
    assert found.level == doctor.WARN
    assert (
        "Codex CLI's default gpt-5.6-sol: LADO cannot check it: your shell failed" in found.detail
    )
    assert len(asked) == 1


def test_the_agents_environment_is_read_once_for_all_built_in_defaults(monkeypatch):
    state.set_cli_default(state.ModelRef("codex", None, "gpt-5.6-sol"))
    state.set_cli_default(state.ModelRef("claude", None, "opus"))
    _listing(monkeypatch, "gpt-5.6-sol")
    asked = []
    real = doctor.agent_env.layers
    monkeypatch.setattr(doctor.agent_env, "layers", lambda: asked.append(1) or real())
    assert doctor.check_default_models({}).level == doctor.OK
    assert len(asked) == 1


def test_a_built_in_default_the_list_has_is_fine(monkeypatch):
    state.set_cli_default(state.ModelRef("codex", None, "gpt-5.6-sol"))
    _listing(monkeypatch, "gpt-5.6-sol")
    assert doctor.check_default_models({}).level == doctor.OK


def test_the_line_of_the_defaults_is_in_the_checks(monkeypatch):
    _versions(monkeypatch)
    monkeypatch.setattr(gui_session.sys, "platform", "linux")
    state.set_cli_default(state.ModelRef("codex", None, "gpt-5.6-sol"))
    _listing(monkeypatch, "gpt-5.6-sol")
    assert "Default models" in [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]


# The saved git servers.

GIT_TOKEN = "glpat-CANARY-d0c70r"  # a canary: no line of doctor may hold it


@pytest.fixture
def git_api():
    servers = []

    def start(profile, **kwargs):
        server = fake_git_api.Server(profile, **kwargs)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


def _git_saved(url, kind="gitlab", login="ivan.petrov") -> state.GitServer:
    at = git_servers.address(url)
    checked = git_servers.Checked(git_kinds.by_name(kind), login)
    return git_servers.save(at, checked, GIT_TOKEN)[0]


def _git_lines() -> list[doctor.Check]:
    found = doctor.check_git_servers()
    assert GIT_TOKEN not in "\n".join(f"{c.detail} {c.hint}" for c in found)
    return found


def test_a_working_and_a_refused_git_server(git_api, lado_home):
    works = git_api("gitlab-full", token=GIT_TOKEN)
    refuses = git_api("github-refuses")
    _git_saved(works.url)
    _git_saved(refuses.url.replace("127.0.0.1", "localhost"), "github")
    refused_root = refuses.url.replace("127.0.0.1", "localhost")
    assert _git_lines() == [
        doctor.Check(
            f"git server {works.url}",
            doctor.OK,
            "Works: GitLab, signed in as ivan.petrov, may clone and push.",
        ),
        doctor.Check(
            f"git server {refused_root}",
            doctor.WARN,
            "GitHub refused the token: it expired or was revoked",
            f"replace it: lado git-server add {refused_root} --token",
        ),
    ]


def test_a_gitlab_token_without_api_warns_for_its_merge_requests(git_api, lado_home):
    works = git_api("gitlab-git", token=GIT_TOKEN)
    _git_saved(works.url)
    assert _git_lines() == [
        doctor.Check(
            f"git server {works.url}",
            doctor.WARN,
            "Works: GitLab, signed in as ivan.petrov, may clone and push; glab cannot open "
            "merge requests: the token lacks api.",
            f"replace it with a token with the scope api: lado git-server add {works.url} --token",
        )
    ]


def test_no_saved_git_server_prints_no_line(lado_home):
    assert doctor.check_git_servers() == []
    assert not (lado_home / "lado.db").exists()
    state.add_session(state.Session("s", "/r", None, provider="claude"))
    assert doctor.check_git_servers() == []


def test_lado_db_at_another_schema_asks_no_git_server(git_api, lado_home):
    server = git_api("gitlab-full", token=GIT_TOKEN)
    _git_saved(server.url)
    agent_helpers.previous_schema()
    assert doctor.check_git_servers() == [
        doctor.Check("git servers", doctor.INFO, doctor.NOT_AT_SCHEMA)
    ]
    assert server.requests == []
    _unchanged(lado_home, OLDER)


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_git_server_that_does_not_answer_is_a_warning(git_api, lado_home):
    works = git_api("gitlab-full", token=GIT_TOKEN)
    silent = f"http://localhost:{_closed_port()}"
    _git_saved(silent)
    _git_saved(works.url)
    first, second = _git_lines()  # by host: 127.0.0.1 before localhost
    assert (first.name, first.level) == (f"git server {works.url}", doctor.OK)
    assert (second.name, second.level) == (f"git server {silent}", doctor.WARN)
    assert second.detail.startswith(f"localhost:{silent.rsplit(':', 1)[1]} does not answer: ")
    assert second.hint == git_servers.REACH_HINT


def test_a_missing_token_file_sends_nothing(git_api, lado_home):
    server = git_api("gitlab-full", token=GIT_TOKEN)
    saved = _git_saved(server.url)
    (lado_home / "git-servers" / saved.id / "token").unlink()
    assert _git_lines() == [
        doctor.Check(
            f"git server {server.url}",
            doctor.WARN,
            f"the token file of {server.url} is missing",
            f"replace it: lado git-server add {server.url} --token",
        )
    ]
    assert server.requests == []


def test_a_saved_address_no_longer_taken_is_its_own_warning(git_api, lado_home):
    works = git_api("gitlab-full", token=GIT_TOKEN)
    _git_saved(works.url)
    state.save_git_server(
        "old1", "https://aaa.corp.example?x=1", "aaa.corp.example", "gitlab", None
    )
    first, second = _git_lines()  # by host: 127.0.0.1 before aaa.corp.example
    assert (first.name, first.level) == (f"git server {works.url}", doctor.OK)
    assert second == doctor.Check(
        "git server https://aaa.corp.example?x=1",
        doctor.WARN,
        "its saved address is not taken any more (a git server's address holds no query)",
        "remove it: lado git-server remove https://aaa.corp.example?x=1",
    )


def test_git_servers_are_asked_at_once(git_api, lado_home, monkeypatch):
    monkeypatch.setattr(model_servers, "TIMEOUT", 2)
    _git_saved(git_api("hang").url)
    _git_saved(git_api("hang").url.replace("127.0.0.1", "localhost"))
    started = time.monotonic()
    found = _git_lines()
    assert [c.level for c in found] == [doctor.WARN, doctor.WARN]
    assert time.monotonic() - started < 3.5  # one after the other: 4 s


def test_the_git_server_lines_follow_git_author(git_api, lado_home, monkeypatch):
    _versions(monkeypatch)
    server = git_api("gitlab-full", token=GIT_TOKEN)
    _git_saved(server.url)
    names = [c.name for c in doctor.run_checks(which=lambda cmd: cmd)]
    assert names[names.index("git author") + 1] == f"git server {server.url}"


def test_git_server_lines_never_change_the_exit_status(git_api, lado_home, monkeypatch, capsys):
    _versions(monkeypatch)
    status_before, out = _doctor_output(monkeypatch, capsys)
    assert "git server" not in out
    refuses = git_api("gitlab-refuses")
    _git_saved(refuses.url)
    _git_saved(f"http://localhost:{_closed_port()}")
    status = doctor.main()
    out = capsys.readouterr().out
    assert status == status_before
    assert (
        f"[warn] git server {refuses.url}: GitLab refused the token: it expired or was revoked\n"
        f"       replace it: lado git-server add {refuses.url} --token\n"
    ) in out
    assert "[FAIL] git server" not in out


def test_doctor_saves_no_git_login(git_api, lado_home):
    server = git_api("gitlab-full", token=GIT_TOKEN)
    before = _git_saved(server.url, login=None)
    [line] = _git_lines()
    assert (line.level, line.detail) == (
        doctor.OK,
        "Works: GitLab, signed in as ivan.petrov, may clone and push.",
    )
    assert state.git_servers() == [before]


# The GitHub login (openspec capability doctor).


@pytest.fixture
def no_github(monkeypatch):
    for name in agent_env.GITHUB_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv(agent_env.ENV_DIR_VAR, raising=False)
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)


def _github_lines() -> list[tuple[str, str]]:
    return [(c.level, f"{c.name}: {c.detail}") for c in doctor.check_github_login()]


OUTSIDE = "GitHub login outside LADO"
NOT_USED = "set but not used: github.com takes its token from Settings → Git servers"


def test_the_outside_folder_and_a_projects_secret_are_named(no_github, monkeypatch, tmp_path, ws):
    folder = tmp_path / "secrets"
    folder.mkdir()
    (folder / "GH_TOKEN").write_text("ghp_CANARY_out\n")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(folder))
    projects.create("shop", None)
    projects.set_secret("shop", "GH_TOKEN", "ghp_CANARY_project")
    state.record_github_takeover("none", None)
    lines = _github_lines()
    assert lines == [
        (doctor.WARN, f"{OUTSIDE}: GH_TOKEN in {folder}, GH_TOKEN of project shop {NOT_USED}")
    ]
    assert "CANARY" not in str(lines)


def test_the_shell_and_gh_s_own_login(no_github, monkeypatch):
    from lado import github_takeover

    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setattr(github_takeover, "gh_token", lambda env: "gho_own")
    state.record_github_takeover("none", None)
    assert _github_lines() == [
        (doctor.WARN, f"{OUTSIDE}: GITHUB_TOKEN of your shell {NOT_USED}"),
        (doctor.INFO, f"{OUTSIDE}: the GitHub CLI's own login is not used by agents"),
    ]


def test_no_github_login_no_line(no_github):
    state.record_github_takeover("none", None)
    assert _github_lines() == []


def test_the_takeover_lines(no_github):
    assert _github_lines() == [
        (doctor.INFO, "GitHub login: taken over at the next lado ui or lado start")
    ]
    state.record_github_takeover("pending", "the GitHub CLI's login", "keychain locked")
    assert _github_lines() == [
        (
            doctor.INFO,
            "GitHub login: taken over at the next lado ui or lado start; the last try could "
            "not read the GitHub CLI's login: keychain locked",
        )
    ]
    state.record_github_takeover("saved", "GH_TOKEN in /run/secrets")
    with state.connect() as db:
        db.execute("UPDATE github_takeover SET ran_at = '2026-11-18 10:00:00'")
    assert _github_lines() == [
        (doctor.INFO, "GitHub login: taken over from GH_TOKEN in /run/secrets on 2026-11-18")
    ]
    state.record_github_takeover("refused", "GH_TOKEN of your shell")
    assert _github_lines() == [
        (doctor.WARN, "GitHub login: GitHub refused the token of GH_TOKEN of your shell")
    ]
    for outcome in ("kept", "none"):
        state.record_github_takeover(outcome, None)
        assert _github_lines() == []


def test_a_busy_lado_db_is_one_warning(no_github, monkeypatch, capsys):
    _versions(monkeypatch)
    _git_saved("https://gitlab.corp.ru")

    def busy():
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "git_servers", busy)
    monkeypatch.setattr(state, "github_takeover", busy)
    status, out = _doctor_output(monkeypatch, capsys)
    assert out.count("lado.db is busy") == 1
    assert "[warn] git servers: not checked: lado.db is busy\n" in out
    assert "Python" in out.split("lado.db is busy")[0] + out.split("lado.db is busy")[1]


# A git server's certificate.


def _corp(git_api, tmp_path, profile="gitlab-full"):
    root = certificates.authority("Corp Root CA")
    leaf = certificates.server("localhost", root)
    chain = certificates.write_chain(tmp_path / profile, leaf, root)
    server = git_api(profile, token=GIT_TOKEN, certificate=chain)
    return server.url.replace("127.0.0.1", "localhost"), root


def test_an_untrusted_certificate_is_a_warning_that_trusts_nothing(git_api, lado_home, tmp_path):
    url, _ = _corp(git_api, tmp_path)
    saved = _git_saved(url)
    assert _git_lines() == [
        doctor.Check(
            f"git server {url}",
            doctor.WARN,
            f"the certificate of {url} is not trusted",
            f"trust it: lado git-server check {url}, or Check in Settings → Git servers",
        )
    ]
    assert git_servers.certificate(saved) is None


def test_a_github_server_with_a_certificate_says_gh_does_not_get_it(git_api, lado_home, tmp_path):
    url, root = _corp(git_api, tmp_path, "github-repo")
    at = git_servers.address(url)
    git_servers.save(
        at, git_servers.Checked(git_kinds.by_name("github"), "ivan"), GIT_TOKEN, root.pem
    )
    assert _git_lines() == [
        doctor.Check(
            f"git server {url}",
            doctor.OK,
            "Works: GitHub, signed in as ivan.petrov, may clone and push.",
        ),
        doctor.Check(
            "gh",
            doctor.INFO,
            f"does not get the certificate of {url}: agents' gh cannot reach it; git can",
        ),
    ]


def test_a_certificate_trust_cannot_fix_keeps_the_checks_hint(git_api, lado_home, tmp_path):
    root = certificates.authority("Corp Root CA")
    leaf = certificates.server("other.corp.example", root)
    chain = certificates.write_chain(tmp_path / "other", leaf, root)
    url = git_api("gitlab-full", token=GIT_TOKEN, certificate=chain).url
    url = url.replace("127.0.0.1", "localhost")
    _git_saved(url)
    assert _git_lines() == [
        doctor.Check(
            f"git server {url}",
            doctor.WARN,
            f"the certificate of {url} is not issued for localhost: trusting it would not help",
            "ask the server's administrator",
        )
    ]


# The saved servers' tools (openspec capability doctor).


@pytest.fixture
def agents_tools(monkeypatch, tmp_path):
    """The agents' environment is LADO's own, its PATH a folder of the test's tools and git."""
    import shutil

    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    folder = tmp_path / "tools"
    folder.mkdir()
    (folder / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(folder))

    def tool(name, line):
        (folder / name).write_text(f"#!/bin/sh\necho '{line}'\n")
        (folder / name).chmod(0o755)

    return tool


def test_glab_of_a_saved_gitlab_is_ok_with_its_version(agents_tools, lado_home):
    agents_tools("glab", "glab 1.130.0 (206ebab4f)")
    _git_saved("https://gitlab.corp.example")
    assert doctor.check_host_tools() == [
        doctor.Check("glab", doctor.OK, "glab 1.130.0 (206ebab4f)")
    ]


def test_a_missing_glab_warns_with_what_to_install(agents_tools, lado_home):
    _git_saved("https://gitlab.corp.example")
    _git_saved("https://git.lan")
    assert doctor.check_host_tools() == [
        doctor.Check(
            "glab",
            doctor.WARN,
            "not on the agents' PATH: agents cannot open merge requests on "
            "https://git.lan, https://gitlab.corp.example",
            "install glab 1.114.0 or newer",
        )
    ]


def test_an_old_glab_warns(agents_tools, lado_home):
    agents_tools("glab", "glab 1.80.0 (x)")
    _git_saved("https://gitlab.corp.example")
    assert doctor.check_host_tools() == [
        doctor.Check(
            "glab",
            doctor.WARN,
            "glab 1.80.0 is older than 1.114.0, which LADO needs to sign it in",
            "update glab",
        )
    ]


def test_only_github_saved_gives_a_gh_line_alone(agents_tools, lado_home):
    agents_tools("gh", "gh version 2.83.0 (2026-10-01)")
    agents_tools("glab", "glab 1.130.0 (x)")
    _git_saved("https://github.com", "github")
    assert doctor.check_host_tools() == [
        doctor.Check("gh", doctor.OK, "gh version 2.83.0 (2026-10-01)")
    ]


def test_no_saved_server_no_tool_line(agents_tools, lado_home):
    assert doctor.check_host_tools() == []
    assert not (lado_home / "lado.db").exists()


def test_a_missing_tool_never_changes_the_exit_status(agents_tools, lado_home, monkeypatch, capsys):
    _git_saved("https://gitlab.corp.example")
    monkeypatch.setattr(doctor, "check_git_servers", lambda: [])
    monkeypatch.setattr(doctor, "run_checks", lambda: doctor.check_host_tools())
    assert doctor.main() == 0
    assert "[warn] glab: not on the agents' PATH" in capsys.readouterr().out


# The GitLab login outside LADO (openspec capability doctor).

GITLAB_OUTSIDE = "GitLab login outside LADO"
GITLAB_NOT_USED = "set but not used: a GitLab takes its token from Settings → Git servers"
GLAB_OWN = (doctor.INFO, f"{GITLAB_OUTSIDE}: the GitLab CLI's own login is not used by agents")


@pytest.fixture
def no_gitlab(monkeypatch, tmp_path):
    for name in (*agent_env.GITLAB_VARIABLES, "OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv(agent_env.ENV_DIR_VAR, raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv(agent_env.SOURCE_VAR, agent_env.INHERIT)
    home = tmp_path / "human"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


def _gitlab_lines() -> list[tuple[str, str]]:
    return [(c.level, f"{c.name}: {c.detail}") for c in doctor.check_gitlab_login()]


def test_a_gitlab_token_of_the_shell_is_named(no_gitlab, monkeypatch):
    monkeypatch.setenv("GITLAB_TOKEN", "glpat-CANARY")
    lines = _gitlab_lines()
    assert lines == [
        (doctor.WARN, f"{GITLAB_OUTSIDE}: GITLAB_TOKEN of your shell {GITLAB_NOT_USED}")
    ]
    assert "CANARY" not in str(lines)


def test_a_gitlab_host_of_the_shell_is_named(no_gitlab, monkeypatch):
    monkeypatch.setenv("GITLAB_API_HOST", "gitlab.other.example")
    monkeypatch.setenv("GITLAB_REPO", "gitlab.other.example/team/app")
    assert _gitlab_lines() == [
        (
            doctor.WARN,
            f"{GITLAB_OUTSIDE}: GITLAB_API_HOST of your shell, GITLAB_REPO of your shell "
            f"{GITLAB_NOT_USED}",
        )
    ]


def test_an_oauth_token_agents_keep_is_named(no_gitlab, monkeypatch):
    # glab sends OAUTH_TOKEN to a GitLab not in the list (gitlab.com for a repository on
    # none); agents keep it, as other tools read it too.
    monkeypatch.setenv("OAUTH_TOKEN", "CANARY-oauth")
    lines = _gitlab_lines()
    assert lines == [
        (
            doctor.WARN,
            f"{GITLAB_OUTSIDE}: OAUTH_TOKEN of your shell reaches agents: their glab sends it "
            "to a GitLab not in Settings → Git servers (gitlab.com by default)",
        )
    ]
    assert "CANARY" not in str(lines)
    [check] = doctor.check_gitlab_login()
    assert check.hint == "remove it from the agents' environment unless another tool needs it"


def test_a_gitlab_variable_of_the_folder_and_a_project_are_named(
    no_gitlab, monkeypatch, tmp_path, ws
):
    folder = tmp_path / "secrets"
    folder.mkdir()
    (folder / "GITLAB_TOKEN").write_text("glpat-CANARY\n")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(folder))
    projects.create("shop", None)
    projects.set_secret("shop", "GL_HOST", "gitlab.corp.example")
    assert _gitlab_lines() == [
        (
            doctor.WARN,
            f"{GITLAB_OUTSIDE}: GITLAB_TOKEN in {folder}, GL_HOST of project shop "
            f"{GITLAB_NOT_USED}",
        )
    ]


@pytest.mark.parametrize(
    "text",
    [
        "hosts:\n    gitlab.com:\n        token: glpat-CANARY\n",
        "hosts:\n    gitlab.com:\n        use_keyring: true\n",
    ],
)
@pytest.mark.parametrize("xdg", [False, True])
def test_the_gitlab_clis_own_login_is_named(no_gitlab, monkeypatch, tmp_path, text, xdg):
    config = tmp_path / "xdg" if xdg else no_gitlab / ".config"
    if xdg:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    (config / "glab-cli").mkdir(parents=True)
    (config / "glab-cli" / "config.yml").write_text(text)
    assert _gitlab_lines() == [GLAB_OWN]


@pytest.mark.parametrize(
    "text",
    [
        'hosts:\n    gitlab.com:\n        token: ""\n        use_keyring: false\n',
        # glab's own first configuration: empty keys, each after its comment.
        "hosts:\n    gitlab.com:\n        # Your GitLab access token.\n        token:\n"
        "        # CI job token used for Job-Token authentication.\n        job_token:\n"
        "        # Store the host's credentials in the keyring (true/false).\n"
        "        use_keyring:\n        # A token-helper, valueFromCommand: x\n",
    ],
)
def test_glab_without_a_login_is_not_named(no_gitlab, text):
    (no_gitlab / ".config" / "glab-cli").mkdir(parents=True)
    (no_gitlab / ".config" / "glab-cli" / "config.yml").write_text(text)
    assert _gitlab_lines() == []


def test_no_gitlab_login_no_line(no_gitlab):
    assert _gitlab_lines() == []


def test_a_closed_lado_folder_is_ok_right_after_the_lado_line(lado_home):
    lado_home.mkdir(mode=0o700)
    checks = doctor.run_checks(which=lambda c: c)
    names = [c.name for c in checks]
    assert names[names.index("LADO") + 1] == "LADO's folder"
    assert doctor.check_home() == doctor.Check(
        "LADO's folder", doctor.OK, f"{lado_home}, closed to other users"
    )


def test_a_lado_folder_not_made_yet_is_ok_and_not_made(lado_home):
    assert doctor.check_home() == doctor.Check(
        "LADO's folder", doctor.OK, f"{lado_home}, not made yet: LADO makes it closed to others"
    )
    assert not lado_home.exists()


def test_the_users_open_lado_folder_is_named_with_the_command_and_left_open(lado_home):
    lado_home.mkdir(mode=0o700)
    lado_home.chmod(0o755)
    quoted = shlex.quote(str(lado_home))
    assert doctor.check_home() == doctor.Check(
        "LADO's folder",
        doctor.WARN,
        f"{lado_home} is open to other users (mode 755)",
        f"close it: chmod 700 {quoted} (lado start does it too)",
    )
    doctor.run_checks(which=lambda c: c)
    assert lado_home.stat().st_mode & 0o777 == 0o755


def test_another_users_open_lado_folder_is_named_with_its_owner(lado_home, monkeypatch):
    lado_home.mkdir(mode=0o700)
    lado_home.chmod(0o755)
    owner = lado_home.stat().st_uid
    names = {owner: "alice", owner + 1: "bob"}
    monkeypatch.setattr(os, "getuid", lambda: owner + 1)
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name=names[uid]))
    quoted = shlex.quote(str(lado_home))
    assert doctor.check_home() == doctor.Check(
        "LADO's folder",
        doctor.WARN,
        f"{lado_home} belongs to alice, not to you: LADO leaves it as it is, and other users "
        "may read it",
        f"make it yours and close it: sudo chown bob {quoted} && chmod 700 {quoted}, or set "
        "LADO_HOME to a folder of your own",
    )
    assert lado_home.stat().st_mode & 0o777 == 0o755


def test_an_owner_without_an_account_is_named_by_uid(lado_home, monkeypatch):
    lado_home.mkdir(mode=0o700)
    lado_home.chmod(0o777)
    owner = lado_home.stat().st_uid
    monkeypatch.setattr(os, "getuid", lambda: owner + 1)

    def no_account(uid):
        raise KeyError(uid)

    monkeypatch.setattr(pwd, "getpwuid", no_account)
    check = doctor.check_home()
    assert check.detail.startswith(f"{lado_home} belongs to {owner}, not to you")
    assert f"sudo chown {owner + 1} " in check.hint
