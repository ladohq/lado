"""lado.clone: a repository from its git URL (openspec change clone-from-url)."""

import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
from agent_helpers import (
    PRIVATE_URL,
    bare_remote,
    ended,
    fake_git,
    fake_git_calls,
    init_repo,
    private_access,
)

from lado import agent_env, clone, git_workspace, project_secrets, projects, runtime


@pytest.mark.parametrize(
    "source",
    [
        "https://github.com/ladohq/lado",
        "http://git.example.com/a/b.git",
        "ssh://git@host:2222/a/b.git",
        "git://host/a/b",
        "file:///srv/app.git",
        "git@github.com:ladohq/lado.git",
    ],
)
def test_a_git_url(source):
    assert clone.is_url(source)


@pytest.mark.parametrize(
    "source", ["~/projects/app", "app", "/srv/app.git", "host:path", "C:/x", ".", ""]
)
def test_a_folder(source):
    assert not clone.is_url(source)


def test_default_folder(home_workspace, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("LADO_REPOS", raising=False)
    assert clone.default_folder("https://github.com/ladohq/marketplace.git/") == (
        tmp_path / "workspace" / "marketplace"
    )
    assert clone.default_folder("git@github.com:ladohq/lado.git") == (
        tmp_path / "workspace" / "lado"
    )
    assert clone.default_folder("file:///srv/app.git") == tmp_path / "workspace" / "app"


def test_the_default_folder_is_in_the_workspace(home_workspace, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "repos"))
    assert clone.default_folder("git@github.com:acme/app.git") == tmp_path / "repos" / "app"
    monkeypatch.setenv("LADO_REPOS", "code")  # relative: ignored
    assert clone.default_folder("git@github.com:acme/app.git") == tmp_path / "workspace" / "app"


def test_address_parts():
    ssh = clone.Address.parse("ssh://deploy@Git.Example.com:2222/~/team/app.git")
    assert (ssh.scheme, ssh.user, ssh.host, ssh.port) == ("ssh", "deploy", "git.example.com", 2222)
    assert (ssh.repo_name, ssh.owner) == ("app", "team")
    scp = clone.Address.parse("git@github.com:ladohq/lado.git")
    assert (scp.scheme, scp.user, scp.host, scp.port) == ("ssh", "git", "github.com", None)
    assert (scp.repo_name, scp.owner) == ("lado", "ladohq")
    https = clone.Address.parse("https://ghp_x@github.com/acme/app")
    assert (https.user, https.host, https.repo_name, https.owner) == (
        "ghp_x",
        "github.com",
        "app",
        "acme",
    )
    assert clone.Address.parse("https://host/app").owner is None


SAME = [
    ("git@github.com:ladohq/lado.git", "https://github.com/ladohq/lado"),
    ("https://github.com/ladohq/lado.git", "ssh://git@github.com:22/ladohq/lado"),
    ("https://GitHub.com/ladohq/lado/", "git://github.com/ladohq/lado.git"),
    ("ssh://git@host/~/team/app.git", "git@host:team/app"),
    ("https://user:pw@host/a/b", "https://host/a/b"),
]
OTHER = [
    ("git@github.com:acme/app.git", "git@github.com:ladohq/app.git"),
    ("https://github.com/ladohq/lado", "https://gitlab.com/ladohq/lado"),
    ("https://github.com/ladohq/lado", "file:///srv/lado"),
]


@pytest.mark.parametrize(("one", "other"), SAME)
def test_the_same_repository_over_another_protocol(one, other):
    assert clone.Address.parse(one).same_repo(clone.Address.parse(other))
    assert clone.Address.parse(other).same_repo(clone.Address.parse(one))


@pytest.mark.parametrize(("one", "other"), OTHER)
def test_another_repository(one, other):
    assert not clone.Address.parse(one).same_repo(clone.Address.parse(other))


def test_local_repositories_compare_by_real_path(tmp_path):
    (tmp_path / "app.git").mkdir()
    (tmp_path / "link.git").symlink_to(tmp_path / "app.git")
    url = clone.Address.parse(f"file://{tmp_path}/app.git")
    assert url.same_repo(clone.Address.parse(f"file://{tmp_path}/link.git"))
    assert url.same_repo(clone.Address.parse(str(tmp_path / "link.git")))
    assert not url.same_repo(clone.Address.parse(f"file://{tmp_path}/other.git"))


def _with_origin(path: Path, origin: str | None) -> Path:
    init_repo(path)
    if origin:
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", origin], check=True)
    return path


def _listing(path: Path) -> list[tuple[str, int]]:
    return sorted((str(p), p.stat().st_mtime_ns) for p in [path, *path.rglob("*")])


def test_a_new_folder(tmp_path):
    target = clone.check_target("https://github.com/ladohq/lado", str(tmp_path / "lado"))
    assert (target.state, target.text) == ("new", "a new folder")
    assert not (tmp_path / "lado").exists()


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """The workspace <tmp>/ws with the project shop titled Shop; its folder."""
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    projects.create("shop", "Shop")
    return projects.folder("shop")


@pytest.mark.parametrize("made", [False, True])  # checked before the other states
def test_a_folder_in_a_project_is_no_target(shop, made):
    web = shop / "web"
    if made:
        web.mkdir()
    target = clone.check_target("https://github.com/shop/web", str(web))
    assert (target.state, target.text) == (
        "in_project",
        f"{web} belongs to the project Shop: start a session in the project",
    )
    assert target.hint == (
        runtime.Hint("See the project's repositories:", "lado project show shop")
        if made  # a folder of the name: adding the repository is refused too
        else runtime.Hint(
            "Add a repository to the project:",
            "lado project repo add shop https://github.com/shop/web",
        )
    )
    assert "in_project" not in clone.CAN_CLONE
    assert (
        clone.check_target("https://github.com/shop/web", str(shop.parent.parent / "web")).hint
        is None
    )


