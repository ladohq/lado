"""An agent's launch as a pure render and a materialize (lado.providers.base.Bundle)."""

import dataclasses
import functools
import importlib.util
import json
import os
import re
import shlex
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from lado import interpreter, mcp_exec, places, providers, state, toml_text
from lado.providers import base, codex, gitpaths

# Codex's sandbox probe itself: the autouse fixture codex_sandbox replaces it in each test.
REAL_PROBE = codex._sandbox_error

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

# A path an interpreter may have that the shell must quote: a space and a quote.
ODD_PYTHON = "/opt/my python/bin/py'thon"


def _write(bundle, folder, python=ODD_PYTHON):
    return base.write(bundle, folder, python)


def test_the_placeholder_is_put_in_whole_and_as_a_shell_command(tmp_path):
    data = {
        "command": base.LADO,
        "args": ["-c", "x"],
        "hooks": [f"{base.LADO} -c 'print(1)' --flag"],
        "inside": f"echo {base.LADO}",
    }
    bundle = base.Bundle(
        base.Launch([base.LADO, "-c", "x"]),
        files={
            "conf/c.json": base.Json(data, lado=(("command",), ("hooks", 0))),
            "note.md": base.Text(f"{base.LADO} as is"),
        },
    )
    launch = _write(bundle, tmp_path / "agent")
    assert launch.argv == [ODD_PYTHON, "-c", "x"]
    written = (tmp_path / "agent" / "conf" / "c.json").read_text()
    assert json.loads(written) == {
        "command": ODD_PYTHON,
        "args": ["-c", "x"],
        "hooks": [f"{shlex.quote(ODD_PYTHON)} -c 'print(1)' --flag"],
        "inside": f"echo {base.LADO}",
    }
    assert written == json.dumps(json.loads(written), indent=2)
    # A text file is written as it is: a role is never changed.
    assert (tmp_path / "agent" / "note.md").read_text() == f"{base.LADO} as is"


def test_the_shell_form_comes_out_as_shlex_join_made_it(tmp_path):
    argv = [ODD_PYTHON, "-c", "import sys; sys.path[:1] == ['']", "lado.hook_entry", "x y"]
    data = {"command": f"{base.LADO} {shlex.join(argv[1:])}"}
    bundle = base.Bundle(
        base.Launch(["a"]), files={"h.json": base.Json(data, lado=(("command",),))}
    )
    _write(bundle, tmp_path)
    assert json.loads((tmp_path / "h.json").read_text())["command"] == shlex.join(argv)


@pytest.mark.parametrize("kind", [base.Json, base.Toml])
def test_only_the_listed_places_get_the_interpreter(tmp_path, kind):
    """A kit's argument or variable that spells the placeholder is the kit's text."""
    data = {
        "servers": {
            "lado": {"command": base.LADO, "args": ["-c", "x"]},
            "kit": {
                "command": base.LADO,
                "args": [base.LADO, f"{base.LADO} --flag"],
                "env": {"PY": base.LADO, "RUN": f"{base.LADO} go"},
            },
        }
    }
    places_ = (("servers", "lado", "command"), ("servers", "kit", "command"))
    name = "c.json" if kind is base.Json else "c.toml"
    _write(base.Bundle(base.Launch(["a"]), files={name: kind(data, lado=places_)}), tmp_path)
    text = (tmp_path / name).read_text()
    written = json.loads(text) if kind is base.Json else tomllib.loads(text)
    kit = data["servers"]["kit"]
    assert written["servers"]["kit"] == {**kit, "command": ODD_PYTHON}
    assert written["servers"]["lado"]["command"] == ODD_PYTHON


@pytest.mark.parametrize(
    "place", [("command",), ("args", 0), ("missing",), ("args", 5), ("command", "x")]
)
def test_a_listed_place_without_the_placeholder_is_refused_with_nothing_written(tmp_path, place):
    data = {"command": "node", "args": ["-c"]}
    bundle = base.Bundle(base.Launch(["a"]), files={"c.json": base.Json(data, lado=(place,))})
    with pytest.raises(ValueError, match=r"c\.json.*" + re.escape(base.LADO)):
        _write(bundle, tmp_path / "agent")
    assert not (tmp_path / "agent").exists()


def test_only_a_whole_argv_element_is_the_interpreter(tmp_path):
    """A notice line (Codex's first input on its command line) is never changed."""
    notice = f"{base.LADO} said: hello"
    launch = _write(base.Bundle(base.Launch([base.LADO, "x", notice])), tmp_path)
    assert launch.argv == [ODD_PYTHON, "x", notice]


