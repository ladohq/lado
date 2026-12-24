import json
import os
import subprocess
import sys
import time

import pytest
from agent_helpers import OLD_MODE_VARIABLE

from lado import agent_env


@pytest.fixture
def shell(tmp_path, monkeypatch):
    """Make $SHELL a script with the given rc lines before it runs the `-ilc` command, and
    the given lines after it."""

    def make(rc: str = "", after: str = "") -> str:
        path = tmp_path / "fake-shell"
        path.write_text(f'#!/bin/sh\n{rc}\n/bin/sh -c "$2"\nstatus=$?\n{after}\nexit $status\n')
        path.chmod(0o755)
        monkeypatch.setenv("SHELL", str(path))
        return str(path)

    monkeypatch.delenv(agent_env.SOURCE_VAR, raising=False)
    return make


def test_the_shell_is_run_as_a_login_interactive_shell(shell, tmp_path):
    seen = tmp_path / "args"
    shell(rc=f'echo "$1" > {seen}')
    agent_env.resolve()
    assert seen.read_text().strip() == "-ilc"


def test_variables_come_from_the_shell_between_its_noise(shell):
    shell(
        rc="echo 'Welcome to the machine'; printf 'prompt%% '; export FROM_RC=yes",
        after="echo 'bye'",
    )
    env = agent_env.resolve()
    assert env["FROM_RC"] == "yes"
    assert not any("Welcome" in v or "bye" in v for v in env.values())


def test_a_value_with_newlines_survives(shell):
    shell(rc="export MULTI='first\nsecond\n'")
    assert agent_env.resolve()["MULTI"] == "first\nsecond\n"


def test_the_callers_own_variables_do_not_reach_the_shell(shell, monkeypatch):
    shell(rc="export FROM_RC=yes")
    monkeypatch.setenv("ONLY_IN_CALLER", "1")
    monkeypatch.setenv("PATH", "/caller/bin:/usr/bin:/bin")
    env = agent_env.resolve()
    assert "ONLY_IN_CALLER" not in env
    assert "/caller/bin" not in env["PATH"]
    assert env["HOME"] == os.environ["HOME"]


def test_the_shell_does_not_start_from_what_lado_set_for_the_callers_launch(shell, monkeypatch):
    """An agent's `lado mcp` that spawns a worker has the TMPDIR LADO gave the agent (its own
    folder, named in LAUNCH_VARS): the worker's shell starts without it, so the worker's
    folder is never inside its spawner's (LAD-247); the user's TMPDIR still reaches it."""
    shell()
    monkeypatch.setenv("TMPDIR", "/tmp/lado-1000/shop/supervisor")
    monkeypatch.setenv(agent_env.LAUNCH_VARS, "LADO_AGENT,TMPDIR")
    assert "TMPDIR" not in agent_env.resolve()
    monkeypatch.setenv(agent_env.LAUNCH_VARS, "LADO_AGENT")
    assert agent_env.resolve()["TMPDIR"] == "/tmp/lado-1000/shop/supervisor"


def test_the_shells_own_bookkeeping_is_dropped(shell):
    shell()
    env = agent_env.resolve()
    assert not {"PWD", "OLDPWD", "SHLVL", "_"} & env.keys()


