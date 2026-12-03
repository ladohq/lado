"""`--agent-api inprocess|server` (tests/agent_api_mode.py): the integration tests' Agent API
mode, the run's header naming it, and a test pinned to one mode with its reason."""

import pytest

pytest_plugins = "pytester"


@pytest.fixture
def suite(pytester):
    pytester.makeconftest("pytest_plugins = ['agent_api_mode']")
    pytester.makeini(
        "[pytest]\nmarkers =\n"
        "    agent_api(mode, reason): pinned\n"
        "    own_server: starts its own server\n"
    )
    pytester.makepyfile(
        test_modes="""
import pytest

def test_either(request):
    print("mode", request.config.getoption("agent_api"))

@pytest.mark.agent_api("server", reason="a lost answer asked for again")
def test_server_only():
    pass

@pytest.mark.agent_api("inprocess", reason="the old argv")
def test_inprocess_only():
    pass
"""
    )
    return pytester


def run(suite, *args):
    """A run in this process without pytest-playwright, which refuses a test run inside a
    test."""
    return suite.runpytest("-p", "no:playwright", *args)


def test_the_default_mode_is_inprocess_and_the_header_names_it(suite):
    result = run(suite, "-s", "-v", "-rs")
    result.stdout.fnmatch_lines(["agent API: inprocess*", "*mode inprocess*"])
    result.stdout.fnmatch_lines(
        [
            "*::test_server_only SKIPPED*",
            "SKIPPED [[]1[]] test_modes.py:*: agent API server only: a lost answer asked for again",
        ]
    )
    result.assert_outcomes(passed=2, skipped=1)


def test_server_mode_skips_the_inprocess_pins_with_their_reason(suite):
    result = run(suite, "-s", "-v", "-rs", "--agent-api", "server")
    result.stdout.fnmatch_lines(["agent API: server*", "*mode server*"])
    result.stdout.fnmatch_lines(
        [
            "*::test_inprocess_only SKIPPED*",
            "SKIPPED [[]1[]] test_modes.py:*: agent API inprocess only: the old argv",
        ]
    )
    result.assert_outcomes(passed=2, skipped=1)


def test_an_unknown_mode_is_a_usage_error(suite):
    result = run(suite, "--agent-api", "remote")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*--agent-api*invalid choice*remote*"])


@pytest.mark.parametrize(
    "mark, what",
    [
        ('agent_api("server")', "no reason"),
        ('agent_api("server", reason="")', "no reason"),
        ('agent_api("remote", reason="why")', "mode 'remote'"),
        ('agent_api(reason="why")', "mode None"),
    ],
)
def test_a_pin_without_a_reason_or_with_an_unknown_mode_fails_the_collection(suite, mark, what):
    suite.makepyfile(
        test_bad=f"import pytest\n\n@pytest.mark.{mark}\ndef test_pinned():\n    pass\n"
    )
    result = run(suite)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*test_bad.py::test_pinned*{what}*"])