def test_a_clone_into_a_project_makes_nothing(shop):
    with pytest.raises(clone.CloneError) as refused:
        clone.clone("https://github.com/shop/web", str(shop / "web"))
    assert refused.value.kind == "in_project"
    assert refused.value.hint.command == "lado project repo add shop https://github.com/shop/web"
    assert list(shop.iterdir()) == []  # no temporary folder either


def test_a_folder_directly_in_the_named_project_takes_a_clone(shop):
    target = clone.check_target("https://github.com/shop/web", str(shop / "web"), project="shop")
    assert (target.state, target.hint) == ("new", None)


def test_every_other_folder_in_projects_stays_refused_with_a_project(shop):
    projects.create("acme", None)
    url = "https://github.com/shop/web"
    for path, project in [
        (shop / "web", "acme"),  # another project's
        (shop / "web" / "sub", "shop"),  # deeper down
        (shop, "shop"),  # the project's folder itself
        (projects.folder("acme") / "web", "shop"),
    ]:
        assert clone.check_target(url, str(path), project=project).state == "in_project"


def test_a_clone_into_a_project_lands_in_its_folder(shop):
    url = bare_remote(shop.parent.parent.parent)
    assert clone.clone(url, str(shop / "app"), project="shop") == str(shop / "app")
    assert _branch(shop / "app") == "main"
    assert sorted(p.name for p in shop.iterdir()) == ["app"]


def test_a_failed_clone_into_a_project_leaves_nothing(shop, tmp_path):
    with pytest.raises(clone.CloneError) as refused:
        clone.clone((tmp_path / "nothing.git").as_uri(), str(shop / "app"), project="shop")
    assert refused.value.kind == "not_found"
    assert list(shop.iterdir()) == []


def test_a_cancelled_clone_into_a_project_leaves_nothing(shop, tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path / "fake", "slow").items():
        monkeypatch.setenv(key, value)
    seen, cancelled = [], threading.Event()
    with pytest.raises(clone.CloneError, match="was cancelled"):
        clone.clone(
            "https://github.com/shop/web",
            str(shop / "web"),
            None,
            _cancel_after_first_progress(seen, cancelled),
            cancelled,
            project="shop",
        )
    [call] = fake_git_calls(tmp_path / "fake")
    assert ended(call["pid"]) and ended(call["child"])
    assert list(shop.iterdir()) == []


def test_an_empty_folder(tmp_path):
    (tmp_path / "lado").mkdir()
    target = clone.check_target("https://github.com/ladohq/lado", str(tmp_path / "lado"))
    assert (target.state, target.text) == ("empty", "an empty folder")


def test_a_clone_of_the_same_repository(tmp_path):
    folder = _with_origin(tmp_path / "lado", "git@github.com:ladohq/lado.git")
    before = _listing(folder)
    target = clone.check_target("https://github.com/ladohq/lado", str(folder))
    assert target.state == "same_repo"
    assert target.text == (
        f"{folder} is already a clone of this repository "
        "(origin git@github.com:ladohq/lado.git), on branch main"
    )
    assert (target.origin, target.branch) == ("git@github.com:ladohq/lado.git", "main")
    assert _listing(folder) == before


def test_another_repository_with_the_same_name(tmp_path):
    folder = _with_origin(tmp_path / "app", "git@github.com:acme/app.git")
    before = _listing(folder)
    target = clone.check_target("git@github.com:ladohq/app.git", str(folder))
    assert target.state == "other_repo"
    assert target.suggestion == str(tmp_path / "ladohq-app")
    assert target.text == (
        f"{folder} is a clone of another repository (origin git@github.com:acme/app.git): "
        f"choose another folder, e.g. {tmp_path / 'ladohq-app'}"
    )
    assert _listing(folder) == before


def test_no_suggestion_when_that_folder_is_taken_or_there_is_no_owner(tmp_path):
    folder = _with_origin(tmp_path / "app", "https://ghp_secret@github.com/acme/app")
    (tmp_path / "ladohq-app").mkdir()
    target = clone.check_target("git@github.com:ladohq/app.git", str(folder))
    assert (target.state, target.suggestion) == ("other_repo", None)
    assert target.text.endswith("(origin https://github.com/acme/app): choose another folder")
    assert "ghp_secret" not in target.text + str(target.origin)
    target = clone.check_target("https://host/app", str(folder))
    assert (target.state, target.suggestion) == ("other_repo", None)


def test_a_folder_with_other_files(tmp_path):
    folder = tmp_path / "app"
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    before = _listing(folder)
    target = clone.check_target("https://github.com/acme/app", str(folder))
    assert target.state == "not_empty"
    assert target.text == (
        f"{folder} is not empty and is not a clone of https://github.com/acme/app: "
        "choose another folder"
    )
    assert _listing(folder) == before


def test_a_subfolder_of_a_repository_or_one_without_origin_is_not_empty(tmp_path):
    repo = _with_origin(tmp_path / "app", "https://github.com/acme/app")
    (repo / "sub").mkdir()
    (repo / "sub" / "x").write_text("x")
    assert clone.check_target("https://github.com/acme/app", str(repo / "sub")).state == (
        "not_empty"
    )
    bare = _with_origin(tmp_path / "bare", None)
    assert clone.check_target("https://github.com/acme/bare", str(bare)).state == "not_empty"


def test_a_file(tmp_path):
    (tmp_path / "app").write_text("x")
    target = clone.check_target("https://github.com/acme/app", str(tmp_path / "app"))
    assert (target.state, target.text) == (
        "not_folder",
        f"{tmp_path / 'app'} is a file, not a folder",
    )