def test_the_placeholder_in_a_variable_is_refused_with_nothing_written(tmp_path):
    bundle = base.Bundle(
        base.Launch(["a"], {"PYTHON": f"{base.LADO}"}), files={"f.md": base.Text("x")}
    )
    with pytest.raises(ValueError, match="PYTHON"):
        _write(bundle, tmp_path / "agent")
    assert not (tmp_path / "agent").exists()


@pytest.mark.parametrize(
    "parts",
    [
        {"files": {"../out.md": base.Text("x")}},
        {"files": {"/tmp/out.md": base.Text("x")}},
        {"links": {"skills/../../out": "/somewhere"}},
        {"clear": ("..",)},
    ],
)
def test_a_path_out_of_the_agent_s_folder_is_refused_with_nothing_written(tmp_path, parts):
    bundle = base.Bundle(base.Launch(["a"]), **parts)
    with pytest.raises(ValueError, match="agent's folder"):
        _write(bundle, tmp_path / "agent")
    assert not (tmp_path / "agent").exists()


def test_clear_removes_a_folder_and_links_are_made_anew(tmp_path):
    folder = tmp_path / "agent"
    (folder / "skills" / "old").mkdir(parents=True)
    target = tmp_path / "skill"
    target.mkdir()
    bundle = base.Bundle(
        base.Launch(["a"]), links={"skills/s/one": target}, clear=("skills", "gone")
    )
    _write(bundle, folder)
    other = tmp_path / "other"
    other.mkdir()
    _write(base.Bundle(base.Launch(["a"]), links={"skills/s/one": other}), folder)
    assert [p.name for p in (folder / "skills").iterdir()] == ["s"]
    assert (folder / "skills" / "s" / "one").resolve() == other  # a link there is replaced


def test_a_file_s_mode_is_given_to_a_new_and_to_an_existing_file(tmp_path):
    folder = tmp_path / "agent"
    folder.mkdir()
    (folder / "old.toml").write_text("")
    (folder / "old.toml").chmod(0o644)
    bundle = base.Bundle(
        base.Launch(["a"]),
        files={
            "old.toml": base.Toml({"a": 1}, mode=0o600),
            "new.md": base.Text("x", mode=0o600),
            "plain.json": base.Json({}),
        },
    )
    _write(bundle, folder)
    for name in ("old.toml", "new.md"):
        assert stat.S_IMODE((folder / name).stat().st_mode) == 0o600
    assert stat.S_IMODE((folder / "plain.json").stat().st_mode) == 0o666 & ~_umask()
    assert (folder / "old.toml").read_text() == "a = 1\n"


def _umask() -> int:
    old = os.umask(0)
    os.umask(old)
    return old


def test_a_toml_file_is_written_by_lado_s_toml_writer(tmp_path):
    data = {"top": "x", "table": {"key": [1, 2]}}
    _write(base.Bundle(base.Launch(["a"]), files={"c.toml": base.Toml(data)}), tmp_path)
    assert (tmp_path / "c.toml").read_text() == toml_text.toml_text(data)


def test_a_bundle_s_folders_are_made_empty_and_a_cleared_file_is_removed(tmp_path):
    folder = tmp_path / "agent"
    folder.mkdir()
    (folder / "models.json").write_text("{}")
    (folder / "skills").mkdir()
    (folder / "skills" / "kept").write_text("")
    bundle = base.Bundle(base.Launch(["a"]), folders=("skills", "deep/er"), clear=("models.json",))
    _write(bundle, folder)
    assert not (folder / "models.json").exists()
    assert (folder / "deep" / "er").is_dir()
    assert [p.name for p in (folder / "skills").iterdir()] == ["kept"]  # a folder there stays


def test_a_toml_value_it_cannot_write_is_refused_with_nothing_written(tmp_path):
    import datetime

    bundle = base.Bundle(
        base.Launch(["a"]),
        files={"a.md": base.Text("x"), "c.toml": base.Toml({"d": datetime.date(2026, 1, 1)})},
    )
    with pytest.raises(toml_text.Unwritable, match="d"):
        _write(bundle, tmp_path / "agent")
    assert not (tmp_path / "agent").exists()


