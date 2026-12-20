import subprocess
import sys
from importlib.metadata import version

import lado


def _modules_after(code: str) -> set[str]:
    """The modules a fresh LADO process has loaded after `code`."""
    shown = f"{code}; import sys; print(' '.join(sys.modules))"
    done = subprocess.run([sys.executable, "-c", shown], capture_output=True, text=True, check=True)
    return set(done.stdout.split())


def test_the_version_is_the_installed_package_s():
    assert lado.__version__ == version("lado")


def test_importing_lado_and_its_hooks_does_not_read_the_package_metadata():
    """Every hook process imports them: the metadata costs 15-20 ms each time."""
    assert "importlib.metadata" not in _modules_after("import lado")
    assert "importlib.metadata" not in _modules_after("import lado.hooks")


def test_the_hook_client_loads_no_lado_state():
    """The client half of a hook (lado.agent_client) reaches LADO's state only through the
    server half: it must run where that state is out of reach."""
    loaded = _modules_after("import lado.agent_client")
    assert {"lado.state", "lado.runtime", "lado.tmux"}.isdisjoint(loaded)


def test_the_mcp_front_loads_no_lado_state():
    """The front of `lado mcp` (lado.mcp_stdio) reaches LADO's state only through the server
    half (lado.agent_client): it must run where that state is out of reach."""
    loaded = _modules_after("import lado.mcp_stdio")
    assert {"lado.state", "lado.runtime", "lado.tmux"}.isdisjoint(loaded)


def test_a_hook_process_does_not_load_the_http_client_of_the_model_servers():
    """It costs every hook about 15 ms, and only a launch or a probe needs it."""
    assert "lado.model_servers" not in _modules_after("import lado.hooks")


def test_the_cli_imports_what_only_some_commands_need_in_those_commands():
    loaded = _modules_after("import lado.cli")
    lazy = {
        "lado.doctor",
        "lado.update",
        "lado.self_update",
        "lado.server",
        "lado.stats",
        "lado.bug_report",
        "webbrowser",
        "importlib.metadata",
    }
    assert lazy.isdisjoint(loaded)


def test_the_error_journal_imports_nothing_heavy():
    """Every hook and LADO process imports lado.telemetry; only its sender goes to the
    network, and only the report reads the providers, kits and installer."""
    loaded = _modules_after("import lado.telemetry")
    heavy = {"urllib.request", "http.client", "ssl", "lado.doctor", "lado.update", "lado.kits"}
    assert heavy.isdisjoint(loaded)
    assert "importlib.metadata" not in loaded


def test_a_lado_command_that_does_not_show_the_version_does_not_read_it(tmp_path, monkeypatch):
    """`lado hook`, `lado mcp` and `lado loop` build the whole parser, `--version` too."""
    monkeypatch.setenv("LADO_HOME", str(tmp_path))
    run_loop = "from lado import cli; cli.main(['loop', 'no-such-session'])"
    assert "importlib.metadata" not in _modules_after(run_loop)


def test_the_hook_s_entry_loads_neither_lado_state_nor_the_cli_nor_the_mcp_sdk():
    """Every hook process starts with it (lado.hook_entry): what it loads is the hook's
    cost, and its client must run where LADO's state is out of reach."""
    for module in ("lado.hook_entry", "lado.agent_client", "lado.agent_queue"):
        loaded = _modules_after(f"import {module}")
        heavy = {"mcp", "lado.cli", "lado.state", "lado.runtime", "lado.tmux", "lado.mcp_server"}
        assert heavy.isdisjoint(loaded), (module, heavy & loaded)


def test_the_error_lines_load_no_lado_state():
    """The hook's client writes its log and scrubs its errors with them (lado.error_lines),
    where LADO's state is out of reach."""
    loaded = _modules_after("import lado.error_lines")
    assert {"lado.state", "lado.runtime", "lado.tmux"}.isdisjoint(loaded)