KIND_LINES = [
    (
        "git@github.com: Permission denied (publickey).\n"
        "fatal: Could not read from remote repository.\n",
        "ssh_denied",
    ),
    ("Host key verification failed.\nfatal: Could not read from remote repository.", "host_key"),
    (
        "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
        "login_needed",
    ),
    ("remote: Invalid username or password.\nfatal: Authentication failed for 'x'", "login_needed"),
    ("ERROR: Repository not found.\nfatal: Could not read from remote repository.", "not_found"),
    ("remote: Repository not found.\nfatal: repository 'https://x/a/b/' not found", "not_found"),
    ("fatal: '/x' does not appear to be a git repository", "not_found"),
    (
        "ssh: Could not resolve hostname nohost: nodename nor servname provided, or not known",
        "unreachable",
    ),
    ("fatal: unable to access 'https://x/': Could not resolve host: x", "unreachable"),
    ("ssh: connect to host h port 22: Connection refused", "unreachable"),
    ("ssh: connect to host h port 22: Operation timed out", "unreachable"),
    (
        "warning: Could not find remote branch dev to clone.\n"
        "fatal: Remote branch dev not found in upstream origin",
        "no_branch",
    ),
    ("fatal: something else entirely", "git_failed"),
]


@pytest.mark.parametrize(("stderr", "kind"), KIND_LINES)
def test_each_failure_kind_by_gits_words(stderr, kind):
    assert clone.failure("clone", "git@github.com:acme/app.git", stderr, "dev").kind == kind


def test_an_ssh_key_the_host_refuses():
    error = clone.failure("list", "git@github.com:acme/app.git", KIND_LINES[0][0])
    assert str(error) == (
        "cannot read git@github.com:acme/app.git: github.com refused this machine's ssh key "
        "(fatal: Could not read from remote repository.)"
    )
    assert error.hint == runtime.Hint(
        "Check that this machine's ssh key is added to your account on github.com:",
        "ssh -T git@github.com",
    )


def test_an_unknown_host_key_with_a_port_and_a_user():
    error = clone.failure("clone", "ssh://deploy@git.example.com:2222/a/b", KIND_LINES[1][0])
    assert str(error).startswith(
        "cannot clone ssh://deploy@git.example.com:2222/a/b: this machine does not know "
        "git.example.com's ssh host key yet ("
    )
    assert error.hint == runtime.Hint(
        "Connect once in a terminal and accept the host key:",
        "ssh -T -p 2222 deploy@git.example.com",
    )


def test_a_private_https_repository_without_a_login():
    error = clone.failure("clone", "https://github.com/acme/private", KIND_LINES[2][0])
    assert str(error) == (
        "cannot clone https://github.com/acme/private: github.com asks for a login "
        "(fatal: could not read Username for 'https://github.com': terminal prompts disabled)"
    )
    assert error.hint == runtime.Hint(
        "Add it as a git server with a token:", "lado git-server add https://github.com --token"
    )
    other = clone.failure("clone", "https://git.example.com/a/b", KIND_LINES[2][0])
    assert "git.example.com asks for a login (" in str(other)  # no saved server: add one
    assert other.hint == runtime.Hint(
        "Add it as a git server with a token:",
        "lado git-server add https://git.example.com --token",
    )
    ssh = clone.failure("clone", "ssh://git@git.example.com:2222/a/b", KIND_LINES[2][0])
    assert (
        "git.example.com asks for a login; set up a git credential helper for it on this "
        "machine (" in str(ssh)
    )
    assert ssh.hint is None


def test_a_github_login_hint_names_no_token_outside_lado(tmp_path, monkeypatch):
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(tmp_path))
    error = clone.failure("clone", "https://github.com/acme/private", KIND_LINES[2][0])
    assert error.hint.command == "lado git-server add https://github.com --token"
    assert "GH_TOKEN" not in error.hint.text and "gh auth" not in error.hint.command


def test_a_repository_github_does_not_show():
    error = clone.failure("list", "git@github.com:acme/app.git", KIND_LINES[4][0])
    assert str(error) == (
        "cannot read git@github.com:acme/app.git: no repository there, or this machine's "
        "account cannot read it (ERROR: Repository not found.)"
    )
    assert error.hint is None
    assert clone.failure("list", "https://gitlab.com/a/b", KIND_LINES[4][0]).hint is None


def test_unreachable_no_branch_and_other_failures_have_no_hint():
    unreachable = clone.failure("clone", "https://x/a/b", KIND_LINES[8][0])
    assert str(unreachable) == (
        "cannot clone https://x/a/b: x cannot be reached "
        "(fatal: unable to access 'https://x/': Could not resolve host: x)"
    )
    no_branch = clone.failure("clone", "https://x/a/b", KIND_LINES[11][0], "dev")
    assert str(no_branch) == (
        "cannot clone https://x/a/b: no branch dev "
        "(fatal: Remote branch dev not found in upstream origin)"
    )
    other = clone.failure("clone", "https://x/a/b", "hint: something\nlast words")
    assert str(other) == "cannot clone https://x/a/b: last words"
    assert (unreachable.hint, no_branch.hint, other.hint) == (None, None, None)


def test_a_token_in_the_url_is_never_shown():
    url = "https://ghp_secret@github.com/acme/app"
    stderr = (
        "fatal: unable to access 'https://ghp_secret@github.com/acme/app/': Could not resolve host"
    )
    error = clone.failure("clone", url, stderr)
    assert "https://github.com/acme/app" in str(error)
    assert "ghp_secret" not in str(error)