def test_a_variable_holds_its_file_s_written_text(tmp_path):
    hook = {"hooks": [f"{base.LADO} -m x"], "kit": [base.LADO]}
    bundle = base.Bundle(
        base.Launch(["a"], {"SWITCH": "1"}),
        files={"conf/c.json": base.Json(hook, lado=(("hooks", 0),))},
        file_env={"CONFIG_TEXT": "conf/c.json"},
    )
    launch = _write(bundle, tmp_path / "agent")
    written = (tmp_path / "agent" / "conf" / "c.json").read_text()
    assert launch.env == {"SWITCH": "1", "CONFIG_TEXT": written}
    assert json.loads(written)["hooks"] == [f"{shlex.quote(ODD_PYTHON)} -m x"]
    assert json.loads(written)["kit"] == [base.LADO]  # a kit's text, not a listed place


@pytest.mark.parametrize(
    "file_env, launch_env",
    [({"CONFIG_TEXT": "missing.json"}, {}), ({"CONFIG_TEXT": "c.json"}, {"CONFIG_TEXT": "x"})],
)
def test_a_file_s_variable_it_cannot_set_is_refused_with_nothing_written(
    tmp_path, file_env, launch_env
):
    bundle = base.Bundle(
        base.Launch(["a"], launch_env), files={"c.json": base.Json({})}, file_env=file_env
    )
    with pytest.raises(ValueError, match="CONFIG_TEXT"):
        _write(bundle, tmp_path / "agent")
    assert not (tmp_path / "agent").exists()


class _Neither(base.Provider):
    name = title = command = install_hint = "neither"
    capabilities = base.Capabilities(False, False, False, False)
    events = {}
    permission_modes = ()

    def parse_event(self, native, payload, launch):
        return None


def test_a_provider_with_neither_half_cannot_be_launched(repo, lado_home):
    sess = state.Session("s", str(repo), None, "neither")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "neither")
    with pytest.raises(NotImplementedError, match="render"):
        base.prepare(_Neither(), agent, sess, providers.AgentSpec("the role"))
    assert not base.renders(_Neither())


class _NoBundle(_Neither):
    """It implements render, but its render gives no bundle."""

    name = title = "no-bundle"

    def render(self, agent, session, spec, folder, notice=None):
        return None

    def launch_command(self, agent, session, spec, notice=None):
        raise AssertionError("launch_command called")


def test_a_renderer_that_gives_no_bundle_is_refused_by_name(repo, lado_home):
    """Its spec names the interpreter by the placeholder, which nothing would put in."""
    sess = state.Session("s", str(repo), None, "no-bundle")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "no-bundle")
    with pytest.raises(ValueError, match="no-bundle renders its launch but gave none"):
        base.prepare(_NoBundle(), agent, sess, providers.AgentSpec("the role"))
    assert not base.config_path(agent).exists()