def test_exclusions_apply_to_the_shells_environment(shell):
    shell(rc="export TMUX=/tmp/x,1,0 TMUX_PANE=%1 CLAUDECODE=1 CLAUDE_CODE_SESSION_ID=s KEEP=1")
    env = agent_env.resolve()
    assert env["KEEP"] == "1"
    assert not {"TMUX", "TMUX_PANE", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID"} & env.keys()


def test_a_missing_shell_is_an_error(shell, monkeypatch):
    monkeypatch.delenv("SHELL")
    with pytest.raises(agent_env.AgentEnvError, match=r"\$SHELL is not set.*LADO_AGENT_ENV"):
        agent_env.resolve()


def test_a_shell_that_cannot_run_is_an_error(shell, monkeypatch, tmp_path):
    monkeypatch.setenv("SHELL", str(tmp_path / "no-such-shell"))
    with pytest.raises(agent_env.AgentEnvError, match="no-such-shell"):
        agent_env.resolve()


def test_a_failing_shell_is_an_error_with_its_command_and_stderr(shell):
    path = shell(rc="echo one >&2; echo 'rc is broken' >&2; exit 3")
    with pytest.raises(agent_env.AgentEnvError) as error:
        agent_env.resolve()
    text = str(error.value)
    assert path in text and "-ilc" in text
    assert "exit status 3" in text
    assert "rc is broken" in text


def test_a_shell_that_prints_no_environment_is_an_error(shell):
    path = shell(rc="echo 'no dump here' >&2; exit 0")
    with pytest.raises(agent_env.AgentEnvError, match="printed no environment") as error:
        agent_env.resolve()
    assert path in str(error.value) and "no dump here" in str(error.value)


def test_a_slow_shell_times_out(shell, monkeypatch, tmp_path):
    monkeypatch.setattr(agent_env, "TIMEOUT", 0.5)
    printed = tmp_path / "printed"
    shell(rc=f"echo stuck >&2; : > {printed}; sleep 30 & wait")
    # The deadline runs from the shell's start, and under load the shell may not print
    # its line within 0.5 s: the deadline's check waits until it has, the deadline itself
    # stays as it was.
    read_until = agent_env._read_until

    def after_the_line(fd, end, deadline):
        waited = time.monotonic() + 30
        while not printed.exists():
            if time.monotonic() > waited:
                pytest.fail(f"the shell did not write {printed}")
            time.sleep(0.01)
        return read_until(fd, end, deadline)

    monkeypatch.setattr(agent_env, "_read_until", after_the_line)
    with pytest.raises(agent_env.AgentEnvError, match=r"did not finish in 0.5 s") as error:
        agent_env.resolve()
    assert "stuck" in str(error.value)


def test_a_background_program_of_the_rc_files_does_not_hold_it_up(shell, monkeypatch):
    # It keeps the shell's output open after the shell is done, as a daemon started
    # without redirection does.
    monkeypatch.setattr(agent_env, "TIMEOUT", 2)
    shell(rc="sleep 4 & export FROM_RC=yes")
    assert agent_env.resolve()["FROM_RC"] == "yes"


def test_it_is_resolved_anew_each_time(shell, tmp_path):
    rc = tmp_path / "rc"
    rc.write_text("export VALUE=1\n")
    shell(rc=f". {rc}")
    assert agent_env.resolve()["VALUE"] == "1"
    rc.write_text("export VALUE=2\n")
    assert agent_env.resolve()["VALUE"] == "2"


def test_inherit_takes_the_callers_environment_without_the_exclusions(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("SHELL", "/no/such/shell")  # not run
    monkeypatch.setenv("ONLY_IN_CALLER", "1")
    monkeypatch.setenv("TMUX", "/tmp/x,1,0")
    monkeypatch.setenv("CLAUDECODE", "1")
    env = agent_env.resolve()
    assert env["ONLY_IN_CALLER"] == "1"
    assert not {"TMUX", "CLAUDECODE"} & env.keys()
    assert agent_env.source() == "inherit"


def test_inherit_takes_nothing_of_the_launch_of_the_agent_it_runs_in(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("ONLY_IN_CALLER", "1")
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"model": "a/b"}')
    monkeypatch.setenv("LADO_MODEL_KEY_GW", "KEY-CANARY")
    monkeypatch.setenv(agent_env.LAUNCH_VARS, "LADO_MODEL_KEY_GW,OPENCODE_CONFIG_CONTENT")
    env = agent_env.resolve()
    assert env["ONLY_IN_CALLER"] == "1"
    assert not {"OPENCODE_CONFIG_CONTENT", "LADO_MODEL_KEY_GW", agent_env.LAUNCH_VARS} & env.keys()


def test_inherit_takes_no_label_of_the_update_s_commands(monkeypatch):
    """`lado update` runs `lado start` with LADO_STARTED_BY (lado.server_start): an agent
    that start launches never hands it on to a server or a session it starts."""
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("LADO_STARTED_BY", "update")
    assert "LADO_STARTED_BY" not in agent_env.resolve()


def test_an_unknown_source_is_an_error(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "login")
    with pytest.raises(agent_env.AgentEnvError, match='LADO_AGENT_ENV="login"'):
        agent_env.resolve()


def test_the_launch_runs_its_command_with_exactly_that_environment(tmp_path):
    file = tmp_path / "agent" / "env.json"
    file.parent.mkdir()
    argv = agent_env.command(file, {"A": "1", "MULTI": "x\ny", "TERM": "dumb"}, ["env", "-0"])
    assert (file.stat().st_mode & 0o777) == 0o600
    # The pane's process has tmux's server environment and tmux's own variables.
    pane = {"PATH": os.environ["PATH"], "STRAY": "1", "TERM": "tmux-256color", "TMUX_PANE": "%3"}
    out = subprocess.run(argv, env=pane, capture_output=True, text=True, check=True).stdout
    got = dict(item.split("=", 1) for item in out.split("\0") if item)
    assert got == {"A": "1", "MULTI": "x\ny", "TERM": "tmux-256color", "TMUX_PANE": "%3"}
    assert not file.exists()  # it holds the user's keys: gone once read


def test_an_env_file_left_readable_by_all_is_made_the_users_only(tmp_path):
    file = tmp_path / "env.json"
    file.write_text("{}")  # left by a launch whose window never read it
    file.chmod(0o644)
    agent_env.command(file, {"KEY": "k"}, ["env"])
    assert (file.stat().st_mode & 0o777) == 0o600


def test_the_launch_finds_its_program_on_the_resolved_path(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    program = bin_dir / "only-here"
    program.write_text("#!/bin/sh\necho found\n")
    program.chmod(0o755)
    argv = agent_env.command(
        tmp_path / "env.json", {"PATH": f"{bin_dir}:/usr/bin:/bin"}, ["only-here"]
    )
    out = subprocess.run(argv, env={}, capture_output=True, text=True, check=True).stdout
    assert out == "found\n"


def test_the_dump_is_json_between_markers():
    # Guard the format the parser expects: one JSON object, nothing else, between markers.
    script, begin, end = agent_env.dump_script()
    out = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, check=True)
    inner = out.stdout.split(begin, 1)[1].split(end, 1)[0]
    assert json.loads(inner)["PATH"] == os.environ["PATH"]
    assert sys.executable in script


@pytest.fixture
def linux(tmp_path, monkeypatch):
    """A Linux machine of temporary files: no /etc/environment yet, not WSL, with a
    /usr/lib/wsl/lib folder (that alone makes no WSL)."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(agent_env, "ENVIRONMENT_FILE", tmp_path / "environment")
    monkeypatch.setattr(agent_env, "WSL_INTEROP", tmp_path / "WSLInterop")
    version = tmp_path / "version"
    version.write_text("Linux version 6.8.0-45-generic (buildd@lcy02-amd64-075) #45-Ubuntu\n")
    monkeypatch.setattr(agent_env, "PROC_VERSION", version)
    wsl_lib = tmp_path / "wsl-lib"
    wsl_lib.mkdir()
    monkeypatch.setattr(agent_env, "WSL_LIB", wsl_lib)
    return agent_env.ENVIRONMENT_FILE


def test_on_macos_the_path_starts_as_path_helper_rebuilds_it(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert agent_env.base_path() == agent_env.BasePath(
        agent_env.SHELL_PATH, "path_helper", "", False
    )


def test_on_linux_the_path_starts_from_etc_environment(linux):
    linux.write_text('PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/snap/bin"\n')
    assert agent_env.base_path() == agent_env.BasePath(
        "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/snap/bin", str(linux), "", False
    )


@pytest.mark.parametrize(
    ("text", "path"),
    [
        ("PATH=/a:/b\n", "/a:/b"),
        ('PATH="/a:/b"\n', "/a:/b"),
        ("export PATH=/a\n", "/a"),
        ('export PATH="/a"\n', "/a"),
        ("# PATH=/commented\n\n  \nLANG=C\nPATH=/a\n", "/a"),
        ("PATH=/first\nPATH=/last\n", "/last"),
    ],
)
def test_etc_environment_is_read_as_pam_env_reads_its_simple_form(linux, text, path):
    linux.write_text(text)
    assert agent_env.base_path().path == path


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("LANG=C.UTF-8\n", "no PATH in {file}"),
        ('PATH=""\n', "no PATH in {file}"),
        ("# PATH=/a\n", "no PATH in {file}"),
        ('PATH="/opt/bin:$PATH"\n', "a `$` in the PATH of {file}"),
    ],
)
def test_without_a_usable_path_there_the_linux_login_default_is_taken(linux, text, reason):
    linux.write_text(text)
    assert agent_env.base_path() == agent_env.BasePath(
        agent_env.LINUX_PATH, "default", reason.format(file=linux), False
    )


def test_a_missing_etc_environment_gives_the_default(linux):
    base = agent_env.base_path()
    assert (base.path, base.source) == (agent_env.LINUX_PATH, "default")
    assert base.reason == f"no {linux}"


def test_an_unreadable_etc_environment_gives_the_default_with_the_error(linux):
    linux.mkdir()  # reading a folder fails
    base = agent_env.base_path()
    assert (base.path, base.source) == (agent_env.LINUX_PATH, "default")
    assert base.reason.startswith(f"cannot read {linux}: ")


def test_wsl_is_told_by_its_interop_file_or_proc_version(linux):
    assert not agent_env.is_wsl()
    agent_env.WSL_INTEROP.write_text("enabled\n")
    assert agent_env.is_wsl()
    agent_env.WSL_INTEROP.unlink()
    agent_env.PROC_VERSION.write_text("Linux version 5.15.153.1-microsoft-standard-WSL2\n")
    assert agent_env.is_wsl()


def test_on_wsl_its_lib_folder_is_added_and_no_windows_path(linux, monkeypatch):
    agent_env.WSL_INTEROP.write_text("enabled\n")
    monkeypatch.setenv("PATH", "/usr/bin:/bin:/mnt/c/Windows/system32")  # the caller's
    linux.write_text('PATH="/usr/local/bin:/usr/bin:/bin"\n')
    assert agent_env.base_path() == agent_env.BasePath(
        f"/usr/local/bin:/usr/bin:/bin:{agent_env.WSL_LIB}", str(linux), "", True
    )
    linux.unlink()
    base = agent_env.base_path()
    assert base.path == f"{agent_env.LINUX_PATH}:{agent_env.WSL_LIB}" and base.wsl
    assert "/mnt/c" not in base.path


def test_on_wsl_a_missing_lib_folder_is_not_added(linux):
    agent_env.WSL_INTEROP.write_text("enabled\n")
    agent_env.WSL_LIB.rmdir()
    assert agent_env.base_path().path == agent_env.LINUX_PATH


def test_the_shell_starts_from_the_base_path(shell, linux, monkeypatch):
    linux.write_text("PATH=/opt/from-etc:/usr/bin:/bin\n")
    shell()
    assert agent_env.resolve()["PATH"] == "/opt/from-etc:/usr/bin:/bin"


# The outside folder (LADO_ENV_DIR): one file per variable, laid over the login shell's.


def write(folder, name, data: bytes):
    (folder / name).write_bytes(data)


@pytest.fixture
def outdir(tmp_path, monkeypatch):
    folder = tmp_path / "secrets"
    folder.mkdir()
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(folder))
    return folder


def test_a_file_is_a_variable(outdir):
    write(outdir, "YOUGILE_API_KEY", b"k-123\n")
    assert agent_env.outside().values == {"YOUGILE_API_KEY": "k-123"}


def test_one_trailing_newline_dropped(outdir):
    write(outdir, "A", b"x\r\n")
    write(outdir, "B", b"y\n\n")
    write(outdir, "C", b" z ")
    write(outdir, "lower_case", b"v")
    assert agent_env.outside().values == {"A": "x", "B": "y\n", "C": " z ", "lower_case": "v"}


def test_files_not_used_are_named_with_their_reason(outdir):
    write(outdir, "gh-token.txt", b"x")
    write(outdir, "GH_TOKEN~", b"x")
    write(outdir, "PATH", b"/evil")
    write(outdir, "HOME", b"/evil")
    write(outdir, "LADO_HOME", b"/x")
    write(outdir, "BIG", b"a" * 65537)
    write(outdir, "BIN", b"a\0b")
    write(outdir, "LATIN", b"\xff\xfe")
    write(outdir, ".hidden", b"x")
    write(outdir, ".GH_TOKEN.swp", b"x")
    (outdir / "sub").mkdir()
    os.mkfifo(outdir / "FIFO")
    found = agent_env.outside()
    assert found.values == {}
    folder = str(outdir)
    assert sorted(found.unused) == sorted(
        [
            f"variable file BIG in {folder} not used: larger than 64 KiB",
            f"variable file BIN in {folder} not used: not UTF-8 text",
            f"variable file LATIN in {folder} not used: not UTF-8 text",
            f"variable file FIFO in {folder} not used: not a regular file",
            f"variable file HOME in {folder} not used: a reserved name",
            f"variable file LADO_HOME in {folder} not used: a reserved name",
            f"variable file PATH in {folder} not used: a reserved name",
            f"variable file gh-token.txt in {folder} not used: not a variable name",
            f"variable file GH_TOKEN~ in {folder} not used: not a variable name",
            f"variable file sub/ in {folder} not used: in a subfolder",
        ]
    )


def test_a_file_of_exactly_the_limit_is_taken(outdir):
    write(outdir, "EDGE", b"a" * agent_env.MAX_VALUE)
    assert len(agent_env.outside().values["EDGE"]) == agent_env.MAX_VALUE


def test_a_symbolic_link_to_a_file_is_followed(outdir, tmp_path):
    # Docker's and Kubernetes' secrets are such links.
    (tmp_path / "real").write_text("v\n")
    (outdir / "LINKED").symlink_to(tmp_path / "real")
    assert agent_env.outside().values == {"LINKED": "v"}


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_an_unreadable_file_is_named(outdir):
    write(outdir, "SHUT", b"x")
    (outdir / "SHUT").chmod(0)
    [line] = agent_env.outside().unused
    assert line.startswith(f"variable file SHUT in {outdir} not used: cannot be read: ")


def test_no_folder_variable_no_layer(monkeypatch):
    monkeypatch.delenv(agent_env.ENV_DIR_VAR, raising=False)
    assert agent_env.outside() == agent_env.Outside("", {}, [])
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, "")
    assert agent_env.outside() == agent_env.Outside("", {}, [])


def test_a_missing_folder_is_no_layer_and_no_warning(tmp_path, monkeypatch):
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(tmp_path / "none"))
    found = agent_env.outside()
    assert (found.values, found.unused) == ({}, [])


def test_the_null_device_is_no_layer_and_no_warning(monkeypatch):
    # compose's default binds /dev/null at /run/secrets: no secrets, said nowhere.
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, os.devnull)
    assert agent_env.outside() == agent_env.Outside(os.devnull, {}, [])


def test_a_link_to_the_null_device_is_no_layer(tmp_path, monkeypatch):
    # A path where the null device is, not its name: as a bind of /dev/null is.
    (tmp_path / "secrets").symlink_to(os.devnull)
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(tmp_path / "secrets"))
    assert agent_env.outside() == agent_env.Outside(str(tmp_path / "secrets"), {}, [])


def test_another_device_is_named(monkeypatch):
    # Only the null device means "no secrets"; another one there is a mistake.
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, "/dev/zero")
    assert agent_env.outside().unused == [
        "variable folder /dev/zero (LADO_ENV_DIR) not used: not a folder"
    ]


def test_a_relative_folder_is_named(monkeypatch):
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, "secrets")
    assert agent_env.outside().unused == [
        "variable folder secrets (LADO_ENV_DIR) not used: not an absolute path"
    ]


def test_a_file_in_place_of_the_folder_is_named(tmp_path, monkeypatch):
    (tmp_path / "f").write_text("x")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, str(tmp_path / "f"))
    assert agent_env.outside().unused == [
        f"variable folder {tmp_path / 'f'} (LADO_ENV_DIR) not used: not a folder"
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists any folder")
def test_folder_cannot_be_listed(outdir):
    write(outdir, "KEY", b"v")
    outdir.chmod(0)
    try:
        found = agent_env.outside()
        [line] = found.unused
        assert line.startswith(
            f"variable folder {outdir} (LADO_ENV_DIR) not used: cannot be listed"
        )
        assert found.values == {}
    finally:
        outdir.chmod(0o700)


def test_the_folder_wins_over_the_login_shell(shell, outdir):
    shell(rc="export YOUGILE_API_KEY=old KEEP=1")
    write(outdir, "YOUGILE_API_KEY", b"new\n")
    env = agent_env.resolve()
    assert (env["YOUGILE_API_KEY"], env["KEEP"]) == ("new", "1")


def test_the_folder_wins_over_the_inherited_environment(outdir, monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("YOUGILE_API_KEY", "old")
    write(outdir, "YOUGILE_API_KEY", b"new\n")
    write(outdir, "PATH", b"/evil")
    env = agent_env.resolve()
    assert env["YOUGILE_API_KEY"] == "new"
    assert env["PATH"] == os.environ["PATH"]


def test_github_variables_from_no_layer(shell, outdir):
    names = agent_env.GITHUB_VARIABLES
    shell(rc="export " + " ".join(f"{name}=shell" for name in names))
    for name in names:
        write(outdir, name, b"out\n")
    env = agent_env.resolve({name: "project" for name in names})
    assert [name for name in names if name in env] == []
    layers = agent_env.layers({"GH_TOKEN": "project"})
    assert (layers.shell["GH_TOKEN"], layers.outside["GH_TOKEN"]) == ("shell", "out")  # kept


def test_gitlab_variables_from_no_layer(shell, outdir):
    names = agent_env.GITLAB_VARIABLES
    assert names == (
        "GITLAB_TOKEN",
        "GITLAB_ACCESS_TOKEN",
        "GITLAB_HOST",
        "GITLAB_URI",
        "GL_HOST",
        "GLAB_CONFIG_DIR",
        "GITLAB_API_HOST",
        "GITLAB_REPO",
    )
    assert "GITLAB_URL" not in names  # glab 1.131 sends no request elsewhere by it
    shell(rc="export OAUTH_TOKEN=shell CA_CERT=shell " + " ".join(f"{n}=shell" for n in names))
    for name in names:
        write(outdir, name, b"out\n")
    env = agent_env.resolve({name: "project" for name in names})
    assert [name for name in names if name in env] == []
    # Names glab reads that other tools read too stay theirs.
    assert (env["OAUTH_TOKEN"], env["CA_CERT"]) == ("shell", "shell")


def test_for_git_drops_github_variables(outdir, monkeypatch, lado_home):
    for name in agent_env.GITHUB_VARIABLES:
        monkeypatch.setenv(name, "lado's")
        write(outdir, name, b"out\n")
    env = agent_env.for_git({"GH_TOKEN": "project"})
    assert [name for name in agent_env.GITHUB_VARIABLES if name in env] == ["GH_CONFIG_DIR"]
    assert env["GH_CONFIG_DIR"] == str(lado_home / "gh")


def test_the_project_wins_over_the_folder_and_the_login_shell(shell, outdir):
    shell(rc="export BOARD_URL=shell MODEL_URL=shell-m KEEP=1")
    write(outdir, "BOARD_URL", b"out\n")
    write(outdir, "OTHER", b"o")
    env = agent_env.resolve({"BOARD_URL": "proj", "MODEL_URL": "proj-m"})
    assert (env["BOARD_URL"], env["MODEL_URL"], env["OTHER"], env["KEEP"]) == (
        "proj",
        "proj-m",
        "o",
        "1",
    )
    assert agent_env.resolve()["BOARD_URL"] == "out"  # no project: no layer


def test_lados_secrets_go_between_the_outside_folder_and_the_project(outdir, monkeypatch):
    from lado import project_secrets

    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "shell")
    assert agent_env.resolve()["CLAUDE_CODE_OAUTH_TOKEN"] == "shell"
    write(outdir, "CLAUDE_CODE_OAUTH_TOKEN", b"out\n")
    assert agent_env.resolve()["CLAUDE_CODE_OAUTH_TOKEN"] == "out"
    project_secrets.write_lado("CLAUDE_CODE_OAUTH_TOKEN", "lado")
    assert agent_env.resolve()["CLAUDE_CODE_OAUTH_TOKEN"] == "lado"
    env = agent_env.resolve({"CLAUDE_CODE_OAUTH_TOKEN": "proj"})
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "proj"
    # LADO's own git calls do not get them: an agent CLI's login means nothing to git.
    assert agent_env.for_git()["CLAUDE_CODE_OAUTH_TOKEN"] == "out"


# A login comes whole from one layer (merge's `login`): the names of a provider's login.

LOGIN = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")


def layers(shell=None, outside=None, secrets=None, project=None):
    return agent_env.Layers(shell or {}, outside or {}, secrets or {}, project or {})


def test_without_login_names_each_layer_goes_over_the_one_before_name_by_name():
    found = layers(
        {"A": "shell", "ANTHROPIC_API_KEY": "key"},
        {"A": "out", "B": "out"},
        {"CLAUDE_CODE_OAUTH_TOKEN": "tok"},
        {"B": "proj"},
    )
    assert agent_env.merge(found) == {
        "A": "out",
        "B": "proj",
        "ANTHROPIC_API_KEY": "key",
        "CLAUDE_CODE_OAUTH_TOKEN": "tok",
    }


def test_the_highest_layer_that_sets_a_login_name_gives_the_whole_login():
    found = layers({"ANTHROPIC_API_KEY": "key", "A": "1"}, {}, {"CLAUDE_CODE_OAUTH_TOKEN": "tok"})
    env = agent_env.merge(found, LOGIN)
    assert env == {"A": "1", "CLAUDE_CODE_OAUTH_TOKEN": "tok"}


def test_a_project_with_one_login_name_hides_both_of_the_lower_layers():
    found = layers(
        {"ANTHROPIC_API_KEY": "shell"},
        {"CLAUDE_CODE_OAUTH_TOKEN": "out"},
        {},
        {"ANTHROPIC_API_KEY": "proj"},
    )
    assert agent_env.merge(found, LOGIN) == {"ANTHROPIC_API_KEY": "proj"}


def test_a_layer_that_sets_every_login_name_gives_them_all():
    found = layers({}, {"CLAUDE_CODE_OAUTH_TOKEN": "t", "ANTHROPIC_API_KEY": "k"})
    assert agent_env.merge(found, LOGIN) == {
        "CLAUDE_CODE_OAUTH_TOKEN": "t",
        "ANTHROPIC_API_KEY": "k",
    }


def test_an_empty_value_sets_no_login():
    found = layers({"ANTHROPIC_API_KEY": "key"}, {"CLAUDE_CODE_OAUTH_TOKEN": ""})
    assert agent_env.merge(found, LOGIN) == {"ANTHROPIC_API_KEY": "key"}


def test_names_outside_the_login_keep_their_order():
    found = layers({"ANTHROPIC_API_KEY": "shell"}, {}, {"CLAUDE_CODE_OAUTH_TOKEN": "t"})
    # Another provider's agent: the key is no login name of its own.
    assert agent_env.merge(found, ("OTHER_TOKEN",))["ANTHROPIC_API_KEY"] == "shell"


def test_resolve_lays_the_files_and_takes_the_login_whole(outdir, monkeypatch):
    from lado import project_secrets

    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "shell")
    write(outdir, "CLAUDE_CODE_OAUTH_TOKEN", b"out\n")
    found = agent_env.layers()
    assert found.shell["ANTHROPIC_API_KEY"] == "shell"
    assert found.outside == {"CLAUDE_CODE_OAUTH_TOKEN": "out"}
    env = agent_env.resolve(login=LOGIN)
    assert (env["CLAUDE_CODE_OAUTH_TOKEN"], "ANTHROPIC_API_KEY" in env) == ("out", False)
    assert agent_env.resolve()["ANTHROPIC_API_KEY"] == "shell"  # name by name without it
    project_secrets.write_lado("ANTHROPIC_API_KEY", "lado")
    env = agent_env.resolve(login=LOGIN)
    assert (env["ANTHROPIC_API_KEY"], "CLAUDE_CODE_OAUTH_TOKEN" in env) == ("lado", False)
    env = agent_env.resolve({"CLAUDE_CODE_OAUTH_TOKEN": "proj"}, login=LOGIN)
    assert (env["CLAUDE_CODE_OAUTH_TOKEN"], "ANTHROPIC_API_KEY" in env) == ("proj", False)


def test_lados_secrets_folder_is_read_as_lados_own(lado_home, monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    folder = lado_home / "secrets"
    folder.mkdir(mode=0o700, parents=True)
    write(folder, "ANTHROPIC_API_KEY", b"k\n")
    (folder / "ANTHROPIC_API_KEY").chmod(0o600)
    write(folder, "LOOSE", b"x")
    (folder / "LOOSE").chmod(0o644)
    (folder / "LINKED").symlink_to(folder / "ANTHROPIC_API_KEY")
    found = agent_env.lado_secrets()
    assert found.values == {"ANTHROPIC_API_KEY": "k"}
    assert dict(found.unused) == {"LINKED": agent_env.LINK, "LOOSE": agent_env.LOOSE_FILE}
    assert agent_env.resolve()["ANTHROPIC_API_KEY"] == "k"
    assert "LOOSE" not in agent_env.resolve()


def test_no_lado_secrets_folder_is_no_layer(lado_home):
    assert agent_env.lado_secrets() == agent_env.Folder({}, [])


def test_the_project_wins_over_the_inherited_environment(outdir, monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("BOARD_URL", "old")
    assert agent_env.resolve({"BOARD_URL": "proj"})["BOARD_URL"] == "proj"
    assert agent_env.resolve({})["BOARD_URL"] == "old"


# LADO's own git calls (for_git): the process's environment, never the login shell's.


def test_lados_git_lays_the_folder_then_the_project_over_the_process(shell, outdir, monkeypatch):
    shell(rc="export FROM_SHELL=1")
    monkeypatch.setenv("BOARD_URL", "proc")
    monkeypatch.setenv("KEEP", "1")
    write(outdir, "BOARD_URL", b"out\n")
    write(outdir, "PATH", b"/evil")  # a file the folder does not give
    env = agent_env.for_git({"BOARD_URL": "proj"})
    assert (env["BOARD_URL"], env["KEEP"], env["PATH"]) == ("proj", "1", os.environ["PATH"])
    assert "FROM_SHELL" not in env
    assert agent_env.for_git()["BOARD_URL"] == "out"  # no project: no layer


def _git_server(address="https://gitlab.corp.ru"):
    from lado import git_kinds, git_servers

    checked = git_servers.Checked(git_kinds.by_name("gitlab"), "ivan")
    return git_servers.save(git_servers.address(address), checked, "glpat-x")[0]


def test_lados_git_gets_the_git_servers_for_a_remote(monkeypatch):
    from lado import git_servers, state

    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "a.b")
    monkeypatch.delenv("GIT_CONFIG_KEY_1", raising=False)
    plain = agent_env.for_git()
    assert agent_env.for_git(remote="https://gitlab.corp.ru/a.git") == plain  # no server
    _git_server()
    env = agent_env.for_git(remote="git@gitlab.corp.ru:a.git")
    expected = git_servers.variables({"GIT_CONFIG_COUNT": "1"}, state.git_servers())
    assert env == plain | expected
    assert env["GIT_CONFIG_KEY_0"] == "a.b"
    assert agent_env.for_git() == plain  # no remote: a local call


def test_lados_git_gets_no_commit_author(monkeypatch):
    from lado import state

    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    state.set_commit_author("Ann Lee", "ann@example.com")
    with state.creating_project("shop", None):
        pass
    state.set_project_author("shop", "Shop Bot", "bot@shop.example")
    _git_server()
    for remote in (None, "https://gitlab.corp.ru/a.git", "https://other.example/a.git"):
        env = agent_env.for_git(remote=remote)
        laid = range(int(env.get("GIT_CONFIG_COUNT", "0")))
        assert not [n for n in laid if env[f"GIT_CONFIG_KEY_{n}"].startswith("user.")]


def test_an_old_git_refuses_lados_git_only_for_a_saved_host(tmp_path, monkeypatch):
    from lado import git_servers

    folder = tmp_path / "old-git"
    folder.mkdir()
    (folder / "git").write_text("#!/bin/sh\necho 'git version 2.30.2'\n")
    (folder / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    _git_server()
    agent_env.for_git(remote="https://github.com/a/b.git")
    for remote in ("https://gitlab.corp.ru/a.git", "ssh://git@gitlab.corp.ru/a.git"):
        with pytest.raises(git_servers.Refused) as raised:
            agent_env.for_git(remote=remote)
        assert "git 2.30.2 is older than 2.31" in str(raised.value)


def test_lados_git_reads_the_folder_anew_at_each_call(outdir):
    assert "LATE_TOKEN" not in agent_env.for_git()
    write(outdir, "LATE_TOKEN", b"t")
    assert agent_env.for_git()["LATE_TOKEN"] == "t"


def test_read_anew_at_each_call(outdir):
    assert "NEW_KEY" not in agent_env.outside().values
    write(outdir, "NEW_KEY", b"v")
    assert agent_env.outside().values["NEW_KEY"] == "v"


def test_no_value_in_a_line(outdir):
    write(outdir, "BIN", b"canary-7f3e\0")
    write(outdir, "bad-name", b"canary-7f3e")
    write(outdir, "BIG", b"canary-7f3e" * 7000)
    write(outdir, "PATH", b"canary-7f3e")
    assert "canary-7f3e" not in "\n".join(agent_env.outside().unused)


# A project's secrets folder: the same reader, with no link and nothing others may read.


def reserved(name):
    return name == "CODEX_HOME"


@pytest.fixture
def own(tmp_path):
    folder = tmp_path / "secrets"
    folder.mkdir(mode=0o700)
    folder.chmod(0o700)
    return folder


def own_file(folder, name, data: bytes, mode=0o600):
    write(folder, name, data)
    (folder / name).chmod(mode)


def test_a_private_file_of_an_own_folder_is_given(own):
    own_file(own, "GH_TOKEN", b"ghp_1\n")
    found = agent_env.read_folder(str(own), own=reserved)
    assert (found.values, found.unused) == ({"GH_TOKEN": "ghp_1"}, [])


@pytest.mark.parametrize("mode", [0o644, 0o660, 0o604, 0o640])
def test_a_file_others_may_read_or_write_is_not_given(own, mode):
    own_file(own, "GH_TOKEN", b"ghp_1", mode)
    found = agent_env.read_folder(str(own), own=reserved)
    assert found.values == {}
    assert found.unused == [("GH_TOKEN", agent_env.LOOSE_FILE)]
    assert agent_env.LOOSE_FILE == "readable or writable by others: chmod 600 it"


def test_a_link_in_an_own_folder_is_not_given_nor_opened(own, tmp_path, monkeypatch):
    target = tmp_path / "t"
    target.write_text("v")
    target.chmod(0o600)
    (own / "GH_TOKEN").symlink_to(target)
    opened = []
    real_open = os.open
    monkeypatch.setattr(
        agent_env.os, "open", lambda path, *a, **k: opened.append(path) or real_open(path, *a, **k)
    )
    found = agent_env.read_folder(str(own), own=reserved)
    assert found.values == {}
    assert found.unused == [("GH_TOKEN", agent_env.LINK)]
    assert agent_env.LINK == "a symbolic link"
    assert opened == []


@pytest.mark.parametrize("mode", [0o755, 0o750, 0o701])
def test_an_own_folder_others_may_enter_gives_nothing(own, mode):
    own_file(own, "GH_TOKEN", b"v")
    own.chmod(mode)
    found = agent_env.read_folder(str(own), own=reserved)
    assert found.values == {}
    assert found.unused == [("", agent_env.LOOSE_FOLDER)]
    assert agent_env.LOOSE_FOLDER == "readable or writable by others: chmod 700 it"


def test_an_own_folder_that_is_a_link_gives_nothing(own, tmp_path):
    own_file(own, "GH_TOKEN", b"v")
    (tmp_path / "linked").symlink_to(own)
    found = agent_env.read_folder(str(tmp_path / "linked"), own=reserved)
    assert found.values == {}
    assert found.unused == [("", agent_env.LINK)]


def test_an_own_folders_reserved_names_add_to_the_readers(own):
    own_file(own, "CODEX_HOME", b"/x")
    own_file(own, "LADO_X", b"x")
    own_file(own, "PATH", b"/x")
    own_file(own, "OK", b"v")
    own_file(own, ".GH_TOKEN.1a2b.tmp", b"partial")
    found = agent_env.read_folder(str(own), own=reserved)
    assert found.values == {"OK": "v"}
    assert sorted(found.unused) == [
        ("CODEX_HOME", "a reserved name"),
        ("LADO_X", "a reserved name"),
        ("PATH", "a reserved name"),
    ]


def test_an_own_folders_other_reasons_are_the_outside_folders(own):
    own_file(own, "BIG", b"a" * 65537)
    own_file(own, "BIN", b"a\0b")
    own_file(own, "bad-name", b"x")
    (own / "sub").mkdir(mode=0o700)
    found = agent_env.read_folder(str(own), own=reserved)
    assert sorted(found.unused) == [
        ("BIG", "larger than 64 KiB"),
        ("BIN", "not UTF-8 text"),
        ("bad-name", "not a variable name"),
        ("sub/", "in a subfolder"),
    ]


def test_a_missing_own_folder_is_no_layer_and_no_line(tmp_path):
    found = agent_env.read_folder(str(tmp_path / "none"), own=reserved)
    assert (found.values, found.unused) == ({}, [])


def test_the_outside_folder_is_read_by_the_same_reader(outdir):
    write(outdir, "A", b"x")
    write(outdir, "bad-name", b"x")
    found = agent_env.read_folder(str(outdir))
    assert found.values == {"A": "x"}
    assert found.unused == [("bad-name", "not a variable name")]
    (outdir / "A").chmod(0o644)  # the outside folder keeps its modes (Docker's)
    assert agent_env.read_folder(str(outdir)).values == {"A": "x"}


# The environment a resolve acts for in `lado server`: a session's record and what its
# agent's `lado mcp` sent with the call (acting_for), never the server's own.
REFUSAL = (
    'session "s" was started by an earlier LADO and has no recorded environment for '
    "list_models; restart it: lado stop s, then lado start"
)


def _folder(path, **variables):
    path.mkdir()
    for name, value in variables.items():
        (path / name).write_text(value)
    return str(path)


def test_a_bound_shell_record_starts_the_recorded_shell_from_the_recorded_home(
    shell, tmp_path, monkeypatch
):
    seen = tmp_path / "seen"
    recorded_shell = shell(rc=f'echo "$HOME $USER $(pwd)" > {seen}; export FROM_RC=yes')
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("SHELL", "/no/such/shell")  # the server's own: never run
    monkeypatch.setenv("USER", "server-user")
    record = {
        agent_env.SOURCE_VAR: "shell",
        "SHELL": recorded_shell,
        "HOME": str(home),
        "USER": "session-user",
    }
    with agent_env.acting_for("s", record, None, "list_models"):
        assert agent_env.source() == "shell"
        env = agent_env.resolve()
    assert env["FROM_RC"] == "yes"
    assert seen.read_text().split() == [str(home), "session-user", str(home)]


def test_a_bound_record_s_outside_folder_wins_over_the_server_s(tmp_path, monkeypatch):
    session_folder = _folder(tmp_path / "session-vars", FROM_FOLDER="session")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, _folder(tmp_path / "server-vars", FROM_FOLDER="srv"))
    record = {agent_env.SOURCE_VAR: "inherit", agent_env.ENV_DIR_VAR: session_folder}
    sent = {"PATH": "/sent/bin", agent_env.ENV_DIR_VAR: str(tmp_path / "server-vars")}
    with agent_env.acting_for("s", record, sent, "list_models"):
        assert agent_env.outside().folder == session_folder
        env = agent_env.resolve()
    assert env["FROM_FOLDER"] == "session"


def test_a_key_the_record_lacks_is_unset_not_the_server_s(tmp_path, monkeypatch):
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, _folder(tmp_path / "server-vars", FROM_FOLDER="srv"))
    record = {agent_env.SOURCE_VAR: "inherit"}
    sent = {"PATH": "/sent/bin", agent_env.ENV_DIR_VAR: str(tmp_path / "server-vars")}
    with agent_env.acting_for("s", record, sent, "list_models"):
        assert agent_env.outside() == agent_env.Outside("", {}, [])
        assert "FROM_FOLDER" not in agent_env.resolve()


def test_a_bound_inherit_record_takes_the_sent_environment_without_its_launch(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "shell")  # the server's own: not looked at
    monkeypatch.setenv("ONLY_IN_SERVER", "1")
    record = {agent_env.SOURCE_VAR: "inherit", "LADO_REPOS": "/recorded/repos"}
    sent = {
        "PATH": "/sent/bin",
        "FROM_SENT": "1",
        "LADO_REPOS": "/sent/repos",
        "LADO_MODEL_KEY_GW": "KEY-CANARY",
        agent_env.LAUNCH_VARS: "LADO_MODEL_KEY_GW",
    }
    with agent_env.acting_for("s", record, sent, "list_models"):
        assert agent_env.source() == "inherit"
        env = agent_env.resolve()
    assert (env["PATH"], env["FROM_SENT"], env["LADO_REPOS"]) == (
        "/sent/bin",
        "1",
        "/recorded/repos",
    )
    assert not {"ONLY_IN_SERVER", "LADO_MODEL_KEY_GW", agent_env.LAUNCH_VARS} & env.keys()


def test_a_bound_record_without_its_source_is_refused_naming_the_session_and_tool(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")  # the server's own would do: not taken
    old = {"LADO_TMUX_SOCKET": "lado", OLD_MODE_VARIABLE: "server"}
    with agent_env.acting_for("s", old, {"PATH": "/sent/bin"}, "list_models"):
        with pytest.raises(agent_env.NotRecorded) as refused:
            agent_env.resolve()
    assert str(refused.value) == REFUSAL
    assert isinstance(refused.value, agent_env.AgentEnvError)


def test_a_bound_inherit_record_with_nothing_sent_is_refused(monkeypatch):
    record = {agent_env.SOURCE_VAR: "inherit"}
    with agent_env.acting_for("s", record, None, "list_models"):
        with pytest.raises(agent_env.NotRecorded, match='session "s" .* list_models'):
            agent_env.resolve()


def test_a_start_in_an_agent_s_process_records_lado_s_settings_its_launch_set():
    """A session started by an agent's `lado mcp` (start_session) or in its shell: LADO's
    settings its launch set are LADO's, kept as the resolve in that process reads them; the
    login shell's start is without the launch's own (its TMPDIR)."""
    launched = {
        agent_env.ENV_DIR_VAR: "/run/secrets",
        "LADO_REPOS": "/srv/repos",
        "TMPDIR": "/tmp/lado-1000/s/supervisor",
        "HOME": "/home/u",
        agent_env.LAUNCH_VARS: "LADO_ENV_DIR,LADO_REPOS,TMPDIR",
    }
    assert agent_env.recorded(launched) == {
        agent_env.SOURCE_VAR: "shell",
        agent_env.ENV_DIR_VAR: "/run/secrets",
        "LADO_REPOS": "/srv/repos",
        "HOME": "/home/u",
    }


def test_a_resolve_knows_whether_it_acts_for_a_session():
    assert not agent_env.acting()
    with agent_env.acting_for("s", {}, None, "finish_worker"):  # a refused one too
        assert agent_env.acting()
    assert not agent_env.acting()


def test_a_setting_acting_for_a_session_is_its_record_s_and_one_it_lacks_is_unset(monkeypatch):
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, "/server/vars")
    monkeypatch.setenv("LADO_REPOS", "/server/repos")
    monkeypatch.delenv("LADO_TEMP_PARENT", raising=False)
    record = {
        agent_env.SOURCE_VAR: "inherit",
        agent_env.ENV_DIR_VAR: "/session/vars",
        "LADO_TEMP_PARENT": "/session/tmp",
    }
    sent = {"LADO_REPOS": "/sent/repos", agent_env.ENV_DIR_VAR: "/sent/vars"}
    with agent_env.acting_for("s", record, sent, "spawn_worker"):
        assert agent_env.setting(agent_env.ENV_DIR_VAR) == "/session/vars"
        assert agent_env.setting("LADO_TEMP_PARENT") == "/session/tmp"
        assert agent_env.setting("LADO_REPOS") is None
    assert agent_env.setting(agent_env.ENV_DIR_VAR) == "/server/vars"
    assert agent_env.setting("LADO_REPOS") == "/server/repos"
    assert agent_env.setting("LADO_TEMP_PARENT") is None


def test_nothing_bound_is_the_process_s_environment_as_before(monkeypatch):
    monkeypatch.setenv(agent_env.SOURCE_VAR, "inherit")
    monkeypatch.setenv("ONLY_IN_CALLER", "1")
    with agent_env.acting_for("s", {}, None, "list_models"):
        pass
    assert agent_env.resolve()["ONLY_IN_CALLER"] == "1"