def test_git_runs_with_no_terminal_and_no_prompt(tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path, "fail").items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("GIT_ASKPASS", "/usr/local/bin/some-askpass")  # an IDE's, say
    with pytest.raises(clone.CloneError):
        clone.list_branches("https://github.com/acme/app")
    [call] = fake_git_calls(tmp_path)
    assert call["args"][0] == "ls-remote"
    assert call["sid"] == call["pid"]  # a session, and so a process group, of its own
    assert call["tty"] is False
    env = call["env"]
    assert (env["GIT_TERMINAL_PROMPT"], env["SSH_ASKPASS_REQUIRE"]) == ("0", "never")
    assert (env["GCM_INTERACTIVE"], env["LC_ALL"]) == ("never", "C")
    # Empty: git asks no askpass program (GIT_ASKPASS, core.askPass or SSH_ASKPASS).
    assert env["GIT_ASKPASS"] == ""
    assert "GIT_SSH_COMMAND" not in env


def _git_server():
    from lado import git_kinds, git_servers

    checked = git_servers.Checked(git_kinds.by_name("gitlab"), "ivan")
    return git_servers.save(git_servers.address("https://gitlab.corp.ru"), checked, "glpat-x")[0]


def test_a_clone_reaches_the_saved_git_servers(tmp_path, monkeypatch):
    from lado import git_servers

    for key, value in fake_git(tmp_path, "fail").items():
        monkeypatch.setenv(key, value)
    server = _git_server()
    with pytest.raises(clone.CloneError):
        clone.list_branches("git@gitlab.corp.ru:team/app.git")
    [call] = [c for c in fake_git_calls(tmp_path) if c["args"][0] == "ls-remote"]
    env = call["env"]
    expected = git_servers.variables(os.environ, [server])
    assert {k: env[k] for k in expected} == expected