def _record():
    """tests/data/launch_bundle/record.py as a module (it puts the fake providers' folder on
    sys.path)."""
    spec = importlib.util.spec_from_file_location("launch_record", RECORD / "record.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORD = Path(__file__).parent / "data" / "launch_bundle"
record = _record()
import fake_provider  # noqa: E402  (on sys.path through the record)

# The providers whose launch is rendered, with the fakes the integration tests run on.
RENDERING = [
    "claude",
    "codex",
    "kilo",
    "opencode",
    "fake",
    "fake-claude",
    "fake-codex",
    "fake-server",
    "fake-login",
]


@pytest.fixture
def fakes(monkeypatch):
    for fake in fake_provider.FAKES:
        monkeypatch.setitem(providers._PROVIDERS, fake.name, fake)


@pytest.fixture
def test_home(tmp_path, monkeypatch):
    """The record's home: LADO_HOME, HOME, CLAUDE_CONFIG_DIR and the repository under one
    folder, with the record's umask."""
    root = tmp_path.resolve()
    for name in ("lado-home", "user", "claude-config", "My Repo"):
        (root / name).mkdir()
    monkeypatch.setenv("LADO_HOME", str(root / "lado-home"))
    monkeypatch.setenv("HOME", str(root / "user"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root / "claude-config"))
    old = os.umask(0o022)
    yield root
    os.umask(old)


def _rendered_cases():
    """The record's cases, their commands named as a rendering provider's spec names them."""
    rendered = functools.partial(interpreter.run_module, python=base.LADO)
    return record.cases(rendered, functools.partial(mcp_exec.wrap, python=base.LADO))


@pytest.mark.parametrize("name", sorted(_rendered_cases()))
def test_a_materialized_launch_is_the_recorded_one(name, fakes, test_home, monkeypatch):
    case = _rendered_cases()[name]
    provider = providers.get(case[0])
    if not base.renders(provider):  # its spec names the interpreter by its path, as runtime's
        case = record.cases(interpreter.run_module, mcp_exec.wrap)[name]
    agent, sess, spec = record.setup(case, test_home)
    spec = dataclasses.replace(spec, git=gitpaths.folders(Path(agent.cwd)))  # as runtime's
    monkeypatch.setattr(codex, "_sandbox_error", REAL_PROBE)  # the record's fake `codex` answers
    folder = base.config_path(agent)
    with record.pinned(case):
        bundle = base.prepare(provider, agent, sess, spec, record.notice(case))
        env = {**spec.environ, **bundle.launch.env}
        # materialize's files (its settling: below)
        launch = provider.write_launch(bundle, folder, Path(agent.cwd), env)
    found = record.snapshot(folder, launch, test_home, record.state_folder(case, agent))
    assert found == json.loads((RECORD / f"{name}.json").read_text())


def _tree(*roots: Path) -> dict:
    """Every path under `roots` with its mode and bytes, or its link's target."""
    found = {}
    for root in roots:
        for path in [root, *root.rglob("*")]:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                found[str(path)] = ("link", os.readlink(path))
            elif stat.S_ISDIR(info.st_mode):
                found[str(path)] = ("dir", info.st_mode)
            else:
                found[str(path)] = ("file", info.st_mode, path.read_bytes())
    return found


def _no_process(*args, **kwargs):
    raise AssertionError("render started a process")


@pytest.mark.parametrize("name", RENDERING)
def test_rendering_a_launch_writes_nothing_and_starts_nothing(
    name, fakes, test_home, agents_tmp, monkeypatch
):
    skills = {"alpha": str(test_home / "kit" / "alpha")}
    spec = {"skills": skills, "read": ["<HOME>/read"]}
    case = (name, "bypassPermissions", True, spec)
    if name.endswith("codex"):
        # Its permission profile, its trust and its repository's hooks read git's folders,
        # and the user's config is carried: in a worktree, in the sandbox.
        user = {"user/.codex/config.toml": record.USER_CONFIG}
        case = (name, "default", True, spec, {"files": user, "worktree": True})
    model = "m1"
    if name in record.FAMILY:
        # The user's model memory and TUI settings are seeded at materialize; OpenCode on a
        # server's model reads the user's config folder for npm's switches.
        users = f"user/.local/state/{name}"
        files = {f"{users}/model.json": record._memory(name), f"{users}/kv.json": "{}"}
        spec = {**spec, "environ": {"HOME": "<HOME>/user"}}
        case = (name, "bypassPermissions", True, spec, {"files": files})
        model = "lado-local/m1"
    agent, sess, spec = record.setup(case, test_home)
    # Not base.mcp_server: its token's record makes the agent's folder (lado.runtime._spec).
    lado = base.McpServer(interpreter.run_module("lado.mcp_stdio", python=base.LADO))
    spec = dataclasses.replace(
        spec,
        mcp={"lado": lado},
        model=model,
        servers=(record._server(),) if name != "fake-login" else (),
        temp_dir=base.temp_path(agent, {}),
        git=gitpaths.folders(Path(agent.cwd)),
    )
    roots = (test_home, agents_tmp)
    before = _tree(*roots)
    with monkeypatch.context() as m:
        for module, call in [(subprocess, "Popen"), (os, "posix_spawn"), (os, "fork")]:
            m.setattr(module, call, _no_process)
        bundle = providers.get(name).render(agent, sess, spec, places.agent_folder(agent, sess))
    assert _tree(*roots) == before
    assert bundle.files and bundle.links
    assert base.LADO in bundle.launch.argv or base.LADO in json.dumps(
        [f.data for f in bundle.files.values() if isinstance(f, (base.Json, base.Toml))]
    )


def test_rendering_leaves_claude_code_s_config_alone(repo, claude_config, lado_home):
    """Not even made when missing: the trust, the first run and a key's approval are
    materialize's."""
    claude_config.path.unlink()
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    providers.get("claude").render(
        agent, sess, providers.AgentSpec("r"), places.agent_folder(agent, sess)
    )
    assert not claude_config.path.exists()


def test_claude_code_s_trust_is_recorded_at_materialize(repo, claude_config, lado_home):
    claude_config.trust()  # it trusts no folder
    before = claude_config.path.read_bytes()
    claude = providers.get("claude")
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    folder = places.agent_folder(agent, sess)
    bundle = claude.render(agent, sess, providers.AgentSpec("r"), folder)
    assert claude_config.path.read_bytes() == before
    env = {**os.environ}
    launch, blocker = claude.materialize(bundle, folder, places.local(str(repo)), env)
    trusted = json.loads(claude_config.path.read_text())["projects"][str(repo)]
    assert trusted["hasTrustDialogAccepted"] is True
    assert blocker.notes == (claude_config.note(repo),)
    assert (base.config_path(agent) / "settings.json").exists() and launch.argv[0] == "claude"


ELSEWHERE = places.Place("test-box")


def _claude_bundle(repo):
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    folder = places.agent_folder(agent, sess)
    return (
        agent,
        folder,
        providers.get("claude").render(agent, sess, providers.AgentSpec("r"), folder),
    )


@pytest.mark.parametrize("which", ["folder", "cwd"])
def test_materialize_refuses_a_plain_path_writing_nothing(repo, lado_home, which):
    agent, folder, bundle = _claude_bundle(repo)
    given = {"folder": folder, "cwd": places.local(str(repo))}
    given[which] = str(base.config_path(agent)) if which == "folder" else str(repo)
    with pytest.raises(TypeError, match="materialize"):
        providers.get("claude").materialize(bundle, given["folder"], given["cwd"], {})
    assert not base.config_path(agent).exists()


@pytest.mark.parametrize("which", ["folder", "cwd"])
def test_materialize_refuses_a_handle_of_another_place_writing_nothing(repo, lado_home, which):
    agent, folder, bundle = _claude_bundle(repo)
    given = {"folder": folder, "cwd": places.local(str(repo))}
    given[which] = places.Handle(ELSEWHERE, given[which].path)
    with pytest.raises(places.ForeignPlace, match="materialize.*test-box"):
        providers.get("claude").materialize(bundle, given["folder"], given["cwd"], {})
    assert not base.config_path(agent).exists()


def test_render_refuses_a_plain_path(repo, lado_home):
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    with pytest.raises(TypeError, match="render"):
        providers.get("claude").render(
            agent, sess, providers.AgentSpec("r"), base.config_path(agent)
        )


def test_render_writes_the_place_s_paths(repo, lado_home):
    """A handle's path is text for the place's process, whatever the place."""
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    folder = places.Handle(ELSEWHERE, places.local("/srv/agents/s/w1").path)
    bundle = providers.get("claude").render(agent, sess, providers.AgentSpec("r"), folder)
    assert "/srv/agents/s/w1/mcp.json" in bundle.launch.argv


@pytest.mark.parametrize("which", ["folder", "cwd"])
def test_a_codex_bundle_at_another_place_is_refused_running_and_writing_nothing(
    repo, lado_home, monkeypatch, which
):
    """Its catalogue and its sandbox's probe are asked at the place: not here for another."""
    monkeypatch.setattr(subprocess, "Popen", _no_process)
    monkeypatch.setattr(codex, "_sandbox_error", _no_process)
    codex_cli = providers.get("codex")
    sess = state.Session("s", str(repo), "default", "codex")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "codex")
    folder = places.agent_folder(agent, sess)
    spec = providers.AgentSpec("r", model="m1", servers=(record._server(),))
    bundle = codex_cli.render(agent, sess, spec, folder)
    given = {"folder": folder, "cwd": places.local(str(repo))}
    given[which] = places.Handle(ELSEWHERE, given[which].path)
    with pytest.raises(places.ForeignPlace, match="materialize.*test-box"):
        codex_cli.materialize(bundle, given["folder"], given["cwd"], {})
    assert not base.config_path(agent).exists()


