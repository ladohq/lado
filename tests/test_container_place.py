"""The tests' container place without Docker: its launch helper mirrors the runtime's launch
order (a change of that order fails here, naming container_place.launch_fake to follow it),
and the fake provider renders for a folder there with the container's paths. The place
itself runs under the marker container (tests/container/)."""

import ast
import inspect
import json
from pathlib import PurePosixPath

import container_place
import fake_provider
import pytest

from lado import places, providers, runtime, state
from lado.errors import ExecutionError
from lado.providers import base


def calls_in_order(function, names: set[str]) -> list[str]:
    """The calls of `function` whose name (or attribute) is one of `names`, in source order."""
    tree = ast.parse(inspect.getsource(function).lstrip())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = node.func.attr if isinstance(node.func, ast.Attribute) else None
            called = called or (node.func.id if isinstance(node.func, ast.Name) else None)
            if called in names:
                found.append((node.lineno, node.col_offset, called))
    return [name for *_, name in sorted(found)]


def test_launch_fake_mirrors_the_runtime_s_launch_order():
    """container_place.launch_fake does what runtime._start_session does for its supervisor,
    in this order; when this fails, the runtime's launch changed: change launch_fake the same
    way, then this list."""
    start = {"_add_agent", "_launch_command", "_before_window", "start_host", "window_opened"}
    assert calls_in_order(runtime._start_session, start) == [
        "_add_agent",
        "_launch_command",
        "_before_window",
        "start_host",
        "window_opened",
    ]
    assert calls_in_order(runtime._before_window, {"_launch_env", "materialize", "_command"}) == [
        "_launch_env",
        "materialize",
        "_command",
    ]
    assert calls_in_order(runtime._command, {"command"}) == ["command"]
    assert calls_in_order(base.prepare, {"agent_folder", "render"}) == ["agent_folder", "render"]
    mirrored = {
        "_add_agent",
        "mcp_server",
        "render",
        "agent_env",
        "materialize",
        "put_file",
        "run_module",
        "start_host",
        "window_opened",
    }
    assert calls_in_order(container_place.launch_fake, mirrored) == [
        "_add_agent",
        "mcp_server",
        "render",
        "agent_env",
        "materialize",
        "put_file",
        "run_module",
        "start_host",
        "window_opened",
    ]


def test_the_fake_provider_renders_the_container_s_paths(lado_home, monkeypatch):
    for fake in fake_provider.FAKES:
        monkeypatch.setitem(providers._PROVIDERS, fake.name, fake)
    state.add_session(state.Session("box", "/work/repo", None, "fake"))
    agent = state.Agent(
        "box", "supervisor", "lead", "/work/repo", None, None, state.STARTING, "fake"
    )
    state.add_agent(agent)
    folder = container_place.place("c1").agent_folder("box", "supervisor")
    spec = base.AgentSpec(prompt="p")
    spec.mcp["lado"] = base.McpServer(["lado-mcp"], {"LADO_AGENT_API_ADDRESS": "tcp://h:1"})
    bundle = fake_provider.FAKES[0].render(agent, state.get_session("box"), spec, folder)
    mounted = str(container_place.MOUNTED)
    assert bundle.launch.argv == [
        base.LADO,
        f"{mounted}/fake_agent.py",
        "/agent/box/supervisor/fake.json",
    ]
    config = bundle.files["fake.json"].data
    assert config["mcp"]["lado"]["command"] == [base.LADO, f"{mounted}/fake_provider.py", "mcp"]
    assert all(hook[1] == f"{mounted}/fake_provider.py" for hook in config["hooks"].values())
    assert config["inputs"] == "/agent/box/supervisor/logs/inputs.jsonl"
    assert str(lado_home) not in json.dumps(config["hooks"]) + config["inputs"] + config["seen"]
    local = fake_provider.FAKES[0].render(
        agent, state.get_session("box"), spec, places.local("/x/a")
    )
    assert local.launch.argv[1] == str(fake_provider.AGENT)  # here, as before


def test_install_chooses_the_place_of_the_registry_s_sessions(tmp_path, monkeypatch):
    registry = tmp_path / "places.json"
    container_place.install(registry, monkeypatch.setattr)
    state.add_session(state.Session("box", "/work/repo", None, "fake"))
    state.add_session(state.Session("here", "/r", None, "fake"))
    assert places.of(state.get_session("box")) == places.LOCAL  # no file yet
    registry.write_text(json.dumps({"box": "c1"}))
    assert places.of(state.get_session("box")) == container_place.place("c1")
    assert places.of(state.get_session("here")) == places.LOCAL
    assert places.repo(state.get_session("box")).path == PurePosixPath("/work/repo")
    from lado import execution, git_workspace

    assert isinstance(execution.for_session("box"), container_place.ContainerBackend)
    assert isinstance(execution.for_session("here"), execution.LocalBackend)
    found = git_workspace.for_session(state.get_session("box"))
    assert isinstance(found, container_place.ContainerGitWorkspace)
    assert found.root == container_place.place("c1").repo()


@pytest.mark.parametrize(
    "said",
    [
        "docker inspect failed: Error: No such object: c1",  # Docker 27
        "docker inspect failed: error: no such object: c1",  # Docker 29
        "docker inspect failed: Error response from daemon: No such container: c1",
    ],
)
def test_a_gone_container_is_not_alive_in_any_docker_s_words(monkeypatch, said):
    def docker(*args, **kwargs):
        raise ExecutionError(said)

    monkeypatch.setattr(container_place, "docker", docker)
    assert not container_place.ContainerBackend(container_place.place("c1")).alive("s")


def test_another_docker_failure_is_raised(monkeypatch):
    def docker(*args, **kwargs):
        raise ExecutionError("docker inspect failed: permission denied")

    monkeypatch.setattr(container_place, "docker", docker)
    with pytest.raises(ExecutionError, match="permission denied"):
        container_place.ContainerBackend(container_place.place("c1")).alive("s")