def test_an_old_git_refuses_a_clone_from_a_saved_server(tmp_path, monkeypatch):
    folder = tmp_path / "old-git"
    folder.mkdir()
    (folder / "git").write_text("#!/bin/sh\necho 'git version 2.30.2'\n")
    (folder / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    _git_server()
    with pytest.raises(clone.CloneError) as refused:
        clone.list_branches("https://gitlab.corp.ru/team/app.git")
    assert refused.value.kind == "git_too_old"
    assert str(refused.value).startswith("git 2.30.2 is older than 2.31")


# A failure's way out through the git servers.

LOGIN_LINE = "fatal: Authentication failed for 'https://gitlab.corp.ru/team/app.git/'"
DENIED_LINE = (
    "fatal: unable to access 'https://gitlab.corp.ru/team/app.git/': The requested URL "
    "returned error: 403"
)
NOT_FOUND_LINE = "fatal: repository 'https://gitlab.corp.ru/team/app.git/' not found"


def check_hint(root: str) -> runtime.Hint:
    return runtime.Hint(
        "Check the git server:",
        f"lado git-server check {root}",
        (
            runtime.Hint(
                "If its token expired or was revoked, replace it:",
                f"lado git-server add {root} --token",
            ),
        ),
    )


CHECK_HINT = check_hint("https://gitlab.corp.ru")
CHECK_WAY = clone.ServerWay(
    "check",
    "gitlab.corp.ru",
    "https://gitlab.corp.ru",
    "Check this git server; if its token expired or was revoked, replace it there.",
)


def test_a_403_is_access_denied():
    assert clone.kind_of(DENIED_LINE) == "access_denied"
    assert clone.kind_of("remote: HTTP Basic: Access denied\n" + LOGIN_LINE) == "login_needed"


def test_github_403_without_an_entry_offers_to_add_it():
    stderr = (
        "fatal: unable to access 'https://github.com/acme/app/': The requested URL returned "
        "error: 403"
    )
    error = clone.failure("list", "https://github.com/acme/app", stderr)
    assert error.kind == "access_denied"
    assert str(error) == (
        "cannot read https://github.com/acme/app: github.com refused access "
        "(fatal: unable to access 'https://github.com/acme/app/': The requested URL returned "
        "error: 403)"
    )
    assert error.hint == ADD_GITHUB
    assert error.server == GITHUB_WAY


ADD_GITHUB = runtime.Hint(
    "Add it as a git server with a token:", "lado git-server add https://github.com --token"
)
GITHUB_WAY = clone.ServerWay(
    "add",
    "github.com",
    "https://github.com",
    "Add github.com as a git server with a token: LADO and its agents then sign in to it.",
)


def test_github_com_saved_and_refused_gets_the_two_line_hint(capsys):
    from lado import git_kinds, git_servers

    checked = git_servers.Checked(git_kinds.by_name("github"), "octo")
    git_servers.save(git_servers.address("github.com"), checked, "ghp_x")
    error = clone.failure("clone", "https://github.com/acme/private", KIND_LINES[2][0])
    assert str(error).startswith(
        "cannot clone https://github.com/acme/private: github.com refused the token of the git "
        "server https://github.com ("
    )
    assert error.hint == check_hint("https://github.com")
    assert error.hint.lines() == [
        "Check the git server: lado git-server check https://github.com",
        "If its token expired or was revoked, replace it: lado git-server add "
        "https://github.com --token",
    ]


def test_a_server_with_a_port_is_named_with_its_port():
    from lado import git_kinds, git_servers

    checked = git_servers.Checked(git_kinds.by_name("gitlab"), "ivan")
    git_servers.save(git_servers.address("https://git.test:8443"), checked, "glpat-x")
    error = clone.failure(
        "list", "https://git.test:8443/team/app.git", "fatal: Authentication failed for 'x'"
    )
    assert str(error).startswith(
        "cannot read https://git.test:8443/team/app.git: git.test:8443 refused the token of the "
        "git server https://git.test:8443 ("
    )
    assert error.hint == check_hint("https://git.test:8443")


@pytest.mark.parametrize(
    ("stderr", "kind", "reason"),
    [
        (
            LOGIN_LINE,
            "login_needed",
            "gitlab.corp.ru refused the token of the git server https://gitlab.corp.ru",
        ),
        (
            DENIED_LINE,
            "access_denied",
            "gitlab.corp.ru refused access with the token of the git server https://gitlab.corp.ru",
        ),
        (
            NOT_FOUND_LINE,
            "not_found",
            "no repository there, or the token of the git server https://gitlab.corp.ru "
            "cannot read it",
        ),
    ],
)
def test_a_saved_server_refusing_its_token_gets_the_check_hint(stderr, kind, reason):
    _git_server()
    error = clone.failure("list", "https://gitlab.corp.ru/team/app.git", stderr)
    assert error.kind == kind
    assert str(error) == (
        f"cannot read https://gitlab.corp.ru/team/app.git: {reason} ({stderr.strip()})"
    )
    assert (error.hint, error.server) == (CHECK_HINT, CHECK_WAY)


@pytest.mark.parametrize(
    "url", ["git@gitlab.corp.ru:team/app.git", "ssh://git@gitlab.corp.ru/team/app.git"]
)
def test_an_ssh_address_of_a_saved_server_gets_the_check_hint(url):
    _git_server()
    error = clone.failure("clone", url, LOGIN_LINE)
    assert "gitlab.corp.ru refused the token of the git server https://gitlab.corp.ru (" in str(
        error
    )
    assert (error.hint, error.server) == (CHECK_HINT, CHECK_WAY)


@pytest.mark.parametrize(
    ("url", "root", "key"),
    [
        ("https://git.acme.example/team/app.git", "https://git.acme.example", "git.acme.example"),
        (
            "http://git.acme.example:8080/team/app.git",
            "http://git.acme.example:8080",
            "git.acme.example:8080",
        ),
    ],
)
@pytest.mark.parametrize(
    ("stderr", "reason"),
    [
        (KIND_LINES[2][0], "asks for a login"),
        ("fatal: unable to access 'x': The requested URL returned error: 403", "refused access"),
    ],
)
def test_an_unsaved_host_asking_for_a_login_gets_the_add_hint(url, root, key, stderr, reason):
    _git_server()  # another host's
    error = clone.failure("list", url, stderr)
    assert str(error).startswith(f"cannot read {url}: git.acme.example {reason} (")
    assert error.hint == runtime.Hint(
        "Add it as a git server with a token:", f"lado git-server add {root} --token"
    )
    assert error.server == clone.ServerWay(
        "add",
        key,
        root,
        f"Add {key} as a git server with a token: LADO and its agents then sign in to it.",
    )


def test_an_unsaved_host_not_found_gets_no_hint():
    error = clone.failure("list", "https://git.acme.example/team/app.git", NOT_FOUND_LINE)
    assert "no repository there, or this machine's account cannot read it (" in str(error)
    assert (error.hint, error.server) == (None, None)


def test_an_unreachable_unsaved_host_gets_no_hint():
    stderr = "fatal: unable to access 'https://git.acme.example/': Could not resolve host: x"
    error = clone.failure("list", "https://git.acme.example/team/app.git", stderr)
    assert str(error).startswith(
        "cannot read https://git.acme.example/team/app.git: git.acme.example cannot be reached ("
    )
    assert (error.hint, error.server) == (None, None)


def test_an_unsaved_ssh_host_keeps_its_ssh_hints():
    error = clone.failure("list", "git@git.acme.example:team/app.git", KIND_LINES[0][0])
    assert error.kind == "ssh_denied"
    assert error.hint == runtime.Hint(
        "Check that this machine's ssh key is added to your account on git.acme.example:",
        "ssh -T git@git.acme.example",
    )
    assert error.server is None


@pytest.mark.parametrize(
    "url", ["http://gitlab.corp.ru/team/app.git", "https://gitlab.corp.ru:8443/team/app.git"]
)
def test_a_host_saved_under_another_scheme_gets_no_server_hint(url):
    _git_server()
    error = clone.failure("list", url, KIND_LINES[2][0])
    assert "gitlab.corp.ru asks for a login; set up a git credential helper for it" in str(error)
    assert (error.hint, error.server) == (None, None)


def test_github_without_an_entry_is_any_unsaved_host():
    _git_server()
    login = clone.failure("clone", "https://github.com/acme/private", KIND_LINES[2][0])
    assert "github.com asks for a login (" in str(login)
    assert (login.hint, login.server) == (ADD_GITHUB, GITHUB_WAY)
    hidden = clone.failure("list", "git@github.com:acme/app.git", KIND_LINES[4][0])
    assert (hidden.hint, hidden.server) == (None, None)


def test_a_kits_failure_carries_the_git_server_hints():
    _git_server()
    assert clone.explain("https://gitlab.corp.ru/kits/app.git", LOGIN_LINE) == (
        f"gitlab.corp.ru refused the token of the git server https://gitlab.corp.ru "
        f"({LOGIN_LINE}). Check the git server: lado git-server check https://gitlab.corp.ru. "
        "If its token expired or was revoked, replace it: lado git-server add "
        "https://gitlab.corp.ru --token"
    )
    assert clone.explain("https://github.com/ladohq/kit-epic.git", KIND_LINES[2][0]) == (
        f"github.com asks for a login ({KIND_LINES[2][0]}). Add it as a git server with a "
        "token: lado git-server add https://github.com --token"
    )
    assert clone.explain("https://git.acme.example/kits/app.git", KIND_LINES[2][0]).endswith(
        ". Add it as a git server with a token: lado git-server add https://git.acme.example "
        "--token"
    )


def test_a_clone_failure_with_lado_db_at_another_schema(lado_home):
    import agent_helpers

    _git_server()
    agent_helpers.previous_schema()
    error = clone.failure("list", "https://gitlab.corp.ru/team/app.git", LOGIN_LINE)
    assert "gitlab.corp.ru asks for a login; set up a git credential helper" in str(error)
    assert (error.hint, error.server) == (None, None)


def test_a_failure_with_no_lado_db_makes_none(lado_home):
    error = clone.failure("list", "https://git.acme.example/team/app.git", KIND_LINES[2][0])
    assert error.server is not None
    assert not (lado_home / "lado.db").exists()


# LADO's container has no ssh: an ssh failure there points at Settings → Git servers.

SSH_LINES = [KIND_LINES[0][0], KIND_LINES[1][0]]
NO_SSH = "LADO's container has no ssh: clone by the repository's https address"


@pytest.fixture
def in_container(monkeypatch):
    monkeypatch.setenv("LADO_CONTAINER", "1")


@pytest.mark.parametrize("stderr", SSH_LINES)
@pytest.mark.parametrize(
    "url", ["git@github.com:acme/app.git", "ssh://git@github.com:22/acme/app.git"]
)
def test_in_the_container_an_unsaved_ssh_host_gets_the_add_way(in_container, url, stderr):
    _git_server()  # another host's
    error = clone.failure("clone", url, stderr)
    assert str(error).startswith(
        f"cannot clone {url}: LADO's container has no ssh key for github.com ("
    )
    assert error.hint == ADD_GITHUB
    assert error.server == clone.ServerWay(
        "add",
        "github.com",
        "https://github.com",
        "Add github.com as a git server with a token: its git@ addresses then go over https too.",
    )


@pytest.mark.parametrize("stderr", SSH_LINES)
@pytest.mark.parametrize(
    "url",
    [
        "ssh://git@git.example:2222/team/app.git",
        "alice@github.com:acme/app.git",
        "ssh://github.com/acme/app.git",  # no user: ssh takes the local one
        "git@gitlab.corp.ru:team/app.git",  # saved, yet ssh ran
    ],
)
def test_in_the_container_another_ssh_address_asks_for_https(in_container, url, stderr):
    _git_server()
    error = clone.failure("list", url, stderr)
    assert str(error).startswith(f"cannot read {url}: {NO_SSH} (")
    assert (error.hint, error.server) == (None, None)


def test_in_the_container_a_kits_ssh_failure_names_the_git_server(in_container):
    assert clone.explain("git@github.com:ladohq/kit-epic.git", KIND_LINES[0][0]) == (
        "LADO's container has no ssh key for github.com (fatal: Could not read from remote "
        "repository.). Add it as a git server with a token: lado git-server add "
        "https://github.com --token"
    )


def test_in_the_container_an_ssh_failure_makes_no_lado_db(in_container, lado_home):
    error = clone.failure("list", "git@github.com:acme/app.git", KIND_LINES[0][0])
    assert error.server is not None
    assert not (lado_home / "lado.db").exists()


def test_in_the_container_lado_db_at_another_schema_asks_for_https(in_container, lado_home):
    import agent_helpers

    agent_helpers.previous_schema()
    error = clone.failure("list", "git@github.com:acme/app.git", KIND_LINES[0][0])
    assert NO_SSH in str(error)
    assert (error.hint, error.server) == (None, None)


@pytest.mark.parametrize("flag", ["", "0"])
def test_outside_the_container_the_ssh_hints_stay(monkeypatch, flag):
    monkeypatch.setenv("LADO_CONTAINER", flag)
    error = clone.failure("list", "git@github.com:acme/app.git", KIND_LINES[0][0])
    assert "github.com refused this machine's ssh key (" in str(error)
    assert error.server is None


def test_no_git(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(clone.CloneError) as refused:
        clone.list_branches("https://github.com/acme/app")
    assert refused.value.kind == "no_git"
    assert refused.value.hint is not None


def test_branches_and_the_default_one(tmp_path):
    remote = clone.list_branches(bare_remote(tmp_path))
    assert remote.branches == ["main", "develop", "release/1.2"]
    assert remote.default == "main"


def _write_layer(folder: Path, variables: dict[str, str]) -> None:
    folder.mkdir(exist_ok=True)
    for name, value in variables.items():
        (folder / name).write_text(value)


def test_the_outside_folder_gives_the_listing_and_the_clone_their_access(tmp_path, monkeypatch):
    access = private_access(bare_remote(tmp_path))
    monkeypatch.delenv(agent_env.ENV_DIR_VAR, raising=False)
    with pytest.raises(clone.CloneError) as refused:
        clone.list_branches(PRIVATE_URL)
    assert refused.value.kind == "unreachable"
    with pytest.raises(clone.CloneError):
        clone.clone(PRIVATE_URL, str(tmp_path / "none"))
    _write_layer(tmp_path / "secrets", access)  # after the first calls: read anew
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(tmp_path / "secrets"))
    assert clone.list_branches(PRIVATE_URL).default == "main"
    clone.clone(PRIVATE_URL, str(tmp_path / "copy"))
    assert _branch(tmp_path / "copy") == "main"


def test_a_projects_secrets_give_its_clone_their_access(shop, tmp_path, monkeypatch):
    monkeypatch.delenv(agent_env.ENV_DIR_VAR, raising=False)
    for name, value in private_access(bare_remote(tmp_path)).items():
        project_secrets.write("shop", name, value)
    assert clone.list_branches(PRIVATE_URL, project="shop").default == "main"
    projects.add_clone("shop", PRIVATE_URL, None)
    assert _branch(shop / "private") == "main"
    with pytest.raises(clone.CloneError) as refused:  # no project: none of a project's
        clone.list_branches(PRIVATE_URL)
    assert refused.value.kind == "unreachable"
    with pytest.raises(clone.CloneError):
        clone.clone(PRIVATE_URL, str(tmp_path / "other"))


def test_the_project_wins_over_the_outside_folder(shop, tmp_path, monkeypatch):
    remote = bare_remote(tmp_path / "theirs", branches=("theirs",))
    _write_layer(tmp_path / "secrets", private_access(remote))
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(tmp_path / "secrets"))
    for name, value in private_access(bare_remote(tmp_path / "ours", branches=())).items():
        project_secrets.write("shop", name, value)
    assert clone.list_branches(PRIVATE_URL, project="shop").branches == ["main"]
    assert clone.list_branches(PRIVATE_URL).branches == ["main", "theirs"]


