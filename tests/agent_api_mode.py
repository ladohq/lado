"""`pytest --agent-api inprocess|server`: the Agent API mode of the integration tests.

`inprocess` (the default) runs every test as before: the hooks and `lado mcp` run the
server half in their own process. `server` runs every integration test with
`LADO_AGENT_API=server` and a `lado server` of its own (tests/integration/conftest.py,
`isolated`), so the hooks reach it over the Agent API's socket. CI runs both
(.github/workflows/ci.yml). The run's header names the mode.

A test that only means something in one mode is marked `agent_api("<mode>", reason="...")`:
in the other mode's run it is skipped with "agent API <mode> only: <reason>", never
deselected without a word; a pin without a reason or with an unknown mode stops the run at
collection, naming the test. tests/conftest.py loads this plugin.
"""

import pytest

INPROCESS = "inprocess"
SERVER = "server"
MODES = (INPROCESS, SERVER)


def pytest_addoption(parser):
    parser.addoption(
        "--agent-api",
        choices=MODES,
        default=INPROCESS,
        help="the integration tests' Agent API mode: inprocess (default) or server, where "
        "each test has a lado server of its own",
    )


def mode(config) -> str:
    return config.getoption("agent_api")


def pytest_report_header(config):
    return f"agent API: {mode(config)}"


def pytest_collection_modifyitems(config, items):
    run = mode(config)
    for item in items:
        for mark in item.iter_markers("agent_api"):
            pinned = mark.args[0] if mark.args else None
            reason = mark.kwargs.get("reason")
            if pinned not in MODES:
                raise pytest.UsageError(
                    f"{item.nodeid}: agent_api mark of mode {pinned!r}: one of {', '.join(MODES)}"
                )
            if not reason:
                raise pytest.UsageError(
                    f'{item.nodeid}: agent_api("{pinned}") mark with no reason: say why the '
                    "test means something only in that mode"
                )
            if pinned != run:
                item.add_marker(pytest.mark.skip(reason=f"agent API {pinned} only: {reason}"))