def _family(name, repo, home):
    """An OpenCode or Kilo agent of `repo` whose user, under `home`, has a model memory and TUI
    settings; its provider, the agent, its folder and its spec."""
    users = home / "user" / ".local" / "state" / name
    users.mkdir(parents=True)
    (users / "model.json").write_text(record._memory(name))
    (users / "kv.json").write_text('{"theme":"x"}')
    sess = state.Session("s", str(repo), None, name)
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, name)
    spec = providers.AgentSpec("r", environ={"HOME": str(home / "user")})
    return providers.get(name), agent, places.agent_folder(agent, sess), spec, sess


@pytest.mark.parametrize("which", ["folder", "cwd"])
@pytest.mark.parametrize("name", record.FAMILY)
def test_an_opencode_or_kilo_bundle_at_another_place_is_refused_writing_nothing(
    repo, lado_home, tmp_path, monkeypatch, name, which
):
    monkeypatch.setattr(subprocess, "Popen", _no_process)
    provider, agent, folder, spec, sess = _family(name, repo, tmp_path)
    bundle = provider.render(agent, sess, spec, folder)
    given = {"folder": folder, "cwd": places.local(str(repo))}
    given[which] = places.Handle(ELSEWHERE, given[which].path)
    with pytest.raises(places.ForeignPlace, match="materialize.*test-box"):
        provider.materialize(bundle, given["folder"], given["cwd"], {})
    assert not base.config_path(agent).exists()
    assert not base.state_path(agent).exists()