def test_an_empty_repository(tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "empty.git")], check=True)
    with pytest.raises(clone.CloneError) as refused:
        clone.list_branches((tmp_path / "empty.git").as_uri())
    assert str(refused.value).endswith(": the repository has no branches yet")


def test_a_remote_that_is_not_there(tmp_path):
    with pytest.raises(clone.CloneError) as refused:
        clone.list_branches((tmp_path / "nothing.git").as_uri())
    assert refused.value.kind == "not_found"


def test_a_remote_that_does_not_answer(tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path, "slow").items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(clone, "LIST_TIMEOUT", 0.5)
    started = time.monotonic()
    with pytest.raises(clone.CloneError) as refused:
        clone.list_branches("https://git.example.com/a/b")
    assert time.monotonic() - started < 5
    assert str(refused.value) == (
        "cannot read https://git.example.com/a/b: git.example.com did not answer within 0.5 s"
    )
    [call] = fake_git_calls(tmp_path)
    assert ended(call["pid"]) and ended(call["child"])


def _branch(folder: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(folder), "symbolic-ref", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _leftovers(parent: Path) -> list[str]:
    return [p.name for p in parent.iterdir() if ".clone-" in p.name]


def test_a_clone_of_a_branch_lands_in_the_target(tmp_path):
    url = bare_remote(tmp_path)
    target = tmp_path / "deep" / "er" / "app"
    assert clone.clone(url, str(target), "develop") == str(target)
    assert _branch(target) == "develop"
    assert git_workspace.local(str(target)).origin_url() == url
    log = subprocess.run(
        ["git", "-C", str(target), "log", "--format=%s"], capture_output=True, text=True
    ).stdout.split()
    assert log == ["develop", "init"]  # all its history
    assert _leftovers(target.parent) == []


def test_a_clone_without_a_branch_takes_the_default_one_into_an_empty_folder(tmp_path):
    url = bare_remote(tmp_path)
    (tmp_path / "app").mkdir()
    clone.clone(url, str(tmp_path / "app"))
    assert _branch(tmp_path / "app") == "main"
    assert _leftovers(tmp_path) == []


def test_a_branch_that_is_not_there(tmp_path):
    url = bare_remote(tmp_path)
    with pytest.raises(clone.CloneError) as refused:
        clone.clone(url, str(tmp_path / "app"), "dev")
    assert refused.value.kind == "no_branch"
    assert f"cannot clone {url}: no branch dev (" in str(refused.value)
    assert not (tmp_path / "app").exists()
    assert _leftovers(tmp_path) == []


def test_a_folder_that_may_not_take_a_clone_is_refused_before_git(tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path / "fake", "ok").items():
        monkeypatch.setenv(key, value)
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "mine.txt").write_text("x")
    with pytest.raises(clone.CloneError) as refused:
        clone.clone("https://github.com/acme/app", str(tmp_path / "app"))
    assert refused.value.kind == "not_empty"
    assert fake_git_calls(tmp_path / "fake") == []
    assert sorted(p.name for p in (tmp_path / "app").iterdir()) == ["mine.txt"]


def _cancel_after_first_progress(seen, cancelled):
    def on_progress(progress):
        seen.append(progress)
        cancelled.set()

    return on_progress


def test_cancel_during_the_clone(tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path / "fake", "slow").items():
        monkeypatch.setenv(key, value)
    seen, cancelled = [], threading.Event()
    started = time.monotonic()
    with pytest.raises(clone.CloneError) as refused:
        clone.clone(
            "https://github.com/acme/app",
            str(tmp_path / "app"),
            "dev",
            _cancel_after_first_progress(seen, cancelled),
            cancelled,
        )
    assert time.monotonic() - started < 5
    assert refused.value.kind == "cancelled"
    assert str(refused.value) == "the clone of https://github.com/acme/app was cancelled"
    assert seen[0] == clone.Progress(
        "Receiving objects",
        0,
        "1.00 MiB | 2.00 MiB/s",
        "Receiving objects:  0% (0/100), 1.00 MiB | 2.00 MiB/s",
    )
    [call] = fake_git_calls(tmp_path / "fake")
    assert call["args"][:5] == ["clone", "--progress", "--no-recurse-submodules", "--branch", "dev"]
    assert ended(call["pid"]) and ended(call["child"])
    assert not (tmp_path / "app").exists()
    assert _leftovers(tmp_path) == []


def test_ctrl_c_during_the_clone_cleans_up_alike(tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path / "fake", "slow").items():
        monkeypatch.setenv(key, value)

    def interrupted(progress):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        clone.clone("https://github.com/acme/app", str(tmp_path / "app"), None, interrupted)
    [call] = fake_git_calls(tmp_path / "fake")
    assert ended(call["pid"]) and ended(call["child"])
    assert not (tmp_path / "app").exists()
    assert _leftovers(tmp_path) == []