@pytest.mark.parametrize("name", record.FAMILY)
def test_opencode_s_and_kilo_s_state_is_seeded_at_materialize_only(repo, lado_home, tmp_path, name):
    provider, agent, folder, spec, sess = _family(name, repo, tmp_path)
    users = tmp_path / "user" / ".local" / "state" / name
    (users / "model.json").write_text("{not json")
    bundle = provider.render(agent, sess, spec, folder)
    assert not base.state_path(agent).exists()
    assert bundle.launch.warnings == []  # the user's memory is not read at render
    launch, _ = provider.materialize(bundle, folder, places.local(str(repo)), {})
    own = base.state_path(agent) / name
    assert (own / "kv.json").read_text() == '{"theme":"x"}'
    assert not (own / "model.json").exists()
    assert launch.warnings == [
        f"{users / 'model.json'} cannot be read, so the agent starts without it: "
        "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"
    ]


@pytest.mark.parametrize("name", record.FAMILY)
def test_a_kit_s_placeholder_stays_in_opencode_s_and_kilo_s_config(repo, lado_home, tmp_path, name):
    """Only the hooks and the MCP servers LADO's interpreter runs get it, in the file and in
    the variable of its text alike."""
    provider, agent, folder, spec, sess = _family(name, repo, tmp_path)
    kit = base.McpServer(
        mcp_exec.wrap("notes", ["node", "s.js", base.LADO], {}, python=base.LADO),
        {"RUN": f"{base.LADO} go"},
    )
    lado = base.McpServer(interpreter.run_module("lado.mcp_stdio", python=base.LADO))
    spec = dataclasses.replace(spec, mcp={"lado": lado, "notes": kit})
    bundle = provider.render(agent, sess, spec, folder)
    launch = base.write(bundle, base.config_path(agent), ODD_PYTHON)
    text = (base.config_path(agent) / provider.config_file_name).read_text()
    assert launch.env[provider.config_variable] == text
    config = json.loads(text)
    assert config["mcp"]["lado"]["command"][0] == ODD_PYTHON
    assert config["mcp"]["notes"]["command"][0] == ODD_PYTHON
    assert config["mcp"]["notes"]["command"][-1] == base.LADO
    assert config["mcp"]["notes"]["environment"] == {"RUN": f"{base.LADO} go"}
    hooks = config["plugin"][0][1]["hooks"]
    assert hooks and all(argv[0] == ODD_PYTHON for argv in hooks.values())
    tui = json.loads((base.config_path(agent) / "tui.json").read_text())
    assert tui["plugin"][0][1]["hook"][0] == ODD_PYTHON


def test_a_launch_again_without_skills_leaves_none(repo, lado_home, tmp_path):
    skill_dir = tmp_path / "notes"
    skill_dir.mkdir()
    claude = providers.get("claude")
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    folder, handle = base.config_path(agent), places.agent_folder(agent, sess)
    with_skills = providers.AgentSpec("r", skills={"notes": skill_dir})
    base.write(claude.render(agent, sess, with_skills, handle), folder)
    assert (folder / "skills" / ".claude" / "skills" / "notes").is_symlink()
    base.write(claude.render(agent, sess, providers.AgentSpec("r"), handle), folder)
    assert not (folder / "skills").exists()


def test_the_providers_that_render_are_named():
    """A provider that starts or stops rendering its launch changes this list."""
    rendering = {name for name in providers.names() if base.renders(providers.get(name))}
    assert rendering == {"claude", "codex"}
    assert set(providers.names()) - rendering == {"kilo", "opencode"}