def test_a_target_filled_during_the_clone(tmp_path, monkeypatch):
    for key, value in fake_git(tmp_path / "fake", "ok").items():
        monkeypatch.setenv(key, value)

    def meanwhile(progress):
        (tmp_path / "app").mkdir(exist_ok=True)
        (tmp_path / "app" / "theirs.txt").write_text("x")

    with pytest.raises(clone.CloneError) as refused:
        clone.clone("https://github.com/acme/app", str(tmp_path / "app"), None, meanwhile)
    assert refused.value.kind == "not_empty"
    assert sorted(p.name for p in (tmp_path / "app").iterdir()) == ["theirs.txt"]
    assert _leftovers(tmp_path) == []
    [call] = fake_git_calls(tmp_path / "fake")
    assert ended(call["pid"]) and ended(call["child"])


@pytest.mark.parametrize(
    ("line", "progress"),
    [
        (
            "Receiving objects:  45% (450/1000), 12.30 MiB | 2.10 MiB/s",
            ("Receiving objects", 45, "12.30 MiB | 2.10 MiB/s"),
        ),
        ("remote: Counting objects: 100% (3/3), done.", ("Counting objects", 100, "done.")),
        ("Resolving deltas:  12% (1/8)", ("Resolving deltas", 12, "")),
        ("Updating files: 100% (12/12), done.", ("Updating files", 100, "done.")),
        ("Cloning into 'app'...", None),
        ("remote: Enumerating objects: 5, done.", None),
    ],
)
def test_progress_lines(line, progress):
    parsed = clone.parse_progress(line)
    if progress is None:
        assert parsed is None
    else:
        assert (parsed.phase, parsed.percent, parsed.detail) == progress
        assert parsed.line == line


@pytest.fixture
def locked(tmp_path):
    """A folder no one may read or enter, and one that may be read but not written."""
    closed, read_only = tmp_path / "closed", tmp_path / "read-only"
    closed.mkdir()
    read_only.mkdir()
    closed.chmod(0o000)
    read_only.chmod(0o555)
    yield closed, read_only
    closed.chmod(0o755)
    read_only.chmod(0o755)


def test_a_folder_that_cannot_be_read_is_refused_not_raised(locked):
    closed, _ = locked
    for path in (closed, closed / "app"):
        with pytest.raises(clone.CloneError) as refused:
            clone.check_target("https://h/a/app", str(path))
        assert refused.value.kind == "no_access"
        assert str(refused.value).startswith(f"cannot look at {path}: ")


def test_a_folder_that_cannot_be_written_is_refused_not_raised(locked, tmp_path):
    _, read_only = locked
    url = bare_remote(tmp_path)
    with pytest.raises(clone.CloneError) as refused:
        clone.clone(url, str(read_only / "app"))
    assert refused.value.kind == "no_access"
    assert str(refused.value).startswith(f"cannot make a folder in {read_only}: ")


@pytest.mark.parametrize(
    "url", ["https://example.com/", "file:///", "git@host:.git", "https://h/x/..", "git@h:x/."]
)
def test_a_url_that_names_no_repository_has_no_default_folder(url, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(clone.CloneError) as refused:
        clone.default_folder(url)
    assert refused.value.kind == "no_repo_name"
    assert str(refused.value) == f"{url} names no repository: give the folder to clone into"


# A git server's certificate.

CERT_LINE = (
    "fatal: unable to access 'https://gitlab.corp.ru/team/app.git/': SSL certificate problem: "
    "unable to get local issuer certificate"
)


@pytest.mark.parametrize(
    "stderr",
    [
        CERT_LINE,
        "fatal: unable to access 'https://gitlab.corp.ru/team/app.git/': server certificate "
        "verification failed. CAfile: none CRLfile: none",
        # curl 8 with GnuTLS: the CI runner's git, as it said it
        "fatal: unable to access 'https://gitlab.corp.ru/team/app.git/': SSL certificate "
        "verification failed: certificate signer not trusted. (CAfile: "
        "/etc/ssl/certs/ca-certificates.crt CRLfile: none)",
        # a certificate of another host: curl with OpenSSL, then with GnuTLS
        "fatal: unable to access 'https://gitlab.corp.ru/team/app.git/': SSL: no alternative "
        "certificate subject name matches target host name 'gitlab.corp.ru'",
        "fatal: unable to access 'https://gitlab.corp.ru/team/app.git/': SSL: certificate "
        "subject name (other.corp.ru) does not match target host name 'gitlab.corp.ru'",
    ],
)
def test_a_saved_servers_untrusted_certificate_points_to_its_check(stderr):
    _git_server()
    error = clone.failure("clone", "https://gitlab.corp.ru/team/app.git", stderr)
    assert error.kind == "cert_untrusted"
    assert str(error) == (
        "cannot clone https://gitlab.corp.ru/team/app.git: the certificate of gitlab.corp.ru is "
        f"not trusted ({stderr})"
    )
    assert error.hint == runtime.Hint(
        "Check the git server and trust its certificate:",
        "lado git-server check https://gitlab.corp.ru",
    )
    assert error.server == clone.ServerWay(
        "check",
        "gitlab.corp.ru",
        "https://gitlab.corp.ru",
        "Check the git server and trust its certificate there.",
    )


def test_an_ssh_address_of_a_saved_server_with_an_untrusted_certificate():
    _git_server()
    error = clone.failure("clone", "git@gitlab.corp.ru:team/app.git", CERT_LINE)
    assert error.kind == "cert_untrusted"
    assert error.server.way == "check"


def test_an_unsaved_hosts_untrusted_certificate_points_to_add():
    error = clone.failure("list", "https://git.lab.example/app.git", CERT_LINE)
    assert error.kind == "cert_untrusted"
    assert str(error).startswith(
        "cannot read https://git.lab.example/app.git: the certificate of git.lab.example is not "
        "trusted ("
    )
    assert error.hint == runtime.Hint(
        "Add it as a git server with a token:",
        "lado git-server add https://git.lab.example --token",
    )
    assert error.server.way == "add"
